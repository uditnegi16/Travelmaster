import time
from core.logging import get_logger

logger = get_logger(__name__)


class Timer:
    def __init__(self, name: str):
        self.name = name
        self.start: float = 0.0

    def __enter__(self):
        self.start = time.time()
        return self

    def __exit__(self, exc_type, exc, tb):
        duration = (time.time() - self.start) * 1000
        logger.info(f"[TIMING] {self.name}: {duration:.2f} ms")