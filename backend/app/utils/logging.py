import logging
import re

SECRET_PATTERNS = [
    re.compile(r"(api_key\s*[:=]\s*)['\"]?([A-Za-z0-9_\-\.]{8,})['\"]?", re.IGNORECASE),
    re.compile(r"(Bearer\s+)([A-Za-z0-9_\-\.]{8,})", re.IGNORECASE),
    re.compile(r"\b(AIza[0-9A-Za-z\-_]{20,})\b"),
    re.compile(r"\b(sk-[A-Za-z0-9\-_]{16,})\b"),
    re.compile(r"\b(sk-or-v1-[A-Za-z0-9\-_]{16,})\b"),
]


def redact_secrets(text: str) -> str:
    """Scrub API keys and bearer tokens from log strings."""
    result = text
    for pattern in SECRET_PATTERNS:
        if pattern.groups >= 2:
            result = pattern.sub(r"\1[REDACTED]", result)
        else:
            result = pattern.sub("[REDACTED]", result)
    return result


class SecretRedactingFilter(logging.Filter):
    """Logging filter that prevents raw API credentials from reaching logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_secrets(arg) if isinstance(arg, str) else arg for arg in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_secrets(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def configure_logging() -> logging.Logger:
    """Configure root logger with secret-redaction filter."""
    root_logger = logging.getLogger()
    if not root_logger.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )
    redactor = SecretRedactingFilter()
    for handler in root_logger.handlers:
        handler.addFilter(redactor)
    logger = logging.getLogger("ilearner")
    logger.setLevel(logging.INFO)
    return logger
