from __future__ import annotations

import requests
from datetime import datetime
from typing import Any

from core.config import DUFFEL_ACCESS_TOKEN, DUFFEL_BASE_URL, DUFFEL_TIMEOUT, DUFFEL_API_VERSION
from core.logging import get_logger

logger = get_logger(__name__)

AIRLINE_NAMES = {
    "AI": "Air India",
    "6E": "IndiGo",
    "UK": "Vistara",
    "SG": "SpiceJet",
    "QP": "Akasa Air",
    "BA": "British Airways",
    "ZZ": "Duffel Airways",
}
class DuffelFlightAPIError(RuntimeError):
    pass


def _headers() -> dict[str, str]:
    if not DUFFEL_ACCESS_TOKEN:
        raise DuffelFlightAPIError("DUFFEL_ACCESS_TOKEN is not configured")

    return {
        "Authorization": f"Bearer {DUFFEL_ACCESS_TOKEN}",
        "Duffel-Version": DUFFEL_API_VERSION,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _iso_duration(start: str, end: str) -> str:
    try:
        s = datetime.fromisoformat(start.replace("Z", "+00:00"))
        e = datetime.fromisoformat(end.replace("Z", "+00:00"))
        mins = int((e - s).total_seconds() // 60)
        h, m = divmod(max(mins, 0), 60)
        return f"PT{h}H{m}M"
    except Exception:
        return ""


def _duffel_offer_to_amadeus_like(offer: dict[str, Any], currency: str) -> dict[str, Any] | None:
    slices = offer.get("slices") or []
    if not slices:
        return None

    first_slice = slices[0]
    segments = first_slice.get("segments") or []
    if not segments:
        return None

    converted_segments = []

    for seg in segments:
        origin = seg.get("origin") or {}
        destination = seg.get("destination") or {}
        marketing_carrier = seg.get("marketing_carrier") or {}
        operating_carrier = seg.get("operating_carrier") or marketing_carrier

        dep_time = seg.get("departing_at") or ""
        arr_time = seg.get("arriving_at") or ""

        converted_segments.append({
            "departure": {
                "iataCode": origin.get("iata_code") or "",
                "at": dep_time,
            },
            "arrival": {
                "iataCode": destination.get("iata_code") or "",
                "at": arr_time,
            },
            "carrierCode": marketing_carrier.get("iata_code") or operating_carrier.get("iata_code") or "",
            "carrierName": marketing_carrier.get("name") or operating_carrier.get("name") or "",
            "number": seg.get("marketing_carrier_flight_number") or "",
            "duration": _iso_duration(dep_time, arr_time),
            "cabin": "ECONOMY",
        })

    first_dep = converted_segments[0]["departure"]["at"]
    last_arr = converted_segments[-1]["arrival"]["at"]

    amount = offer.get("total_amount") or offer.get("base_amount") or "0"
    offer_currency = offer.get("total_currency") or currency

    total_duration = _iso_duration(first_dep, last_arr)

    return {
        "id": offer.get("id") or "",
        "source": "DUFFEL",
        "price": {
            "grandTotal": amount,
            "total": amount,
            "currency": offer_currency,
        },
        "itineraries": [
            {
                "duration": total_duration,
                "segments": converted_segments,
            }
        ],
        "duffel_offer_id": offer.get("id"),
        "booking_url": (
            f"https://www.google.com/travel/flights?q={converted_segments[0]['departure']['iataCode']}"
            f"%20to%20{converted_segments[-1]['arrival']['iataCode']}"
            f"%20flights%20{converted_segments[0]['departure']['at'][:10]}"
        ),
        "duffel_offer_id": offer.get("id") or "",
    }


def search_flights_duffel_api(
    origin_iata: str,
    destination_iata: str,
    departure_date: str,
    adults: int = 1,
    travel_class: str = "ECONOMY",
    non_stop: bool = False,
    max_results: int = 10,
    currency: str = "INR",
) -> list[dict]:
    logger.info(
        "Searching Duffel flights: %s → %s date=%s adults=%s class=%s non_stop=%s",
        origin_iata,
        destination_iata,
        departure_date,
        adults,
        travel_class,
        non_stop,
    )

    cabin_class = {
        "ECONOMY": "economy",
        "PREMIUM_ECONOMY": "premium_economy",
        "BUSINESS": "business",
        "FIRST": "first",
    }.get((travel_class or "ECONOMY").upper(), "economy")

    passengers = [{"type": "adult"} for _ in range(max(1, adults))]

    payload = {
    "data": {
        "private_fares": {},
        "slices": [
                {
                    "origin": origin_iata.upper(),
                    "destination": destination_iata.upper(),
                    "departure_date": departure_date,
                }
            ],
            "passengers": passengers,
            "cabin_class": cabin_class,
            "return_offers": True,
        }
    }

    if non_stop:
        payload["data"]["max_connections"] = 0

    url = f"{DUFFEL_BASE_URL.rstrip('/')}/air/offer_requests"

    try:
        response = requests.post(
            url,
            headers=_headers(),
            json=payload,
            timeout=DUFFEL_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json().get("data") or {}

        offers = data.get("offers") or []
        logger.info("Duffel returned %s raw offer(s)", len(offers))

        converted = []
        for offer in offers[:max_results]:
            mapped = _duffel_offer_to_amadeus_like(offer, currency)
            if mapped:
                converted.append(mapped)

        logger.info("Duffel mapped %s offer(s) to internal flight format", len(converted))
        return converted

    except requests.exceptions.HTTPError as e:
        logger.error("Duffel HTTP error: %s | body=%s", e, getattr(e.response, "text", ""))
        return []
    except requests.exceptions.RequestException as e:
        logger.error("Duffel request failed: %s", e)
        return []
    except Exception as e:
        logger.exception("Duffel flight search failed: %s", e)
        return []