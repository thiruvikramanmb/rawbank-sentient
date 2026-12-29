"use client";
import { ArrowUp, Check, Copy, Download, Plus } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Timeline } from "@/components/Drawer";
import { useApp } from "@/components/Shell";
import { copilotUrl, Severity } from "@/components/ui";
import { askCopilot, nice, person, useApi, usd, type Answer, type Row, type Subject } from "@/lib/api";

type Msg = { id: number; q: string; a?: Answer; error?: string };
const START: Record<string, string[]> = {
  transaction: ["Why was this transaction flagged?", "Compare it with the customer's normal behaviour", "What evidence weakens the fraud hypothesis?", "Generate the escalation summary"],
  customer: ["Tell me everything unusual about this customer", "Which devices does this customer use?", "Were there failed logins or password resets?", "What should I verify next?"],
  beneficiary: ["Who sent money to this beneficiary?", "Could this be a false positive?", "What should I verify next?"],
  device: ["Which customers used this device?", "Could this be a false positive?", "What should I verify next?"],
  none: ["Which customers have the most alerts?", "Show transactions over USD 2,000 from untrusted devices", "Which beneficiaries received money from the most customers?", "What does rule FR-14 mean?"],
};
const LAYER: Record<string, string> = { entity: "RapidFuzz and IDs", sql: "DuckDB and rules", semantic: "FAISS search", ai: "Groq AI", rules: "Python rules" };
const KINDS = { EXACT: "Exact", CALCULATED: "Calculated", RETRIEVED: "Retrieved" };

function Report({ text, id }: { text: string; id: string }) {
  const [done, setDone] = useState(false);
  const save = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
    a.download = `investigation-${id}.md`;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  return (
    <div className="report">
      <div className="row"><b>Investigation summary</b><span className="grow" /><button className="btn" onClick={() => navigator.clipboard.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1800); })}>{done ? <Check size={15} /> : <Copy size={15} />}{done ? "Copied" : "Copy"}</button><button className="btn" onClick={save}><Download size={15} />Download</button></div>
      <div className="report-body">{text.split("\n").filter(Boolean).map((l, i) => l.startsWith("## ") ? <h4 key={i}>{l.slice(3)}</h4> : l.startsWith("# ") ? null : l.startsWith("- ") ? <p key={i} className="li">{l.slice(2)}</p> : <p key={i}>{l.replaceAll("**", "").replaceAll("_", "")}</p>)}</div>
    </div>
  );
}

function Copilot() {
  const url = useSearchParams();
  const router = useRouter();
  const { open, health } = useApp();
  const type = url.get("type") as Subject["type"] | null, id = url.get("id");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState<number | null>(null);
  const [hot, setHot] = useState<string | null>(null);
  const next = useRef(1);
  const list = useRef<HTMLDivElement>(null);
  const subject: Subject | null = type && id ? { type, id, name: "" } : null;
  const { data: queue } = useApi<Row>("/api/alerts?open_only=true&sort=priority");
  const { data: txn, error: missing } = useApi<Row>(type === "transaction" && id ? `/api/transactions/${id}` : null);
  const detail = txn && txn.row.transaction_id === id ? txn : null;

  const send = useCallback(async (q: string, ctx: Subject | null) => {
    if (!q.trim() || busy) return;
    const n = next.current++;
    setBusy(true); setText(""); setSel(n);
    setMsgs((m) => [...m, { id: n, q }]);
    try {
      const a = await askCopilot(q, ctx, msgs.map((m) => m.q));
      setMsgs((m) => m.map((x) => (x.id === n ? { ...x, a } : x)));
    } catch (e) {
      setMsgs((m) => m.map((x) => (x.id === n ? { ...x, error: (e as Error).message } : x)));
    }
    setBusy(false);
  }, [busy, msgs]);
  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" }); }, [msgs]);

  const cur = msgs.find((m) => m.id === sel)?.a ?? [...msgs].reverse().find((m) => m.a)?.a;
  const show = (e: string, n: number) => { setSel(n); setHot(e); setTimeout(() => document.getElementById(`ev-${e}`)?.scrollIntoView({ block: "center", behavior: "smooth" }), 60); };
  const refId = (r: string) => (r.startsWith("TXN") ? () => open(r) : /^(CUS|BEN|DEV)-/.test(r) ? () => router.push(copilotUrl({ CUS: "customer", BEN: "beneficiary", DEV: "device" }[r.slice(0, 3)]!, r)) : null);
  const cell = (v: string) => (/^TXN-SYN\d{7}$/.test(v) ? <button className="link" onClick={() => open(v)}>{v}</button> : /^(CUS|BEN|DEV)-\d{5}$/.test(v) ? <button className="link" onClick={refId(v)!}>{v}</button> : v);
  const starters = START[type ?? "none"] ?? START.none;

  return (
    <div className="cop">
      <aside className="cop-ctx">
        <h1>Investigation Copilot</h1>
        {subject ? <div className="subject">
          <span className="muted">Open {type}</span><h2>{id}</h2>
          {missing && <p className="notice error">{missing}</p>}
          {detail && <>
            <p>{person(detail.row.customer_name)}, {usd(detail.row.amount_usd_equiv, 2)}</p>
            <div className="row"><Severity level={detail.row.alert_severity} control={detail.control_only} /><span className="chip">Score {detail.score}</span></div>
            <dl><div><dt>Pattern</dt><dd>{nice(detail.pattern)}</dd></div><div><dt>Case</dt><dd>{detail.row.case_id === "NONE" ? "None" : detail.row.case_id}</dd></div><div><dt>Strength</dt><dd>{detail.strength.level}</dd></div><div><dt>Next step</dt><dd>{nice(detail.action)}</dd></div></dl>
            <span className="muted">Connected to</span>
            <div className="links">
              <button className="link" onClick={() => router.push(copilotUrl("customer", detail.row.customer_id))}>{detail.row.customer_id}<small>{person(detail.row.customer_name)}</small></button>
              {detail.row.beneficiary_id !== "NONE" && <button className="link" onClick={() => router.push(copilotUrl("beneficiary", detail.row.beneficiary_id))}>{detail.row.beneficiary_id}<small>{person(detail.row.beneficiary_name)}</small></button>}
              {detail.row.device_id !== "NONE" && <button className="link" onClick={() => router.push(copilotUrl("device", detail.row.device_id))}>{detail.row.device_id}<small>{detail.row.device_os}</small></button>}
            </div>
            <button className="btn" onClick={() => open(id!)}>See all details</button></>}
          <button className="btn quiet" onClick={() => router.push("/copilot")}>Close this {type}</button>
        </div> : <p className="muted">Nothing is open. Choose an alert below, or ask about any ID or name.</p>}
        <h3>Most urgent alerts</h3>
        <div className="pick">{queue?.rows.slice(0, 12).map((r: Row) => <button key={r.transaction_id} className={r.transaction_id === id ? "on" : ""} onClick={() => router.push(copilotUrl("transaction", r.transaction_id))}><b>{r.alert_score}</b><span>{person(r.customer_name)}<small>{nice(r.alert_primary_pattern)}, {usd(r.amount_usd_equiv)}</small></span></button>)}</div>
      </aside>

      <section className="cop-chat">
        <div className="msgs" ref={list} aria-live="polite">
          {!msgs.length && <div className="hello"><h2>{subject ? `Ask about this ${type}` : "What do you want to investigate?"}</h2><p>Every answer shows its evidence, its counter-evidence and what is still unknown.{health && !health.ai.ready ? " AI writing is off because there is no Groq key. Answers are written by rules from the same evidence." : ""}</p><div className="starters">{starters.map((s) => <button key={s} onClick={() => send(s, subject)}>{s}</button>)}</div></div>}
          {msgs.map((m) => (
            <article key={m.id}>
              <p className="q">{m.q}</p>
              {!m.a && !m.error && <div className="a"><span className="spin" />Collecting evidence</div>}
              {m.error && <div className="notice error"><span>{m.error}</span><button className="btn" onClick={() => send(m.q, subject)}>Try again</button></div>}
              {m.a && <div className={`a ${sel === m.id ? "sel" : ""}`} onClick={() => setSel(m.id)}>
                {m.a.subject && <p className="about">About {m.a.subject.type} {m.a.subject.id}, {person(m.a.subject.name)}</p>}
                <p className="ans">{m.a.answer}</p>
                {m.a.candidates.length > 0 && <div className="starters">{m.a.candidates.map((c) => <button key={c.id} onClick={() => { router.push(copilotUrl(c.type, c.id)); send(`Tell me about ${c.id}`, null); }}>{c.name ? `${person(c.name)}, ` : ""}{c.id}</button>)}</div>}
                {m.a.reasoning.length > 0 && m.a.intent !== "portfolio" && <ul className="why">{m.a.reasoning.map((p, i) => <li key={i}>{p.text} {p.evidence.map((e) => <button key={e} className="cite" onClick={(ev) => { ev.stopPropagation(); show(e, m.id); }} aria-label={`Show evidence ${e}`}>{e}</button>)}</li>)}</ul>}
                {m.a.table && <div className="scroll"><table><caption>{m.a.table.title}</caption><thead><tr>{m.a.table.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead><tbody>{m.a.table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{cell(c)}</td>)}</tr>)}</tbody></table></div>}
                {m.a.timeline.length > 1 && m.a.intent === "summary" && <Timeline events={m.a.timeline} open={open} />}
                {m.a.report && <Report text={m.a.report} id={m.a.subject?.id ?? "case"} />}
                <p className={`by ${m.a.guard.status}`}>{m.a.source === "ai" ? `Written by AI (${m.a.model}). ` : ""}{m.a.guard.detail}</p>
              </div>}
              {m.a && m.id === msgs[msgs.length - 1].id && <div className="starters small">{m.a.followups.map((s) => <button key={s} disabled={busy} onClick={() => send(s, subject ?? (m.a!.subject ? m.a!.subject : null))}>{s}</button>)}</div>}
            </article>))}
        </div>
        <form className="ask" onSubmit={(e) => { e.preventDefault(); send(text, subject ?? ([...msgs].reverse().find((m) => m.a?.subject)?.a?.subject ?? null)); }}>
          {msgs.length > 0 && <button type="button" className="btn quiet" title="Start again" aria-label="Start a new conversation" onClick={() => { setMsgs([]); setSel(null); }}><Plus size={18} /></button>}
          <input id="ask" value={text} onChange={(e) => setText(e.target.value)} maxLength={600} placeholder={subject ? `Ask about ${id}` : "Ask about an ID, a name or the whole bank"} aria-label="Your question" autoComplete="off" />
          <button className="btn main" disabled={busy || !text.trim()} aria-label="Send"><ArrowUp size={18} /></button>
        </form>
      </section>

      <aside className="cop-ev">
        <h2>Evidence</h2>
        {!cur?.sections.length && <p className="muted">The evidence for each answer appears here, in seven parts: facts, metrics, rules, support, counter-evidence, gaps and next action.</p>}
        {cur && cur.sections.length > 0 && <>
          {cur.strength && <div className={`strength ${cur.strength.level.toLowerCase()}`}><b>{cur.strength.level} evidence</b><small>{cur.strength.why}</small></div>}
          {cur.sections.map((s) => <details key={s.key} open={s.items.length > 0} className={s.key}><summary>{s.title}<em>{s.items.length}</em></summary>
            {s.items.map((e) => <div key={e.id} id={`ev-${e.id}`} className={`ev ${hot === e.id ? "hot" : ""}`}><p><b>{e.id}</b>{e.title && <strong>{/^[A-Z_]{5,}$/.test(e.title) ? nice(e.title) : e.title}</strong>} {e.text}</p><div><span className={`kind ${e.kind.toLowerCase()}`}>{KINDS[e.kind]}</span>{e.refs.filter((r) => refId(r)).slice(0, 4).map((r) => <button key={r} className="link" onClick={refId(r)!}>{r}</button>)}</div></div>)}
            {!s.items.length && <p className="muted">None found in the data.</p>}</details>)}
          {cur.sql && <details><summary>Database query</summary><pre>{cur.sql}</pre></details>}
        </>}
        {cur && <details open><summary>How this answer was made</summary><ol className="trace">{cur.trace.map((t, i) => <li key={i}><b>{t.step}</b><small>{t.detail}</small><span className="kind">{LAYER[t.layer]}, {t.ms} ms</span></li>)}</ol></details>}
      </aside>
    </div>
  );
}
export default function Page() { return <Suspense><Copilot /></Suspense>; }
