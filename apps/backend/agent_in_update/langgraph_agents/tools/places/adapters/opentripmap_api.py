"""
OpenTripMap API adapter.
Replaces Google Places for tourist attractions.
"""

import requests

from core.config import OPENTRIPMAP_API_KEY, OPENTRIPMAP_TIMEOUT
from core.logging import get_logger

logger = get_logger(__name__)

GEONAME_URL = "https://api.opentripmap.com/0.1/en/places/geoname"
RADIUS_URL = "https://api.opentripmap.com/0.1/en/places/radius"


class OpenTripMapAPIError(RuntimeError):
    pass


def search_places_opentripmap_api(
    city: str,
    radius_m: int = 10000,
    limit: int = 20,
) -> list[dict]:
    if not OPENTRIPMAP_API_KEY:
        logger.warning("OPENTRIPMAP_API_KEY not configured — returning empty places")
        return []

    if not city or not isinstance(city, str):
        raise ValueError("city must be a non-empty string")

    city = city.strip()

    try:
        geo_res = requests.get(
            GEONAME_URL,
            params={
                "name": city,
                "country": "IN",
                "apikey": OPENTRIPMAP_API_KEY,
            },
            timeout=OPENTRIPMAP_TIMEOUT,
        )
        geo_res.raise_for_status()
        geo_data = geo_res.json()

        lat = geo_data.get("lat")
        lon = geo_data.get("lon")

        if lat is None or lon is None:
            logger.warning(f"OpenTripMap geoname returned no coordinates for city='{city}'")
            return []

        places_res = requests.get(
            RADIUS_URL,
            params={
                "radius": min(radius_m, 7000),
                "lon": lon,
                "lat": lat,
                "limit": min(limit, 50),
                "kinds": "interesting_places,architecture,historic,cultural,religion,museums,monuments",
                "format": "json",
                "apikey": OPENTRIPMAP_API_KEY,
            },
            timeout=OPENTRIPMAP_TIMEOUT,
        )
        places_res.raise_for_status()
        places = places_res.json()
        logger.info(f"OpenTripMap raw places sample: {places[:2] if isinstance(places, list) else places}")

        if not isinstance(places, list):
            logger.warning(f"OpenTripMap unexpected response type: {type(places)}")
            return []

        normalized_places = []

        for p in places:
            name = (p.get("name") or "").strip()
            if not name:
                continue

            point = p.get("point") or {}
            kinds = p.get("kinds") or ""
            blocked_kinds = ["banks", "bank", "shops", "foods", "restaurants"]
            if any(bad in kinds for bad in blocked_kinds):
                continue

            normalized_places.append({
                "id": p.get("xid") or p.get("id") or name,
                "displayName": {"text": name},
                "types": kinds.split(",") if kinds else [],
                "rating": min(float(p.get("rate") or 0), 5.0),
                "formattedAddress": "",
                "location": {
                    "latitude": point.get("lat", 0),
                    "longitude": point.get("lon", 0),
                },
                "regularOpeningHours": None,
                "priceLevel": None,
                "websiteUri": None,
                "googleMapsUri": None,
                "userRatingCount": 0,
            })

        logger.info(f"OpenTripMap returned {len(places)} raw places, normalized {len(normalized_places)} for city='{city}'")
        return normalized_places[:limit]

    except requests.exceptions.RequestException as e:
        raise OpenTripMapAPIError(f"OpenTripMap request failed: {e}") from e
    except Exception as e:
        raise OpenTripMapAPIError(f"OpenTripMap failed: {e}") from e