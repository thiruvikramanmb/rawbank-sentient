"""Data checks. Used by the validator script and by the Data & Rules page in the app."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from .features import CITY_PROVINCE, add_features, visa_direct_totals
from .rules import evaluate


def _bool(s: pd.Series) -> pd.Series:
    return s.astype(str).str.upper() == "TRUE"


def run_checks(df: pd.DataFrame, schema_dir: Path) -> list[dict]:
    out: list[dict] = []
    group = ""

    def check(name: str, ok, detail: str) -> None:
        out.append({"group": group, "name": name, "passed": bool(ok), "detail": detail})

    template = list(pd.read_csv(schema_dir / "03_RAWBANK_SENTIENT_MASTER_TEMPLATE.csv", encoding="utf-8-sig", nrows=0).columns)
    allowed = pd.read_csv(schema_dir / "02_RAWBANK_SENTIENT_CONTROLLED_VALUES.csv", encoding="utf-8-sig", keep_default_na=False)
    corp = _bool(df.corporate_payment_flag)

    group = "Shape and schema"
    check("Row count is 2,400 to 2,600", 2400 <= len(df) <= 2600, f"{len(df):,} rows")
    check("110 columns in the supplied order", list(df.columns) == template, f"{df.shape[1]} columns")
    check("Transaction IDs are unique", df.transaction_id.is_unique and df.transaction_id.str.fullmatch(r"TXN-[A-Z0-9]{10}").all(), f"{df.transaction_id.nunique():,} IDs")
    core = ["transaction_id", "event_timestamp_local", "customer_id", "account_id", "amount", "currency", "channel"]
    check("Key fields are never empty", df[core].notna().all().all(), ", ".join(core))
    bad = {f: sorted(set(df[f].dropna()) - set(g.allowed_value)) for f, g in allowed.groupby("field")}
    bad = {k: v for k, v in bad.items() if v}
    check("Only allowed values are used", not bad, str(bad) if bad else f"{allowed.field.nunique()} controlled fields checked")
    leak = [c for c in df.columns if re.search("ground_truth|scenario|is_fraud|expected_", c)]
    check("No answer-key columns in the app data", not leak, "none found" if not leak else str(leak))
    check("At least 97% of rows have quality flag OK", (df.data_quality_flag == "OK").mean() >= .97, f"{(df.data_quality_flag == 'OK').mean():.1%}")

    group = "Entities stay the same"
    for ent, key, cols, lo, hi in (("Customers", "customer_id", ["customer_name", "customer_type", "customer_segment", "home_country", "relationship_tenure_days", "kyc_risk_band"], 100, 140),
                                   ("Beneficiaries", "beneficiary_id", ["beneficiary_name", "beneficiary_type"], 150, 220),
                                   ("Devices", "device_id", ["device_type", "device_os"], 120, 170)):
        d = df[df[key] != "NONE"]
        n = d[key].nunique()
        check(f"{ent}: count and stable details", lo <= n <= hi and (d.groupby(key)[cols].nunique(dropna=False) == 1).all().all(), f"{n} (target {lo} to {hi})")
    check("Each account belongs to one customer", (df.groupby("account_id").customer_id.nunique() == 1).all(), f"{df.account_id.nunique()} accounts")
    check("All names are marked as synthetic", df.customer_name.str.startswith("SYN ").all() and df[df.beneficiary_id != "NONE"].beneficiary_name.str.startswith("SYN ").all(), "every name starts with SYN")
    cd = df[df.origin_country == "CD"]
    check("City and province match", (cd.txn_city.map(CITY_PROVINCE) == cd.txn_province).all(), f"{len(cd):,} rows in DRC")

    group = "Products and controls"
    check("SIOP and Swift Light are Corporate only", (df[df.channel.isin(["SIOP", "SWIFT_LIGHT"])].customer_type == "CORPORATE").all(), f"{df.channel.isin(['SIOP', 'SWIFT_LIGHT']).sum()} payments")
    check("Illicocash uses CDF or USD", df[df.channel == "ILLICOCASH"].currency.isin(["CDF", "USD"]).all(), f"{(df.channel == 'ILLICOCASH').sum()} payments")
    check("Approvals never exceed what is required", (df.approvals_completed <= df.approvals_required).all(), "checked on every row")
    done = df[corp & (df.transaction_status == "COMPLETED")]
    check("Completed corporate payments have all approvals", (done.approvals_completed == done.approvals_required).all(), f"{len(done)} payments")

    group = "Numbers can be re-calculated"
    check("USD value = amount x FX rate", ((df.amount * df.fx_rate_to_usd - df.amount_usd_equiv).abs() < .011).all(), "every row")
    check("One FX rate per currency per day", (df.assign(d=df.event_timestamp_local.str[:10]).groupby(["d", "currency"]).fx_rate_to_usd.nunique() == 1).all(), "every day")
    sign = df.direction.map({"CREDIT": 1, "DEBIT": -1}) * (df.transaction_status == "COMPLETED")
    check("Balances add up on each row", ((df.available_balance_before_usd + sign * df.amount_usd_equiv - df.available_balance_after_usd).abs() < .011).all() and (df.available_balance_after_usd >= 0).all(), "before + movement = after, never negative")
    prev = df.groupby("account_id").available_balance_after_usd.shift()
    check("Balances continue from row to row", ((df.available_balance_before_usd - prev).dropna().abs() < .011).all(), "per account")

    base = df.copy()
    for c in ("is_cross_border", "device_trusted_flag"):
        base[c] = _bool(base[c])
    again = add_features(base)
    feats = ["customer_median_txn_usd_90d", "customer_avg_txn_usd_30d", "amount_to_median_ratio", "txn_count_10m", "txn_count_1h", "outbound_amount_1h_usd", "minutes_since_prev_txn",
             "beneficiary_prior_txn_count", "beneficiary_distinct_sender_count_30d", "device_accounts_seen_30d", "geo_distance_from_home_km", "behavioral_deviation_score"]
    a = df.sort_values("transaction_id").reset_index(drop=True)
    b = again.sort_values("transaction_id").reset_index(drop=True)
    diff = {f: int(((pd.to_numeric(a[f]).fillna(-1).astype(float) - pd.to_numeric(b[f]).fillna(-1).astype(float)).abs() > .011).sum()) for f in feats}
    for f in ("impossible_travel_flag", "unusual_time_flag", "new_beneficiary_flag", "new_device_flag"):
        diff[f] = int((_bool(a[f]) != _bool(b[f])).sum())
    check("Behaviour fields match a fresh calculation", not any(diff.values()), f"{len(diff)} fields re-calculated on every row" if not any(diff.values()) else str(diff))

    vd = visa_direct_totals(df)
    wrong = 0
    for r in df.to_dict("records"):
        e = evaluate(r, vd.get(r["transaction_id"]))
        wrong += (e["score"] != r["alert_score"] or e["severity"] != r["alert_severity"] or e["alert"] != (str(r["alert_generated_flag"]).upper() == "TRUE")
                  or ("|".join(e["codes"]) or "NONE") != r["alert_reason_codes"])
    check("Alert scores match the rule engine", wrong == 0, f"{len(df) - wrong:,} of {len(df):,} rows agree")

    group = "Realistic mix"
    rate = _bool(df.alert_generated_flag).mean()
    check("Alert rate is 14% to 18%", .14 <= rate <= .18, f"{rate:.1%}")
    check("All 9 channels appear", df.channel.nunique() == 9, f"{df.channel.nunique()} channels")
    days = pd.to_datetime(df.event_timestamp_local.str[:10])
    check("About 90 days of activity", 85 <= (days.max() - days.min()).days + 1 <= 91, f"{days.min():%d %b %Y} to {days.max():%d %b %Y}")
    return out
