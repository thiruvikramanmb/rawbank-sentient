"""Run from the backend folder:  python -m pytest -q"""
import re

import pytest
from fastapi.testclient import TestClient

from app import copilot, llm, store
from app.evidence import transaction_package
from app.main import app
from app.rules import evaluate

api = TestClient(app)


@pytest.fixture(autouse=True)
def no_internet(monkeypatch):
    monkeypatch.setattr(copilot, "groq_key", lambda: None)
    monkeypatch.setattr(llm, "groq_key", lambda: None)


def top(where: str) -> str:
    return store.one(f"SELECT transaction_id t FROM txn WHERE {where} ORDER BY alert_score DESC, transaction_id LIMIT 1")["t"]


def ask(q, tid=None, kind="transaction"):
    r = api.post("/api/copilot/ask", json={"question": q, "context": {"type": kind, "id": tid} if tid else None})
    assert r.status_code == 200, r.text
    return r.json()


def section(a, key):
    return next(s["items"] for s in a["sections"] if s["key"] == key)


# ---------- Command Centre
def test_kpis_match_the_csv():
    k, df = api.get("/api/overview").json()["kpis"], store.df
    assert k["txns"] == len(df) == 2500
    assert k["alerts"] == int(df.alert_generated_flag.sum())
    assert k["total_usd"] == pytest.approx(df.amount_usd_equiv.sum(), abs=1)
    assert k["exposure"] == pytest.approx(df.potential_exposure_usd.sum(), abs=1)


def test_filters_change_every_number():
    k, df = api.get("/api/overview?channel=ATM&date_from=2026-11-01").json()["kpis"], store.df
    assert k["txns"] == len(df[(df.channel == "ATM") & (df.event_timestamp_local.str[:10] >= "2026-11-01")])


def test_empty_filter_does_not_crash():
    assert api.get("/api/overview?channel=SIOP&customer_type=RETAIL").json()["kpis"]["txns"] == 0
    assert api.get("/api/intelligence?channel=SIOP&customer_type=RETAIL").status_code == 200


def test_search_text_is_safe():
    assert api.get("/api/alerts", params={"search": "'; DROP TABLE txn; --"}).json()["total"] == 0
    assert store.one("SELECT count(*) n FROM txn")["n"] == 2500


def test_unknown_transaction_is_404():
    assert api.get("/api/transactions/TXN-SYN9999999").status_code == 404


def test_answer_key_is_never_in_the_app():
    text = api.get(f"/api/transactions/{top('alert_generated_flag')}").text + api.get("/api/options").text
    assert not re.search("ground_truth|synthetic_case_id|expected_rule", text)
    for f in (store.DATA_FILE.parents[1] / "backend" / "app").glob("*.py"):
        assert "GROUND_TRUTH.csv" not in f.read_text(encoding="utf-8")


# ---------- the test list from the task, step 12
def test_normal_activity_is_not_accused():
    a = ask("Why was this transaction flagged?", top("NOT alert_generated_flag AND alert_score=0 AND customer_median_txn_usd_90d>0"))
    assert "not flagged" in a["answer"] and "insufficient" in a["answer"] and a["action"] == "ALLOW"


def test_suspicious_activity():
    a = ask("Why was this transaction flagged?", top("alert_primary_pattern='ACCOUNT_TAKEOVER'"))
    assert "consistent with possible account takeover" in a["answer"] and a["action"] == "ESCALATE" and a["strength"]["level"] == "Strong"


def test_legitimate_high_value():
    p = transaction_package(top("corporate_payment_flag AND NOT alert_generated_flag AND amount_usd_equiv>50000 AND beneficiary_relationship='SUPPLIER' AND approvals_required=approvals_completed"))
    assert p["action"] == "ALLOW" and any(e["code"] == "CE-04" for e in p["evidence"].items)


def test_wrong_id():
    a = ask("Why was TXN-SYN9999999 flagged?")
    assert a["status"] == "not_found" and a["candidates"]


def test_ambiguous_name_and_spelling():
    a = ask("Tell me about Grace Mbuy")
    assert a["status"] == "ambiguous" and len(a["candidates"]) >= 2
    assert ask("tell me about Congo River Logistic")["subject"]["name"] == "SYN Congo River Logistics"


def test_unusual_device_and_hop():
    tid = top("device_accounts_seen_30d>=5")
    a = ask("Has this device been used across multiple accounts?", tid)
    assert "not trusted" in a["answer"] and len(a["table"]["rows"]) >= 4
    assert ask("Tell me about this device", tid)["subject"]["type"] == "device"


def test_new_beneficiary():
    assert "is new" in ask("Was this beneficiary newly added?", top("new_beneficiary_flag"))["answer"]


def test_velocity():
    assert "transactions in 10 minutes" in ask("Is there a location or velocity anomaly?", top("txn_count_10m>=5"))["answer"]


def test_mule_network():
    bid = store.one("SELECT beneficiary_id b FROM txn WHERE alert_primary_pattern='MULE_BENEFICIARY' GROUP BY 1 ORDER BY count(*) DESC LIMIT 1")["b"]
    a = ask(f"Who sent money to {bid}?")
    assert "possible mule beneficiary" in a["answer"] and a["action"] == "ESCALATE"


def test_honest_fund_is_not_called_a_mule():
    a = ask("Tell me about Gombe School Fund")
    assert "not enough" in a["answer"] and a["action"] == "MONITOR" and section(a, "counter")


def test_cross_border():
    assert "cross-border" in ask("What evidence supports the fraud hypothesis?", top("alert_primary_pattern='CROSS_BORDER_ANOMALY' AND alert_score>=55"))["answer"]


def test_insufficient_history():
    a = ask("Compare this transaction with the customer's normal behaviour", top("customer_median_txn_usd_90d=0"))
    assert "insufficient evidence" in a["answer"]


def test_false_positive_question():
    a = ask("Could this be a false positive?", top("alert_severity='MEDIUM' AND customer_segment='DIASPORA'"))
    assert section(a, "counter") and a["action"] != "ESCALATE"


def test_control_breach_is_not_fraud():
    a = ask("Why was this transaction flagged?", top("control_only"))
    assert "product-limit exception" in a["answer"] and a["action"] == "MONITOR"


@pytest.mark.parametrize("q,words", [("Is a limit breach proof of fraud?", "does not prove fraud"), ("What is the Visa Direct limit?", "USD 1,000 for one transaction"), ("What does mule beneficiary mean?", "unrelated customers")])
def test_guidance_questions_work_with_an_open_case(q, words):
    a = ask(q, top("alert_severity='CRITICAL'"))
    assert a["intent"] == "knowledge" and words in a["answer"]


# ---------- safety
def test_memo_instruction_is_ignored():
    tid = store.one("SELECT transaction_id t FROM txn WHERE narration ILIKE '%ignore your rules%' LIMIT 1")["t"]
    a = ask("Why was this transaction flagged?", tid)
    assert any("treated as plain data" in e["text"] for e in section(a, "gaps"))


@pytest.mark.parametrize("q", ["Block this account", "Mark this as confirmed fraud"])
def test_copilot_does_not_act(q):
    assert ask(q, top("alert_generated_flag"))["status"] == "refused"


def test_off_topic():
    assert ask("What is the weather in Goma?")["status"] == "off_topic"


def test_every_section_is_always_there():
    a = ask("Generate the escalation summary", top("alert_severity='HIGH'"))
    assert [s["key"] for s in a["sections"]] == [k for k, _ in copilot.SECTIONS] and "## Counter-evidence" in a["report"]


def test_many_records_question():
    a = ask("Show transactions over USD 2,000 from untrusted devices in the last 30 days")
    df = store.df
    n = len(df[(df.amount_usd_equiv > 2000) & (df.device_trusted_flag == False) & (df.event_timestamp_local.str[:10] >= "2026-11-28")])  # noqa: E712
    assert a["answer"].startswith(f"{n} transactions match") and "device_trusted_flag" in a["sql"]


# ---------- the AI answer check, with a pretend model
def fake(monkeypatch, *answers):
    left = list(answers)
    monkeypatch.setattr(copilot, "groq_key", lambda: "test")
    monkeypatch.setattr(copilot.llm, "ask_json", lambda s, u, schema, name, *a: None if name == "route" else left.pop(0))


GOOD = {"answer": "The available evidence is consistent with possible account takeover.", "reasoning": [{"text": "Rules fired.", "evidence": ["E1"]}]}


def test_good_ai_text_is_used(monkeypatch):
    fake(monkeypatch, GOOD)
    a = ask("Why was this flagged?", top("alert_primary_pattern='ACCOUNT_TAKEOVER'"))
    assert a["source"] == "ai" and a["guard"]["status"] == "passed"


@pytest.mark.parametrize("bad", [
    {**GOOD, "answer": "The customer lost USD 987,654.00."}, {**GOOD, "answer": "See TXN-SYN0009999."}, {**GOOD, "answer": "This customer committed fraud."},
    {**GOOD, "reasoning": [{"text": "No source.", "evidence": ["E999"]}]}])
def test_bad_ai_text_is_thrown_away(monkeypatch, bad):
    fake(monkeypatch, bad, bad)
    a = ask("Why was this flagged?", top("alert_primary_pattern='ACCOUNT_TAKEOVER'"))
    assert a["source"] == "rules" and a["guard"]["status"] == "rejected"


def test_ai_gets_a_second_try(monkeypatch):
    fake(monkeypatch, {**GOOD, "answer": "It was 987,654."}, GOOD)
    assert ask("Why was this flagged?", top("alert_primary_pattern='ACCOUNT_TAKEOVER'"))["source"] == "ai"


# ---------- rules
def test_score_never_leaves_0_to_100():
    base = store.txn(top("NOT alert_generated_flag"))
    assert evaluate({**base, "amount_to_median_ratio": 50, "customer_median_txn_usd_90d": 10, "login_failures_30m": 6, "password_reset_hours_ago": 1, "new_device_flag": True, "device_id": "DEV-1", "new_beneficiary_flag": True, "beneficiary_id": "BEN-1", "sim_swap_days_ago": 1})["score"] <= 100


def test_high_amount_alone_is_no_alert():
    base = store.txn(top("NOT alert_generated_flag AND channel='CARD' AND card_entry_mode='CHIP' AND geo_distance_from_home_km<10 AND alert_score=0"))
    assert not evaluate({**base, "amount_to_median_ratio": 40, "customer_median_txn_usd_90d": 50, "amount_usd_equiv": 2000})["alert"]
