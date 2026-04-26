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
    import logging
    _log = logging.getLogger(__name__)
    _log.info(f"[INTERNAL] Starting agent for session={event.get('session_id')}")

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
        _log.error("[INTERNAL] Missing session_id or user_query")
        return {"ok": False, "error": "missing params"}

    t0 = time.time()
    try:
        adapter = AgentAdapter(agent_url=AGENT_URL)
        agent_out = adapter.call_agent({"user_query": user_query}) or {}
        _log.info(f"[INTERNAL] Agent returned. keys={list(agent_out.keys())}")
    except Exception as e:
        _log.error(f"[INTERNAL] Agent call failed: {e}")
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

    _log.info(f"[INTERNAL] Writing to DB. agent_status={payload_row['agent_status']}")
    _upsert_search_results(session_id, payload_row)

    supabase.schema("duosi").table("search_sessions").update(
        {"agent_status": payload_row["agent_status"], "data_source": "LIVE"}
    ).eq("search_id", session_id).execute()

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
        logging.getLogger(__name__).warning(f"Trip ready email failed: {_email_err}")

    _log.info(f"[INTERNAL] Done. session={session_id}")
    return {"ok": True}


def handler(event, context):
    import logging
    _log = logging.getLogger(__name__)
    _log.info(f"[HANDLER] event keys={list(event.keys())} source={event.get('source')} action={event.get('action')}")

    if event.get("source") == "internal" and event.get("action") == "run_agent":
        _log.info(f"[HANDLER] Detected self-invoke for session={event.get('session_id')}")
        return _handle_internal_run_agent(event)

    return _mangum_handler(event, context)