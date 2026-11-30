"""Logging setup. httpx/httpcore log full request URLs at INFO/DEBUG, and Scrapingdog takes
api_key as a query param, so those loggers are pinned to WARNING everywhere."""
import logging
import re

from app.core.redact import MASK, SECRET_PARAM_NAMES

QUIET_LOGGERS = ("httpx", "httpcore", "hpack", "h2")


def quiet_http_loggers() -> None:
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


# ?access_token=... (SSE auth) and any other credential query param in a logged URL.
_QUERY_SECRET = re.compile(r"([?&](?:" + "|".join(sorted(SECRET_PARAM_NAMES)) + r")=)[^&\s\"]+", re.I)


def mask_query_secrets(text: str) -> str:
    return _QUERY_SECRET.sub(lambda m: m.group(1) + MASK, text)


class QuerySecretFilter(logging.Filter):
    """uvicorn's access log prints the full request path, including ?access_token= on SSE requests."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(mask_query_secrets(a) if isinstance(a, str) else a for a in record.args)
        if isinstance(record.msg, str):
            record.msg = mask_query_secrets(record.msg)
        return True


def install_query_secret_filter() -> None:
    for name in ("uvicorn.access", "uvicorn.error", ""):
        lg = logging.getLogger(name)
        if not any(isinstance(f, QuerySecretFilter) for f in lg.filters):
            lg.addFilter(QuerySecretFilter())


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    quiet_http_loggers()
    install_query_secret_filter()
