"""Europe/Istanbul time helpers shared by the data modules.

Every timestamp this server shows is Turkish time. Windows ships no IANA
zone database, so ``tzdata`` is a dependency there. If the zone still cannot
be loaded we say so and use the fixed UTC+3 offset (Türkiye has had no
daylight-saving switch since September 2016) — never UTC, never the machine's
local zone.
"""

from __future__ import annotations

import warnings
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _load_istanbul() -> tzinfo:
    try:
        return ZoneInfo("Europe/Istanbul")
    except ZoneInfoNotFoundError:
        warnings.warn(
            "Europe/Istanbul zone data not found (install the `tzdata` package); "
            "using a fixed UTC+3 offset.",
            RuntimeWarning,
            stacklevel=2,
        )
        return timezone(timedelta(hours=3), "UTC+3")


ISTANBUL: tzinfo = _load_istanbul()


def now_istanbul() -> datetime:
    return datetime.now(ISTANBUL)


def today_istanbul() -> date:
    return now_istanbul().date()


def epoch_to_istanbul(ts: Any) -> datetime:
    """Unix seconds → aware Istanbul datetime. Raises on nonsense input."""
    return datetime.fromtimestamp(int(ts), tz=ISTANBUL)


def epoch_to_iso(ts: Any) -> str | None:
    """Unix seconds → ISO string with +03:00 offset, or None if unusable."""
    try:
        return epoch_to_istanbul(ts).isoformat(timespec="seconds")
    except (TypeError, OverflowError, OSError, ValueError):
        return None
