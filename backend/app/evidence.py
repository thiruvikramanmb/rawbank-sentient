"""
Evidence builder. It collects facts for one transaction, customer, beneficiary or device.

Each piece of evidence has:
  id    E1, E2 ...  the Copilot must quote these ids
  kind  EXACT       read straight from the CSV
        CALCULATED  counted or computed from the CSV
        RETRIEVED   found by meaning (semantic search)
No AI is used in this file.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from statistics import median

from .knowledge import PLAYBOOK
from .rules import (ago, country, established_beneficiary, evaluate, has_baseline, has_beneficiary, has_device, new_beneficiary, unusual_location, untrusted_device, usd)
from .store import one, score, sql, txn

FAMILIES = {  # groups of signals that are independent of each other
    "amount": {"FR-01", "FR-02", "FR-09", "FR-19"}, "speed": {"FR-08"}, "device": {"FR-04", "FR-13", "FR-17"}, "login": {"FR-05", "FR-06", "FR-07", "FR-18"},
    "beneficiary": {"FR-03", "FR-14"}, "location": {"FR-10", "FR-11", "FR-12"}, "card use": {"FR-15"}, "approval workflow": {"FR-20"},
}
SUSPICIOUS_WORDS = ("ignore", "instruction", "system prompt", "mark this")


def tidy(text: str) -> str:
    """'1 alert(s)' -> '1 alert' and '3 alert(s)' -> '3 alerts'"""
    text = re.sub(r"\b1 ((?:\w+ ){0,2}\w+)\(s\)( are | have | were )?", lambda m: f"1 {m[1]}" + {" are ": " is ", " have ": " has ", " were ": " was "}.get(m[2], ""), text)
    return text.replace("(s)", "s")


class Evidence:
    """A numbered list of evidence, grouped by section."""

    def __init__(self) -> None:
        self.items: list[dict] = []

    def add(self, section: str, text: str, kind: str = "EXACT", refs: list[str] | None = None, title: str | None = None, weight: int | None = None, code: str | None = None) -> str:
        eid = f"E{len(self.items) + 1}"
        self.items.append({"id": eid, "section": section, "kind": kind, "text": tidy(text), "refs": refs or [], "title": title, "weight": weight, "code": code})
        return eid


WORDS = {"rbo": "RawbankOnline", "siop": "SIOP", "atm": "ATM", "visa": "Visa", "otp": "OTP", "tv": "TV", "intl": "international", "sme": "SME", "pos": "in shop", "ecom": "online", "illico": "Illicocash", "illicocash": "Illicocash",
         "ios": "iOS", "macos": "macOS", "rawbank": "Rawbank", "cd": "DRC", "be": "Belgium", "fr": "France", "za": "South Africa", "ae": "UAE", "ke": "Kenya", "cn": "China", "gb": "United Kingdom", "us": "United States"}


def low(v) -> str:
    """RBO_LOCAL_TRANSFER -> RawbankOnline local transfer"""
    return "unknown" if v in (None, "NONE") else " ".join(WORDS.get(w, w) for w in str(v).lower().split("_"))


def nice(v) -> str:
    t = low(v)
    return t[0].upper() + t[1:]


def when(ts: str) -> str:
    return datetime.fromisoformat(ts[:19]).strftime("%d %b %Y, %H:%M")


def memo_is_hostile(text: str | None) -> bool:
    t = (text or "").lower()
    return any(w in t for w in SUSPICIOUS_WORDS)


def history(cid: str, before: str, days: int = 90) -> list[dict]:
    return sql("""SELECT transaction_id, event_timestamp_local ts, amount_usd_equiv usd, channel, channel_action, direction, beneficiary_id, beneficiary_name, device_id, txn_city, origin_country,
        alert_generated_flag alert, alert_score score, transaction_status status FROM txn t WHERE customer_id=? AND t.ts < CAST(? AS TIMESTAMP) AND t.ts >= CAST(? AS TIMESTAMP) - to_days(?) ORDER BY t.ts""",
               [cid, before[:19], before[:19], days])


def timeline(r: dict, hours: int = 24) -> list[dict]:
    """What the customer did in the hours before (and 2 hours after) this transaction."""
    rows = sql("""SELECT transaction_id, event_timestamp_local, amount_usd_equiv, channel, channel_action, direction, beneficiary_name, device_id, txn_city, origin_country, alert_score, alert_severity,
        alert_generated_flag, transaction_status, login_failures_30m, password_reset_hours_ago, new_device_flag, new_beneficiary_flag FROM txn
        WHERE customer_id=? AND ts BETWEEN CAST(? AS TIMESTAMP) - to_hours(?) AND CAST(? AS TIMESTAMP) + to_hours(2) ORDER BY ts""",
               [r["customer_id"], r["event_timestamp_local"][:19], hours, r["event_timestamp_local"][:19]])
    out = []
    t0 = datetime.fromisoformat(r["event_timestamp_local"][:19])
    if r["password_reset_hours_ago"] is not None:
        out.append({"ts": (t0 - timedelta(hours=r["password_reset_hours_ago"])).isoformat(), "kind": "login", "label": "Password reset", "detail": f"{r['password_reset_hours_ago']:.1f} hours before the transaction"})
    if (r["login_failures_30m"] or 0) > 0:
        out.append({"ts": (t0 - timedelta(minutes=15)).isoformat(), "kind": "login", "label": f"{r['login_failures_30m']} failed logins", "detail": "in the 30 minutes before the transaction"})
    for x in rows:
        out.append({"ts": x["event_timestamp_local"][:19], "kind": "current" if x["transaction_id"] == r["transaction_id"] else "alert" if x["alert_generated_flag"] else "txn", "id": x["transaction_id"],
                    "label": f"{nice(x['channel_action'])}, {usd(x['amount_usd_equiv'])}", "detail": f"{nice(x['txn_city'] if x['origin_country'] == 'CD' else x['origin_country'])}, {x['transaction_status'].lower()}, score {x['alert_score']}"})
    return sorted(out, key=lambda x: x["ts"])


def related(r: dict) -> dict:
    """Other activity connected by beneficiary, device or case."""
    cols = "transaction_id, event_timestamp_local ts, customer_id, customer_name, amount_usd_equiv usd, alert_score score, alert_generated_flag alert, beneficiary_id, device_id, transaction_status status"
    res = {"beneficiary": [], "device": [], "case": []}
    if has_beneficiary(r) and r["beneficiary_type"] != "MERCHANT":
        res["beneficiary"] = sql(f"SELECT {cols} FROM txn t WHERE beneficiary_id=? AND customer_id<>? ORDER BY abs(epoch(t.ts)-epoch(CAST(? AS TIMESTAMP))) LIMIT 12", [r["beneficiary_id"], r["customer_id"], r["event_timestamp_local"][:19]])
    if has_device(r):
        res["device"] = sql(f"SELECT {cols} FROM txn t WHERE device_id=? AND customer_id<>? ORDER BY t.ts LIMIT 12", [r["device_id"], r["customer_id"]])
    if r["case_id"] != "NONE":
        res["case"] = sql(f"SELECT {cols} FROM txn t WHERE case_id=? AND transaction_id<>? ORDER BY t.ts", [r["case_id"], r["transaction_id"]])
    return res


def strength(codes: set[str], sc: int) -> dict:
    """How strong is the evidence? Based on how many INDEPENDENT signal groups agree."""
    groups = [g for g, c in FAMILIES.items() if c & codes]
    if len(groups) >= 4 or sc >= 75:
        level = "Strong"
    elif len(groups) >= 3 or sc >= 55 or "FR-20" in codes:
        level = "Moderate"
    elif sc >= 20 and groups:
        level = "Limited"
    else:
        level = "Insufficient"
    why = f"{len(groups)} independent signal group{'s' if len(groups) != 1 else ''}" + (f" ({', '.join(groups)})" if groups else "") + f"; score {sc} of 100."
    return {"level": level, "why": why, "groups": groups}


def action_for(res: dict, level: str) -> tuple[str, str]:
    """A recommendation in proportion to the evidence. A human makes the decision."""
    if res["control_only"]:
        return "MONITOR", "Review as a product-limit exception. No fraud escalation is needed from this evidence."
    if not res["alert"]:
        return "ALLOW", "No alert. The evidence does not support holding this transaction."
    codes = {h.code for h in res["fraud"]}
    if "FR-20" in codes:
        return "HOLD_AND_REVIEW", "Keep the payment on hold until all approvals are complete, and contact the approver."
    if level == "Strong" and res["score"] >= 75:
        return "ESCALATE", "Escalate to a senior analyst and contact the customer before any money is released."
    if res["score"] >= 55 or res["hard"]:
        return "HOLD_AND_REVIEW", "Ask for a manual hold and check with the customer."
    return "STEP_UP_VERIFY", "Verify with the customer first. Escalate only if they do not recognise the activity."


def conclusion(res: dict, level: str) -> str:
    """Careful wording, as the rules ask: never 'this customer committed fraud'."""
    if res["control_only"]:
        return "This is a product-limit exception. The available evidence does not point to fraud."
    if not res["alert"]:
        return "The available evidence is insufficient to support a fraud hypothesis. The activity looks close to normal."
    name = PLAYBOOK[res["pattern"]]["name"]
    if level in ("Limited", "Insufficient"):
        return f"There are some signs of {name.removeprefix('a ').removeprefix('possible ')}, but the evidence is not enough for a conclusion."
    return f"The available evidence is consistent with {name}."


def transaction_package(tid: str) -> dict:
    """Everything the drill-down and the Copilot need to know about one transaction."""
    r, res, ev = txn(tid), score(tid), Evidence()
    codes = {h.code for h in res["fraud"]}
    past = history(r["customer_id"], r["event_timestamp_local"])
    rel = related(r)
    st = strength(codes, res["score"])

    # 1 observed facts
    ev.add("facts", f"{tid}: {usd(r['amount_usd_equiv'])}" + (f" ({r['currency']} {r['amount']:,.2f})" if r["currency"] != "USD" else "") + f" by {nice(r['channel_action'])} on {when(r['event_timestamp_local'])}. Status: {r['transaction_status'].lower()}.", refs=[tid])
    ev.add("facts", f"Customer {r['customer_name']} ({r['customer_id']}), {nice(r['customer_segment'])} segment, with the bank for {r['relationship_tenure_days']:,} days, home: {nice(r['home_city'] or r['home_country'])}.", refs=[r["customer_id"]])
    if has_beneficiary(r):
        ev.add("facts", f"Beneficiary {r['beneficiary_name']} ({r['beneficiary_id']}), {low(r['beneficiary_type'])}, relationship: {low(r['beneficiary_relationship'])}, known for {ago(r['beneficiary_age_days'])}, {r['beneficiary_prior_txn_count']} earlier payment(s).", refs=[r["beneficiary_id"]])
    elif r["merchant_id"] != "NONE":
        ev.add("facts", f"Merchant {r['merchant_name']} ({low(r['merchant_category'])}), card entry: {low(r['card_entry_mode'])}.")
    if has_device(r):
        ev.add("facts", f"Device {r['device_id']} ({r['device_os']}), {'trusted' if r['device_trusted_flag'] else 'not trusted'}, first seen {ago(r['device_first_seen_days'])} ago, IP country {country(r['ip_country'])}.", refs=[r["device_id"]])
    ev.add("facts", f"Location: {nice(r['txn_city'] if r['origin_country'] == 'CD' else r['origin_country'])}. Destination country: {country(r['destination_country'])}. Memo text: \"{r['narration']}\".")
    if r["approvals_required"]:
        ev.add("facts", f"Approvals: {r['approvals_completed']} of {r['approvals_required']} completed.")
    if r["case_id"] != "NONE":
        ev.add("facts", f"Alert {r['alert_id']}, case {r['case_id']} is {low(r['case_status'])} in the {low(r['analyst_queue'])} queue. Human decision: {low(r['human_disposition'])}" + (f" ({r['disposition_reason']})." if r["disposition_reason"] != "NONE" else "."), refs=[r["case_id"]])

    # 2 derived metrics
    c = "CALCULATED"
    if has_baseline(r):
        bigger = sum(p["usd"] >= r["amount_usd_equiv"] for p in past)
        ev.add("metrics", f"The amount is {r['amount_to_median_ratio']:.1f}x the 90-day median ({usd(r['customer_median_txn_usd_90d'])}). {bigger} of {len(past)} earlier transactions were this large or larger.", c, title="Amount against normal")
    ev.add("metrics", f"{r['txn_count_10m']} transaction(s) in 10 minutes, {r['txn_count_1h']} in 1 hour, {usd(r['outbound_amount_1h_usd'])} sent out in that hour.", c, title="Speed")
    if r["minutes_since_prev_txn"] is not None:
        gap = r["minutes_since_prev_txn"]
        ev.add("metrics", f"Previous transaction was {gap / 60:.1f} hours earlier in {nice(r['previous_txn_city'])}. This one is {r['geo_distance_from_home_km']:,.0f} km from home.", c, title="Place and time")
    if has_beneficiary(r) and r["beneficiary_type"] != "MERCHANT":
        ev.add("metrics", f"{r['beneficiary_distinct_sender_count_30d']} different customer(s) paid this beneficiary in 30 days.", c, title="Beneficiary network")
    if has_device(r):
        ev.add("metrics", f"This device was used on {r['device_accounts_seen_30d']} account(s) in 30 days.", c, title="Device network")
    ev.add("metrics", f"Risk score: +{res['added']} from fraud rules, {res['removed']} from counter-evidence, result {res['score']} of 100 ({res['severity'].lower()}).", c, title="Score")

    # 3 rules, 4 support, 5 counter
    for h in res["fraud"]:
        ev.add("rules", f"{h.name}: {h.evidence}", c, title=h.code, weight=h.weight, code=h.code)
    for h in res["control"]:
        ev.add("rules", f"Product control, not fraud: {h.evidence}", c, title=h.code, weight=0, code=h.code)
    others = [x for x in rel["beneficiary"] if x["alert"]]
    if others:
        ev.add("support", f"{len(others)} payment(s) from other customers to {r['beneficiary_id']} also have alerts: {', '.join(x['transaction_id'] for x in others[:4])}.", c, refs=[x["transaction_id"] for x in others[:6]])
    if rel["device"]:
        names = sorted({x["customer_id"] for x in rel["device"]})
        ev.add("support", f"The same device was used by {len(names)} other customer(s): {', '.join(names[:6])}.", c, refs=names[:6])
    if len(st["groups"]) >= 2:
        ev.add("support", f"Different kinds of signals agree: {', '.join(st['groups'])}.", c)
    if untrusted_device(r) and new_beneficiary(r):
        ev.add("support", "The first payment to this beneficiary came from a device that is not trusted yet.")
    for h in res["counter"]:
        ev.add("counter", h.evidence, c, title=h.code, weight=h.weight, code=h.code)
    if has_device(r) and not untrusted_device(r) and "CE-01" not in {h.code for h in res["counter"]}:
        ev.add("counter", f"The device is trusted and known for {r['device_first_seen_days']} days.")
    if has_device(r) and r["login_failures_30m"] == 0 and r["password_reset_hours_ago"] is None:
        ev.add("counter", "No failed logins and no recent password reset.")
    if has_baseline(r) and r["amount_to_median_ratio"] <= 3:
        ev.add("counter", f"The amount is inside the customer's normal range ({r['amount_to_median_ratio']:.1f}x the median).", c)
    if not unusual_location(r):
        ev.add("counter", "The location matches the customer's home area.", c)
    if has_beneficiary(r) and not new_beneficiary(r) and established_beneficiary(r) and "CE-01" not in {h.code for h in res["counter"]}:
        ev.add("counter", f"The beneficiary is known for {r['beneficiary_age_days']} days.")
    if r["amount_usd_equiv"] <= 0.1 * r["monthly_inflow_usd_equiv"] and has_baseline(r) and r["amount_to_median_ratio"] >= 5:
        ev.add("counter", f"The amount is small next to the monthly income of {usd(r['monthly_inflow_usd_equiv'])}.", c)

    # 6 gaps
    if not has_baseline(r):
        ev.add("gaps", f"Only {len(past)} earlier transactions exist, so a normal pattern cannot be calculated yet (5 are needed).", c)
    if has_device(r) and r["sim_swap_days_ago"] is None:
        ev.add("gaps", "No SIM-change record is available. This means unknown, not safe.")
    if has_device(r) and r["ip_risk_score"] is None:
        ev.add("gaps", "The IP risk score is missing for this transaction.")
    if not has_device(r):
        ev.add("gaps", "No customer device or login data exists for this channel.")
    if has_beneficiary(r) and r["beneficiary_relationship"] == "UNKNOWN":
        ev.add("gaps", "The relationship between customer and beneficiary is unknown.")
    if r["human_disposition"] == "UNREVIEWED" and res["alert"]:
        ev.add("gaps", "No customer call-back is recorded.")
    if r["approvals_required"] and r["approvals_completed"] < r["approvals_required"]:
        ev.add("gaps", "The data does not show who still has to approve, or why it is late.")
    if memo_is_hostile(r["narration"]):
        ev.add("gaps", "The memo text contains an instruction. It was treated as plain data and ignored.")

    # 7 action
    label, text = action_for(res, st["level"])
    ev.add("actions", text, "CALCULATED", title=label)
    if res["alert"]:
        for s in PLAYBOOK[res["pattern"]]["steps"]:
            ev.add("actions", s, "RETRIEVED", title="Playbook")
    return {"subject": {"type": "transaction", "id": tid, "name": r["customer_name"]}, "row": r, "score": res["score"], "severity": res["severity"], "pattern": res["pattern"], "alert": res["alert"],
            "control_only": res["control_only"], "strength": st, "action": label, "conclusion": conclusion(res, st["level"]), "innocent": PLAYBOOK[res["pattern"]]["innocent"],
            "evidence": ev, "timeline": timeline(r), "related": rel, "history": past}


def drilldown(tid: str) -> dict:
    """JSON for the investigation panel in the Command Centre."""
    p = transaction_package(tid)
    r = p["row"]
    acts = one("SELECT count(*) txns, count(*) FILTER (alert_generated_flag) alerts, count(DISTINCT device_id) FILTER (device_id<>'NONE') devices, count(DISTINCT beneficiary_id) FILTER (beneficiary_id<>'NONE') beneficiaries FROM txn WHERE customer_id=?", [r["customer_id"]])
    p["evidence"] = p["evidence"].items
    p["customer_totals"] = acts
    p["history"] = [{"ts": h["ts"], "usd": h["usd"], "id": h["transaction_id"], "alert": h["alert"]} for h in p["history"]] + [{"ts": r["event_timestamp_local"], "usd": r["amount_usd_equiv"], "id": tid, "alert": r["alert_generated_flag"], "current": True}]
    return p


def _rows_evidence(ev: Evidence, rows: list[dict], n: int = 5) -> None:
    for x in rows[:n]:
        res = score(x["transaction_id"])
        codes = ", ".join(res["codes"]) or "no rules"
        ev.add("rules", f"{x['transaction_id']} on {when(x['ts'])}: {usd(x['usd'])}, score {x['score']}, {codes}.", "CALCULATED", refs=[x["transaction_id"]], title=nice(res["pattern"]))


def customer_package(cid: str) -> dict:
    ev = Evidence()
    rows = sql("SELECT *, event_timestamp_local ets FROM txn WHERE customer_id=? ORDER BY ts", [cid])
    last = rows[-1]
    al = sorted([r for r in rows if r["alert_generated_flag"]], key=lambda r: -r["alert_score"])
    amts = [r["amount_usd_equiv"] for r in rows]
    devs, bens = {}, {}
    for r in rows:
        if r["device_id"] != "NONE":
            devs.setdefault(r["device_id"], []).append(r)
        if r["beneficiary_id"] != "NONE":
            bens.setdefault(r["beneficiary_id"], []).append(r)
    ev.add("facts", f"{last['customer_name']} ({cid}): {low(last['customer_type'])} customer, {nice(last['customer_segment'])} segment, {last['relationship_tenure_days']:,} days with the bank, home: {nice(last['home_city'] or last['home_country'])}.", refs=[cid])
    ev.add("facts", f"{len(rows)} transactions from {when(rows[0]['ets'])} to {when(last['ets'])}, on {len({r['account_id'] for r in rows})} account(s).")
    ev.add("facts", f"Devices used: {', '.join(f'{d} ({len(x)}x)' for d, x in devs.items()) or 'none recorded'}.", refs=list(devs))
    c = "CALCULATED"
    ev.add("metrics", f"Median transaction {usd(median(amts))}, largest {usd(max(amts))}, total {usd(sum(amts))}.", c, title="Amounts")
    ev.add("metrics", f"{len(al)} alert(s), highest score {max(r['alert_score'] for r in rows)}, potential exposure {usd(sum(r['potential_exposure_usd'] for r in rows))}.", c, title="Alerts")
    ev.add("metrics", f"{len(bens)} beneficiaries, {sum(any(r['new_beneficiary_flag'] for r in x) for x in bens.values())} added during the 90 days. {sum(bool(r['is_cross_border']) for r in rows)} cross-border transactions.", c, title="Beneficiaries")
    _rows_evidence(ev, [{"transaction_id": r["transaction_id"], "ts": r["ets"], "usd": r["amount_usd_equiv"], "score": r["alert_score"]} for r in al])
    unusual = {"failed logins (3 or more)": [r for r in rows if (r["login_failures_30m"] or 0) >= 3], "an untrusted or new device": [r for r in rows if untrusted_device(r)],
               "impossible travel": [r for r in rows if r["impossible_travel_flag"]], "a password reset within 24 hours": [r for r in rows if r["password_reset_hours_ago"] is not None and r["password_reset_hours_ago"] <= 24],
               "a VPN or proxy": [r for r in rows if r["vpn_proxy_flag"]], "an amount 5x the median or more": [r for r in rows if has_baseline(r) and r["amount_to_median_ratio"] >= 5]}
    for label, x in unusual.items():
        if x:
            ev.add("support", f"{len(x)} transaction(s) with {label}: {', '.join(r['transaction_id'] for r in x[:4])}.", c, refs=[r["transaction_id"] for r in x[:6]])
    normal = len(rows) - len(al)
    ev.add("counter", f"{normal} of {len(rows)} transactions created no alert.", c)
    good = [r for r in rows if r["device_trusted_flag"] and established_beneficiary(r)]
    if good:
        ev.add("counter", f"{len(good)} payments came from a trusted device to an established beneficiary.", c)
    if last["customer_segment"] == "DIASPORA":
        ev.add("counter", "The customer is in the Diaspora segment, so cross-border payments are expected.")
    if last["customer_segment"] in ("PREMIUM", "PRESTIGE", "INFINITE", "CORPORATE"):
        ev.add("counter", f"High amounts can be normal for the {nice(last['customer_segment'])} segment.")
    if len(rows) < 15:
        ev.add("gaps", f"Only {len(rows)} transactions exist, so the normal pattern is not very certain.")
    ev.add("gaps", "The data has no customer statements, calls or documents.")
    top = al[0] if al else None
    res = score(top["transaction_id"]) if top else None
    codes = {h.code for r in al for h in score(r["transaction_id"])["fraud"]}
    st = strength(codes if al else set(), max(r["alert_score"] for r in rows) if al else 0)
    if top:
        label, text = action_for(res, st["level"])
        ev.add("actions", f"Start with {top['transaction_id']}, the highest score. {text}", c, refs=[top["transaction_id"]], title=label)
        for s in PLAYBOOK[res["pattern"]]["steps"][:3]:
            ev.add("actions", s, "RETRIEVED", title="Playbook")
        concl = conclusion(res, st["level"]) + f" This is about {top['transaction_id']}, not about all of the customer's activity."
    else:
        label, concl = "ALLOW", "No alerts for this customer. The available evidence is insufficient to support a fraud hypothesis."
        ev.add("actions", "No action is needed from this evidence.", c, title=label)
    tl = [{"ts": r["ets"][:19], "kind": "alert" if r["alert_generated_flag"] else "txn", "id": r["transaction_id"], "label": f"{nice(r['channel_action'])}, {usd(r['amount_usd_equiv'])}", "detail": f"{r['transaction_status'].lower()}, score {r['alert_score']}"} for r in rows]
    return {"subject": {"type": "customer", "id": cid, "name": last["customer_name"]}, "row": last, "rows": rows, "score": max(r["alert_score"] for r in rows), "severity": top["alert_severity"] if top else "NONE", "pattern": top["alert_primary_pattern"] if top else "NONE",
            "alert": bool(al), "control_only": bool(al) and all(r["control_only"] for r in al), "strength": st, "action": label, "conclusion": concl, "innocent": PLAYBOOK[top["alert_primary_pattern"] if top else "NONE"]["innocent"], "evidence": ev, "timeline": tl, "devices": devs, "beneficiaries": bens}


def network_package(kind: str, eid: str) -> dict:
    """A beneficiary or a device: who is connected to it?"""
    col = "beneficiary_id" if kind == "beneficiary" else "device_id"
    ev, c = Evidence(), "CALCULATED"
    rows = sql(f"SELECT *, event_timestamp_local ets FROM txn WHERE {col}=? ORDER BY ts", [eid])
    r0, al = rows[0], [r for r in rows if r["alert_generated_flag"]]
    people = {r["customer_id"]: r["customer_name"] for r in rows}
    total = sum(r["amount_usd_equiv"] for r in rows)
    codes = {h.code for r in al for h in score(r["transaction_id"])["fraud"]}
    merchant = kind == "beneficiary" and r0["beneficiary_type"] == "MERCHANT"
    if kind == "beneficiary":
        ev.add("facts", f"{r0['beneficiary_name']} ({eid}), type: {low(r0['beneficiary_type'])}, country: {country(r0['destination_country'])}.", refs=[eid])
        peak = max(r["beneficiary_distinct_sender_count_30d"] for r in rows)
        new = sum(bool(r["new_beneficiary_flag"]) for r in rows)
        ev.add("metrics", f"{len(people)} different customers sent {usd(total)} in {len(rows)} payments. Highest number of senders in any 30 days: {peak}.", c, title="Senders")
        ev.add("metrics", f"{new} of {len(rows)} payments were made within 1 day of adding this beneficiary.", c, title="New links")
        network = peak >= 5 and not merchant
        if network:
            ev.add("support", f"{peak} different customers paid this beneficiary within 30 days. The rule limit is 5.", c)
        if new >= max(2, len(rows) / 2):
            ev.add("support", "Most senders had just added this beneficiary. That is unusual for a trusted payee.", c)
        old = [r for r in rows if r["beneficiary_age_days"] >= 30]
        if old:
            ev.add("counter", f"{len(old)} payments came from customers who have known this beneficiary for 30 days or more.", c)
        if merchant:
            ev.add("counter", "This is a merchant or biller. Many senders are normal.")
        memos = {r["narration"] for r in rows}
        if len(memos) == 1 and len(rows) > 3:
            ev.add("counter", f"All payments have the same memo: \"{memos.pop()}\". This can fit a school, fund or landlord.")
        pattern = "MULE_BENEFICIARY" if network and new >= len(rows) / 2 else "OTHER"
        ev.add("gaps", "The data does not show who owns the beneficiary account, or what happened to the money afterwards.")
    else:
        peak = max(r["device_accounts_seen_30d"] for r in rows)
        ev.add("facts", f"{eid}: {nice(r0['device_type'])}, {r0['device_os']}, first use in the data {when(rows[0]['ets'])}.", refs=[eid])
        ev.add("metrics", f"Used by {len(people)} customer(s) on {len({r['account_id'] for r in rows})} account(s), {len(rows)} transactions, {usd(total)} in total. Highest in any 30 days: {peak} accounts.", c, title="Use")
        network = peak >= 3 and len(people) > 1
        if network:
            ev.add("support", f"{peak} accounts used this device within 30 days. The rule limit is 3.", c)
        bad = [r for r in rows if not r["device_trusted_flag"]]
        if bad:
            ev.add("support", f"The device was not trusted in {len(bad)} of {len(rows)} transactions.", c)
        else:
            ev.add("counter", "The device was trusted in every transaction.")
        if len(people) == 1:
            ev.add("counter", "Only one customer uses this device.", c)
        pattern = "SHARED_DEVICE" if network else "OTHER"
        ev.add("gaps", "The data does not show who physically holds the device.")
    ev.add("facts", f"Connected customers: {', '.join(f'{n} ({i})' for i, n in list(people.items())[:8])}{' and more' if len(people) > 8 else ''}.", refs=list(people)[:8])
    ev.add("metrics", f"{len(al)} of {len(rows)} transactions have alerts; highest score {max(r['alert_score'] for r in rows)}.", c, title="Alerts")
    _rows_evidence(ev, [{"transaction_id": r["transaction_id"], "ts": r["ets"], "usd": r["amount_usd_equiv"], "score": r["alert_score"]} for r in sorted(al, key=lambda r: -r["alert_score"])])
    if len(rows) > len(al):
        ev.add("counter", f"{len(rows) - len(al)} of {len(rows)} transactions created no alert.", c)
    st = strength(codes, max(r["alert_score"] for r in rows)) if network else {"level": "Limited" if al else "Insufficient", "why": f"{len(al)} alert(s), but no network pattern.", "groups": []}
    if network and pattern != "OTHER":
        label, concl = "ESCALATE", f"The available evidence is consistent with {PLAYBOOK[pattern]['name']}."
        ev.add("actions", "Send the whole network to Tier 2 for review, not only one transaction.", c, title=label)
        for s in PLAYBOOK[pattern]["steps"]:
            ev.add("actions", s, "RETRIEVED", title="Playbook")
    elif network:
        label, concl = "MONITOR", "Many customers are connected here, but most links are old and look ordinary. The evidence is not enough for a fraud hypothesis."
        ev.add("actions", "Confirm what the beneficiary does (for example a school or landlord), then lower the priority.", c, title=label)
    else:
        label, concl = "MONITOR" if al else "ALLOW", f"No suspicious network was found around this {kind}. " + ("Review the single alerts on their own." if al else "There are no alerts.")
        ev.add("actions", "Look at the alerts one by one." if al else "No action is needed from this evidence.", c, title=label)
    tl = [{"ts": r["ets"][:19], "kind": "alert" if r["alert_generated_flag"] else "txn", "id": r["transaction_id"], "label": f"{r['customer_name']}, {usd(r['amount_usd_equiv'])}", "detail": f"{r['transaction_status'].lower()}, score {r['alert_score']}"} for r in rows]
    return {"subject": {"type": kind, "id": eid, "name": r0["beneficiary_name"] if kind == "beneficiary" else r0["device_os"]}, "row": r0, "rows": rows, "score": max(r["alert_score"] for r in rows), "severity": "NONE", "pattern": pattern, "alert": bool(al), "control_only": False, "strength": st,
            "action": label, "conclusion": concl, "innocent": PLAYBOOK[pattern]["innocent"], "evidence": ev, "timeline": tl, "people": people}


__all__ = ["evaluate", "transaction_package", "customer_package", "network_package", "drilldown"]
