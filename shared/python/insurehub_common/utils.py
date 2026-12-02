import uuid
from datetime import UTC, datetime


def utcnow() -> datetime:
    """Timezone-aware current UTC time. Never use naive datetimes."""
    return datetime.now(UTC)


def new_id() -> str:
    return str(uuid.uuid4())


def as_utc(value: datetime) -> datetime:
    """SQLite drops tzinfo; re-attach UTC to values read back from the database."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)
