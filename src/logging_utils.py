"""脱敏日志配置。"""

import logging
import re


_COOKIE_PATTERN = re.compile(r"(?i)(cookie|anti-csrftoken-a2z)(\s*[:=]\s*)([^\s,;]+)")


def redact(message: str) -> str:
    """移除日志中常见的 Cookie/Token 值。"""
    return _COOKIE_PATTERN.sub(r"\1\2[REDACTED]", message)


class RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(str(record.msg))
        record.args = ()
        return True


def configure_logging() -> logging.Logger:
    logger = logging.getLogger("amazon_stockout")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        handler.addFilter(RedactionFilter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger

