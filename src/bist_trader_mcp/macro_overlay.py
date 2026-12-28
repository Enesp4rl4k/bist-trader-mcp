"""Short macro overlay when TCMB_EVDS_API_KEY is set."""

from __future__ import annotations

import os
from typing import Any


async def fetch_macro_overlay_brief() -> dict[str, Any] | None:
    """TLREF spread over the policy rate and over TCMB's funding cost (AOFM).

    The policy spread is None while a new PPK decision is missing from the
    monthly EVDS series; the AOFM spread is daily and labelled as AOFM.
    """
    if not os.environ.get("TCMB_EVDS_API_KEY"):
        return None
    try:
        from .tools import get_repo_curve

        repo = await get_repo_curve(window_days=5)
        if repo.get("error"):
            return None
        spreads = repo.get("spreads_bps") or {}
        vs_policy = spreads.get("tlref_minus_policy_bps")
        vs_aofm = spreads.get("tlref_minus_avg_funding_bps")
        if vs_policy is None and vs_aofm is None:
            return None
        policy = next(
            (r for r in repo.get("panel") or [] if r.get("key") == "policy_rate_1w_repo"), {}
        )
        parts = []
        if vs_policy is not None:
            parts.append(f"TLREF - politika faizi {vs_policy:+.0f} bps")
        if vs_aofm is not None:
            parts.append(f"TLREF - TCMB fonlama maliyeti (AOFM) {vs_aofm:+.0f} bps")
        return {
            "tlref_bps_vs_policy": vs_policy,
            "tlref_bps_vs_avg_funding": vs_aofm,
            "policy_rate": policy.get("rate_pct"),
            "policy_rate_as_of": policy.get("as_of"),
            "warnings": repo.get("warnings") or [],
            "summary_tr": "Makro: " + ", ".join(parts),
        }
    except Exception:
        return None


__all__ = ["fetch_macro_overlay_brief"]
