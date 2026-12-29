"""Wrong-data regressions: stale, relabelled or invented numbers must not pass.

Offline — every upstream call is replaced.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from bist_trader_mcp import (
    _cache,
    _tz,
    bist_snapshot,
    calendar_data,
    kap,
    macro_overlay,
    onchain,
    policy_rate,
    server,
    tools,
    viop,
)
from bist_trader_mcp._browser import BrowserCallError
from bist_trader_mcp.bist_eod import _epoch, _parse_yahoo_chart
from bist_trader_mcp.crypto import CryptoSpot
from bist_trader_mcp.evds import EVDSObservation
from bist_trader_mcp.fx import fx_forward_curve
from bist_trader_mcp.http_utils import SourceError
from bist_trader_mcp.recipes import render_recipe
from bist_trader_mcp.series_catalog import (
    CPI_HEADLINE,
    DAILY_RATE_SERIES,
    POLICY_RATE_SERIES,
    TCMB_AVG_FUNDING_COST,
    TCMB_POLICY_RATE_1W_REPO,
)


@pytest.fixture(autouse=True)
def _tmp_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(_cache, "_cache_root", lambda: tmp_path)


def _ist(*args: int) -> datetime:
    return datetime(*args, tzinfo=_tz.ISTANBUL)


# --- 1. PPK calendar -------------------------------------------------------

def _mpc(year: int) -> list[str]:
    return [
        d for d, label in calendar_data.MPC_DATES
        if d.startswith(str(year)) and "ara toplantı" not in label
    ]


def test_ppk_dates_match_tcmb_published_calendar():
    assert _mpc(2026) == [
        "2026-01-22", "2026-03-12", "2026-04-22", "2026-06-11",
        "2026-07-23", "2026-09-10", "2026-10-22", "2026-12-10",
    ]
    assert _mpc(2027) == [
        "2027-01-21", "2027-03-18", "2027-04-22", "2027-06-10",
        "2027-07-22", "2027-09-16", "2027-10-21", "2027-12-16",
    ]


def test_calendar_warns_when_list_runs_out(monkeypatch):
    monkeypatch.setattr(tools, "today_istanbul", lambda: date(2026, 12, 28))
    ok = tools.get_economic_calendar()
    assert ok["warnings"] == []
    assert "2027-01-21" in [e["date"] for e in ok["events"]]

    beyond = tools.get_economic_calendar(since="2028-05-01", until="2028-12-31")
    assert any("2028-06-15" in w for w in beyond["warnings"])

    monkeypatch.setattr(tools, "today_istanbul", lambda: date(2029, 1, 5))
    assert any("tükendi" in w for w in tools.get_economic_calendar()["warnings"])
    inflation = tools.get_economic_calendar(categories=["inflation"])
    assert inflation["warnings"] == []


def test_calendar_describes_itself_truthfully():
    out = tools.get_economic_calendar(since="2026-01-01", until="2026-03-31")
    assert "authoritative" not in json.dumps(out)
    assert out["mpc_calendar"]["last_verified"] == calendar_data.MPC_LAST_VERIFIED
    assert all(u.startswith("https://www.tcmb.gov.tr/") for u in out["mpc_calendar"]["source_urls"])
    for e in out["events"]:
        assert e["date_is_estimate"] is (e["category"] == "inflation")


# --- 2. policy rate vs AOFM ------------------------------------------------

class _EVDS:
    def __init__(self, data):
        self.data = data
        self.calls: list[list[str]] = []

    async def get_series(self, codes, start, end, **kw):
        self.calls.append(list(codes))
        return [
            EVDSObservation(date=d, value=v, series_code=c)
            for c in codes for d, v in self.data.get(c, [])
        ]


def test_series_codes():
    assert TCMB_POLICY_RATE_1W_REPO == "TP.BISPOLFAIZ.TUR"
    assert TCMB_AVG_FUNDING_COST == "TP.APIFON4"
    assert POLICY_RATE_SERIES["policy_rate_1w_repo"] != TCMB_AVG_FUNDING_COST


async def test_policy_and_funding_cost_are_reported_separately():
    client = _EVDS({
        TCMB_POLICY_RATE_1W_REPO: [("2026-10", 36.0), ("2026-11", 36.0)],
        TCMB_AVG_FUNDING_COST: [("25-12-2026", 39.0)],
        DAILY_RATE_SERIES["tlref_overnight"]: [("25-12-2026", 38.99)],
    })
    out = await tools.get_repo_curve(as_of="2026-12-28", client=client)
    panel = {r["key"]: r for r in out["panel"]}
    assert panel["policy_rate_1w_repo"]["rate_pct"] == 36.0
    assert panel["policy_rate_1w_repo"]["as_of"] == "2026-11"
    assert panel["tcmb_avg_funding_cost"]["rate_pct"] == 39.0
    # the 10 December decision is not in the monthly series yet
    assert any("2026-12-10" in w for w in out["warnings"])
    assert out["spreads_bps"]["tlref_minus_policy_bps"] is None
    assert out["spreads_bps"]["tlref_minus_avg_funding_bps"] == pytest.approx(-1.0)
    # monthly series is never mixed into a daily request
    assert [TCMB_POLICY_RATE_1W_REPO] in client.calls
    assert not any(TCMB_POLICY_RATE_1W_REPO in c and len(c) > 1 for c in client.calls)


def test_policy_rate_does_not_leak_a_later_decision():
    rows = [{"date": "2026-09", "value": 37.0}, {"date": "2026-10", "value": 36.0}]
    assert policy_rate.pick_policy_rate(rows, date(2026, 10, 21)).value == 37.0
    assert policy_rate.pick_policy_rate(rows, date(2026, 10, 22)).value == 36.0


async def test_macro_overlay_reads_the_real_spread_key(monkeypatch):
    monkeypatch.setenv("TCMB_EVDS_API_KEY", "test")

    async def repo(**kw):
        return {
            "panel": [{"key": "policy_rate_1w_repo", "rate_pct": 37.0, "as_of": "2026-05"}],
            "spreads_bps": {"tlref_minus_policy_bps": 300.0, "tlref_minus_avg_funding_bps": 0.0},
            "warnings": [],
        }

    monkeypatch.setattr(tools, "get_repo_curve", repo)
    out = await macro_overlay.fetch_macro_overlay_brief()
    assert out["tlref_bps_vs_policy"] == 300.0
    assert out["policy_rate"] == 37.0
    assert "AOFM" in out["summary_tr"]


# --- 3. VIOP ---------------------------------------------------------------

_VIOP_HTML = """<table><tr><td title="F_XU0300227 | x">XU030 Subat 2027 Vadeli</td>
<td>15.000,00</td><td>1,00</td><td>150,00</td><td>1.000</td><td>5</td></tr></table>"""


@pytest.fixture
def viop_clock(monkeypatch):
    state = {"now": _ist(2026, 12, 28, 14, 0), "fetches": 0}

    async def fetch():
        state["fetches"] += 1
        return _VIOP_HTML

    monkeypatch.setattr(viop, "now_istanbul", lambda: state["now"])
    monkeypatch.setattr(viop, "_fetch_html", fetch)
    return state


async def test_viop_refuses_a_past_date(viop_clock):
    out = await tools.get_viop_settlement(trade_date="2026-12-01")
    assert out["error"] == "only_current_snapshot"
    assert "rows" not in out
    assert viop_clock["fetches"] == 0
    for call in (tools.get_viop_term_structure, tools.get_viop_option_chain):
        assert (await call(underlying="XU030", as_of="2026-12-01"))["error"] == (
            "only_current_snapshot"
        )


async def test_viop_cache_keeps_real_fetch_time(viop_clock):
    first = await tools.get_viop_settlement(trade_date="2026-12-28")
    viop_clock["now"] = _ist(2026, 12, 28, 14, 30)
    second = await tools.get_viop_settlement()
    assert viop_clock["fetches"] == 1
    assert first["fetched_at"] == second["fetched_at"] == "2026-12-28T14:00:00+03:00"
    assert second["trade_date"] == "2026-12-28"
    # unknown underlying: no rows, still truthful about the snapshot
    empty = await tools.get_viop_settlement(underlying="YOK")
    assert empty["count"] == 0 and empty["trade_date"] == "2026-12-28"


async def test_viop_weekend_is_not_stamped_today(viop_clock):
    viop_clock["now"] = _ist(2026, 12, 27, 12, 0)  # Sunday
    out = await tools.get_viop_settlement()
    assert out["trade_date"] == "2026-12-25"
    assert out["fetched_at"].startswith("2026-12-27")
    assert (await tools.get_viop_settlement(trade_date="2026-12-27"))["error"]


async def test_viop_cache_is_dropped_when_a_new_session_starts(viop_clock):
    viop_clock["now"] = _ist(2026, 12, 28, 9, 30)
    assert (await tools.get_viop_settlement())["trade_date"] == "2026-12-25"
    viop_clock["now"] = _ist(2026, 12, 28, 10, 0)
    assert (await tools.get_viop_settlement())["trade_date"] == "2026-12-28"
    assert viop_clock["fetches"] == 2


# --- 4. KAP ----------------------------------------------------------------

_KAP_ROW = {"disclosureBasic": {
    "disclosureId": "1", "disclosureIndex": 1, "stockCode": "THYAO",
    "title": "Kar Payı", "publishDate": "01.12.2026 10:00:00",
}}


@pytest.fixture
def kap_net(monkeypatch):
    state = {"blocked": False}

    async def xhr(**kw):
        if state["blocked"]:
            raise BrowserCallError("WAF")
        return [_KAP_ROW]

    monkeypatch.setattr(kap, "playwright_available", lambda: True)
    monkeypatch.setattr(kap, "call_json_xhr", xhr)
    return state


def _age_cache(tmp_path, hours: float) -> str:
    (path,) = tmp_path.glob("kap*.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    saved = datetime.now(timezone.utc) - timedelta(hours=hours)
    data["saved_at"] = saved.isoformat(timespec="seconds")
    path.write_text(json.dumps(data), encoding="utf-8")
    return path.read_text(encoding="utf-8")


async def test_kap_stale_copy_is_marked_and_not_refreshed(kap_net, tmp_path):
    window = {"since": "2026-12-01", "until": "2026-12-02"}
    fresh = await tools.get_kap_disclosures(**window)
    assert fresh["stale"] is False and "warning" not in fresh

    before = _age_cache(tmp_path, hours=5)
    kap_net["blocked"] = True
    for _ in range(2):
        out = await tools.get_kap_disclosures(**window)
        assert out["stale"] is True and out["count"] == 1
        assert "ESKİ VERİ" in out["warning"]
        saved = datetime.fromisoformat(json.loads(before)["saved_at"])
        assert datetime.fromisoformat(out["fetched_at"]) == saved
    (path,) = tmp_path.glob("kap*.json")
    assert path.read_text(encoding="utf-8") == before


async def test_kap_copy_past_max_age_is_an_error(kap_net, tmp_path):
    window = {"since": "2026-12-01", "until": "2026-12-02"}
    await tools.get_kap_disclosures(**window)
    _age_cache(tmp_path, hours=25)
    kap_net["blocked"] = True
    out = await tools.get_kap_disclosures(**window)
    assert out["error"] == "kap_error"
    assert "disclosures" not in out


async def test_kap_rejects_unknown_filter():
    handler = server.TOOL_REGISTRY["get_kap_disclosures"]["handler"]
    out = handler({"company": "THYAO"})
    assert out["error"] == "unknown_argument"
    assert "company" in out["detail"] and "ticker" in out["detail"]


# --- 5. missing is not zero ------------------------------------------------

async def test_macro_snapshot_missing_is_none_not_zero():
    out = await tools._fetch_macro_snapshot(_EVDS({}))
    keys = ["POLICY_RATE_PCT", "O_NIGHT_LENDING", "O_NIGHT_BORROWING", "CPI_YOY_PCT"]
    assert [out[k] for k in keys] == [None] * 4
    assert out["MISSING"] == keys
    assert out["AS_OF_DATE"] == "veri yok"


async def test_macro_snapshot_uses_same_month_last_year():
    today = date.today()
    y, m = today.year, today.month
    client = _EVDS({
        CPI_HEADLINE: [(f"{y - 1}-{m}", 100.0), (f"{y}-{m}", 130.0)],
        DAILY_RATE_SERIES["tlref_overnight"]: [("25-12-2026", 38.99)],
    })
    out = await tools._fetch_macro_snapshot(client)
    assert out["CPI_YOY_PCT"] == pytest.approx(30.0)
    assert out["AS_OF_DATE"] == "25-12-2026"


async def test_pine_recipe_shows_missing_as_na():
    out = await tools.render_pine_recipe("tr_macro_backdrop", auto_fetch=True, client=_EVDS({}))
    assert "float policy_rate    = na\n" in out["pine_v6_source"]
    assert "None" not in out["pine_v6_source"]
    assert "POLICY_RATE_PCT" in out["missing"]


def test_recipe_none_renders_as_na():
    data = {k: 1 for k in ("POLICY_RATE_PCT", "O_NIGHT_LENDING", "O_NIGHT_BORROWING")}
    data |= {"CPI_YOY_PCT": None, "PPK_DATES_JSON": [1], "AS_OF_DATE": "x"}
    assert "float cpi_yoy        = na\n" in render_recipe("tr_macro_backdrop", data)


def _yahoo(price, ts=1_798_441_200):
    meta = {"regularMarketPrice": price, "chartPreviousClose": 90.0, "regularMarketTime": ts}
    return {"chart": {"result": [{"meta": meta, "timestamp": [], "indicators": {}}]}}


async def test_snapshot_failures_are_reported(monkeypatch):
    async def fetch(url, **kw):
        if "GARAN" in url:
            raise SourceError("yahoo", "HTTP 503")
        return _yahoo(100.0)

    monkeypatch.setattr(bist_snapshot, "fetch_json", fetch)
    out = await tools.get_bist_snapshot(["THYAO", "GARAN"])
    good, bad = out["snapshots"]
    assert good["last_price"] == 100.0 and good["as_of"].endswith("+03:00")
    assert "error" not in good
    assert bad["as_of"] is None and "503" in bad["error"]
    assert list(out["errors"]) == ["GARAN"]

    assert (await tools.get_bist_snapshot(["GARAN"]))["error"] == "snapshot_error"


async def test_summary_and_pulse_carry_time_and_errors(monkeypatch):
    async def ok(url, **kw):
        return _yahoo(100.0)

    monkeypatch.setattr(bist_snapshot, "fetch_json", ok)
    summary = await tools.get_market_summary()
    assert summary["categories"]["fx"]["USDTRY"]["as_of"].endswith("+03:00")
    pulse = await tools.get_global_pulse(["treasuries"])
    assert all(v["as_of"] for v in pulse["categories"]["treasuries"].values())

    async def down(url, **kw):
        raise SourceError("yahoo", "down")

    monkeypatch.setattr(bist_snapshot, "fetch_json", down)
    assert (await tools.get_market_summary())["error"] == "summary_error"
    assert (await tools.get_global_pulse())["error"] == "global_pulse_error"
    assert "VERİ ALINAMADI" in await server._render_daily_report()


def test_eod_bar_date_is_istanbul():
    # 21:30 UTC on the 14th is 00:30 on the 15th in Istanbul
    ts = int(datetime(2026, 5, 14, 21, 30, tzinfo=timezone.utc).timestamp())
    payload = {"chart": {"result": [
        {"timestamp": [ts], "indicators": {"quote": [{"close": [1.0]}]}}
    ]}}
    assert _parse_yahoo_chart(payload, "X.IS")[0].date == "2026-05-15"
    assert _epoch(date(2026, 5, 15)) == ts - 1800


def test_missing_zone_data_falls_back_to_utc3_loudly(monkeypatch):
    def broken(name):
        raise _tz.ZoneInfoNotFoundError(name)

    monkeypatch.setattr(_tz, "ZoneInfo", broken)
    with pytest.warns(RuntimeWarning, match="tzdata"):
        tz = _tz._load_istanbul()
    assert tz.utcoffset(None) == timedelta(hours=3)


# --- FX forward, units, symbols --------------------------------------------

def test_forward_uses_simple_rates_hand_computed():
    one_year, two_years = fx_forward_curve(40.0, 45.0, 4.5, tenors=["1Y", "2Y"])
    assert one_year.forward_outright == pytest.approx(55.5024, abs=1e-4)   # 40*1.45/1.045
    assert two_years.forward_outright == pytest.approx(77.0129, abs=1e-4)  # 40*(1.45/1.045)^2


async def test_assumed_foreign_rate_is_disclosed():
    kw = {"pair": "EURTRY", "spot": 50.0, "domestic_rate_pct": 39.0, "client": object()}
    out = await tools.get_fx_forward_curve(**kw)
    assert out["foreign_rate_assumed"] is True
    assert "VARSAYILDI" in out["warnings"][0]
    given = await tools.get_fx_forward_curve(foreign_rate_pct=2.0, **kw)
    assert given["foreign_rate_assumed"] is False and given["warnings"] == []


def test_crypto_usd_names_only_for_usd():
    spot = CryptoSpot("bitcoin", "BTC", "Bitcoin", 1.0, 2.0, 1, 3.0, 0.1, 0.2, 4.0, 5.0, 6.0,
                      None, "x")
    assert tools._spot_payload(spot, "usd")["price_usd"] == 1.0
    in_try = tools._spot_payload(spot, "try")
    assert in_try["price"] == 1.0
    assert not [k for k in in_try if k.endswith("_usd")]


async def test_btc_hashrate_is_converted_to_terahash(monkeypatch):
    async def text(url, **kw):
        return "1000000000000"  # GH/s

    monkeypatch.setattr(onchain, "fetch_text", text)
    assert (await onchain.fetch_btc_network_stats()).hashrate_th_s == 1e9


def test_foreign_exchange_suffix_is_kept():
    assert bist_snapshot._to_yahoo("FTSEMIB.MI") == "FTSEMIB.MI"
    assert bist_snapshot._to_yahoo("000001.SS") == "000001.SS"
    assert bist_snapshot._to_yahoo("THYAO") == "THYAO.IS"
