"""
Checks the CSV before anyone uses it (RuleSet section 13).

    python data_generator/validate_dataset.py

It re-calculates the derived fields and the alert scores from zero and compares them with the file.
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.quality import run_checks  # noqa: E402

df = pd.read_csv(ROOT / "data/RAWBANK_SENTIENT_KB.csv", keep_default_na=False, na_values=[""])
checks = run_checks(df, ROOT / "data/schema")

gt = pd.read_csv(ROOT / "evaluation/RAWBANK_SENTIENT_GROUND_TRUTH.csv", keep_default_na=False)
schema = pd.read_csv(ROOT / "data/schema/04_RAWBANK_SENTIENT_GROUND_TRUTH_SCHEMA.csv", encoding="utf-8-sig")
mix = gt["ground_truth_class"].value_counts(normalize=True)
m = df.merge(gt, on="transaction_id")
alert = m["alert_generated_flag"].astype(str).str.upper() == "TRUE"
fraud = m["ground_truth_class"] == "FRAUD"


def extra(name, ok, detail):
    checks.append({"group": "Answer key (evaluation only)", "name": name, "passed": bool(ok), "detail": detail})


extra("Answer key follows its schema", list(gt.columns) == schema["column_name"].tolist(), f"{len(gt.columns)} columns")
extra("Every transaction has one answer", set(gt.transaction_id) == set(df.transaction_id) and len(gt) == len(df), f"{len(gt)} rows")
extra("Class mix near 87 / 8 / 5", mix["NORMAL"] > .84 and .07 < mix["FRAUD"] < .1 and .04 < mix["BENIGN_ANOMALY"] < .07, ", ".join(f"{k} {v:.1%}" for k, v in mix.items()))
extra("All 10 fraud scenarios are present", m[fraud].ground_truth_scenario.nunique() == 10, ", ".join(sorted(m[fraud].ground_truth_scenario.unique())))
extra("Rules find most of the seeded fraud", (alert & fraud).sum() / fraud.sum() > .75, f"recall {(alert & fraud).sum() / fraud.sum():.1%} ({(alert & fraud).sum()} of {fraud.sum()} rows)")
extra("There are false alarms to investigate", (alert & ~fraud).sum() > 50, f"precision {(alert & fraud).sum() / alert.sum():.1%}; {(alert & ~fraud).sum()} alerts are not fraud")

group = ""
for c in checks:
    if c["group"] != group:
        group = c["group"]
        print(f"\n{group}")
    print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['name']}: {c['detail']}")
bad = sum(not c["passed"] for c in checks)
print(f"\n{len(checks) - bad} of {len(checks)} checks passed")
sys.exit(1 if bad else 0)
