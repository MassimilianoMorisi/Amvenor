import logging
from typing import Final

from app.core.config import LogLevel

LOG_FORMAT: Final[str] = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"


def configure_logging(level: LogLevel) -> None:
    logging.basicConfig(
        level=level.value,
        format=LOG_FORMAT,
        force=True,
    )
