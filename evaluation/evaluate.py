"""
Compares the system with the hidden answer key. Run it after the build, never inside the app:

    python evaluation/evaluate.py
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.evidence import transaction_package  # noqa: E402

gt = pd.read_csv(ROOT / "evaluation/RAWBANK_SENTIENT_GROUND_TRUTH.csv", keep_default_na=False)
rows = []
for g in gt[gt.ground_truth_class != "NORMAL"].to_dict("records"):
    p = transaction_package(g["transaction_id"])
    counter = sum(e["section"] == "counter" for e in p["evidence"].items)
    rows.append({**g, "alert": p["alert"], "pattern": p["pattern"], "action": p["action"], "level": p["strength"]["level"], "counter": counter})
r = pd.DataFrame(rows)
fraud, good = r[r.ground_truth_class == "FRAUD"], r[r.ground_truth_class == "BENIGN_ANOMALY"]
table = fraud.groupby("ground_truth_scenario").agg(rows=("alert", "size"), alerted=("alert", "sum"), cases=("synthetic_case_id", "nunique"))
table["cases_found"] = fraud[fraud.alert].groupby("ground_truth_scenario").synthetic_case_id.nunique()
table["right_pattern"] = fraud[fraud.alert & (fraud.pattern == fraud.ground_truth_scenario)].groupby("ground_truth_scenario").size()
print("SEEDED FRAUD\n", table.fillna(0).astype(int).to_string())
print(f"\nFraud rows with an alert:    {fraud.alert.sum()} of {len(fraud)} ({fraud.alert.mean():.1%})")
found = fraud.groupby("synthetic_case_id").alert.any()
print(f"Fraud cases with an alert:   {found.sum()} of {len(found)} ({found.mean():.1%})")
print(f"\nHONEST BUT UNUSUAL\nRows with an alert:          {good.alert.sum()} of {len(good)}")
print(f"Told to escalate (bad):      {(good.action == 'ESCALATE').sum()} of {len(good)}")
print(f"Counter-evidence was shown:  {(good.counter > 0).sum()} of {len(good)}")
print("Recommended actions:        ", good.action.value_counts().to_dict())
missed = fraud[~fraud.alert]
print(f"\nMissed fraud rows by scenario: {missed.ground_truth_scenario.value_counts().to_dict()}")
