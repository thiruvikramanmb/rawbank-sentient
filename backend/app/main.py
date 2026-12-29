"""FastAPI app. Start:  uvicorn app.main:app --port 8000  (from the backend folder). API docs: /docs"""
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from . import analytics, copilot, evidence, llm, retrieval, store
from .config import GROQ_MODEL, SCHEMA_DIR, groq_key
from .quality import run_checks
from .rules import catalogue


@asynccontextmanager
async def lifespan(_: FastAPI):
    retrieval.start_loading()
    yield


app = FastAPI(title="Sentient Fraud Intelligence API", description="Synthetic data only. Academic prototype.", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=2000)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"], allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

F = Annotated[analytics.Filters, Depends()]
Page = Annotated[int, Query(ge=1, le=1000)]
_quality: list[dict] | None = None


@app.get("/api/health")
def health():
    return {"ok": True, "rows": len(store.df), "columns": 110, "sha256": store.SHA, "from": store.FIRST_DAY, "to": store.LAST_DAY,
            "ai": {"ready": bool(groq_key()), "model": GROQ_MODEL, "last_error": llm.last_error}, "search": retrieval.state}


@app.get("/api/options")
def options():
    return analytics.options()


@app.get("/api/overview")
def overview(f: F):
    return analytics.overview(f)


@app.get("/api/intelligence")
def intelligence(f: F):
    return analytics.intelligence(f)


@app.get("/api/alerts")
def alerts(f: F, search: str = Query("", max_length=80), severity: str = "", pattern: str = "", queue: str = "", case_status: str = "", escalated: str = "", open_only: bool = False, sort: str = "priority", page: Page = 1):
    return analytics.alerts(f, search, severity, pattern, queue, case_status, escalated, open_only, sort, page)


@app.get("/api/transactions")
def transactions(f: F, search: str = Query("", max_length=80), status: str = "", type: str = "", flagged: str = "", sort: str = "newest", page: Page = 1):
    return analytics.transactions(f, search, status, type, flagged, sort, page)


@app.get("/api/transactions/{tid}")
def transaction(tid: str):
    if not store.txn(tid):
        raise HTTPException(404, f"Transaction {tid} does not exist in the data.")
    return evidence.drilldown(tid)


@app.get("/api/entities/{kind}")
def entities(kind: Literal["customers", "beneficiaries", "devices"], search: str = Query("", max_length=80), page: Page = 1):
    return analytics.entities(kind, search, page)


@app.get("/api/quality")
def quality():
    global _quality
    if _quality is None:
        import pandas as pd
        from .config import DATA_FILE
        _quality = run_checks(pd.read_csv(DATA_FILE, keep_default_na=False, na_values=[""]), SCHEMA_DIR)
    return {"checks": _quality, "rules": catalogue()}


@app.post("/api/copilot/ask")
def ask(a: copilot.Ask):
    return copilot.ask(a)
