"""Logging setup. httpx/httpcore log full request URLs at INFO/DEBUG, and Scrapingdog takes
api_key as a query param, so those loggers are pinned to WARNING everywhere."""
import logging

QUIET_LOGGERS = ("httpx", "httpcore", "hpack", "h2")


def quiet_http_loggers() -> None:
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    quiet_http_loggers()
