import pybreaker

flight_breaker = pybreaker.CircuitBreaker(
    fail_max=3,
    reset_timeout=30,
    name="flight_api",
)

hotel_breaker = pybreaker.CircuitBreaker(
    fail_max=3,
    reset_timeout=30,
    name="hotel_api",
)

places_breaker = pybreaker.CircuitBreaker(
    fail_max=3,
    reset_timeout=30,
    name="places_api",
)

weather_breaker = pybreaker.CircuitBreaker(
    fail_max=3,
    reset_timeout=30,
    name="weather_api",
)
import pybreaker

flight_breaker = pybreaker.CircuitBreaker(fail_max=3, reset_timeout=30, name="flight_api")
hotel_breaker = pybreaker.CircuitBreaker(fail_max=3, reset_timeout=30, name="hotel_api")
places_breaker = pybreaker.CircuitBreaker(fail_max=3, reset_timeout=30, name="places_api")
weather_breaker = pybreaker.CircuitBreaker(fail_max=3, reset_timeout=30, name="weather_api")