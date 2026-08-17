"""Canonical service-plan registry (config/plans.yaml).

Single source of truth for advertised speeds/pricing. The BDC filed speeds
per tier are the max advertised among that tier's plans; UCRM service plans
map onto registry entries via case-insensitive substring matching.
"""

from pathlib import Path

import yaml

TIERS = ("baseline", "wave")


def load_plans(path: str | Path) -> dict:
    with open(path) as f:
        data = yaml.safe_load(f) or {}
    plans = data.get("plans") or []
    for plan in plans:
        if plan.get("tier") not in TIERS:
            raise ValueError(f"plan {plan.get('id')}: unknown tier {plan.get('tier')}")
    return {"plans": plans, "common": data.get("common") or {}}


def tier_speeds(registry: dict) -> dict:
    """Max advertised down/up per tier — the BDC availability speeds.

    Legacy/grandfathered plans (legacy: true) are excluded: they still count
    in Form 477 subscriptions at their own speeds, but they are not
    *advertised*, so they must not inflate the filed availability records."""
    out = {}
    for tier in TIERS:
        tier_plans = [p for p in registry["plans"]
                      if p["tier"] == tier and not p.get("legacy")]
        if tier_plans:
            out[tier] = {
                "down_mbps": max(int(p["down_mbps_max"]) for p in tier_plans),
                "up_mbps": max(int(p["up_mbps_max"]) for p in tier_plans),
            }
    return out


def match_plan(registry: dict, crm_plan_name: str) -> dict | None:
    """Map a UCRM service-plan name onto a registry plan, or None."""
    name = (crm_plan_name or "").lower()
    best = None
    for plan in registry["plans"]:
        for fragment in plan.get("crm_match") or [plan["name"].lower()]:
            if fragment in name:
                # Longest matching fragment wins ("ruby wave" over "ruby").
                if best is None or len(fragment) > best[0]:
                    best = (len(fragment), plan)
    return best[1] if best else None
