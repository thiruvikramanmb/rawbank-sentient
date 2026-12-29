"""Command Centre numbers. Every figure is a DuckDB query on the CSV. Nothing is hard-coded."""
from __future__ import annotations

from pydantic import BaseModel, Field

from . import store
from .rules import catalogue
from .store import one, sql


class Filters(BaseModel):
    """Filters shared by all Command Centre screens. Pydantic checks the types."""
    date_from: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_to: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    channel: str | None = None
    customer_type: str | None = None
    province: str | None = None
    currency: str | None = None

    def where(self) -> tuple[str, list]:
        parts, vals = ["1=1"], []
        if self.date_from:
            parts.append("day >= ?"); vals.append(self.date_from)
        if self.date_to:
            parts.append("day <= ?"); vals.append(self.date_to)
        for col, v in (("channel", self.channel), ("customer_type", self.customer_type), ("txn_province", self.province), ("currency", self.currency)):
            if v:
                parts.append(f"{col} = ?"); vals.append(v)
        return " AND ".join(parts), vals


OPEN = "case_status IN ('NEW','IN_REVIEW','ESCALATED')"


def options() -> dict:
    pick = lambda c: [r["v"] for r in sql(f"SELECT DISTINCT {c} v FROM txn WHERE {c} IS NOT NULL AND {c} <> 'NONE' ORDER BY 1")]  # noqa: E731
    return {"date_from": store.FIRST_DAY, "date_to": store.LAST_DAY, "channel": pick("channel"), "customer_type": pick("customer_type"), "province": pick("txn_province"),
            "currency": pick("currency"), "pattern": pick("alert_primary_pattern"), "queue": pick("analyst_queue"), "case_status": pick("case_status"),
            "status": pick("transaction_status"), "type": pick("transaction_type")}


def overview(f: Filters) -> dict:
    w, v = f.where()
    k = one(f"""SELECT count(*) txns, coalesce(sum(amount_usd_equiv),0) AS total_usd, count(*) FILTER (alert_generated_flag) alerts,
        count(*) FILTER (alert_generated_flag AND alert_severity='CRITICAL') critical, count(*) FILTER (alert_generated_flag AND alert_severity='HIGH') high,
        count(*) FILTER (alert_generated_flag AND alert_severity='MEDIUM') medium, count(*) FILTER (alert_generated_flag AND alert_severity='LOW') low,
        count(*) FILTER (control_only) control_only, coalesce(sum(potential_exposure_usd),0) exposure,
        count(DISTINCT case_id) FILTER ({OPEN}) open_cases, count(DISTINCT case_id) FILTER (case_id<>'NONE') cases,
        count(*) FILTER (escalation_required_flag) escalations, count(DISTINCT customer_id) customers,
        count(DISTINCT customer_id) FILTER (alert_generated_flag) customers_alerted FROM txn WHERE {w}""", v)
    k["alert_rate"] = k["alerts"] / k["txns"] if k["txns"] else 0
    k["open_exposure"] = one(f"SELECT coalesce(sum(potential_exposure_usd),0) x FROM txn WHERE {w} AND {OPEN}", v)["x"]
    end = min(f.date_to or store.LAST_DAY, store.LAST_DAY)
    k["alerts_7d"], k["alerts_prev_7d"] = (one(f"""SELECT count(*) n FROM txn WHERE {w} AND alert_generated_flag
        AND CAST(day AS DATE) > CAST(? AS DATE) - {a} AND CAST(day AS DATE) <= CAST(? AS DATE) - {b}""", v + [end, end])["n"] for a, b in ((7, 0), (14, 7)))
    alert = f"{w} AND alert_generated_flag"
    places = sql(f"""SELECT txn_province province, txn_city city, count(*) txns, count(*) FILTER (alert_generated_flag) alerts, coalesce(sum(potential_exposure_usd),0) exposure
        FROM txn WHERE {w} AND origin_country='CD' GROUP BY 1,2 ORDER BY alerts DESC""", v)
    for p in places:
        p["lat"], p["lon"] = store.coords("CD", p["city"])
    return {
        "kpis": k,
        "trend": sql(f"""SELECT day, count(*) txns, sum(amount_usd_equiv) AS total_usd, count(*) FILTER (alert_generated_flag) alerts,
            count(*) FILTER (alert_generated_flag AND alert_severity='CRITICAL') critical, count(*) FILTER (alert_generated_flag AND alert_severity='HIGH') high,
            count(*) FILTER (alert_generated_flag AND alert_severity NOT IN ('CRITICAL','HIGH')) other, sum(potential_exposure_usd) exposure
            FROM txn WHERE {w} GROUP BY 1 ORDER BY 1""", v),
        "patterns": sql(f"SELECT alert_primary_pattern pattern, count(*) alerts, sum(potential_exposure_usd) exposure, count(*) FILTER (control_only) control_only FROM txn WHERE {alert} GROUP BY 1 ORDER BY 2 DESC", v),
        "channels": sql(f"""SELECT channel, count(*) txns, count(*) FILTER (alert_generated_flag) alerts, sum(potential_exposure_usd) exposure,
            count(*) FILTER (alert_generated_flag)/count(*) rate FROM txn WHERE {w} GROUP BY 1 ORDER BY alerts DESC""", v),
        "places": places,
        "abroad": sql(f"SELECT origin_country country, count(*) txns, count(*) FILTER (alert_generated_flag) alerts, sum(potential_exposure_usd) exposure FROM txn WHERE {w} AND origin_country<>'CD' GROUP BY 1 ORDER BY alerts DESC, txns DESC", v),
        "hours": sql(f"SELECT dayofweek(ts) dow, hour, count(*) txns, count(*) FILTER (alert_generated_flag) alerts FROM txn WHERE {w} GROUP BY 1,2", v),
        # one line per case: the most urgent alert of each open case
        "queue": sql(f"""SELECT {ALERT_COLS}, count(*) OVER (PARTITION BY case_id) case_alerts FROM txn WHERE {alert} AND {OPEN}
            QUALIFY row_number() OVER (PARTITION BY case_id ORDER BY priority DESC, transaction_id)=1 ORDER BY priority DESC LIMIT 7""", v),
    }


def intelligence(f: Filters) -> dict:
    w, v = f.where()
    return {
        "customers": sql(f"""SELECT customer_id, any_value(customer_name) name, any_value(customer_segment) segment, count(*) txns, count(*) FILTER (alert_generated_flag) alerts,
            max(alert_score) max_score, sum(potential_exposure_usd) exposure FROM txn WHERE {w} GROUP BY 1 HAVING alerts>0 ORDER BY max_score*0.5+alerts*8 DESC, exposure DESC LIMIT 10""", v),
        "beneficiaries": sql(f"""SELECT beneficiary_id, any_value(beneficiary_name) name, any_value(beneficiary_type) type, max(beneficiary_distinct_sender_count_30d) senders_30d,
            count(*) txns, sum(amount_usd_equiv) received, count(*) FILTER (alert_generated_flag) alerts FROM txn WHERE {w} AND beneficiary_id<>'NONE' AND beneficiary_type<>'MERCHANT'
            GROUP BY 1 HAVING alerts>0 ORDER BY senders_30d DESC, alerts DESC LIMIT 10""", v),
        "devices": sql(f"""SELECT device_id, any_value(device_type) type, max(device_accounts_seen_30d) accounts_30d, count(DISTINCT customer_id) customers, count(*) txns,
            count(*) FILTER (alert_generated_flag) alerts, bool_or(NOT device_trusted_flag) untrusted FROM txn WHERE {w} AND device_id<>'NONE'
            GROUP BY 1 HAVING alerts>0 ORDER BY customers DESC, accounts_30d DESC, alerts DESC LIMIT 10""", v),
        "velocity": sql(f"""SELECT customer_id, any_value(customer_name) name, day, max(txn_count_10m) max_10m, max(outbound_amount_1h_usd) out_1h, arg_max(transaction_id, txn_count_10m) transaction_id
            FROM txn WHERE {w} AND txn_count_10m>=3 GROUP BY 1,3 ORDER BY max_10m DESC, out_1h DESC LIMIT 8""", v),
        "cross_border": sql(f"""SELECT CASE WHEN destination_country='CD' THEN origin_country ELSE destination_country END country, count(*) txns, sum(amount_usd_equiv) AS total_usd,
            count(*) FILTER (alert_generated_flag) alerts, sum(potential_exposure_usd) exposure FROM txn WHERE {w} AND is_cross_border GROUP BY 1 ORDER BY alerts DESC""", v),
        "rules": sql(f"""SELECT code, count(*) hits FROM (SELECT unnest(string_split(alert_reason_codes,'|')) code FROM txn WHERE {w} AND alert_generated_flag) WHERE code<>'NONE' GROUP BY 1 ORDER BY 2 DESC""", v),
        "travel": sql(f"""SELECT transaction_id, customer_id, customer_name, previous_txn_city, txn_city, origin_country, minutes_since_prev_txn, alert_score FROM txn WHERE {w} AND impossible_travel_flag ORDER BY alert_score DESC LIMIT 8""", v),
        "disposition": sql(f"SELECT human_disposition disposition, count(DISTINCT case_id) cases FROM txn WHERE {w} AND case_id<>'NONE' GROUP BY 1 ORDER BY 2 DESC", v),
        "queues": sql(f"SELECT analyst_queue queue, count(*) alerts, count(DISTINCT case_id) FILTER ({OPEN}) open_cases, sum(potential_exposure_usd) exposure FROM txn WHERE {w} AND alert_generated_flag GROUP BY 1 ORDER BY 2 DESC", v),
        "rule_names": {r["code"]: r["name"] for r in catalogue()},
    }


ALERT_COLS = """transaction_id, event_timestamp_local ts, alert_id, customer_id, customer_name, customer_segment, amount, currency, amount_usd_equiv, channel, channel_action, alert_score, alert_severity,
    control_only, alert_primary_pattern, alert_reason_codes, case_id, case_status, analyst_queue, escalation_required_flag, escalation_tier, potential_exposure_usd, priority, transaction_status, human_disposition"""
SORTS = {"priority": "priority DESC, alert_score DESC", "score": "alert_score DESC, potential_exposure_usd DESC", "newest": "ts DESC", "oldest": "ts ASC", "amount": "amount_usd_equiv DESC", "exposure": "potential_exposure_usd DESC"}
SEARCH = "(transaction_id ILIKE ? OR customer_id ILIKE ? OR customer_name ILIKE ? OR alert_id ILIKE ? OR case_id ILIKE ? OR beneficiary_id ILIKE ? OR beneficiary_name ILIKE ? OR device_id ILIKE ? OR account_id ILIKE ?)"


def _page(cols: str, w: str, v: list, sort: str, page: int, size: int) -> dict:
    total = one(f"SELECT count(*) n, coalesce(sum(potential_exposure_usd),0) x FROM txn WHERE {w}", v)
    rows = sql(f"SELECT {cols} FROM txn WHERE {w} ORDER BY {SORTS.get(sort, SORTS['priority'])}, transaction_id LIMIT ? OFFSET ?", v + [size, (page - 1) * size])
    return {"rows": rows, "total": total["n"], "exposure": total["x"], "page": page, "pages": max(1, -(-total["n"] // size))}


def alerts(f: Filters, search: str = "", severity: str = "", pattern: str = "", queue: str = "", case_status: str = "", escalated: str = "", open_only: bool = False,
           sort: str = "priority", page: int = 1, page_size: int = 25) -> dict:
    w, v = f.where()
    w += " AND alert_generated_flag"
    if search.strip():
        w += f" AND {SEARCH}"
        v += [f"%{search.strip()}%"] * 9
    if severity == "CONTROL":
        w += " AND control_only"
    elif severity:
        w += " AND alert_severity=? AND NOT control_only"
        v.append(severity)
    for col, val in (("alert_primary_pattern", pattern), ("analyst_queue", queue), ("case_status", case_status)):
        if val:
            w += f" AND {col}=?"
            v.append(val)
    if escalated in ("yes", "no"):
        w += f" AND {'NOT ' if escalated == 'no' else ''}escalation_required_flag"
    if open_only:
        w += f" AND {OPEN}"
    return _page(ALERT_COLS, w, v, sort, page, page_size)


def transactions(f: Filters, search: str = "", status: str = "", type: str = "", flagged: str = "", sort: str = "newest", page: int = 1, page_size: int = 25) -> dict:
    w, v = f.where()
    if search.strip():
        w += f" AND {SEARCH}"
        v += [f"%{search.strip()}%"] * 9
    for col, val in (("transaction_status", status), ("transaction_type", type)):
        if val:
            w += f" AND {col}=?"
            v.append(val)
    if flagged in ("yes", "no"):
        w += f" AND {'NOT ' if flagged == 'no' else ''}alert_generated_flag"
    cols = ALERT_COLS + ", transaction_type, direction, beneficiary_id, beneficiary_name, device_id, txn_city, origin_country, amount_to_median_ratio"
    return _page(cols, w, v, sort, page, page_size)


ENTITY = {
    "customers": ("customer_id", """any_value(customer_name) name, any_value(customer_segment) detail, any_value(coalesce(home_city, home_country)) place, count(DISTINCT account_id) links,
        count(DISTINCT nullif(device_id,'NONE')) extra"""),
    "beneficiaries": ("beneficiary_id", "any_value(beneficiary_name) name, any_value(beneficiary_type) detail, any_value(destination_country) place, count(DISTINCT customer_id) links, max(beneficiary_distinct_sender_count_30d) extra"),
    "devices": ("device_id", "any_value(device_os) name, any_value(device_type) detail, any_value(ip_country) place, count(DISTINCT account_id) links, max(device_accounts_seen_30d) extra"),
}


def entities(kind: str, search: str = "", page: int = 1, size: int = 25) -> dict:
    key, cols = ENTITY[kind]
    inner = f"""SELECT {key} id, {cols}, count(*) txns, sum(amount_usd_equiv) AS total_usd, count(*) FILTER (alert_generated_flag) alerts, max(alert_score) max_score,
        sum(potential_exposure_usd) exposure FROM txn WHERE {key}<>'NONE' GROUP BY 1"""
    like = f"%{search.strip()}%"
    total = one(f"SELECT count(*) n FROM ({inner}) WHERE id ILIKE ? OR name ILIKE ?", [like, like])["n"]
    rows = sql(f"SELECT * FROM ({inner}) WHERE id ILIKE ? OR name ILIKE ? ORDER BY alerts DESC, max_score DESC, id LIMIT ? OFFSET ?", [like, like, size, (page - 1) * size])
    return {"rows": rows, "total": total, "page": page, "pages": max(1, -(-total // size))}
