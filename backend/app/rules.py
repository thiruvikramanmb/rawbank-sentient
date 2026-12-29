"""
Rule engine: the ONE place where fraud rules, control rules and counter-evidence live.

It is used by
  * the data generator   (to score every synthetic transaction)
  * the validator        (to re-check every score)
  * the FastAPI backend  (to explain WHY a rule fired, with the real numbers)

Source: SentientData_RuleSet.md sections 4, 5, 6 and 7.
These are synthetic workshop rules. They are not Rawbank's real rules.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Callable

HIGH_VALUE_SEGMENTS = {"PREMIUM", "PRESTIGE", "INFINITE", "CORPORATE"}
ESTABLISHED_AGE_DAYS = 30
ESTABLISHED_PRIOR = 3
FAR_FROM_HOME_KM = 400
VISA_DIRECT_LIMITS = {"txn": 1_000, "day": 2_500, "week": 5_000, "month": 10_000}
ATM_DEPOSIT_LIMIT = 4_000
ATM_RECYCLER_LIMIT = 9_900


@dataclass
class Hit:
    code: str
    name: str
    weight: int
    kind: str          # FRAUD | CONTROL | COUNTER
    hard: bool
    evidence: str      # plain sentence with the actual values from the row

    def dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------- helpers
def _n(row: dict, key: str, default: float = 0.0) -> float:
    """Number or default. Handles None and NaN."""
    v = row.get(key)
    if v is None or v == "" or v != v:
        return default
    return float(v)


def _has(row: dict, key: str) -> bool:
    v = row.get(key)
    return not (v is None or v == "" or v != v)


def _b(row: dict, key: str) -> bool:
    v = row.get(key)
    return v is True or str(v).upper() == "TRUE"


COUNTRY = {"CD": "DR Congo", "BE": "Belgium", "FR": "France", "ZA": "South Africa", "AE": "UAE", "KE": "Kenya", "CN": "China", "GB": "United Kingdom", "US": "United States"}


def country(code) -> str:
    return COUNTRY.get(str(code), "unknown")


def ago(days: float) -> str:
    """0 -> 'less than a day', 1 -> '1 day', 5 -> '5 days'"""
    d = int(days)
    return "less than a day" if d == 0 else "1 day" if d == 1 else f"{d:,} days"


def usd(v: float) -> str:
    return f"USD {v:,.2f}"


def place_name(city) -> str:
    return "a foreign city" if city == "FOREIGN_CITY" else str(city).replace("_", "-").title()


def has_baseline(r: dict) -> bool:
    return _n(r, "customer_median_txn_usd_90d") > 0


def has_beneficiary(r: dict) -> bool:
    return str(r.get("beneficiary_id") or "NONE") not in ("NONE", "nan")


def has_device(r: dict) -> bool:
    return str(r.get("device_id") or "NONE") not in ("NONE", "nan")


def established_beneficiary(r: dict) -> bool:
    if not has_beneficiary(r) or r.get("beneficiary_relationship") == "UNKNOWN":
        return False
    return (_n(r, "beneficiary_age_days") >= ESTABLISHED_AGE_DAYS
            or _n(r, "beneficiary_prior_txn_count") >= ESTABLISHED_PRIOR)


def untrusted_device(r: dict) -> bool:
    return has_device(r) and (_b(r, "new_device_flag") or not _b(r, "device_trusted_flag"))


def new_beneficiary(r: dict) -> bool:
    return has_beneficiary(r) and _b(r, "new_beneficiary_flag")


def unusual_location(r: dict) -> bool:
    ip = str(r.get("ip_country") or "NONE")
    ip_mismatch = ip not in ("NONE", "nan", str(r.get("home_country")), str(r.get("origin_country")))
    return _n(r, "geo_distance_from_home_km") >= FAR_FROM_HOME_KM or ip_mismatch


def ratio(r: dict) -> float:
    return _n(r, "amount_to_median_ratio")


def failed_logins(r: dict) -> bool:
    return _n(r, "login_failures_30m") >= 3


def recent_reset(r: dict) -> bool:
    return _has(r, "password_reset_hours_ago") and _n(r, "password_reset_hours_ago") <= 24


# ---------------------------------------------------------------- fraud rules
@dataclass
class Rule:
    code: str
    name: str
    weight: int
    hard: bool
    test: Callable[[dict], bool]
    explain: Callable[[dict], str]
    description: str


def _ratio_text(r: dict) -> str:
    return (f"Amount {usd(_n(r, 'amount_usd_equiv'))} is {ratio(r):.1f}x the customer's "
            f"90-day median of {usd(_n(r, 'customer_median_txn_usd_90d'))}.")


FRAUD_RULES: list[Rule] = [
    Rule("FR-01", "Amount at least 5x median", 12, False,
         lambda r: has_baseline(r) and ratio(r) >= 5, _ratio_text,
         "Amount >= 5x customer median"),
    Rule("FR-02", "Amount at least 10x median", 20, False,
         lambda r: has_baseline(r) and ratio(r) >= 10, _ratio_text,
         "Amount >= 10x customer median"),
    Rule("FR-03", "New beneficiary", 12, False, new_beneficiary,
         lambda r: f"Beneficiary {r['beneficiary_id']} was added {ago(_n(r, 'beneficiary_age_days'))} "
                   f"before this payment and had {int(_n(r, 'beneficiary_prior_txn_count'))} earlier payments from this customer.",
         "New beneficiary (added within 1 day)"),
    Rule("FR-04", "New or untrusted device", 12, False, untrusted_device,
         lambda r: f"Device {r['device_id']} was first seen for this customer {ago(_n(r, 'device_first_seen_days'))} ago "
                   f"and is {'trusted' if _b(r, 'device_trusted_flag') else 'not trusted'}.",
         "New / untrusted device"),
    Rule("FR-05", "Failed logins", 14, False, failed_logins,
         lambda r: f"{int(_n(r, 'login_failures_30m'))} failed logins in the 30 minutes before the transaction.",
         "3+ failed logins in 30 min"),
    Rule("FR-06", "Recent password reset", 10, False, recent_reset,
         lambda r: f"Password was reset {_n(r, 'password_reset_hours_ago'):.1f} hours before the transaction.",
         "Password reset within 24h"),
    Rule("FR-07", "Recent SIM change", 8, False,
         lambda r: _has(r, "sim_swap_days_ago") and _n(r, "sim_swap_days_ago") <= 7,
         lambda r: f"SIM was changed {ago(_n(r, 'sim_swap_days_ago'))} before the transaction.",
         "Recent SIM change (within 7 days)"),
    Rule("FR-08", "Transaction burst", 14, False,
         lambda r: _n(r, "txn_count_10m") >= 4,
         lambda r: f"{int(_n(r, 'txn_count_10m'))} transactions in 10 minutes.",
         "4+ transactions in 10 min"),
    Rule("FR-09", "Abnormal 1-hour outbound value", 12, False,
         lambda r: has_baseline(r) and _n(r, "txn_count_1h") >= 2
         and _n(r, "outbound_amount_1h_usd") >= 6 * _n(r, "customer_median_txn_usd_90d"),
         lambda r: f"{usd(_n(r, 'outbound_amount_1h_usd'))} left the customer's accounts in one hour, over "
                   f"{int(_n(r, 'txn_count_1h'))} transactions (median single transaction is "
                   f"{usd(_n(r, 'customer_median_txn_usd_90d'))}).",
         "Outbound value in 1 hour >= 6x median, over 2+ transactions"),
    Rule("FR-10", "Impossible travel", 20, True,
         lambda r: _b(r, "impossible_travel_flag"),
         lambda r: f"Previous transaction was in {place_name(r.get('previous_txn_city'))} only {_n(r, 'minutes_since_prev_txn'):.0f} minutes "
                   f"earlier; this one is in {place_name(r.get('txn_city')) + ', ' if r.get('origin_country') == 'CD' else ''}{country(r.get('origin_country'))}.",
         "Impossible travel (needs more than 900 km/h)"),
    Rule("FR-11", "Unusual location", 7, False, unusual_location,
         lambda r: f"Activity is {_n(r, 'geo_distance_from_home_km'):,.0f} km from home"
                   + (f" and the IP address is in {country(r['ip_country'])}." if str(r.get("ip_country")) not in ("NONE", "None", "nan") else "."),
         "Unusual country/location (400+ km from home, or IP country mismatch)"),
    Rule("FR-12", "VPN or proxy", 5, False,
         lambda r: _b(r, "vpn_proxy_flag"),
         lambda r: f"VPN or proxy detected; IP risk score is {int(_n(r, 'ip_risk_score'))}/100.",
         "VPN / proxy signal"),
    Rule("FR-13", "Shared device", 13, False,
         lambda r: has_device(r) and _n(r, "device_accounts_seen_30d") >= 3,
         lambda r: f"Device {r['device_id']} was used on {int(_n(r, 'device_accounts_seen_30d'))} accounts in 30 days.",
         "Device used across 3+ accounts"),
    Rule("FR-14", "Beneficiary with many senders", 15, False,
         lambda r: has_beneficiary(r) and r.get("beneficiary_type") != "MERCHANT"
         and _n(r, "beneficiary_distinct_sender_count_30d") >= 5,
         lambda r: f"Beneficiary {r['beneficiary_id']} received money from "
                   f"{int(_n(r, 'beneficiary_distinct_sender_count_30d'))} different customers in 30 days.",
         "Beneficiary receives from 5+ customers (merchants are excluded)"),
    Rule("FR-15", "Card-not-present with unusual behaviour", 12, False,
         lambda r: r.get("card_entry_mode") in ("ECOM", "MANUAL")
         and ((has_baseline(r) and ratio(r) >= 5) or untrusted_device(r) or unusual_location(r)),
         lambda r: f"Card was used without being present ({r.get('card_entry_mode')}) together with unusual value, device or location.",
         "Card-not-present + unusual behaviour"),
    Rule("FR-16", "Unusual time", 4, False,
         lambda r: _b(r, "unusual_time_flag"),
         lambda r: f"Transaction at {str(r.get('event_timestamp_local'))[11:16]} is outside the customer's usual hours.",
         "Unusual transaction time"),
    Rule("FR-17", "New device and new beneficiary", 12, False,
         lambda r: _b(r, "new_device_flag") and new_beneficiary(r),
         lambda r: f"A new device ({r['device_id']}) paid a new beneficiary ({r['beneficiary_id']}).",
         "New device + new beneficiary"),
    Rule("FR-18", "Login failures, reset and new device", 18, True,
         lambda r: failed_logins(r) and recent_reset(r) and _b(r, "new_device_flag"),
         lambda r: f"{int(_n(r, 'login_failures_30m'))} failed logins, a password reset {_n(r, 'password_reset_hours_ago'):.1f} hours ago "
                   f"and a new device appear together.",
         "Failed logins + reset + new device"),
    Rule("FR-19", "New cross-border beneficiary with abnormal value", 14, False,
         lambda r: _b(r, "is_cross_border") and new_beneficiary(r) and has_baseline(r) and ratio(r) >= 5,
         lambda r: f"First payment to a new beneficiary in {country(r.get('destination_country'))} at {ratio(r):.1f}x the median.",
         "New cross-border beneficiary + abnormal value"),
    Rule("FR-20", "Incomplete corporate approval", 25, True,
         lambda r: _b(r, "corporate_payment_flag") and _n(r, "approvals_completed") < _n(r, "approvals_required"),
         lambda r: f"Only {int(_n(r, 'approvals_completed'))} of {int(_n(r, 'approvals_required'))} required approvals were completed.",
         "Incomplete Corporate approval"),
]

# ---------------------------------------------------------------- counter-evidence
COUNTER_RULES: list[Rule] = [
    Rule("CE-01", "Trusted device and established beneficiary", -12, False,
         lambda r: has_device(r) and not untrusted_device(r) and established_beneficiary(r),
         lambda r: f"Trusted device {r['device_id']} (known {int(_n(r, 'device_first_seen_days'))} days) paid an established beneficiary "
                   f"{r['beneficiary_id']} (known {int(_n(r, 'beneficiary_age_days'))} days, "
                   f"{int(_n(r, 'beneficiary_prior_txn_count'))} earlier payments).",
         "Trusted device + established beneficiary"),
    Rule("CE-02", "Recurring known payment", -10, False,
         lambda r: _b(r, "recurring_or_scheduled_flag") and established_beneficiary(r),
         lambda r: "The payment is marked recurring or scheduled, to a known beneficiary.",
         "Recurring / scheduled known payment"),
    Rule("CE-03", "Expected diaspora cross-border activity", -10, False,
         lambda r: r.get("customer_segment") == "DIASPORA" and _b(r, "is_cross_border")
         and r.get("origin_country") in ("CD", r.get("home_country"))
         and r.get("destination_country") in ("CD", r.get("home_country")),
         lambda r: f"Diaspora customer living in {country(r.get('home_country'))}; activity between {country(r.get('origin_country'))} and "
                   f"{country(r.get('destination_country'))} is expected.",
         "Diaspora + expected cross-border activity"),
    Rule("CE-04", "Established supplier, approvals complete", -15, False,
         lambda r: _b(r, "corporate_payment_flag") and r.get("beneficiary_relationship") == "SUPPLIER"
         and established_beneficiary(r) and _n(r, "approvals_required") > 0
         and _n(r, "approvals_completed") == _n(r, "approvals_required"),
         lambda r: f"Established supplier {r['beneficiary_id']} and all {int(_n(r, 'approvals_required'))} approvals are complete.",
         "Established Corporate supplier + approvals complete"),
    Rule("CE-05", "High-value customer inside normal range", -8, False,
         lambda r: r.get("customer_segment") in HIGH_VALUE_SEGMENTS and has_baseline(r)
         and _n(r, "amount_usd_equiv") >= 500 and ratio(r) <= 3,
         lambda r: f"{str(r.get('customer_segment')).title()} customer; the amount is {ratio(r):.1f}x the median, inside the normal range.",
         "High-value customer behaving within normal baseline"),
]

CONTROL_INFO = {
    "CTL-VD-TXN": "Visa Direct: more than USD 1,000 in one transaction",
    "CTL-VD-DAY": "Visa Direct: more than USD 2,500 in 24 hours",
    "CTL-VD-WEEK": "Visa Direct: more than USD 5,000 in 7 days",
    "CTL-VD-MONTH": "Visa Direct: more than USD 10,000 in 30 days",
    "CTL-ATM-DEP": "ATM deposit above the machine limit (USD 4,000 normal, USD 9,900 recycler)",
}


def control_hits(r: dict, vd: dict[str, float] | None = None) -> list[Hit]:
    """Product limits. A breach needs review. It is NOT proof of fraud."""
    hits: list[Hit] = []
    amt = _n(r, "amount_usd_equiv")
    if r.get("channel_action") == "VISA_DIRECT_SEND":
        sums = {"txn": amt, **(vd or {})}
        for key, label in (("txn", "TXN"), ("day", "DAY"), ("week", "WEEK"), ("month", "MONTH")):
            total, limit = sums.get(key, 0), VISA_DIRECT_LIMITS[key]
            if total > limit + 0.005:
                code = f"CTL-VD-{label}"
                hits.append(Hit(code, CONTROL_INFO[code], 0, "CONTROL", False,
                                f"Visa Direct {'transaction' if key == 'txn' else key} total is {usd(total)}; the limit is {usd(limit)}."))
    if r.get("transaction_type") == "ATM_DEPOSIT":
        recycler = str(r.get("touchpoint_id", "")).startswith("ATM-REC")
        limit = ATM_RECYCLER_LIMIT if recycler else ATM_DEPOSIT_LIMIT
        if amt > limit + 0.005:
            hits.append(Hit("CTL-ATM-DEP", CONTROL_INFO["CTL-ATM-DEP"], 0, "CONTROL", False,
                            f"ATM deposit of {usd(amt)} is above the {usd(limit)} limit for this machine."))
    return hits


def severity_of(score: int) -> str:
    if score >= 75:
        return "CRITICAL"
    if score >= 55:
        return "HIGH"
    if score >= 35:
        return "MEDIUM"
    if score >= 20:
        return "LOW"
    return "NONE"


def primary_pattern(codes: set[str], r: dict) -> str:
    """The rule engine's first guess. It is a starting hypothesis, not a verdict."""
    if "FR-20" in codes:
        return "CORPORATE_APPROVAL_ANOMALY"
    if "FR-18" in codes or {"FR-04", "FR-05"} <= codes:
        return "ACCOUNT_TAKEOVER"
    if "FR-10" in codes:
        return "IMPOSSIBLE_TRAVEL"
    if "FR-06" in codes and codes & {"FR-03", "FR-04", "FR-01"}:
        return "CREDENTIAL_RESET_ABUSE"
    if "FR-13" in codes:
        return "SHARED_DEVICE"
    if "FR-14" in codes:
        return "MULE_BENEFICIARY"
    if "FR-08" in codes:
        return "VELOCITY_BURST"
    if "FR-15" in codes:
        return "CARD_NOT_PRESENT"
    if "FR-19" in codes or (_b(r, "is_cross_border") and codes & {"FR-01", "FR-03"}):
        return "CROSS_BORDER_ANOMALY"
    if "FR-03" in codes and codes & {"FR-01", "FR-02"}:
        return "NEW_BENEFICIARY_HIGH_VALUE"
    if "FR-09" in codes:
        return "VELOCITY_BURST"
    return "OTHER"


def evaluate(r: dict, vd: dict[str, float] | None = None) -> dict[str, Any]:
    """Run every rule on one transaction row and return the full, explainable result."""
    fraud = [Hit(x.code, x.name, x.weight, "FRAUD", x.hard, x.explain(r)) for x in FRAUD_RULES if x.test(r)]
    counter = [Hit(x.code, x.name, x.weight, "COUNTER", False, x.explain(r)) for x in COUNTER_RULES if x.test(r)]
    control = control_hits(r, vd)
    raw = sum(h.weight for h in fraud) + sum(h.weight for h in counter)
    score = max(0, min(100, raw))
    hard = any(h.hard for h in fraud)
    alert = score >= 35 or hard or bool(control)
    codes = {h.code for h in fraud}
    return {
        "fraud": fraud, "counter": counter, "control": control,
        "added": sum(h.weight for h in fraud), "removed": sum(h.weight for h in counter),
        "score": score, "severity": severity_of(score), "hard": hard, "alert": alert,
        "pattern": primary_pattern(codes, r) if alert else "NONE",
        "control_only": bool(control) and score < 35 and not hard,
        "codes": [h.code for h in fraud] + [h.code for h in control],
    }


def catalogue() -> list[dict]:
    """All rules as plain data, for the Data & Rules page and the Copilot."""
    out = [{"code": x.code, "name": x.name, "weight": x.weight, "kind": "FRAUD", "hard": x.hard, "description": x.description}
           for x in FRAUD_RULES]
    out += [{"code": c, "name": n, "weight": 0, "kind": "CONTROL", "hard": False, "description": n} for c, n in CONTROL_INFO.items()]
    out += [{"code": x.code, "name": x.name, "weight": x.weight, "kind": "COUNTER", "hard": False, "description": x.description}
            for x in COUNTER_RULES]
    return out
