"""Offline checks for what a new user hits first: startup, missing keys, wording."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest
from mcp.types import CallToolRequest, CallToolRequestParams, ListToolsRequest

from bist_trader_mcp import (
    __version__,
    bist_sectors,
    bist_snapshot,
    global_markets,
    onchain,
    server,
    swing_trade,
    tools,
    turib,
    valuation,
)
from bist_trader_mcp._wip import wip_payload
from bist_trader_mcp.evds import EVDSClient, EVDSError
from bist_trader_mcp.http_utils import SourceError


async def test_server_starts_and_lists_tools():
    result = await server.server.request_handlers[ListToolsRequest](
        ListToolsRequest(method="tools/list")
    )
    names = {t.name for t in result.root.tools}
    assert {"get_bist_eod_ohlcv", "get_viop_settlement", "get_health_status"} <= names


def test_missing_evds_key_says_where_to_get_one(monkeypatch):
    monkeypatch.delenv("TCMB_EVDS_API_KEY", raising=False)
    with pytest.raises(EVDSError, match="EVDS anahtarı gerekli.*evds3.tcmb.gov.tr"):
        EVDSClient()


async def test_missing_etherscan_key_makes_no_request(monkeypatch):
    monkeypatch.delenv("ETHERSCAN_API_KEY", raising=False)

    async def fail(*args, **kwargs):
        raise AssertionError("must not call the network")

    monkeypatch.setattr(onchain, "fetch_json", fail)
    with pytest.raises(SourceError, match="ETHERSCAN_API_KEY"):
        await onchain.fetch_eth_gas_oracle(use_cache=False)


def test_bist_indices_use_yahoo_is_suffix():
    assert bist_snapshot._to_yahoo("XU100") == "XU100.IS"
    assert bist_snapshot._to_yahoo("XBANK") == "XBANK.IS"
    assert all(v == f"{k}.IS" for k, v in bist_sectors.BIST_SECTORS.items())
    assert bist_sectors._ticker_for_alias("XU100") == "XU100.IS"


async def test_global_pulse_keeps_symbols_past_ten(monkeypatch):
    async def fake(tickers):
        assert len(tickers) <= 10
        return [bist_snapshot._empty_snapshot(t) for t in tickers]

    monkeypatch.setattr(global_markets, "fetch_snapshot", fake)
    pulse = await global_markets.fetch_global_pulse(["indices"])
    assert set(pulse["indices"]) == set(global_markets.GLOBAL_INDICES)


async def test_turib_overview_reads_cache_without_crashing(monkeypatch, tmp_path):
    for var in ("LOCALAPPDATA", "HOME", "USERPROFILE"):
        monkeypatch.setenv(var, str(tmp_path))

    async def fake(*args, **kwargs):
        return "<html>Hububat Endeksi %1,5</html>"

    monkeypatch.setattr(turib, "fetch_text", fake)
    first = await turib.fetch_turib_endeks_overview()
    assert await turib.fetch_turib_endeks_overview() == first


def test_missing_browser_extra_says_what_to_install():
    payload = wip_payload("kap", "Playwright not installed; KAP requires browser session")
    assert ".[browser]" in payload["detail"]


async def test_empty_auction_list_is_marked_as_no_data(monkeypatch):
    async def none(**kwargs):
        return []

    monkeypatch.setattr(tools, "fetch_auctions", none)
    result = await tools.get_dibs_auctions()
    assert result["count"] is None
    assert "Veri yok" in result["warning"]


def test_summaries_avoid_advice_wording():
    swing = swing_trade._summary_tr(
        "THYAO", "breakout_long", "long", "uptrend", 100, 95, 110,
        {"expected_days": 5, "time_stop_bars": 10}, "B", [],
    )
    assert "long senaryosu" in swing and " AL " not in swing

    value = valuation._valuation_summary_tr(
        {"available": True, "fair_value_per_share": 120}, None, 100.0, 0.2, "undervalued", 0.1
    )
    assert "model değerinin altında" in value and "ucuz" not in value


ROOT = Path(__file__).resolve().parents[1]


async def _listed_names() -> set[str]:
    result = await server.server.request_handlers[ListToolsRequest](
        ListToolsRequest(method="tools/list")
    )
    return {t.name for t in result.root.tools}


def test_versions_match():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'\nversion = "{__version__}"\n' in pyproject
    assert f"## [{__version__}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("toolset", ["all", "core"])
def test_stdio_initialize_and_tools_list(monkeypatch, toolset):
    monkeypatch.setenv("BIST_MCP_TOOLSET", toolset)
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "stdio_smoke.py"),
         sys.executable, "-m", "bist_trader_mcp"],
        capture_output=True, text=True, timeout=90, check=True,
    ).stdout
    expected = len(server.CORE_TOOLS if toolset == "core" else server.TOOL_REGISTRY)
    assert f"version={__version__} tools={expected} " in out


async def test_toolset_defaults_to_all(monkeypatch):
    monkeypatch.delenv("BIST_MCP_TOOLSET", raising=False)
    assert await _listed_names() == set(server.TOOL_REGISTRY)
    monkeypatch.setenv("BIST_MCP_TOOLSET", "typo")
    assert await _listed_names() == set(server.TOOL_REGISTRY)


async def test_core_toolset_lists_and_allows_only_core(monkeypatch):
    monkeypatch.setenv("BIST_MCP_TOOLSET", "core")
    assert server.CORE_TOOLS <= set(server.TOOL_REGISTRY)
    assert await _listed_names() == server.CORE_TOOLS

    result = await server.server.request_handlers[CallToolRequest](
        CallToolRequest(
            method="tools/call",
            params=CallToolRequestParams(name="get_kap_disclosures", arguments={}),
        )
    )
    assert json.loads(result.root.content[0].text)["error"] == "tool_not_enabled"


def test_core_data_modules_need_no_key_or_browser():
    """Follow package imports from the core tools' data modules."""
    pkg = ROOT / "src" / "bist_trader_mcp"
    todo = ["bist_eod", "bist_snapshot", "global_fx", "crypto", "deribit",
            "fear_greed", "news", "viop", "mkk"]
    seen: set[str] = set()
    while todo:
        name = todo.pop()
        if name in seen or not (pkg / f"{name}.py").exists():
            continue
        seen.add(name)
        for node in ast.walk(ast.parse((pkg / f"{name}.py").read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                todo += [node.module] if node.module else [a.name for a in node.names]
    assert not seen & {"_browser", "evds", "kap", "takasbank", "onchain", "tv_bridge"}
