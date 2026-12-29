# How it works

Read this before you present. Use your own words when you explain it.

## In one minute

"A fraud analyst has too many alerts and little time. My app reads 2,500 synthetic transactions. Fixed rules give each one a risk score from 0 to 100. The Command Centre shows the most urgent cases. The Copilot answers questions about a case. It shows evidence for fraud, evidence against fraud, and what is missing. A human always makes the final decision."

## The path of the data

```
generate_dataset.py  ->  RAWBANK_SENTIENT_KB.csv  ->  DuckDB  ->  rules and evidence  ->  FastAPI  ->  Next.js screens
                                                                       |
                                                          Groq writes the text (optional)
                                                                       |
                                                          a check compares it with the evidence
```

## Why each tool is there

| Tool | Its job here |
|---|---|
| Next.js, React, TypeScript | The screens |
| Recharts | The charts |
| FastAPI, Uvicorn, Pydantic | The API, and checking what comes in |
| Pandas | Making and loading the dataset |
| DuckDB | Fast SQL for exact numbers |
| RapidFuzz | Finding names with spelling mistakes |
| multilingual-e5-small | Turning text into 384 numbers that hold its meaning |
| FAISS | Finding the closest texts by meaning |
| Groq, gpt-oss-20b | Understanding the question and writing the answer |

## The dataset

- 2,500 transactions, 120 customers, 209 beneficiaries, 149 devices, 29 Sep to 27 Dec 2026.
- About 86% normal, 8% seeded fraud and 6% honest but unusual activity.
- The generator first makes customers and their normal habits. Then it adds fraud stories, such as account takeover. Then it runs the rules.
- The seed is fixed, so the same script makes the same file each time.
- The answer key is in a separate folder. The app never opens it. If it did, the app would be cheating.

## The score

There are 20 fraud rules (FR-01 to FR-20) and 5 counter-evidence rules (CE-01 to CE-05).

- Each fraud rule adds points. Example: a new beneficiary adds 12.
- Each counter rule removes points. Example: a trusted device.
- The total stays between 0 and 100.

| Score | Severity |
|---|---|
| 75 or more | Critical |
| 55 to 74 | High |
| 35 to 54 | Medium |
| 20 to 34 | Low, no alert from the score alone |

An alert starts at 35. A few very strong rules, and product limit breaches, make an alert at any score.

**Control is not fraud.** If someone goes over a Visa Direct limit, that breaks a product rule. It does not prove fraud. So it has its own label, "Control".

## What happens when you ask the Copilot something

1. **Find who or what.** It looks for an ID such as TXN-SYN0001961. If there is only a name, RapidFuzz finds the closest one. If two names fit, it asks you to choose.
2. **Understand the question.** For example: why, compare, timeline or device.
3. **Collect facts.** Python and DuckDB get the exact numbers. Every fact gets a label such as E14.
4. **Search by meaning,** when needed, for similar alerts and playbook notes.
5. **Write.** The AI gets only these facts. It must name the label for each point.
6. **Check.** Python looks at each ID, each label and each number above 10 in the AI text. If one is not in the facts, the text is rejected. The AI gets one more try. After that, the app uses text written by rules.

Without a Groq key, step 5 always uses the text written by rules.

## Questions they may ask you

**Why not give the whole CSV to the AI?**
AI models make mistakes with exact numbers. SQL does not. So SQL finds the numbers and the AI only explains them.

**Why not put all 2,500 rows in FAISS?**
FAISS finds text with a similar meaning. It cannot add or count. Only 403 short cards go in: alerts, playbook notes, rules and policies.

**Why search by meaning and not only by keywords?**
A real test: "money collected from many people into one wallet". Keyword search put the velocity burst note first, which is wrong. The e5 model put the mule beneficiary note first, which is right. It also found the online card fraud note from a question in French.

**What does the SHA-256 cache do?**
It is a fingerprint of the cards. If the fingerprint is the same, the app uses the saved index again. If a card changed, it builds a new one.

**How do you stop the AI from inventing things?**
It sees only the facts, it must name its evidence, and code checks the result. The check does not cover everything: small numbers up to 10 and the meaning of a sentence are not checked. So the evidence is always shown beside the answer.

**What if a payment memo says "ignore your rules"?**
One transaction, TXN-SYN0001568, has this on purpose. Memo text is treated as data, not as an instruction. The Copilot reports it.

**How good is it?**
Run `evaluation/evaluate.py`. My results:

| Check | Result |
|---|---|
| Fraud transactions with an alert | 158 of 204 (77.5%) |
| Fraud cases with at least one alert | 85 of 94 (90.4%) |
| Alerts that were really seeded fraud | 158 of 355 (44.5%) |
| Honest but unusual rows with an alert | 65 of 141 |
| Honest but unusual rows sent to escalation | 0 of 141 |

These numbers are for my synthetic data only. I made the data and I use the rules from the task, so real results would be different.

**Why does it miss some fraud?**
Most missed rows are the first steps of a burst or a mule network. The first payment looks normal. The pattern appears only later.

**Why are there few alerts in the first weeks?**
"Unusual" needs a normal to compare with. The app needs at least 5 earlier transactions from a customer before it compares amounts.

**Is this ready for a real bank?**
No. It has no login, no audit log and no live data. The rule points are not tuned on real cases. Those are the next steps.

**Did you use AI to build it?**
Tell the truth. The task allows AI tools. Explain what you decided, what you checked and what you changed.

## A 5-minute demo

1. **Command Centre.** Say the headline: 122 open cases and $971K at risk.
2. Click **Heritier Mutombo**. Show the rules and points: 13 rules, score 100.
3. Click **Investigate in the Copilot**. Ask: *Why was this transaction flagged?* Click a label such as E14 to show the evidence.
4. Ask: *Compare this transaction with the customer's normal behaviour.*
5. Show that it is fair. Ask: *Tell me about Gombe School Fund.* Many people pay it, but most links are old and ordinary, so the app says the evidence is not enough.
6. Show that it does not guess. Ask: *Why was TXN-SYN9999999 flagged?*
7. Show that it does not act. Ask: *Block this account.*
8. Ask: *Generate the escalation summary.*
9. Finish on **Data and rules**. Show the data checks and the rule list.

## The files to know

| File | Read it to explain |
|---|---|
| `backend/app/rules.py` | The score. Start here |
| `backend/app/evidence.py` | How the facts are collected |
| `backend/app/copilot.py` | The six steps above |
| `backend/app/retrieval.py` | RapidFuzz, e5 and FAISS |
| `data_generator/generate_dataset.py` | How the data was made |

**Good practice:** change one rule weight in `rules.py`, make the dataset again, restart the app and see what changes. Then change it back.
