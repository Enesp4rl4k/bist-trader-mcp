# Quickstart — BIST Trader MCP

## 1. Get a free TCMB EVDS API key

Register at <https://evds3.tcmb.gov.tr/> (new portal — the legacy
`evds2.tcmb.gov.tr` host now redirects there). From your profile copy the
API key value (Anahtarınız).

> **Note (post 2024-04-05 breaking change):** The key is sent in the
> HTTP `key` header, not as a URL parameter. This client already does
> that. If you're hand-rolling requests against the new endpoint, set
> `headers={"key": api_key}`.

## 2. Install

```powershell
git clone https://github.com/Enesp4rl4k/bist-trader-mcp.git
cd bist-trader-mcp
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

## 3. Smoke test (no MCP client needed)

```powershell
$env:TCMB_EVDS_API_KEY = "your-key"
$env:PYTHONIOENCODING = "utf-8"
python scripts\smoke_test.py
```

The script needs network access and prints one `[OK ]` or `[WIP]` line per source.
Sources that need the browser extra report `[WIP]` without it.

## 4. Run tests

```powershell
pytest -q
```

Offline tests (bond/options math, PA, fusion, market assistant mocks). CI runs on push via GitHub Actions.

## 5. Claude Desktop wiring

Edit `%APPDATA%\Claude\claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "bist-trader": {
      "command": "C:\\path\\to\\bist-trader-mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "bist_trader_mcp"],
      "env": {
        "TCMB_EVDS_API_KEY": "your-key"
      }
    }
  }
}
```

Restart Claude Desktop. Ask:

> TCMB politika faizi, TLREF gecelik ve son TÜFE yıllık değişimini al, sonra `tr_macro_backdrop` Pine recipe'ini bu verilerle render et.

Claude should:
1. Call `render_pine_recipe(name="tr_macro_backdrop", auto_fetch=true)`
2. Receive Pine v6 source with live numbers embedded
3. Either quote it back for manual paste into TradingView, or — if you already have a local copy of `tradingview-mcp` (the upstream `tradesdontlie/tradingview-mcp` repository is no longer available at that address as of 2026-12-29) — hand it to that local copy for direct injection into TradingView Desktop. All data tools work without it.

## 6. Optional — TradingView control

The upstream `tradesdontlie/tradingview-mcp` repository is no longer available at that address as of 2026-12-29. Chart drawing and TradingView Desktop control via Chrome DevTools Protocol therefore require a local copy of `tradingview-mcp` that you already have. All data tools work without it.

## Known status (v0.1.0)

**Live:**
- TCMB EVDS (policy rate, TLREF, BIST overnight repo, CPI YoY, FX)
- Yahoo Finance (BIST EOD OHLCV)
- Bond math (YTM, duration, convexity)
- Black-Scholes (greeks + IV solver)
- Cost-of-carry basis fair value
- Pine v6 recipes (`tr_macro_backdrop`, `tr_basis_monitor`)

**Endpoint discovery pending (v0.3):**
- KAP disclosures
- VIOP daily settlement + term structure
- Takasbank margin parameters + margin-call alerts
- Hazine DİBS auction calendar
- MKK foreign ownership
- DİBS yield curve (needs tenor bucketing over 4046 ISINs)

Each WIP tool returns a structured `{"error": "endpoint_discovery_pending", ...}` payload so the LLM understands the gap and doesn't hallucinate.
