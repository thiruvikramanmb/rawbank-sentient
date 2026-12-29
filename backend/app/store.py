"""
Data layer. Loads the CSV once with Pandas, then answers every question with DuckDB SQL.
Values from the user always go in as SQL parameters (?), never glued into the SQL text.
"""
from __future__ import annotations

import hashlib
from typing import Any

import duckdb
import pandas as pd

from .config import DATA_FILE
from .features import CITY_COORDS, COUNTRY_COORDS, visa_direct_totals
from .rules import evaluate

BOOLS = ["pep_flag", "illicocash_enabled", "rawbank_online_enabled", "alert_banking_enabled", "is_cross_border", "recurring_or_scheduled_flag", "corporate_payment_flag",
         "device_trusted_flag", "vpn_proxy_flag", "auth_success_flag", "impossible_travel_flag", "unusual_time_flag", "new_beneficiary_flag", "new_device_flag",
         "alert_generated_flag", "escalation_required_flag"]


INTS = ["beneficiary_age_days", "beneficiary_prior_txn_count", "beneficiary_distinct_sender_count_30d", "device_first_seen_days", "device_accounts_seen_30d", "ip_risk_score", "login_failures_30m", "sim_swap_days_ago"]


def load() -> pd.DataFrame:
    df = pd.read_csv(DATA_FILE, keep_default_na=False, na_values=[""])
    for c in BOOLS:
        df[c] = df[c].map(lambda v: None if v is None or v != v else str(v).upper() == "TRUE").astype("boolean")
    for c in INTS:
        df[c] = df[c].astype("Int64")
    return df


df = load()
SHA = hashlib.sha256(DATA_FILE.read_bytes()).hexdigest()
_vd = visa_direct_totals(df)

_table = df.copy()
_table["ts"] = pd.to_datetime(_table["event_timestamp_local"].str[:19])
_table["day"] = _table["event_timestamp_local"].str[:10]
_table["hour"] = _table["event_timestamp_local"].str[11:13].astype(int)
_control = _table["alert_reason_codes"].str.contains("CTL-")
_hard = _table["alert_reason_codes"].str.contains("FR-10|FR-18|FR-20")
_table["control_only"] = _control & (_table["alert_score"] < 35) & ~_hard
# Work order for analysts: risk score first, then money at risk. Closed cases go to the bottom.
import numpy as np  # noqa: E402

_table["priority"] = (_table["alert_score"] * 0.7 + 30 * (np.log10(_table["potential_exposure_usd"] + 1) / 5).clip(upper=1)).round(1)
_table.loc[_table["case_status"] == "CLOSED", "priority"] = 0.0

_con = duckdb.connect(":memory:")
_con.register("src", _table)
_con.execute("CREATE TABLE txn AS SELECT * FROM src")
_con.unregister("src")

FIRST_DAY, LAST_DAY = _table["day"].min(), _table["day"].max()
_rows = {r["transaction_id"]: r for r in _table.astype(object).where(_table.notna(), None).to_dict("records")}


def clean(v: Any) -> Any:
    """Make a value safe for JSON."""
    if v is None or v is pd.NA or v is pd.NaT or v != v:
        return None
    if isinstance(v, pd.Timestamp) or hasattr(v, "isoformat"):
        return v.isoformat()
    if hasattr(v, "item"):
        v = v.item()
    return round(v, 4) if isinstance(v, float) else v


def sql(query: str, params: list | tuple = ()) -> list[dict]:
    cur = _con.cursor()          # one cursor per call, so parallel requests are safe
    try:
        res = cur.execute(query, list(params))
        names = [d[0] for d in res.description]
        return [{n: clean(v) for n, v in zip(names, row)} for row in res.fetchall()]
    finally:
        cur.close()


def one(query: str, params: list | tuple = ()) -> dict:
    r = sql(query, params)
    return r[0] if r else {}


def txn(tid: str) -> dict | None:
    r = _rows.get(tid)
    return {k: clean(v) for k, v in r.items()} if r else None


def score(tid: str) -> dict:
    """Run the rule engine on a stored transaction."""
    return evaluate(_rows[tid], _vd.get(tid))


def coords(country: str, city: str) -> tuple[float, float] | None:
    return CITY_COORDS.get(city) if country == "CD" else COUNTRY_COORDS.get(country)


NAMES = {
    "customer": {r["customer_id"]: r["customer_name"] for r in sql("SELECT DISTINCT customer_id, customer_name FROM txn")},
    "beneficiary": {r["beneficiary_id"]: r["beneficiary_name"] for r in sql("SELECT DISTINCT beneficiary_id, beneficiary_name FROM txn WHERE beneficiary_id <> 'NONE'")},
}
DEVICES = {r["device_id"] for r in sql("SELECT DISTINCT device_id FROM txn WHERE device_id <> 'NONE'")}
