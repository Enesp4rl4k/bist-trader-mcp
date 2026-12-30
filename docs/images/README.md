# Screenshots

| File | Market | Symbol | Shows |
|------|--------|--------|--------|
| [linkedin-crypto-btc.png](linkedin-crypto-btc.png) | Crypto | BINANCE:BTCUSDT | **PA** 1S+1R · Elliott (son dalgalar) · Short entry direnç retest |
| [linkedin-bist-thyao.png](linkedin-bist-thyao.png) | BIST | THYAO | Aynı pipeline — position yalnızca MTF `a`/`a_plus` |
| [linkedin-bist-xu030.png](linkedin-bist-xu030.png) | BIST | XU030 | Endeks demo — clean overlay |

Regenerate (TradingView CDP on `:9222`):

> **Note:** The upstream `tradesdontlie/tradingview-mcp` repository is no longer available at that address as of 2026-12-29. Chart drawing and screenshot regeneration therefore require a local copy of `tradingview-mcp` that you already have; all data tools work without it.

```powershell
& "$env:USERPROFILE\Downloads\tradingview-mcp\scripts\launch_tv_debug.bat"
cd $env:USERPROFILE\Downloads\bist-trader-mcp
$env:TRADINGVIEW_MCP_PATH = "$env:USERPROFILE\Downloads\tradingview-mcp"
.venv\Scripts\python.exe scripts\capture_linkedin_screenshots.py
```

Before capture: remove old **“PA Trade”** Pine indicator from the chart (duplicate overlay).
