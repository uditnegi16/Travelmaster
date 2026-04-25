"""
Hotel Search Service.

This module is the business orchestrator for hotel search operations.
It coordinates between adapters, normalizers, and applies business rules.

Responsibilities:
- Resolve city names to IATA codes
- Orchestrate calls to search and ratings adapters
- Apply business rules (filtering, sorting, limiting)
- Return validated HotelOption schema objects

Architecture Layer: Service
- NO direct API calls
- NO data normalization (delegates to normalizer)
- NO schema definitions
- YES business logic and orchestration
"""
from core.timing import Timer
from core.amadeus_iata import UnknownCityError, resolve_city_to_iata
from core.logging import get_logger
from shared.schemas import HotelOption
from .adapters.ratings_api import get_hotel_ratings_api
from .adapters.search_api import search_hotels_api
from .normalize import normalize_hotels
from nlp.hotel_intent_extractor import extract_hotel_intent
from postprocessing.hotel_enrichment import enrich_hotels, EnrichmentResult
from core.cache import cache_get, cache_set
from core.circuit_breakers import hotel_breaker
import pybreaker
logger = get_logger(__name__)


class HotelSearchError(RuntimeError):
    """
    Custom exception raised when hotel search orchestration fails.
    
    This exception wraps all service-layer errors that are not validation
    or city resolution errors.
    """
    pass


def search_hotels(
    query: str | None = None,
    *,
    city: str | None = None,
    check_in: str | None = None,
    check_out: str | None = None,
    guests: int = 1,
    max_price: int | None = None,
    min_stars: int | float | None = None,
    amenities: list[str] | None = None,
    preferences: dict | None = None,
    limit: int = 5,
) -> list[HotelOption]:
    cache_key = f"hotels:{city}:{check_in}:{check_out}:{guests}:{limit}"

    cached = cache_get(cache_key)
    if cached:
        logger.info("HOTEL CACHE HIT")
        return [HotelOption(**h) for h in cached]

    with Timer("HOTELS_TOTAL"):
        if query:
            logger.info(f"NLP mode: extracting intent from query: '{query}'")
            try:
                intent = extract_hotel_intent(query)
                city = intent.city
                check_in = intent.check_in
                check_out = intent.check_out
                guests = intent.guests

                if intent.max_price is not None:
                    max_price = intent.max_price
                if intent.min_stars is not None:
                    min_stars = intent.min_stars
                if intent.amenities:
                    amenities = intent.amenities
                if intent.preferences:
                    preferences = intent.preferences

            except Exception as e:
                logger.error(f"NLP extraction failed: {e}")
                raise ValueError(f"Failed to extract intent from query: {e}") from e

        if not city or not isinstance(city, str) or not city.strip():
            raise ValueError("city must be a non-empty string")

        city = city.strip()

        if limit <= 0:
            limit = 5

        if max_price is not None and max_price <= 0:
            max_price = None

        logger.info(
            f"Starting hotel search for city='{city}', max_price={max_price}, limit={limit}, preferences={preferences}"
        )

        try:
            city_iata = resolve_city_to_iata(city)
            logger.info(f"Resolved city '{city}' to IATA code '{city_iata}'")

            try:
                raw_hotels = hotel_breaker.call(
                    search_hotels_api,
                    city_iata=city_iata,
                    adults=guests,
                    check_in=check_in,
                    check_out=check_out,
                    max_results=max(limit * 3, 30),
                )
            except pybreaker.CircuitBreakerError:
                logger.warning("Hotel circuit breaker OPEN - returning empty hotels")
                return []
            except Exception as e:
                logger.warning(f"Hotel API failed gracefully: {e}")
                return []

            logger.info(f"Retrieved {len(raw_hotels)} raw hotel(s) from search API")

            ratings_map = {}
            logger.info("Skipping hotel ratings lookup - Amadeus removed")

            hotels = normalize_hotels(raw_hotels, ratings_map, check_in, check_out)
            logger.info(
                f"Normalized {len(hotels)} hotels into schema objects with check_in={check_in}, check_out={check_out}"
            )

            if max_price is not None:
                before = len(hotels)
                hotels = [h for h in hotels if h.price_per_night <= max_price]
                logger.info(f"Price filter: {before} -> {len(hotels)} hotels")

            if min_stars is not None:
                before = len(hotels)
                hotels = [h for h in hotels if h.star_category >= min_stars]
                logger.info(f"Star filter: {before} -> {len(hotels)} hotels")

            if amenities:
                before = len(hotels)
                filtered = []
                for h in hotels:
                    hotel_amenities_lower = [a.lower() for a in h.amenities]
                    if all(
                        any(req.lower() in ha for ha in hotel_amenities_lower)
                        for req in amenities
                    ):
                        filtered.append(h)
                hotels = filtered
                logger.info(f"Amenity filter: {before} -> {len(hotels)} hotels")

            if hotels and (preferences or len(hotels) > 1):
                try:
                    enrichment_result = enrich_hotels(hotels, preferences or {})
                    enriched_hotels = enrichment_result.enriched_hotels
                    enriched_hotels.sort(key=lambda eh: eh.rank)
                    enriched_hotels = enriched_hotels[:limit]
                    hotels = [eh.hotel for eh in enriched_hotels]
                except Exception as e:
                    logger.warning(f"Hotel enrichment failed gracefully: {e}")
                    hotels = hotels[:limit]
            else:
                hotels.sort(key=lambda h: h.price_per_night)
                hotels = hotels[:limit]

            logger.info(f"Hotel search complete: returning {len(hotels)} hotel(s) for '{city}'")

            cache_set(
                cache_key,
                [h.model_dump() if hasattr(h, "model_dump") else h.dict() for h in hotels],
            )

            return hotels

        except (ValueError, UnknownCityError):
            raise

        except Exception as e:
            logger.warning(f"Hotel search failed gracefully: {e}")
            return []


def search_hotels_enriched(
    query: str | None = None,
    *,
    city: str | None = None,
    check_in: str | None = None,
    check_out: str | None = None,
    guests: int = 1,
    max_price: int | None = None,
    min_stars: int | float | None = None,
    amenities: list[str] | None = None,
    preferences: dict | None = None,
    limit: int = 5,
) -> EnrichmentResult:
    try:
        hotels = search_hotels(
            query=query,
            city=city,
            check_in=check_in,
            check_out=check_out,
            guests=guests,
            max_price=max_price,
            min_stars=min_stars,
            amenities=amenities,
            preferences=preferences,
            limit=limit,
        )

        if not hotels:
            return EnrichmentResult(
                enriched_hotels=[],
                market_analysis={},
                best_choice=None,
            )

        result = enrich_hotels(hotels, preferences or {})
        result.enriched_hotels.sort(key=lambda eh: eh.rank)
        result.enriched_hotels = result.enriched_hotels[:limit]
        return result

    except Exception as e:
        logger.warning(f"Enriched hotel search failed gracefully: {e}")
        return EnrichmentResult(
            enriched_hotels=[],
            market_analysis={},
            best_choice=None,
        )