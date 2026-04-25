from __future__ import annotations

import requests
from core.config import OPENTRIPMAP_API_KEY
from core.logging import get_logger

logger = get_logger(__name__)

BASE_URL = "https://api.opentripmap.com/0.1/en/places"


def search_hotels_opentripmap(city: str, limit: int = 10):
    url = f"{BASE_URL}/geoname"

    geo = requests.get(
        url,
        params={"name": city, "apikey": OPENTRIPMAP_API_KEY},
        timeout=10,
    ).json()

    lat = geo.get("lat")
    lon = geo.get("lon")

    if not lat or not lon:
        return []

    url = f"{BASE_URL}/radius"

    resp = requests.get(
        url,
        params={
            "radius": 5000,
            "lon": lon,
            "lat": lat,
            "kinds": "accomodations,hotels,hostels",
            "limit": limit,
            "apikey": OPENTRIPMAP_API_KEY,
        },
        timeout=10,
    ).json()

    return resp.get("features", [])