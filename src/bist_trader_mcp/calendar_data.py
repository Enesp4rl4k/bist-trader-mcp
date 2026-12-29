"""Static TR macro / monetary policy calendar.

Two very different kinds of date live here:

    - MPC_DATES: typed in by hand from TCMB's published calendar. Correct as
      of MPC_LAST_VERIFIED; TCMB can still move or add a meeting.
    - CPI / PPI dates: ESTIMATES from a "3rd business day" rule that ignores
      public holidays. TÜİK's real release can be a day or more away from it
      (January 2026 CPI came out on 3 February; the rule says 4 February).

Update protocol:
    1) When TCMB publishes the new year's MPC schedule (late Dec),
       extend MPC_DATES with that year's entries.
       Copy them from the "Ek 2: PPK Toplantıları ve Rapor Takvimi" table
       and update MPC_SOURCE_URLS and MPC_LAST_VERIFIED.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass
class CalendarEvent:
    date: str          # YYYY-MM-DD
    event: str         # short label
    category: str      # "monetary_policy" | "inflation" | "growth" | "labour" | "trade"
    importance: str    # "high" | "medium" | "low"
    notes: str | None = None
    date_is_estimate: bool = False  # True = from a rule, not a published calendar


# TCMB Para Politikası Kurulu (Monetary Policy Committee) — announcement dates.
# Sources (tcmb.gov.tr, checked on MPC_LAST_VERIFIED):
#   2025  PPK page:
#         https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Main+Menu/Temel+Faaliyetler/Para+Politikasi/PPK/2025
#   2026  "2026 Para Politikası" text, Ek 2:
#         https://www.tcmb.gov.tr/wps/wcm/connect/50433504-d77c-472a-82d0-6ad1cc25c927/2026_Para_Politikas%C4%B1_Metni.pdf?MOD=AJPERES
#   2027 and first half of 2028  "2027 Para Politikası" text, Ek 2:
#         https://www.tcmb.gov.tr/wps/wcm/connect/ea5d7e65-1943-4d8e-9178-3a1b3e1010db/2027_Para_Politikas%C4%B1_Metni.pdf?MOD=AJPERES
MPC_LAST_VERIFIED = "2026-12-28"
MPC_SOURCE_URLS: tuple[str, ...] = (
    "https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Main+Menu/Temel+Faaliyetler/Para+Politikasi/PPK/2026",
    "https://www.tcmb.gov.tr/wps/wcm/connect/ea5d7e65-1943-4d8e-9178-3a1b3e1010db/2027_Para_Politikas%C4%B1_Metni.pdf?MOD=AJPERES",
)
MPC_DATES: list[tuple[str, str]] = [
    # 2025
    ("2025-01-23", "TCMB PPK toplantısı (faiz kararı)"),
    ("2025-03-06", "TCMB PPK toplantısı (faiz kararı)"),
    ("2025-03-20", "TCMB PPK ara toplantısı (takvim dışı)"),
    ("2025-04-17", "TCMB PPK toplantısı (faiz kararı)"),
    ("2025-06-19", "TCMB PPK toplantısı (faiz kararı)"),
    ("2025-07-24", "TCMB PPK toplantısı (faiz kararı)"),
    ("2025-09-11", "TCMB PPK toplantısı (faiz kararı)"),
    ("2025-10-23", "TCMB PPK toplantısı (faiz kararı)"),
    ("2025-12-11", "TCMB PPK toplantısı (faiz kararı)"),
    # 2026
    ("2026-01-22", "TCMB PPK toplantısı (faiz kararı)"),
    ("2026-03-12", "TCMB PPK toplantısı (faiz kararı)"),
    ("2026-04-22", "TCMB PPK toplantısı (faiz kararı)"),
    ("2026-06-11", "TCMB PPK toplantısı (faiz kararı)"),
    ("2026-07-23", "TCMB PPK toplantısı (faiz kararı)"),
    ("2026-09-10", "TCMB PPK toplantısı (faiz kararı)"),
    ("2026-10-22", "TCMB PPK toplantısı (faiz kararı)"),
    ("2026-12-10", "TCMB PPK toplantısı (faiz kararı)"),
    # 2027
    ("2027-01-21", "TCMB PPK toplantısı (faiz kararı)"),
    ("2027-03-18", "TCMB PPK toplantısı (faiz kararı)"),
    ("2027-04-22", "TCMB PPK toplantısı (faiz kararı)"),
    ("2027-06-10", "TCMB PPK toplantısı (faiz kararı)"),
    ("2027-07-22", "TCMB PPK toplantısı (faiz kararı)"),
    ("2027-09-16", "TCMB PPK toplantısı (faiz kararı)"),
    ("2027-10-21", "TCMB PPK toplantısı (faiz kararı)"),
    ("2027-12-16", "TCMB PPK toplantısı (faiz kararı)"),
    # 2028 — TCMB has only published the first half so far
    ("2028-01-20", "TCMB PPK toplantısı (faiz kararı)"),
    ("2028-03-16", "TCMB PPK toplantısı (faiz kararı)"),
    ("2028-04-27", "TCMB PPK toplantısı (faiz kararı)"),
    ("2028-06-15", "TCMB PPK toplantısı (faiz kararı)"),
]


def mpc_coverage() -> tuple[date, date]:
    """First and last PPK date in the built-in list."""
    days = [date.fromisoformat(d) for d, _ in MPC_DATES]
    return min(days), max(days)


def mpc_decisions_between(after: date, until: date) -> list[date]:
    """Built-in PPK dates with ``after < date <= until``."""
    return [d for d in (date.fromisoformat(x) for x, _ in MPC_DATES) if after < d <= until]


def calendar_warnings(
    since: date,
    until: date,
    today: date,
    categories: list[str] | None = None,
) -> list[str]:
    """Say when an empty answer means "list ran out", not "no meeting"."""
    if categories and "monetary_policy" not in {c.lower() for c in categories}:
        return []
    first, last = mpc_coverage()
    out: list[str] = []
    if last < today:
        out.append(
            f"PPK listesi tükendi: yerleşik son toplantı {last.isoformat()}. Yaklaşan karar "
            "görünmemesi toplantı olmadığı anlamına gelmez; TCMB takvimine bakın."
        )
    if until > last:
        out.append(
            f"İstenen aralık yerleşik son PPK tarihini ({last.isoformat()}) aşıyor; "
            "sonrasındaki toplantılar bu listede yok."
        )
    if since < first:
        out.append(
            f"Yerleşik PPK listesi {first.isoformat()} tarihinde başlıyor; "
            "öncesindeki toplantılar bu listede yok."
        )
    return out


def _third_business_day(year: int, month: int) -> date:
    """Estimated TÜİK CPI/PPI day: 3rd weekday of the month, holidays ignored."""
    d = date(year, month, 1)
    business_days = 0
    while True:
        if d.weekday() < 5:  # 0-4 = Mon-Fri
            business_days += 1
            if business_days == 3:
                return d
        d += timedelta(days=1)


def cpi_release_dates(since: date, until: date) -> list[CalendarEvent]:
    """TÜFE / Tüketici fiyat endeksi — 3rd business day of each month, covers prior month."""
    out: list[CalendarEvent] = []
    y, m = since.year, since.month
    while date(y, m, 1) <= until:
        d = _third_business_day(y, m)
        if since <= d <= until:
            prev_m = m - 1 or 12
            prev_y = y if m > 1 else y - 1
            out.append(
                CalendarEvent(
                    date=d.isoformat(),
                    event=f"TÜİK TÜFE {prev_y}/{prev_m:02d}",
                    category="inflation",
                    importance="high",
                    notes="TAHMİNİ TARİH. Aylık ve yıllık TÜFE; çekirdek C dahil alt kalemler.",
                    date_is_estimate=True,
                )
            )
        m += 1
        if m > 12:
            m = 1
            y += 1
    return out


def ppi_release_dates(since: date, until: date) -> list[CalendarEvent]:
    """Yİ-ÜFE — 3rd business day of each month (same day as CPI), covers prior month."""
    out: list[CalendarEvent] = []
    y, m = since.year, since.month
    while date(y, m, 1) <= until:
        d = _third_business_day(y, m)
        if since <= d <= until:
            prev_m = m - 1 or 12
            prev_y = y if m > 1 else y - 1
            out.append(
                CalendarEvent(
                    date=d.isoformat(),
                    event=f"TÜİK Yİ-ÜFE {prev_y}/{prev_m:02d}",
                    category="inflation",
                    importance="medium",
                    notes="TAHMİNİ TARİH. Yurt içi üretici fiyatları — TÜFE'yi öncüleyen kalem.",
                    date_is_estimate=True,
                )
            )
        m += 1
        if m > 12:
            m = 1
            y += 1
    return out


def mpc_events(since: date, until: date) -> list[CalendarEvent]:
    out: list[CalendarEvent] = []
    for iso_d, label in MPC_DATES:
        d = date.fromisoformat(iso_d)
        if since <= d <= until:
            out.append(
                CalendarEvent(
                    date=iso_d,
                    event=label,
                    category="monetary_policy",
                    importance="high",
                    notes="Politika faizi ve metin değişiklikleri; piyasa anlık tepki verir.",
                )
            )
    return out


def build_calendar(
    since: date,
    until: date,
    categories: list[str] | None = None,
) -> list[CalendarEvent]:
    """Compose the calendar from all generators within [since, until]."""
    events = [
        *mpc_events(since, until),
        *cpi_release_dates(since, until),
        *ppi_release_dates(since, until),
    ]
    if categories:
        wanted = {c.lower() for c in categories}
        events = [e for e in events if e.category in wanted]
    events.sort(key=lambda e: (e.date, e.importance))
    return events
