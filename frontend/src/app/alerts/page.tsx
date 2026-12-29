"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useApp } from "@/components/Shell";
import { Empty, Pager, Pick, Severity, State } from "@/components/ui";
import { nice, person, query, short, time, useApi, usd, type Row } from "@/lib/api";

function Alerts() {
  const url = useSearchParams();
  const { qs, open, options } = useApp();
  const [f, setF] = useState({ search: url.get("search") ?? "", severity: url.get("severity") ?? "", pattern: url.get("pattern") ?? "", queue: url.get("queue") ?? "", case_status: "", escalated: url.get("escalated") ?? "", open_only: url.get("open") ? "true" : "", sort: url.get("sort") ?? "priority" });
  const [page, setPage] = useState(1);
  const set = (k: keyof typeof f) => (v: string) => { setF((x) => ({ ...x, [k]: v })); setPage(1); };
  useEffect(() => setPage(1), [qs]);
  const { data: d, error, loading, retry } = useApi<Row>(`/api/alerts?${query({ ...f, page })}&${qs}`);
  return (
    <>
      <h1 className="page-title">Alert operations</h1>
      <p className="lead">{d ? `${d.total} alerts match, with ${short(d.exposure)} potential exposure.` : "Loading alerts."} Select a row to see why it was flagged.</p>
      <div className="toolbar">
        <label className="field grow"><span>Search</span><input id="alert-search" value={f.search} onChange={(e) => set("search")(e.target.value)} placeholder="ID, customer, beneficiary, device" /></label>
        <Pick label="Severity" value={f.severity} set={set("severity")} options={["CRITICAL", "HIGH", "MEDIUM", "LOW", "CONTROL"]} />
        <Pick label="Pattern" value={f.pattern} set={set("pattern")} options={options?.pattern ?? []} />
        <Pick label="Queue" value={f.queue} set={set("queue")} options={options?.queue ?? []} />
        <Pick label="Case" value={f.case_status} set={set("case_status")} options={options?.case_status ?? []} />
        <label className="field"><span>Escalation</span><select value={f.escalated} onChange={(e) => set("escalated")(e.target.value)}><option value="">All</option><option value="yes">Needed</option><option value="no">Not needed</option></select></label>
        <label className="field"><span>Sort by</span><select value={f.sort} onChange={(e) => set("sort")(e.target.value)}><option value="priority">Priority</option><option value="score">Score</option><option value="exposure">Exposure</option><option value="amount">Amount</option><option value="newest">Newest</option></select></label>
        <label className="check"><input type="checkbox" checked={!!f.open_only} onChange={(e) => set("open_only")(e.target.checked ? "true" : "")} />Open cases only</label>
      </div>
      <State error={error} retry={retry} loading={loading && !d} />
      {d && <section className={`panel flush ${loading ? "dim" : ""}`}><div className="scroll"><table>
        <thead><tr><th>Severity</th><th className="r">Score</th><th>Alert</th><th>Customer</th><th className="r">Amount</th><th>Channel</th><th>Pattern and rules</th><th>Case</th><th>Queue</th><th>Escalation</th></tr></thead>
        <tbody>{d.rows.map((r: Row) => (
          <tr key={r.transaction_id} className="click" onClick={() => open(r.transaction_id)}>
            <td><Severity level={r.alert_severity} control={r.control_only} /></td><td className="r"><b>{r.alert_score}</b></td>
            <td><button className="link" onClick={(e) => { e.stopPropagation(); open(r.transaction_id); }}>{r.transaction_id}</button><small>{time(r.ts)}</small></td>
            <td>{person(r.customer_name)}<small>{r.customer_id}, {nice(r.customer_segment)}</small></td><td className="r">{usd(r.amount_usd_equiv)}<small>{nice(r.transaction_status)}</small></td><td>{nice(r.channel)}</td>
            <td>{nice(r.alert_primary_pattern)}<small className="codes">{r.alert_reason_codes.replaceAll("|", " ")}</small></td><td>{nice(r.case_status)}<small className="nw">{r.case_id === "NONE" ? "" : r.case_id}</small></td><td>{nice(r.analyst_queue)}</td><td>{r.escalation_required_flag ? nice(r.escalation_tier) : "Not needed"}</td>
          </tr>))}</tbody></table>{!d.rows.length && <Empty>No alerts match. Remove a filter and try again.</Empty>}</div>
        <Pager page={page} pages={d.pages} total={d.total} go={setPage} /></section>}
    </>
  );
}
export default function Page() { return <Suspense><Alerts /></Suspense>; }
