import json
import time
import os
from mangum import Mangum
from api.main import app

_mangum_handler = Mangum(
    app,
    lifespan="off",
    text_mime_types=[
        "application/json",
        "application/javascript",
        "application/xml",
        "application/vnd.api+json",
        "text/html",
        "text/plain",
        "text/css",
        "text/javascript",
        "text/xml",
    ]
)


def _handle_internal_run_agent(event):
    """
    Handles async Lambda self-invoke for agent execution.
    Runs the agent and writes results to DB directly.
    """
    from adapters.agent_adapter import AgentAdapter
    from api.session_routes import (
        _upsert_search_results,
        _normalize_agent_status,
        AGENT_URL,
    )
    from utils.supabase_client import supabase as _supabase
    from typing import cast, Any
    supabase = cast(Any, _supabase)

    session_id = event.get("session_id", "")
    account_id = event.get("account_id", "")
    user_query = event.get("user_query", "")

    if not session_id or not user_query:
        return {"ok": False, "error": "missing params"}

    t0 = time.time()
    try:
        adapter = AgentAdapter(agent_url=AGENT_URL)
        agent_out = adapter.call_agent({"user_query": user_query}) or {}
    except Exception as e:
        agent_out = {
            "flights": [], "hotels": [], "places": [], "weather": [],
            "budget": {}, "narrative": f"Agent failed: {e}", "agent_status": "PARTIAL",
        }

    elapsed = round(time.time() - t0, 4)
    payload_row = {
        "flights": agent_out.get("flights") or [],
        "hotels": agent_out.get("hotels") or [],
        "places": agent_out.get("places") or [],
        "weather": agent_out.get("weather") or [],
        "budget": agent_out.get("budget") or {},
        "narrative": agent_out.get("narrative") or "",
        "agent_status": _normalize_agent_status(agent_out.get("agent_status")),
        "execution_time": float(agent_out.get("execution_time") or elapsed),
    }

    _upsert_search_results(session_id, payload_row)

    supabase.schema("duosi").table("search_sessions").update(
        {"agent_status": payload_row["agent_status"], "data_source": "LIVE"}
    ).eq("search_id", session_id).execute()

    # Send trip ready email (non-blocking)
    try:
        from utils.email_service import send_trip_ready_email
        profile = supabase.schema("user_db").table("user_profiles").select(
            "email, name"
        ).eq("account_id", account_id).limit(1).execute()
        profile_rows = getattr(profile, "data", None) or []
        sess_row = supabase.schema("duosi").table("search_sessions").select(
            "from_location, to_location, start_date"
        ).eq("search_id", session_id).limit(1).execute()
        sess_data = (getattr(sess_row, "data", None) or [{}])[0]
        if profile_rows and profile_rows[0].get("email"):
            send_trip_ready_email(
                to=profile_rows[0]["email"],
                user_name=profile_rows[0].get("name") or "",
                from_location=sess_data.get("from_location") or "",
                to_location=sess_data.get("to_location") or "",
                start_date=sess_data.get("start_date") or "",
                session_id=session_id,
                app_url=os.getenv("APP_URL", "http://localhost:5173"),
            )
    except Exception as _email_err:
        import logging
        logging.getLogger(__name__).warning(f"Trip ready email failed: {_email_err}")

    return {"ok": True}


def handler(event, context):
    # Detect async self-invoke (no httpMethod = not an API Gateway event)
    if event.get("source") == "internal" and event.get("action") == "run_agent":
        return _handle_internal_run_agent(event)

    # Normal API Gateway request — pass to FastAPI via Mangum
    return _mangum_handler(event, context)