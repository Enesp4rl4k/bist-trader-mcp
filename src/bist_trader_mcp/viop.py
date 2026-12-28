"""VIOP (Vadeli İşlem ve Opsiyon Piyasası) live snapshot fetcher.

Source: İş Yatırım's `viop.aspx` page, which is a publicly accessible
HTML page that lists every actively trading VIOP contract along with
its last price, daily % change, absolute change, TL volume and open
interest. No auth, no WAF — a clean plain HTTP scrape.

Why this source and not the official Borsa İstanbul or Takasbank pages:
    - BIST's `datastore.borsaistanbul.com` data is paid (subscription).
    - Takasbank's per-contract margin file is gated behind their portal.
    - The Borsa derivatives bulletin page (`turev-piyasasi-...`) doesn't
      render contract-level data for anonymous clients (no XHR fires).
    - İş Yatırım renders the full 480+ contract table server-side and
      community libraries (borsapy, isyatirimhisse) already validate
      it as the de-facto free source for Turkish derivatives quotes.

Schema (verified live 2026-05-11, 484 contracts):
    <td title="<CODE> | <description>">
        td[0]: contract name (e.g. "CIMSA Haziran 2026 Vadeli")
        td[1]: last price            (Turkish-formatted, e.g. "60,1700")
        td[2]: percent change        (e.g. "-1,55")
        td[3]: absolute change       (e.g. "-0,9500")
        td[4]: volume TL             (e.g. "3.932.186")
        td[5]: open interest / count (e.g. "646")

Contract code format on İş Yatırım: `F_<UNDERLYING><MM><YY>` for futures
and `O_<UNDERLYING><MM><YY>_<C|P><STRIKE>` for options. This is the same
canonical VIOP code used elsewhere.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from ._cache import cache_get, cache_set
from ._tz import ISTANBUL, now_istanbul
from .bist_calendar import BIST_HOLIDAYS
from .http_utils import SourceError, fetch_text

VIOP_PAGE_URL = "https://www.isyatirim.com.tr/tr-tr/analiz/Sayfalar/viop.aspx"
DEFAULT_CACHE_TTL_SECONDS = 60 * 60   # snapshot data, 1 h is plenty
# v2: {"fetched_at", "rows"}. The old key held rows stamped with whatever date
# a caller had asked for, so it must never be read again.
_CACHE_KEY = "viop.snapshot.v2"

# VIOP opens 09:30 and the page runs 15 minutes behind.
_SESSION_VISIBLE_FROM = time(9, 45)
SNAPSHOT_DATE_BASIS = (
    "Sayfa veri tarihi yazmıyor. trade_date, çekim saatinden ve BIST tatil takviminden "
    "çıkarılan son seans günüdür; kesin olan fetched_at alanıdır."
)


class OnlyCurrentSnapshotError(SourceError):
    """A date other than the live snapshot's own was requested."""


class SnapshotRows(list):
    """Contract rows plus when the page was really fetched."""

    def __init__(self, rows: Any = (), *, fetched_at: str, trade_date: str) -> None:
        super().__init__(rows)
        self.fetched_at = fetched_at
        self.trade_date = trade_date

    def replace(self, rows: Any) -> SnapshotRows:
        return SnapshotRows(rows, fetched_at=self.fetched_at, trade_date=self.trade_date)


def session_date_for(moment: datetime) -> date:
    """Last session whose prices the page can be showing at ``moment``."""
    local = moment.astimezone(ISTANBUL)
    d = local.date()
    if local.time() < _SESSION_VISIBLE_FROM:
        d -= timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in BIST_HOLIDAYS:
        d -= timedelta(days=1)
    return d


@dataclass
class VIOPContract:
    contract_code: str       # e.g. F_XU0300625
    underlying: str          # e.g. XU030
    contract_type: str       # "future" | "option"
    expiry_year: int
    expiry_month: int
    option_strike: float | None
    option_right: str | None  # "C" | "P" | None


@dataclass
class VIOPSettlement:
    """One row from the live İş Yatırım VIOP snapshot."""
    contract: VIOPContract
    trade_date: str           # YYYY-MM-DD, inferred session (see SNAPSHOT_DATE_BASIS)
    name: str
    last_price: float | None
    percent_change: float | None
    absolute_change: float | None
    volume_tl: float | None
    open_interest: int | None
    # Settlement / reference price aren't exposed by this source. They are
    # surfaced by Takasbank's overnight feed (separate pipeline); we leave
    # them as None here.
    settle_price: float | None = None
    reference_price: float | None = None
    volume: int | None = None
    high: float | None = None
    low: float | None = None
    fetched_at: str | None = None  # ISO, Europe/Istanbul — when the page was read


# Match both futures and options at the start of an İş Yatırım title attr.
CONTRACT_RX = re.compile(
    r"^(?P<kind>[FO])_(?P<underlying>[A-Z0-9]+?)(?P<month>\d{2})(?P<year>\d{2})"
    r"(?:_(?P<right>[CP])(?P<strike>\d+(?:[.,]\d+)?))?$"
)


def parse_contract_code(code: str) -> VIOPContract:
    """Parse a VIOP contract code into its structured form.

    Raises SourceError when the code doesn't match the F_/O_ pattern.
    """
    m = CONTRACT_RX.match(code.strip().upper())
    if not m:
        raise SourceError("viop", f"unparseable contract code: {code}")

    kind = "future" if m.group("kind") == "F" else "option"
    underlying = m.group("underlying")
    month = int(m.group("month"))
    year_yy = int(m.group("year"))
    expiry_year = 2000 + year_yy if year_yy < 70 else 1900 + year_yy
    raw_strike = m.group("strike")
    strike: float | None = None
    if raw_strike:
        try:
            strike = float(raw_strike.replace(",", "."))
        except ValueError:
            strike = None
    right = m.group("right") or None
    return VIOPContract(
        contract_code=code.strip().upper(),
        underlying=underlying,
        contract_type=kind,
        expiry_year=expiry_year,
        expiry_month=month,
        option_strike=strike,
        option_right=right,
    )


def _to_float(raw: str | None) -> float | None:
    """Parse Turkish-formatted numbers (`1.234,56` → `1234.56`)."""
    if raw is None:
        return None
    s = raw.strip()
    if not s or s in {"-", "—", "n/a"}:
        return None
    cleaned = s.replace(".", "").replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _to_int(raw: str | None) -> int | None:
    val = _to_float(raw)
    if val is None:
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _parse_html(
    html: str, trade_date: str, fetched_at: str | None = None
) -> list[VIOPSettlement]:
    """Extract VIOPSettlement rows from the rendered İş Yatırım page.

    The page uses one `<td title="CODE | description">` cell per row
    followed by numeric td cells with Turkish-formatted values. We use
    BeautifulSoup with lxml backend for speed.
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    out: list[VIOPSettlement] = []
    for tr in soup.select("tr"):
        first_td = tr.find("td", title=True)
        if first_td is None:
            continue
        title = (first_td.get("title") or "").strip()
        if not title or "|" not in title:
            continue
        code = title.split("|", 1)[0].strip()
        try:
            contract = parse_contract_code(code)
        except SourceError:
            continue
        tds = tr.find_all("td")
        if len(tds) < 5:
            continue

        def cell(idx: int, _tds: list = tds) -> str | None:
            if idx >= len(_tds):
                return None
            return _tds[idx].get_text(strip=True) or None

        out.append(
            VIOPSettlement(
                contract=contract,
                trade_date=trade_date,
                name=cell(0) or contract.contract_code,
                last_price=_to_float(cell(1)),
                percent_change=_to_float(cell(2)),
                absolute_change=_to_float(cell(3)),
                volume_tl=_to_float(cell(4)),
                open_interest=_to_int(cell(5)),
                fetched_at=fetched_at,
            )
        )
    return out


async def _fetch_html() -> str:
    try:
        return await fetch_text(VIOP_PAGE_URL, source="viop")
    except SourceError:
        raise


def _serialise(rows: list[VIOPSettlement]) -> list[dict[str, Any]]:
    return [
        {
            "contract_code": r.contract.contract_code,
            "underlying": r.contract.underlying,
            "contract_type": r.contract.contract_type,
            "expiry_year": r.contract.expiry_year,
            "expiry_month": r.contract.expiry_month,
            "option_strike": r.contract.option_strike,
            "option_right": r.contract.option_right,
            "trade_date": r.trade_date,
            "fetched_at": r.fetched_at,
            "name": r.name,
            "last_price": r.last_price,
            "percent_change": r.percent_change,
            "absolute_change": r.absolute_change,
            "volume_tl": r.volume_tl,
            "open_interest": r.open_interest,
        }
        for r in rows
    ]


def _deserialise(rows: list[dict[str, Any]]) -> list[VIOPSettlement]:
    out: list[VIOPSettlement] = []
    for r in rows:
        try:
            contract = VIOPContract(
                contract_code=str(r.get("contract_code", "")),
                underlying=str(r.get("underlying", "")),
                contract_type=str(r.get("contract_type", "future")),
                expiry_year=int(r.get("expiry_year", 0)),
                expiry_month=int(r.get("expiry_month", 0)),
                option_strike=(
                    None if r.get("option_strike") is None else float(r["option_strike"])
                ),
                option_right=r.get("option_right"),
            )
        except (TypeError, ValueError):
            continue
        out.append(
            VIOPSettlement(
                contract=contract,
                trade_date=str(r.get("trade_date", "")),
                name=str(r.get("name", "")),
                last_price=r.get("last_price"),
                percent_change=r.get("percent_change"),
                absolute_change=r.get("absolute_change"),
                volume_tl=r.get("volume_tl"),
                open_interest=r.get("open_interest"),
                fetched_at=r.get("fetched_at"),
            )
        )
    return out


async def fetch_daily_settlement(
    trade_date: date | str | None = None,
    underlying_filter: str | None = None,
    use_cache: bool = True,
    cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
) -> SnapshotRows:
    """Fetch all active VIOP contracts as a live snapshot.

    Note: This returns the **live** quote tape from İş Yatırım — last
    price, percent change, volume — not the official Takasbank end-of-
    day settle. Use `get_viop_dashboard` (Takasbank) for the marketwide
    aggregate margin / volume / OI totals.

    Args:
        trade_date: Leave None. The page only has the current snapshot, so any
            date other than the snapshot's own raises OnlyCurrentSnapshotError
            instead of returning today's prices under that date.
        underlying_filter: Limit to one underlying (e.g. "XU030", "USD").
        use_cache: Serve from disk cache if fresh.
        cache_ttl_seconds: Cache lifetime (default 1 h).
    """
    now = now_istanbul()
    current_session = session_date_for(now)
    requested = _coerce_date(trade_date) if trade_date is not None else None
    if requested is not None and requested != current_session:
        raise OnlyCurrentSnapshotError(
            "viop",
            f"{requested.isoformat()} için veri yok: kaynak yalnızca güncel anlık görüntüyü "
            f"veriyor (şu an {current_session.isoformat()} seansı). Geçmiş gün fiyatı bu "
            "araçtan alınamaz; tarihi boş bırakın.",
        )

    rows: SnapshotRows | None = None
    if use_cache:
        cached = cache_get(_CACHE_KEY, ttl_seconds=cache_ttl_seconds)
        rows = _rows_from_cache(cached, current_session)

    if rows is None:
        html = await _fetch_html()
        fetched_at = now_istanbul()
        iso = fetched_at.isoformat(timespec="seconds")
        session = session_date_for(fetched_at).isoformat()
        parsed = _parse_html(html, trade_date=session, fetched_at=iso)
        if not parsed:
            raise SourceError("viop", "0 rows parsed from İş Yatırım page")
        cache_set(
            _CACHE_KEY,
            {"fetched_at": iso, "rows": _serialise(parsed)},
            ttl_seconds=cache_ttl_seconds,
        )
        rows = SnapshotRows(parsed, fetched_at=iso, trade_date=session)

    if underlying_filter:
        uf = underlying_filter.upper().strip()
        rows = rows.replace(r for r in rows if r.contract.underlying == uf)
    return rows


def _rows_from_cache(cached: Any, current_session: date) -> SnapshotRows | None:
    """Cached rows, unless they belong to an earlier session."""
    if not isinstance(cached, dict) or not isinstance(cached.get("rows"), list):
        return None
    try:
        fetched_at = datetime.fromisoformat(str(cached.get("fetched_at")))
    except ValueError:
        return None
    if session_date_for(fetched_at) != current_session:
        return None
    return SnapshotRows(
        _deserialise(cached["rows"]),
        fetched_at=str(cached["fetched_at"]),
        trade_date=current_session.isoformat(),
    )


async def fetch_option_chain(
    underlying: str,
    expiry_year: int | None = None,
    expiry_month: int | None = None,
    as_of: date | str | None = None,
    use_cache: bool = True,
    cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
) -> SnapshotRows:
    """Options-only chain for one underlying, optionally pinned to one expiry.

    Returns rows sorted by (expiry, strike, right). Callers wanting an
    IV surface should pass the result through `analyze_option_chain` (in
    `tools.py`) with the spot price and risk-free rate.
    """
    settlements = await fetch_daily_settlement(
        trade_date=as_of,
        underlying_filter=underlying,
        use_cache=use_cache,
        cache_ttl_seconds=cache_ttl_seconds,
    )
    opts = [s for s in settlements if s.contract.contract_type == "option"]
    if expiry_year is not None:
        opts = [s for s in opts if s.contract.expiry_year == expiry_year]
    if expiry_month is not None:
        opts = [s for s in opts if s.contract.expiry_month == expiry_month]
    opts.sort(
        key=lambda s: (
            s.contract.expiry_year,
            s.contract.expiry_month,
            s.contract.option_strike or 0.0,
            s.contract.option_right or "",
        )
    )
    return settlements.replace(opts)


async def fetch_term_structure(
    underlying: str,
    as_of: date | str | None = None,
    use_cache: bool = True,
    cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
) -> SnapshotRows:
    """Futures-only term structure for one underlying, sorted by expiry."""
    settlements = await fetch_daily_settlement(
        trade_date=as_of,
        underlying_filter=underlying,
        use_cache=use_cache,
        cache_ttl_seconds=cache_ttl_seconds,
    )
    futs = [s for s in settlements if s.contract.contract_type == "future"]
    futs.sort(key=lambda s: (s.contract.expiry_year, s.contract.expiry_month))
    return settlements.replace(futs)


def _coerce_date(value: date | str) -> date:
    if isinstance(value, date):
        return value
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise SourceError("viop", f"bad date: {value!r}")


__all__ = [
    "VIOPContract",
    "VIOPSettlement",
    "VIOP_PAGE_URL",
    "SNAPSHOT_DATE_BASIS",
    "OnlyCurrentSnapshotError",
    "SnapshotRows",
    "parse_contract_code",
    "fetch_daily_settlement",
    "fetch_term_structure",
]
