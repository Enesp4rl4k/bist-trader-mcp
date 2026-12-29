# Changelog

## [Unreleased] — doğru veri

### Fixed

- **PPK calendar**: 2026 dates corrected (12 March, 22 April, 11 June), 2027 and first-half 2028 added from TCMB's published tables. `get_economic_calendar` returns `warnings` when the list does not cover the window, and marks TÜİK dates as estimates.
- **Policy rate**: `TP.APIFON4` is TCMB's weighted average funding cost (AOFM), not the policy rate. It is now `tcmb_avg_funding_cost`; `policy_rate_1w_repo` reads the monthly `TP.BISPOLFAIZ.TUR` and warns when the latest PPK decision is not in it yet (the policy spread is then null).
- **Macro overlay** read a key that never existed, so it was always empty. It works now and can move the fundamental score.
- **VIOP**: only the current snapshot exists; any other date returns `only_current_snapshot` instead of today's prices under that date. Responses carry `fetched_at`.
- **KAP**: a copy served while KAP is blocked is marked `stale` with its original `fetched_at` and is no longer re-saved as new; older than 24 h is an error. `get_kap_disclosures` rejects unknown parameters.
- **Quotes**: failed symbols carry `error` and total failure is an error; `as_of` is the price's own time.
- **FX forwards** use simple annual rates instead of `exp()` (1Y at 45% / 4.5% was 8% too high). An assumed foreign rate is flagged.
- `FTSEMIB.MI` / `000001.SS` no longer get `.IS` appended; BTC `hashrate_th_s` is really TH/s (was GH/s).
- Daily bar dates use Europe/Istanbul; `tzdata` is installed on Windows and a missing zone falls back to UTC+3 with a warning, not to UTC.
- An EVDS key and personal paths were removed from docs, config and scripts.

### Changed (check if you parse the output)

- Macro values that were `0.0` when unavailable are now `None` (`na` in Pine) and listed in `missing`; `AS_OF_DATE` is the data's date.
- `as_of` on quotes has a `+03:00` offset and is `None` when unknown.
- `get_crypto_spots` money fields are `price`, `market_cap`, …; the `*_usd` names remain only for `vs_currency="usd"`.
- `get_fx_forward_curve` still uses AOFM as the default TL rate, now labelled as such.

## [0.4.0] — unreleased

First version meant for PyPI (the last tagged release is v0.3.0).

### Packaging and first run

- `BIST_MCP_TOOLSET=core` lists 15 data tools that need no API key or browser (default stays `all`)
- `__version__`, the server's reported version and the User-Agent now match the package version
- `mcp` pinned below 2 so a clean install starts; setup steps for Claude Desktop, Claude Code and Cursor
- Source distribution limited to source, tests, README, changelog and license

### Added

- **Fundamental–technical fusion** (`fundamental_technical_fusion`, `fundamental_score`) — single `trade_allowed` gate for `run_market_assistant`
- **`chat_report` v2** — Fusion section, `technical_approved` vs final execution
- **Enriched fundamentals** — sector rotation (mapped tickers), VIOP term structure, macro overlay (EVDS), news headlines from KAP
- **BIST holiday filter** in session bar cleanup
- **EOD HTF fallback** when TradingView HTF quality is thin
- **FVG zone labels** on TradingView (top/bot + ZONE marker)
- MCP prompt **`trade-assistant`**
- Cursor rule **`.cursor/rules/trade-assistant.mdc`**
- GitHub Actions **pytest** workflow
- Unit tests for fusion and BIST calendar

### Changed

- `run_market_assistant` applies fusion after technical approval; blocks chart position when fusion disagrees
- Version aligned to **0.4.0** (open beta)

### Documentation

- [docs/ANALYSIS_PIPELINE.md](docs/ANALYSIS_PIPELINE.md) — gates, fusion, determinism
- [docs/PERFORMANCE_AND_CONSISTENCY.md](docs/PERFORMANCE_AND_CONSISTENCY.md) — latency, single-pass TA
- [docs/TRADE_ASSISTANT.md](docs/TRADE_ASSISTANT.md), [docs/README.md](docs/README.md) — index
- `chat_report.sections` + `trade_allowed` for LLM consumers
- README: trade assistant vs quant layers, 304 tests

## [0.3.0] — prior

- Market assistant, KAP enrich, TÜRİB, Elliott MTF, PA range/FVG, TradingView bridge
