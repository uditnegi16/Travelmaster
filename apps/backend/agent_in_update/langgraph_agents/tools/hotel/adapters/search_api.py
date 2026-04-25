from __future__ import annotations

import requests
from core.logging import get_logger

logger = get_logger(__name__)

CITY_IATA_TO_CITY = {
    "DEL": "Delhi",
    "BOM": "Mumbai",
    "BLR": "Bengaluru",
    "MAA": "Chennai",
    "CCU": "Kolkata",
    "GOI": "Goa",
    "HYD": "Hyderabad",
    "PNQ": "Pune",
    "JAI": "Jaipur",
    "COK": "Kochi",
}

HOTEL_PRICE_ESTIMATES = [2500, 3200, 4500, 5500, 7000]


def _booking_url(name: str, city: str, check_in: str | None, check_out: str | None) -> str:
    query = f"{name} {city} hotel booking".strip().replace(" ", "+")
    url = f"https://www.google.com/travel/hotels?q={query}"
    if check_in:
        url += f"&checkin={check_in}"
    if check_out:
        url += f"&checkout={check_out}"
    return url


def search_hotels_api(
    city_iata: str,
    adults: int = 1,
    check_in: str | None = None,
    check_out: str | None = None,
    radius_km: int = 50,
    max_results: int = 50,
) -> list[dict]:
    city_code = (city_iata or "").strip().upper()
    city = CITY_IATA_TO_CITY.get(city_code, city_code)

    logger.info(f"Starting OSM/Nominatim hotel search for city={city}, adults={adults}, max_results={max_results}")

    try:
        response = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q": f"hotels in {city}, India",
                "format": "json",
                "limit": min(max_results, 20),
                "addressdetails": 1,
            },
            headers={
                "User-Agent": "TravelGuru/1.0 portfolio project"
            },
            timeout=15,
        )
        response.raise_for_status()
        results = response.json()

        mapped_hotels = []

        for idx, item in enumerate(results):
            name = (
                item.get("name")
                or item.get("display_name", "").split(",")[0]
                or f"{city} Hotel {idx + 1}"
            ).strip()

            if not name:
                continue

            price = HOTEL_PRICE_ESTIMATES[idx % len(HOTEL_PRICE_ESTIMATES)]
            rating = 3 + (idx % 3)

            mapped_hotels.append({
                "hotel": {
                    "hotelId": str(item.get("osm_id") or f"{city_code}_{idx}"),
                    "name": name,
                    "cityCode": city_code,
                    "geoCode": {
                        "latitude": float(item.get("lat", 0)),
                        "longitude": float(item.get("lon", 0)),
                    },
                    "address": {
                        "cityName": city,
                        "countryCode": "IN",
                    },
                    "rating": str(rating),
                    "amenities": ["booking_link_available"],
                },
                "offers": [
                    {
                        "id": f"{item.get('osm_id') or idx}_offer",
                        "price": {
                            "total": str(price),
                            "currency": "INR",
                        },
                        "checkInDate": check_in,
                        "checkOutDate": check_out,
                    }
                ],
                "booking_url": _booking_url(name, city, check_in, check_out),
            })

        logger.info(f"OSM/Nominatim hotel search returned {len(mapped_hotels)} mapped hotel(s) for {city}")
        return mapped_hotels[:max_results]

    except Exception as e:
        logger.error(f"OSM/Nominatim hotel search failed: {e}")
        return []