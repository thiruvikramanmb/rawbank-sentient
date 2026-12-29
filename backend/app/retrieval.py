"""
Two kinds of "finding":
  1. resolve()  exact IDs with a pattern, names with RapidFuzz (spelling mistakes are fine)
  2. search()   by meaning, with multilingual-e5-small + FAISS

We do NOT put all 2,500 rows into FAISS. Exact numbers always come from DuckDB.
Only short cards go in: alerts, playbook, rules and policy notes.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import threading
from collections import Counter

import numpy as np
from rapidfuzz import fuzz, process, utils

from . import store
from .config import CACHE_DIR, EMBED_MODEL, USE_EMBEDDINGS
from .knowledge import GOVERNANCE, PLAYBOOK
from .rules import catalogue

# ------------------------------------------------------------------ 1. entities
ID_RE = re.compile(r"\b(TXN|CUS|BEN|DEV|ALT|CASE|ACC)[-\s_]?([A-Z]{0,3}\d{1,10})\b", re.I)
WIDTH = {"CUS": 5, "BEN": 5, "DEV": 5, "ALT": 7, "CASE": 6, "ACC": 7}
KIND = {"TXN": "transaction", "CUS": "customer", "BEN": "beneficiary", "DEV": "device", "ALT": "alert", "CASE": "case", "ACC": "account"}


def _norm(prefix: str, body: str) -> str:
    prefix, digits = prefix.upper(), re.sub(r"\D", "", body)
    return f"TXN-SYN{digits.zfill(7)}" if prefix == "TXN" else f"{prefix}-{digits.zfill(WIDTH[prefix])}"


def resolve(text: str) -> dict:
    """Find the bank objects named in a question. Returns found, missing and ambiguous ones."""
    found, missing, ambiguous = [], [], []
    for p, b in ID_RE.findall(text):
        eid, kind = _norm(p, b), KIND[p.upper()]
        col = "transaction_id" if kind == "transaction" else f"{kind}_id"
        hit = store.one(f"SELECT transaction_id, customer_id, customer_name FROM txn WHERE {col}=? ORDER BY alert_score DESC LIMIT 1", [eid])
        if not hit:
            missing.append({"type": kind, "id": eid})
        elif kind in ("alert", "case"):
            found.append({"type": "transaction", "id": hit["transaction_id"], "name": hit["customer_name"], "via": eid})
        elif kind == "account":
            found.append({"type": "customer", "id": hit["customer_id"], "name": hit["customer_name"], "via": eid})
        else:
            found.append({"type": kind, "id": eid, "name": store.NAMES.get(kind, {}).get(eid, "")})
    if found or missing:
        return {"found": found, "missing": missing, "ambiguous": []}

    # names: compare pairs of words from the question with every known name
    words = re.findall(r"[A-Za-zÀ-ÿ]+", re.sub(r"\bSYN\b", " ", text))
    skip = {"the", "this", "that", "customer", "customers", "beneficiary", "device", "transaction", "transactions", "about", "tell", "everything", "unusual", "show", "with", "from", "what", "why", "was", "and", "for", "all",
            "who", "has", "have", "how", "many", "which", "normal", "behaviour", "behavior", "alert", "alerts", "risk", "high", "compare", "profile", "summary", "does", "did", "flagged", "money", "any", "account", "accounts", "other"}
    words = [w for w in words if len(w) > 2 and w.lower() not in skip]
    best: dict[tuple[str, str], float] = {}
    for n in (3, 2):
        for i in range(len(words) - n + 1):
            phrase = " ".join(words[i:i + n])
            for kind, names in store.NAMES.items():
                plain = {k: v.removeprefix("SYN ") for k, v in names.items()}
                for _, sc, key in process.extract(phrase, plain, scorer=fuzz.WRatio, processor=utils.default_process, score_cutoff=86, limit=4):
                    # WRatio is generous with short pieces, so ask for a good full match as well
                    full = fuzz.ratio(utils.default_process(phrase), utils.default_process(plain[key]))
                    if full >= 78:
                        best[(kind, key)] = max(best.get((kind, key), 0), full)
    if best:
        rank = sorted(best.items(), key=lambda x: -x[1])
        top = rank[0][1]
        near = [x for x in rank if x[1] >= max(80, top - 8)]
        cards = [{"type": k, "id": i, "name": store.NAMES[k][i], "match": round(s)} for (k, i), s in near[:4]]
        exact = [c for c in cards if c["match"] == 100]
        if len(near) == 1 or len(exact) == 1:
            found = exact[:1] or cards[:1]
        else:
            ambiguous = cards
    return {"found": found, "missing": missing, "ambiguous": ambiguous}


def closest_ids(missing: dict) -> list[str]:
    col = "transaction_id" if missing["type"] == "transaction" else f"{missing['type']}_id"
    ids = [r["v"] for r in store.sql(f"SELECT DISTINCT {col} v FROM txn WHERE {col}<>'NONE'")]
    return [x[0] for x in process.extract(missing["id"], ids, scorer=fuzz.ratio, limit=3)]


# ------------------------------------------------------------------ 2. meaning
def build_cards() -> list[dict]:
    cards = []
    for r in store.sql("""SELECT transaction_id, customer_name, customer_segment, channel_action, alert_primary_pattern, alert_severity, alert_reason_codes, narration, txn_city, origin_country, destination_country,
        case_status, human_disposition, disposition_reason, new_device_flag, new_beneficiary_flag, vpn_proxy_flag, login_failures_30m, control_only FROM txn WHERE alert_generated_flag ORDER BY transaction_id"""):
        names = {x["code"]: x["name"] for x in RULES}
        bits = [names[c] for c in r["alert_reason_codes"].split("|") if c in names]
        text = (f"{r['alert_primary_pattern'].replace('_', ' ').lower()} alert. {r['customer_segment'].replace('_', ' ').lower()} customer, {r['channel_action'].replace('_', ' ').lower()}, "
                f"from {r['txn_city'] if r['origin_country'] == 'CD' else r['origin_country']} to {r['destination_country']}. Signals: {'; '.join(bits).lower()}. Memo: {r['narration'][4:]}. "
                f"Human decision: {r['human_disposition'].replace('_', ' ').lower()}.")
        cards.append({"id": r["transaction_id"], "type": "alert", "title": f"{r['transaction_id']}, {r['customer_name']}", "text": text})
    for k, p in PLAYBOOK.items():
        if k != "NONE":
            cards.append({"id": f"PLAY-{k}", "type": "playbook", "title": f"Playbook: {k.replace('_', ' ').lower()}", "text": f"{p['meaning']} Innocent explanation: {p['innocent']} Steps: {' '.join(p['steps'])}"})
    for x in RULES:
        cards.append({"id": x["code"], "type": "rule", "title": f"{x['code']} {x['name']}", "text": (f"{x['name']}. " if x["name"] == x["description"] else f"{x['name']}. {x['description']}. ") + f"Weight {x['weight']}. " + {"FRAUD": "Fraud signal.", "CONTROL": "Product control, not fraud.", "COUNTER": "Counter-evidence, lowers the score."}[x["kind"]]})
    for i, (t, b) in enumerate(GOVERNANCE, 1):
        cards.append({"id": f"POL-{i:02d}", "type": "policy", "title": t, "text": b})
    return cards


RULES = catalogue()
CARDS = build_cards()
_STOP = set("the and for are was what who how does this that with from can you about tell mean means when then has have its not find show similar case cases".split())
_tok = lambda s: [w for w in re.findall(r"[a-zà-ÿ0-9\-]{3,}", s.lower()) if w not in _STOP]  # noqa: E731
_docs = [Counter(_tok(" ".join([c["title"]] * 3 + [c["text"]]))) for c in CARDS]
_df = Counter(w for d in _docs for w in d)

state = {"mode": "keyword", "detail": "Keyword search is active. The embedding model is not loaded yet.", "cards": len(CARDS), "cache": "none"}
_model = _index = None


def _load() -> None:
    """Runs in the background so the app opens at once. The index is re-used when nothing changed (SHA-256)."""
    global _model, _index
    try:
        state["detail"] = "Loading the embedding model. The first time downloads about 500 MB."
        import faiss
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(EMBED_MODEL, device="cpu")
        key = hashlib.sha256((EMBED_MODEL + json.dumps(CARDS, sort_keys=True)).encode()).hexdigest()
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        f_index, f_key = CACHE_DIR / "cards.faiss", CACHE_DIR / "cards.sha256"
        if f_index.exists() and f_key.exists() and f_key.read_text().strip() == key:
            index = faiss.deserialize_index(np.frombuffer(f_index.read_bytes(), dtype="uint8"))
            state["cache"] = "re-used"
        else:
            vec = model.encode([f"passage: {c['title']}. {c['text']}" for c in CARDS], normalize_embeddings=True, batch_size=32, show_progress_bar=False)
            index = faiss.IndexFlatL2(vec.shape[1])
            index.add(np.asarray(vec, dtype="float32"))
            f_index.write_bytes(faiss.serialize_index(index).tobytes())
            f_key.write_text(key)
            state["cache"] = "built"
        _model, _index = model, index
        state.update(mode="semantic", detail=f"{EMBED_MODEL}, FAISS IndexFlatL2, {index.d} dimensions, {index.ntotal} cards.")
    except ModuleNotFoundError:
        state.update(mode="keyword", detail="Keyword search is active. Run setup-ai.bat to add search by meaning.")
    except Exception as e:  # the app must keep working without the model
        state.update(mode="keyword", detail=f"Keyword search is active. The embedding model could not load ({type(e).__name__}).")


def start_loading() -> None:
    if USE_EMBEDDINGS:
        threading.Thread(target=_load, daemon=True).start()
    else:
        state["detail"] = "Keyword search is active. Embeddings are switched off in .env."


def search(query: str, k: int = 4, types: set[str] | None = None, exclude: str | None = None) -> list[dict]:
    ok = lambda c: (not types or c["type"] in types) and c["id"] != exclude  # noqa: E731
    if _index is not None:
        q = np.asarray(_model.encode([f"query: {query}"], normalize_embeddings=True), dtype="float32")
        dist, idx = _index.search(q, len(CARDS))
        # vectors have length 1, so similarity = 1 - distance / 2
        hits = [(1 - float(d) / 2, CARDS[i]) for d, i in zip(dist[0], idx[0]) if ok(CARDS[i])]
    else:
        q, n, hits = set(_tok(query)), len(CARDS), []
        for c, d in zip(CARDS, _docs):
            s = sum(math.log(1 + n / _df[w]) * min(3, d[w]) ** 0.5 for w in q if w in d) / (1 + 0.1 * math.log(1 + sum(d.values())))
            if s > 0 and ok(c):
                hits.append((s, c))
        hits.sort(key=lambda x: (-x[0], x[1]["id"]))
        top = hits[0][0] if hits else 1
        hits = [(s / top, c) for s, c in hits]
    return [{**c, "similarity": round(s, 3)} for s, c in hits[:k]]
