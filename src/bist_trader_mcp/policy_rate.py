"""TCMB policy rate as known on a given day.

EVDS publishes the policy rate monthly (month-end value, after the month
closes). A bare "latest value" can therefore be wrong in two ways: it may
predate a decision already taken, or — for a past date — include a decision
taken later in that month. This module handles both and reports what it did.
"""

from __future__ import annotations

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from .calendar_data import mpc_coverage, mpc_decisions_between
from .evds import EVDSClient, EVDSError
from .series_catalog import TCMB_POLICY_RATE_1W_REPO

# Enough to reach the last closed month even if EVDS publishes late.
_LOOKBACK_DAYS = 130


@dataclass(frozen=True)
class PolicyRate:
    value: float | None
    period: str | None               # "YYYY-MM" the value belongs to
    warning: str | None = None
    decision_missing: bool = False   # a later PPK decision is not in the value


def parse_month(raw: str) -> tuple[int, int] | None:
    """(year, month) from the date styles EVDS uses."""
    s = str(raw).strip()
    m = re.match(r"^(\d{4})-(\d{1,2})(?:-\d{1,2})?$", s)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
    else:
        m = re.match(r"^\d{1,2}-(\d{1,2})-(\d{4})$", s)
        if not m:
            return None
        y, mo = int(m.group(2)), int(m.group(1))
    return (y, mo) if 1 <= mo <= 12 else None


def pick_policy_rate(rows: list[dict[str, Any]], as_of: date) -> PolicyRate:
    """Choose the month-end value that was already in force on ``as_of``."""
    first, last = mpc_coverage()
    months: list[tuple[date, float]] = []
    for row in rows:
        ym = parse_month(row.get("date", ""))
        if ym is None or row.get("value") is None:
            continue
        month_end = date(ym[0], ym[1], monthrange(*ym)[1])
        months.append((month_end, float(row["value"])))
    months.sort(reverse=True)

    for month_end, value in months:
        if month_end > as_of:
            # as_of falls inside this month: usable only if we know that no
            # decision came between as_of and month-end.
            same_month = (month_end.year, month_end.month) == (as_of.year, as_of.month)
            covered = first <= as_of and month_end <= last
            if not same_month or not covered or mpc_decisions_between(as_of, month_end):
                continue
        period = f"{month_end:%Y-%m}"
        missed = mpc_decisions_between(month_end, as_of)
        if missed:
            return PolicyRate(
                value,
                period,
                f"Politika faizi {period} ay sonu değeridir; {missed[-1].isoformat()} PPK "
                "kararı EVDS aylık serisine henüz yansımamış. Güncel oranı TCMB karar "
                "metninden doğrulayın.",
                decision_missing=True,
            )
        return PolicyRate(value, period)
    return PolicyRate(
        None, None, f"Politika faizi bulunamadı (EVDS {TCMB_POLICY_RATE_1W_REPO})."
    )


async def fetch_policy_rows(
    client: EVDSClient, start: date, end: date
) -> tuple[list[dict[str, Any]], str | None]:
    """Monthly policy-rate rows and, if the call failed, a warning.

    Requested on its own: mixed with daily series EVDS would convert
    everything to a single frequency.
    """
    first = min(start, end - timedelta(days=_LOOKBACK_DAYS)).replace(day=1)
    try:
        obs = await client.get_series([TCMB_POLICY_RATE_1W_REPO], start=first, end=end)
    except EVDSError as e:
        return [], f"Politika faizi serisi alınamadı: {e}"
    return [{"date": o.date, "value": o.value} for o in obs], None


__all__ = ["PolicyRate", "fetch_policy_rows", "parse_month", "pick_policy_rate"]
