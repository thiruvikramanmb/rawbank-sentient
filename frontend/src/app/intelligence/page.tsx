"use client";
import { useRouter } from "next/navigation";
import { useApp } from "@/components/Shell";
import { Bars, Empty, Investigate, Panel, State } from "@/components/ui";
import { COUNTRY, day, nice, num, person, short, useApi, type Row } from "@/lib/api";

export default function Intelligence() {
  const { qs, open } = useApp();
  const router = useRouter();
  const { data: d, error, loading, retry } = useApi<Row>(`/api/intelligence?${qs}`);
  if (!d) return <State error={error} retry={retry} loading={loading} />;
  return (
    <>
      <h1 className="page-title">Fraud intelligence</h1>
      <p className="lead">Who and what connects the alerts. Select a name to open it in the Copilot.</p>
      <Panel title="Customers to review" note="Sorted by highest score and number of alerts.">
        <div className="scroll"><table><thead><tr><th>Customer</th><th>Segment</th><th className="r">Transactions</th><th className="r">Alerts</th><th className="r">Highest score</th><th className="r">Exposure</th></tr></thead>
          <tbody>{d.customers.map((c: Row) => <tr key={c.customer_id}><td><Investigate type="customer" id={c.customer_id}>{person(c.name)}</Investigate><small>{c.customer_id}</small></td><td>{nice(c.segment)}</td><td className="r">{c.txns}</td><td className="r">{c.alerts}</td><td className="r"><b>{c.max_score}</b></td><td className="r">{short(c.exposure)}</td></tr>)}</tbody></table>{!d.customers.length && <Empty>No customers match these filters.</Empty>}</div>
      </Panel>
      <div className="grid g-2">
        <Panel title="Beneficiaries with many senders" note="Rule FR-14 fires at 5 different senders in 30 days. Shops and billers are left out.">
          <div className="scroll"><table><thead><tr><th>Beneficiary</th><th className="r">Senders, 30 days</th><th className="r">Received</th><th className="r">Alerts</th></tr></thead>
            <tbody>{d.beneficiaries.map((b: Row) => <tr key={b.beneficiary_id}><td><Investigate type="beneficiary" id={b.beneficiary_id}>{person(b.name)}</Investigate><small>{b.beneficiary_id}, {nice(b.type).toLowerCase()}</small></td><td className="r"><b className={b.senders_30d >= 5 ? "over" : ""}>{b.senders_30d}</b></td><td className="r">{short(b.received)}</td><td className="r">{b.alerts} of {b.txns}</td></tr>)}</tbody></table></div>
        </Panel>
        <Panel title="Shared and risky devices" note="Rule FR-13 fires at 3 accounts in 30 days.">
          <div className="scroll"><table><thead><tr><th>Device</th><th className="r">Customers</th><th className="r">Accounts, 30 days</th><th>Trust</th><th className="r">Alerts</th></tr></thead>
            <tbody>{d.devices.map((b: Row) => <tr key={b.device_id}><td><Investigate type="device" id={b.device_id} /><small>{nice(b.type)}</small></td><td className="r">{b.customers}</td><td className="r"><b className={b.accounts_30d >= 3 ? "over" : ""}>{b.accounts_30d}</b></td><td>{b.untrusted ? "Not trusted" : "Trusted"}</td><td className="r">{b.alerts} of {b.txns}</td></tr>)}</tbody></table></div>
        </Panel>
        <Panel title="Fast bursts" note="3 or more transactions in 10 minutes.">
          <div className="scroll"><table><thead><tr><th>Customer</th><th>Date</th><th className="r">In 10 minutes</th><th className="r">Sent in 1 hour</th></tr></thead>
            <tbody>{d.velocity.map((v: Row) => <tr key={v.transaction_id} className="click" onClick={() => open(v.transaction_id)}><td><button className="link">{person(v.name)}</button></td><td>{day(v.day)}</td><td className="r"><b className={v.max_10m >= 4 ? "over" : ""}>{v.max_10m}</b></td><td className="r">{short(v.out_1h)}</td></tr>)}</tbody></table>{!d.velocity.length && <Empty>No bursts match these filters.</Empty>}</div>
        </Panel>
        <Panel title="Impossible travel" note="The customer would need to move faster than a plane.">
          <div className="scroll"><table><thead><tr><th>Customer</th><th>From</th><th>To</th><th className="r">Minutes</th></tr></thead>
            <tbody>{d.travel.map((v: Row) => <tr key={v.transaction_id} className="click" onClick={() => open(v.transaction_id)}><td><button className="link">{person(v.customer_name)}</button></td><td>{nice(v.previous_txn_city)}</td><td>{v.origin_country === "CD" ? nice(v.txn_city) : COUNTRY[v.origin_country]}</td><td className="r">{Math.round(v.minutes_since_prev_txn)}</td></tr>)}</tbody></table>{!d.travel.length && <Empty>No cases match these filters.</Empty>}</div>
        </Panel>
        <Panel title="Cross-border activity" note="By the country outside DR Congo.">
          <div className="scroll"><table><thead><tr><th>Country</th><th className="r">Transactions</th><th className="r">Value</th><th className="r">Alerts</th><th className="r">Exposure</th></tr></thead>
            <tbody>{d.cross_border.map((c: Row) => <tr key={c.country}><td>{COUNTRY[c.country]}</td><td className="r">{num(c.txns)}</td><td className="r">{short(c.total_usd)}</td><td className="r">{c.alerts}</td><td className="r">{short(c.exposure)}</td></tr>)}</tbody></table></div>
        </Panel>
        <Panel title="Rules that fire most"><Bars rows={d.rules.slice(0, 10).map((r: Row) => ({ key: r.code, label: `${r.code} ${d.rule_names[r.code]}`, value: r.hits }))} /></Panel>
        <Panel title="Work by queue">
          <div className="scroll"><table><thead><tr><th>Queue</th><th className="r">Alerts</th><th className="r">Open cases</th><th className="r">Exposure</th></tr></thead>
            <tbody>{d.queues.map((c: Row) => <tr key={c.queue} className="click" onClick={() => router.push(`/alerts?queue=${c.queue}`)}><td><button className="link">{nice(c.queue)}</button></td><td className="r">{c.alerts}</td><td className="r">{c.open_cases}</td><td className="r">{short(c.exposure)}</td></tr>)}</tbody></table></div>
        </Panel>
        <Panel title="Human decisions" note="Set by people on cases. The AI never sets these."><Bars rows={d.disposition.map((r: Row) => ({ key: r.disposition, label: nice(r.disposition), value: r.cases }))} /></Panel>
      </div>
    </>
  );
}
