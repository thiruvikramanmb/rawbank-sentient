"""
Questions about many transactions, e.g. "Show transactions over USD 2,000 from untrusted devices in the last 7 days".

A QueryPlan is a small, safe description of the question. Pydantic checks it, then WE write the SQL.
The AI model may suggest a plan, but it can never send SQL to the database.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from . import store

NUM = {"amount_usd_equiv", "alert_score", "amount_to_median_ratio", "txn_count_10m", "login_failures_30m", "device_accounts_seen_30d", "beneficiary_distinct_sender_count_30d", "ip_risk_score", "potential_exposure_usd", "hour"}
BOOL = {"alert_generated_flag", "device_trusted_flag", "new_device_flag", "new_beneficiary_flag", "is_cross_border", "vpn_proxy_flag", "impossible_travel_flag", "unusual_time_flag", "escalation_required_flag", "control_only", "corporate_payment_flag"}
TEXT = {"channel", "alert_severity", "alert_primary_pattern", "customer_type", "customer_segment", "transaction_status", "case_status", "txn_city", "txn_province", "destination_country", "origin_country", "customer_id", "beneficiary_id", "device_id", "day", "analyst_queue", "currency", "transaction_type"}
GROUPS = {"channel", "customer_id", "beneficiary_id", "device_id", "alert_primary_pattern", "alert_severity", "txn_province", "txn_city", "customer_segment", "customer_type", "day", "destination_country", "analyst_queue", "transaction_status", "currency"}
VALUES = {c: {r["v"] for r in store.sql(f"SELECT DISTINCT {c} v FROM txn")} for c in ("channel", "alert_severity", "alert_primary_pattern", "customer_type", "customer_segment", "transaction_status", "case_status", "txn_city", "txn_province", "destination_country", "origin_country", "analyst_queue", "currency", "transaction_type")}
METRIC = {"count": "count(*)", "alerts": "count(*) FILTER (alert_generated_flag)", "value": "sum(amount_usd_equiv)", "exposure": "sum(potential_exposure_usd)", "alert_rate": "count(*) FILTER (alert_generated_flag)/count(*)",
          "max_score": "max(alert_score)", "distinct_customers": "count(DISTINCT customer_id)"}


class Filter(BaseModel):
    field: str
    op: Literal["=", "!=", ">", ">=", "<", "<="] = "="
    value: str

    @model_validator(mode="after")
    def check(self):
        if self.field in NUM:
            float(self.value.replace(",", ""))
        elif self.field in BOOL:
            if self.value.lower() not in ("true", "false") or self.op not in ("=", "!="):
                raise ValueError("a yes/no field needs true or false")
        elif self.field in TEXT:
            self.value = self.value if self.field == "day" else self.value.upper().replace(" ", "_")
            if self.field in VALUES and self.value not in VALUES[self.field]:
                raise ValueError(f"unknown value {self.value} for {self.field}")
            if self.field != "day" and self.op not in ("=", "!="):
                raise ValueError("text fields only allow = and !=")
            if self.field == "day":
                date.fromisoformat(self.value)
        else:
            raise ValueError(f"field {self.field} is not allowed")
        return self


class QueryPlan(BaseModel):
    filters: list[Filter] = Field(default_factory=list, max_length=8)
    group_by: str | None = None
    metric: Literal["count", "alerts", "value", "exposure", "alert_rate", "max_score", "distinct_customers"] = "count"
    limit: int = Field(10, ge=1, le=25)

    @field_validator("group_by")
    @classmethod
    def group_ok(cls, v):
        if v in (None, "", "none"):
            return None
        if v not in GROUPS:
            raise ValueError("this grouping is not allowed")
        return v


def run(plan: QueryPlan) -> dict:
    parts, vals = ["1=1"], []
    for f in plan.filters:
        parts.append(f"{f.field} {f.op} ?")
        vals.append(float(f.value.replace(",", "")) if f.field in NUM else f.value.lower() == "true" if f.field in BOOL else f.value)
    if plan.group_by in ("beneficiary_id", "device_id"):
        parts.append(f"{plan.group_by} <> 'NONE'")
    if plan.group_by == "alert_primary_pattern":
        parts.append("alert_generated_flag")
    if plan.group_by == "beneficiary_id" and plan.metric == "distinct_customers":
        parts.append("beneficiary_type <> 'MERCHANT'")          # shops and billers always have many senders
    where = " AND ".join(parts)
    total = store.one(f"SELECT count(*) txns, count(*) FILTER (alert_generated_flag) alerts, coalesce(sum(amount_usd_equiv),0) AS total_usd, coalesce(sum(potential_exposure_usd),0) exposure, count(DISTINCT customer_id) customers FROM txn WHERE {where}", vals)
    if plan.group_by:
        name = {"customer_id": ", any_value(customer_name) AS label", "beneficiary_id": ", any_value(beneficiary_name) AS label"}.get(plan.group_by, "")
        q = f"SELECT {plan.group_by}{name}, count(*) txns, count(*) FILTER (alert_generated_flag) alerts, sum(amount_usd_equiv) AS total_usd, sum(potential_exposure_usd) exposure, {METRIC[plan.metric]} AS metric FROM txn WHERE {where} GROUP BY 1 ORDER BY metric DESC, 1 LIMIT {plan.limit}"
    else:
        q = f"SELECT transaction_id, day, customer_name, amount_usd_equiv, channel, device_id, beneficiary_id, alert_score, alert_severity, transaction_status FROM txn WHERE {where} ORDER BY alert_score DESC, amount_usd_equiv DESC LIMIT {plan.limit}"
    shown = q
    for v in vals:
        shown = shown.replace("?", repr(v), 1)
    return {"total": total, "rows": store.sql(q, vals), "sql": shown, "plan": plan.model_dump()}


def parse(text: str) -> QueryPlan | None:
    """Simple rules that turn common questions into a plan. Used when there is no AI key, or when the AI plan is not valid."""
    q, f = text.lower(), []
    add = lambda field, value, op="=": f.append(Filter(field=field, op=op, value=str(value)))  # noqa: E731
    if m := re.search(r"(over|above|more than|greater than|at least|>=?)\s*(?:usd|us\$|\$)?\s*([\d,]+(?:\.\d+)?)\s*(k\b)?(?!\s*(?:day|hour|customer|account|sender|transaction|failed|x\b))", q):
        add("amount_usd_equiv", float(m[2].replace(",", "")) * (1000 if m[3] else 1), ">=" if m[1] in ("at least", ">=") else ">")
    if m := re.search(r"(under|below|less than)\s*(?:usd|us\$|\$)?\s*([\d,]+(?:\.\d+)?)\s*(k\b)?", q):
        add("amount_usd_equiv", float(m[2].replace(",", "")) * (1000 if m[3] else 1), "<")
    last = date.fromisoformat(store.LAST_DAY)
    days = {"seven": 7, "thirty": 30, "ten": 10, "two": 2, "three": 3}
    if m := re.search(r"(?:last|past|previous)\s+(\d+|seven|thirty|ten|two|three)?\s*(day|week|month)s?", q):
        n = int(m[1]) if (m[1] or "").isdigit() else days.get(m[1] or "", 1)
        add("day", last - timedelta(days=n * {"day": 1, "week": 7, "month": 30}[m[2]] - 1), ">=")
    for phrase, field, value in (("untrusted device", "device_trusted_flag", "false"), ("not trusted", "device_trusted_flag", "false"), ("new device", "new_device_flag", "true"), ("new beneficiar", "new_beneficiary_flag", "true"),
                                 ("cross-border", "is_cross_border", "true"), ("cross border", "is_cross_border", "true"), ("abroad", "is_cross_border", "true"), ("vpn", "vpn_proxy_flag", "true"), ("impossible travel", "impossible_travel_flag", "true"),
                                 ("unusual time", "unusual_time_flag", "true"), ("escalat", "escalation_required_flag", "true"), ("held", "transaction_status", "HELD"), ("declined", "transaction_status", "DECLINED"),
                                 ("visa direct", "channel", "VISA_DIRECT"), ("illicocash", "channel", "ILLICOCASH"), ("rawbank online", "channel", "RAWBANK_ONLINE"), ("rawbankonline", "channel", "RAWBANK_ONLINE"), ("siop", "channel", "SIOP"), ("swift", "channel", "SWIFT_LIGHT"),
                                 ("critical", "alert_severity", "CRITICAL"), ("high severity", "alert_severity", "HIGH"), ("high-severity", "alert_severity", "HIGH"), ("medium", "alert_severity", "MEDIUM"), ("corporate", "customer_type", "CORPORATE"), ("sme", "customer_type", "SME"), ("retail", "customer_type", "RETAIL"),
                                 ("diaspora", "customer_segment", "DIASPORA"), ("control exception", "control_only", "true"), ("control breach", "control_only", "true")):
        if re.search(rf"\b{re.escape(phrase)}", q):
            add(field, value)
    if re.search(r"\batm\b", q):
        add("channel", "ATM")
    if re.search(r"\bcard (payment|transaction|channel|purchase)", q):
        add("channel", "CARD")
    if re.search(r"failed login", q):
        add("login_failures_30m", 3, ">=")
    for c in VALUES["txn_city"] - {"FOREIGN_CITY"}:
        if c.lower().replace("_", " ") in q.replace("-", " "):
            add("txn_city", c)
    for p in VALUES["alert_primary_pattern"] - {"NONE", "OTHER", "IMPOSSIBLE_TRAVEL"}:
        if p.lower().replace("_", " ") in q.replace("-", " "):
            add("alert_primary_pattern", p)
    group = None
    many = r"(top|most|highest|which|rank|by|per|compare|biggest|riskiest|breakdown|list|risky|high-risk|high risk)"
    for word, col in (("channel", "channel"), ("customer", "customer_id"), ("beneficiar", "beneficiary_id"), ("device", "device_id"), ("pattern", "alert_primary_pattern"), ("severit", "alert_severity"), ("province", "txn_province"), ("cit(?:y|ies)", "txn_city"),
                      ("segment", "customer_segment"), ("countr", "destination_country"), ("queue", "analyst_queue"), ("day", "day")):
        if re.search(rf"\b{many}\b[\w\s\-]{{0,22}}\b{word}", q) and not (word == "device" and re.search("untrusted|new device", q)) and not (word == "beneficiar" and "new benef" in q) and not (word == "day" and re.search(r"(last|past)[\w\s]*day", q)):
            at = re.search(rf"\b{word}", q).start()
            if group is None or at < group[1]:        # the first thing named is what the user wants to see
                group = (col, at)
    group = group[0] if group else None
    metric = "exposure" if "exposure" in q else "alert_rate" if "rate" in q else "value" if re.search(r"\bvalue|amount of money|volume", q) else "max_score" if "score" in q else "count"
    if metric == "count" and group and re.search(r"alert|suspicious|risk|fraud", q):
        metric = "alerts"
    if group == "beneficiary_id" and re.search("customers|senders|people", q):
        metric = "distinct_customers"
    if group == "device_id" and re.search("customers|accounts|shared", q):
        metric = "distinct_customers"
    if re.search(r"\balerts?\b|flagged|suspicious|riskiest", q) and not group and not any(x.field == "alert_severity" for x in f):
        add("alert_generated_flag", "true")
    if any(x.field == "alert_severity" for x in f):
        add("alert_generated_flag", "true")
    m = re.search(r"\btop (\d+)", q)
    if not f and not group and not re.search(r"how many|show|list|total|all transactions|riskiest|highest", q):
        return None
    return QueryPlan(filters=f[:8], group_by=group, metric=metric, limit=min(25, int(m[1])) if m else 10)
