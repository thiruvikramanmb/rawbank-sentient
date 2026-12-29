"use client";
import { useState } from "react";
import { Empty, Investigate, Pager, State } from "@/components/ui";
import { COUNTRY, nice, person, query, short, useApi, type Row } from "@/lib/api";

const TABS = { customers: ["Customers", "Accounts", "Devices"], beneficiaries: ["Beneficiaries", "Senders", "Senders, 30 days"], devices: ["Devices", "Accounts", "Accounts, 30 days"] } as const;
type Kind = keyof typeof TABS;

export default function Entities() {
  const [kind, setKind] = useState<Kind>("customers");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const { data: d, error, loading, retry } = useApi<Row>(`/api/entities/${kind}?${query({ search, page })}`);
  const type = { customers: "customer", beneficiaries: "beneficiary", devices: "device" }[kind];
  return (
    <>
      <h1 className="page-title">Entities</h1>
      <p className="lead">Every customer, beneficiary and device in the data. Select one to investigate it.</p>
      <div className="toolbar">
        <div className="seg">{(Object.keys(TABS) as Kind[]).map((k) => <button key={k} className={k === kind ? "on" : ""} onClick={() => { setKind(k); setPage(1); }}>{TABS[k][0]}</button>)}</div>
        <label className="field grow"><span>Search</span><input id="entity-search" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Name or ID" /></label>
      </div>
      <State error={error} retry={retry} loading={loading && !d} />
      {d && <section className={`panel flush ${loading ? "dim" : ""}`}><div className="scroll"><table>
        <thead><tr><th>{TABS[kind][0].replace(/ies$/, "y").replace(/s$/, "")}</th><th>Kind</th><th>Place</th><th className="r">{TABS[kind][1]}</th><th className="r">{TABS[kind][2]}</th><th className="r">Transactions</th><th className="r">Value</th><th className="r">Alerts</th><th className="r">Highest score</th></tr></thead>
        <tbody>{d.rows.map((r: Row) => <tr key={r.id}><td><Investigate type={type} id={r.id}>{kind === "devices" ? r.id : person(r.name)}</Investigate><small>{kind === "devices" ? r.name : r.id}</small></td><td>{nice(r.detail)}</td><td>{COUNTRY[r.place] ?? nice(r.place)}</td><td className="r">{r.links}</td><td className="r">{r.extra}</td><td className="r">{r.txns}</td><td className="r">{short(r.total_usd)}</td><td className="r">{r.alerts}</td><td className="r"><b>{r.max_score}</b></td></tr>)}</tbody></table>{!d.rows.length && <Empty>Nothing matches this search.</Empty>}</div>
        <Pager page={page} pages={d.pages} total={d.total} go={setPage} /></section>}
    </>
  );
}
