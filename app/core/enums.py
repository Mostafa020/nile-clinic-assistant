"""Fixed values live here as Enums."""
from enum import StrEnum


class Role(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class AppointmentStatus(StrEnum):
    BOOKED = "booked"
    CANCELLED = "cancelled"


class DocumentType(StrEnum):
    """The upload allowlist: everything else is rejected."""
    PDF = "pdf"
    TXT = "txt"
    MD = "md"


class Weekday(StrEnum):
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"

    @classmethod
    def from_date(cls, d) -> "Weekday":
        return list(cls)[d.weekday()]


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class EventType(StrEnum):
    """Server-Sent Events names."""
    STATUS = "status"
    TOKEN = "token"
    SOURCES = "sources"
    CONFIRM = "confirm"
    CHANGED = "changed"
    DONE = "done"
    ERROR = "error"
