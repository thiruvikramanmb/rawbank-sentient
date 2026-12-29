"""
Derived fields. Every number here is CALCULATED from the transaction history,
never invented (RuleSet section 9).

The generator calls this to fill the columns. The validator and the backend call it
again to prove that the CSV is correct.
"""
from __future__ import annotations

import math
from bisect import bisect_left
from statistics import median

import pandas as pd

MIN_HISTORY = 5            # we need at least 5 earlier transactions to talk about "normal"
MAX_SPEED_KMH = 900        # about the speed of a passenger plane
MIN_JUMP_KM = 200

CITY_COORDS = {
    "KINSHASA": (-4.32, 15.31), "MATADI": (-5.82, 13.46), "KIKWIT": (-5.04, 18.82), "MBANDAKA": (0.05, 18.26),
    "LUBUMBASHI": (-11.66, 27.48), "LIKASI": (-10.98, 26.73), "KOLWEZI": (-10.72, 25.47),
    "GOMA": (-1.68, 29.23), "BUTEMBO": (0.14, 29.29), "BENI": (0.49, 29.47), "KASINDI": (0.04, 29.71),
    "BUKAVU": (-2.51, 28.86), "BUNIA": (1.56, 30.25), "MAHAGI": (2.30, 30.98),
    "MBUJI_MAYI": (-6.14, 23.59), "KANANGA": (-5.90, 22.42), "KISANGANI": (0.52, 25.20),
}
CITY_PROVINCE = {
    "KINSHASA": "KINSHASA", "MATADI": "KONGO_CENTRAL", "KIKWIT": "KWILU", "MBANDAKA": "EQUATEUR",
    "LUBUMBASHI": "HAUT_KATANGA", "LIKASI": "HAUT_KATANGA", "KOLWEZI": "LUALABA",
    "GOMA": "NORTH_KIVU", "BUTEMBO": "NORTH_KIVU", "BENI": "NORTH_KIVU", "KASINDI": "NORTH_KIVU",
    "BUKAVU": "SOUTH_KIVU", "BUNIA": "ITURI", "MAHAGI": "ITURI",
    "MBUJI_MAYI": "KASAI_ORIENTAL", "KANANGA": "KASAI_CENTRAL", "KISANGANI": "TSHOPO",
}
COUNTRY_COORDS = {
    "BE": (50.85, 4.35), "FR": (48.86, 2.35), "ZA": (-26.20, 28.05), "AE": (25.20, 55.27),
    "KE": (-1.29, 36.82), "CN": (23.13, 113.26), "GB": (51.51, -0.13), "US": (40.71, -74.01),
}
COUNTRY_CITY = {"BE": "BRUSSELS", "FR": "PARIS", "ZA": "JOHANNESBURG", "AE": "DUBAI",
                "KE": "NAIROBI", "CN": "GUANGZHOU", "GB": "LONDON", "US": "NEW_YORK"}


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distance between two points on Earth (haversine formula)."""
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def place(country: str, city) -> tuple[float, float]:
    return CITY_COORDS[city] if country == "CD" else COUNTRY_COORDS[country]


def deviation_score(r: dict) -> int:
    """0-100 summary of how different this row is from the customer's normal behaviour."""
    s = 0.0
    if r["amount_to_median_ratio"] > 1:
        s += min(30, 30 * math.log(r["amount_to_median_ratio"]) / math.log(20))
    s += min(15, 5 * (r["txn_count_10m"] - 1))
    s += 20 if r["impossible_travel_flag"] else min(10, r["geo_distance_from_home_km"] / 200)
    if r["device_id"] != "NONE":
        s += 15 if r["new_device_flag"] else (0 if r["device_trusted_flag"] in (True, "TRUE") else 8)
    s += 10 if r["new_beneficiary_flag"] else 0
    f = r["login_failures_30m"]
    s += min(10, 3 * f) if f == f and f is not None else 0
    s += 4 if r["unusual_time_flag"] else 0
    return int(round(max(0, min(100, s))))


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    """Input: base columns, any order. Output: same rows sorted by time, with derived columns."""
    df = df.sort_values(["event_timestamp_local", "transaction_id"], kind="stable").reset_index(drop=True)
    t = pd.to_datetime(df["event_timestamp_local"]).dt.as_unit("s").astype("int64").tolist()
    rows = df.to_dict("records")
    cust: dict[str, list[int]] = {}
    ben: dict[str, list[int]] = {}
    dev: dict[str, list[int]] = {}
    pair: dict[tuple, int] = {}
    out = []
    for i, r in enumerate(rows):
        now = t[i]
        past = cust.setdefault(r["customer_id"], [])
        times = [t[j] for j in past]
        p90 = past[bisect_left(times, now - 90 * 86400):]
        p30 = past[bisect_left(times, now - 30 * 86400):]
        amounts = [rows[j]["amount_usd_equiv"] for j in p90]
        med = round(median(amounts), 2) if len(amounts) >= MIN_HISTORY else 0.0
        a30 = [rows[j]["amount_usd_equiv"] for j in p30]
        f: dict = {
            "customer_median_txn_usd_90d": med,
            "customer_avg_txn_usd_30d": round(sum(a30) / len(a30), 2) if a30 else 0.0,
            # neutral 1.0 while there is not enough history to compare with
            "amount_to_median_ratio": round(r["amount_usd_equiv"] / max(med, 1.0), 4) if med > 0 else 1.0,
        }
        w10 = [j for j in past if t[j] > now - 600]
        w60 = [j for j in past if t[j] > now - 3600]
        f["txn_count_10m"] = len(w10) + 1
        f["txn_count_1h"] = len(w60) + 1
        f["outbound_amount_1h_usd"] = round(sum(rows[j]["amount_usd_equiv"] for j in w60 + [i] if rows[j]["direction"] == "DEBIT"), 2)

        here = place(r["origin_country"], r["txn_city"])
        home = place(r["home_country"], r["home_city"])
        f["geo_distance_from_home_km"] = round(km(here, home), 2)
        if past:
            prev = rows[past[-1]]
            mins = (now - t[past[-1]]) / 60
            jump = km(here, place(prev["origin_country"], prev["txn_city"]))
            f["minutes_since_prev_txn"] = round(mins, 2)
            f["previous_txn_city"] = prev["txn_city"]
            f["impossible_travel_flag"] = bool(jump >= MIN_JUMP_KM and jump / max(mins / 60, 1 / 60) > MAX_SPEED_KMH)
        else:
            f["minutes_since_prev_txn"] = None
            f["previous_txn_city"] = "NONE"
            f["impossible_travel_flag"] = False

        hour = int(r["event_timestamp_local"][11:13])
        if len(past) >= 8:
            hours = [int(rows[j]["event_timestamp_local"][11:13]) for j in past]
            f["unusual_time_flag"] = not any(min(abs(hour - h), 24 - abs(hour - h)) <= 2 for h in hours)
        else:
            f["unusual_time_flag"] = hour < 5

        b, d = r["beneficiary_id"], r["device_id"]
        if b != "NONE":
            k = (r["customer_id"], b)
            f["beneficiary_prior_txn_count"] = pair.get(k, 0)
            pair[k] = pair.get(k, 0) + 1
            seen = ben.setdefault(b, [])
            f["beneficiary_distinct_sender_count_30d"] = len({rows[j]["customer_id"] for j in seen if t[j] > now - 30 * 86400} | {r["customer_id"]})
            seen.append(i)
            f["new_beneficiary_flag"] = r["beneficiary_age_days"] <= 1
        else:
            f["beneficiary_prior_txn_count"] = f["beneficiary_distinct_sender_count_30d"] = None
            f["new_beneficiary_flag"] = False
        if d != "NONE":
            seen = dev.setdefault(d, [])
            f["device_accounts_seen_30d"] = len({rows[j]["account_id"] for j in seen if t[j] > now - 30 * 86400} | {r["account_id"]})
            seen.append(i)
            f["new_device_flag"] = r["device_first_seen_days"] <= 1
        else:
            f["device_accounts_seen_30d"] = None
            f["new_device_flag"] = False
        f["behavioral_deviation_score"] = deviation_score({**r, **f})
        past.append(i)
        out.append(f)
    feats = pd.DataFrame(out)
    base = df.drop(columns=[c for c in feats.columns if c in df.columns])
    return pd.concat([base, feats], axis=1)


def visa_direct_totals(df: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Rolling Visa Direct totals per customer: 24 hours, 7 days, 30 days (current one included)."""
    vd = df[df["channel_action"] == "VISA_DIRECT_SEND"].copy()
    vd["_t"] = pd.to_datetime(vd["event_timestamp_local"]).dt.as_unit("s").astype("int64")
    res: dict[str, dict[str, float]] = {}
    for _, g in vd.groupby("customer_id"):
        g = g.sort_values("_t")
        for tid, now in zip(g["transaction_id"], g["_t"]):
            res[tid] = {name: round(float(g[(g["_t"] <= now) & (g["_t"] > now - days * 86400)]["amount_usd_equiv"].sum()), 2)
                        for name, days in (("day", 1), ("week", 7), ("month", 30))}
    return res
