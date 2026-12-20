import logging
import re


class _MaskPasswords(logging.Filter):
    """Never print secrets: user:password@host -> user:***@host."""
    _pat = re.compile(r"(://[^:/@\s]+):[^@\s]+@")

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._pat.sub(r"\1:***@", str(record.msg))
        return True


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    for handler in logging.getLogger().handlers:
        handler.addFilter(_MaskPasswords())
    logging.getLogger("httpx").setLevel(logging.WARNING)
