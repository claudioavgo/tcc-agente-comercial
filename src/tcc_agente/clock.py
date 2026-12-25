from datetime import UTC, datetime


def now_iso(timespec="seconds"):
    return datetime.now(UTC).isoformat(timespec=timespec)


def now_iso_ms():
    return now_iso("milliseconds")
