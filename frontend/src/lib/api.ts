"use client";
import { useEffect, useState } from "react";

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Row = Record<string, any>;

export type Evidence = { id: string; section: string; kind: "EXACT" | "CALCULATED" | "RETRIEVED"; text: string; refs: string[]; title: string | null; weight: number | null; code: string | null };
export type Table = { title: string; columns: string[]; rows: string[][] };
export type Subject = { type: "transaction" | "customer" | "beneficiary" | "device"; id: string; name: string; score?: number; severity?: string; pattern?: string };
export type Event = { ts: string; kind: string; label: string; detail: string; id?: string };
export type Strength = { level: string; why: string; groups: string[] };
export type Answer = {
  status: string; question: string; answer: string; reasoning: { text: string; evidence: string[] }[]; source: "ai" | "rules"; subject: Subject | null; intent: string;
  sections: { key: string; title: string; items: Evidence[] }[]; table: Table | null; timeline: Event[]; retrieved: { id: string; title: string; text: string; similarity: number }[];
  candidates: Subject[]; sql: string | null; strength: Strength | null; action: string | null; guard: { status: string; detail: string }; followups: string[];
  trace: { step: string; detail: string; layer: string; ms: number }[]; model: string | null; report?: string | null;
};

export function query(params: Record<string, string | number | undefined>) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") p.set(k, String(v));
  return p.toString();
}

async function read(res: Response) {
  if (res.ok) return res.json();
  const body = await res.json().catch(() => null);
  throw new Error(typeof body?.detail === "string" ? body.detail : "The backend is not answering. Check that the backend window is open, then try again.");
}

/** Load data from the backend. The old data stays on screen while new data loads. */
export function useApi<T = any>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    if (!path) return;
    const stop = new AbortController();
    setLoading(true);
    fetch(path, { signal: stop.signal }).then(read)
      .then((d) => { setData(d); setError(null); setLoading(false); })
      .catch((e) => { if (e.name !== "AbortError") { setError(e.message); setLoading(false); } });
    return () => stop.abort();
  }, [path, tries]);
  return { data, error, loading, retry: () => setTries((n) => n + 1) };
}

export async function askCopilot(question: string, context: Subject | null, history: string[]): Promise<Answer> {
  return read(await fetch("/api/copilot/ask", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, context: context ? { type: context.type, id: context.id } : null, history: history.slice(-6) }),
  }));
}

// ---------------------------------------------------------------- text helpers
export const num = (n: number) => Math.round(n).toLocaleString("en-US");
export const usd = (n: number, digits = 0) => "$" + (n ?? 0).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
export const short = (n: number) => (n >= 1e6 ? `$${(n / 1e6).toFixed(n >= 1e7 ? 1 : 2)}M` : n >= 1e4 ? `$${Math.round(n / 1e3)}K` : usd(n));
export const pct = (n: number) => `${(n * 100).toFixed(1)}%`;
const NAMES: Record<string, string> = { RAWBANK_ONLINE: "RawbankOnline", OTHER: "Other or control", LADYS_FIRST: "Lady's First", VISA_DIRECT: "Visa Direct", SWIFT_LIGHT: "Swift Light", IOS: "iOS", MACOS: "macOS", MBUJI_MAYI: "Mbuji-Mayi", RAWBANK_CUSTOMER: "Rawbank customer" };
const WORDS: Record<string, string> = {
  rbo: "RawbankOnline", siop: "SIOP", atm: "ATM", visa: "Visa", otp: "OTP", tv: "TV", intl: "international", sme: "SME", illico: "Illicocash", illicocash: "Illicocash", pos: "in shop", ecom: "online",
};
export const COUNTRY: Record<string, string> = { CD: "DR Congo", BE: "Belgium", FR: "France", ZA: "South Africa", AE: "UAE", KE: "Kenya", CN: "China", GB: "United Kingdom", US: "United States" };
/** RBO_LOCAL_TRANSFER becomes "RawbankOnline local transfer" */
export function nice(v: string | null | undefined): string {
  if (!v || v === "NONE") return "None";
  if (NAMES[v]) return NAMES[v];
  const t = v.toLowerCase().split("_").map((w) => WORDS[w] ?? w).join(" ");
  return t[0].toUpperCase() + t.slice(1);
}
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** Times are shown exactly as in the CSV, without changing the time zone. */
export const day = (ts: string) => `${Number(ts.slice(8, 10))} ${MONTHS[Number(ts.slice(5, 7)) - 1]}`;
export const time = (ts: string) => `${day(ts)}, ${ts.slice(11, 16)}`;
export const person = (n: string) => n.replace(/^SYN /, "");
