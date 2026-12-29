"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useApp } from "@/components/Shell";
import { Empty, Pager, Pick, Severity, State } from "@/components/ui";
import { COUNTRY, nice, num, person, query, time, useApi, usd, type Row } from "@/lib/api";

function Transactions() {
  const url = useSearchParams();
  const found = url.get("search") ?? "";
  const { qs, open, options } = useApp();
  const [f, setF] = useState({ search: found, status: "", type: "", flagged: "", sort: url.get("sort") ?? "newest" });
  const [page, setPage] = useState(1);
  const set = (k: keyof typeof f) => (v: string) => { setF((x) => ({ ...x, [k]: v })); setPage(1); };
  useEffect(() => { setF((x) => ({ ...x, search: found })); setPage(1); }, [found]);
  useEffect(() => setPage(1), [qs]);
  const { data: d, error, loading, retry } = useApi<Row>(`/api/transactions?${query({ ...f, page })}&${qs}`);
  return (
    <>
      <h1 className="page-title">Transactions</h1>
      <p className="lead">{d ? `${num(d.total)} transactions match.` : "Loading transactions."} Select a row to see all details.</p>
      <div className="toolbar">
        <label className="field grow"><span>Search</span><input id="txn-search" value={f.search} onChange={(e) => set("search")(e.target.value)} placeholder="ID, customer, beneficiary, device" /></label>
        <Pick label="Type" value={f.type} set={set("type")} options={options?.type ?? []} />
        <Pick label="Status" value={f.status} set={set("status")} options={options?.status ?? []} />
        <label className="field"><span>Alert</span><select value={f.flagged} onChange={(e) => set("flagged")(e.target.value)}><option value="">All</option><option value="yes">With alert</option><option value="no">No alert</option></select></label>
        <label className="field"><span>Sort by</span><select value={f.sort} onChange={(e) => set("sort")(e.target.value)}><option value="newest">Newest</option><option value="oldest">Oldest</option><option value="amount">Amount</option><option value="score">Score</option></select></label>
      </div>
      <State error={error} retry={retry} loading={loading && !d} />
      {d && <section className={`panel flush ${loading ? "dim" : ""}`}><div className="scroll"><table>
        <thead><tr><th>Transaction</th><th>Customer</th><th>Type</th><th className="r">Amount</th><th className="r">Against median</th><th>Beneficiary</th><th>Place</th><th>Status</th><th>Alert</th></tr></thead>
        <tbody>{d.rows.map((r: Row) => (
          <tr key={r.transaction_id} className="click" onClick={() => open(r.transaction_id)}>
            <td><button className="link" onClick={(e) => { e.stopPropagation(); open(r.transaction_id); }}>{r.transaction_id}</button><small>{time(r.ts)}</small></td><td>{person(r.customer_name)}<small>{r.customer_id}</small></td>
            <td>{nice(r.transaction_type)}<small>{nice(r.channel)}</small></td><td className="r">{r.direction === "CREDIT" ? "+" : ""}{usd(r.amount_usd_equiv, 2)}<small>{r.currency} {r.amount.toLocaleString("en-US")}</small></td>
            <td className="r">{r.amount_to_median_ratio.toFixed(1)}x</td><td>{r.beneficiary_id === "NONE" ? "None" : person(r.beneficiary_name)}<small>{r.beneficiary_id === "NONE" ? "" : r.beneficiary_id}</small></td>
            <td>{r.origin_country === "CD" ? nice(r.txn_city) : COUNTRY[r.origin_country]}</td><td>{nice(r.transaction_status)}</td><td><Severity level={r.alert_id === "NONE" ? "NONE" : r.alert_severity} control={r.control_only} /></td>
          </tr>))}</tbody></table>{!d.rows.length && <Empty>No transactions match. Remove a filter and try again.</Empty>}</div>
        <Pager page={page} pages={d.pages} total={d.total} go={setPage} /></section>}
    </>
  );
}
export default function Page() { return <Suspense><Transactions /></Suspense>; }
