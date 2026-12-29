"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import CongoMap from "@/components/CongoMap";
import { useApp } from "@/components/Shell";
import { Bars, Panel, Severity, State } from "@/components/ui";
import { COUNTRY, day, nice, num, pct, person, short, useApi, usd, type Row } from "@/lib/api";

const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

/** Group days into weeks so that the bars are easy to read. */
function weekly(rows: Row[]) {
  const out: Row[] = [];
  rows.forEach((r) => {
    const t = Date.parse(r.day + "T00:00:00Z");
    const monday = new Date(t - ((new Date(t).getUTCDay() + 6) % 7) * 864e5).toISOString().slice(0, 10);
    let w = out.find((x) => x.day === monday);
    if (!w) out.push((w = { day: monday, critical: 0, high: 0, other: 0, alerts: 0, txns: 0, exposure: 0 }));
    for (const k of ["critical", "high", "other", "alerts", "txns", "exposure"]) w[k] += r[k] ?? 0;
  });
  return out;
}

function Heat({ rows }: { rows: Row[] }) {
  const get = (d: number, h: number) => rows.filter((r) => r.dow === d && Math.floor(r.hour / 2) === h).reduce((s, r) => ({ a: s.a + r.alerts, t: s.t + r.txns }), { a: 0, t: 0 });
  const cells = [1, 2, 3, 4, 5, 6, 0].map((d) => ({ d, c: Array.from({ length: 12 }, (_, h) => get(d, h)) }));
  const max = Math.max(1, ...cells.flatMap((x) => x.c.map((c) => c.a)));
  return (
    <div className="heat" role="table" aria-label="Alerts by day and time">
      <div role="row"><span />{Array.from({ length: 12 }, (_, h) => <em key={h} role="columnheader">{h % 2 ? "" : `${h * 2}:00`}</em>)}</div>
      {cells.map(({ d, c }) => <div key={d} role="row"><span role="rowheader">{DAYS[d].slice(0, 3)}</span>{c.map((x, h) => (
        <i key={h} role="cell" title={`${DAYS[d]} ${h * 2}:00 to ${h * 2 + 2}:00: ${x.a} alerts in ${x.t} transactions`} aria-label={`${x.a} alerts`} style={{ background: x.a ? `color-mix(in oklab, #B3141B ${12 + 88 * (x.a / max)}%, #fff)` : undefined }} />))}</div>)}
    </div>
  );
}

export default function CommandCentre() {
  const { qs, open, setFilter } = useApp();
  const router = useRouter();
  const [by, setBy] = useState<"alerts" | "exposure">("alerts");
  const { data: d, error, loading, retry } = useApi<Row>(`/api/overview?${qs}`);
  if (!d) return <State error={error} retry={retry} loading={loading} />;
  const k = d.kpis;
  const diff = k.alerts_7d - k.alerts_prev_7d;
  const weeks = weekly(d.trend);
  const go = (params: string) => router.push(`/alerts?${params}`);
  return (
    <>
      <State error={error} retry={retry} loading={false} />
      <section className={`hero ${loading ? "dim" : ""}`}>
        <div className="hero-text">
          <h1>{num(k.open_cases)} open cases, {short(k.open_exposure)} at risk</h1>
          <p>{num(k.alerts)} of {num(k.txns)} transactions need attention. In the last 7 days there were {num(k.alerts_7d)} alerts, {diff === 0 ? "the same as" : `${Math.abs(diff)} ${diff > 0 ? "more" : "fewer"} than`} in the 7 days before.</p>
          <div className="kpis">
            <button onClick={() => router.push("/transactions")}><span>Transactions</span><b>{num(k.txns)}</b></button>
            <button onClick={() => router.push("/transactions?sort=amount")}><span>Value</span><b>{short(k.total_usd)}</b></button>
            <button onClick={() => go("")}><span>Alerts</span><b>{num(k.alerts)}</b></button>
            <div><span>Alert rate</span><b>{pct(k.alert_rate)}</b></div>
            <button onClick={() => go("severity=CRITICAL")}><span><i className="k critical" />Critical</span><b>{num(k.critical)}</b></button>
            <button onClick={() => go("severity=HIGH")}><span><i className="k high" />High</span><b>{num(k.high)}</b></button>
            <button onClick={() => go("severity=MEDIUM")}><span><i className="k medium" />Medium</span><b>{num(k.medium)}</b></button>
            <button onClick={() => go("severity=CONTROL")}><span><i className="k control" />Control only</span><b>{num(k.control_only)}</b></button>
            <button onClick={() => go("sort=exposure")}><span>Potential exposure</span><b>{short(k.exposure)}</b></button>
            <button onClick={() => go("escalated=yes")}><span>Escalations</span><b>{num(k.escalations)}</b></button>
          </div>
        </div>
        <CongoMap places={d.places} pick={(p) => setFilter("province", p)} />
      </section>

      <Panel title="Work on these first" note="The most urgent alert of each open case. Order: 70% risk score, 30% money at risk." right={<Link className="btn" href="/alerts?open=1">All open alerts</Link>}>
        <div className="scroll"><table>
          <thead><tr><th>Severity</th><th className="r">Score</th><th>Customer</th><th>Suspected pattern</th><th>Channel</th><th className="r">Amount</th><th>Case</th><th>Queue</th></tr></thead>
          <tbody>{d.queue.map((r: Row) => (
            <tr key={r.transaction_id} className="click" onClick={() => open(r.transaction_id)}>
              <td><Severity level={r.alert_severity} control={r.control_only} /></td><td className="r"><b>{r.alert_score}</b></td>
              <td><button className="link" onClick={(e) => { e.stopPropagation(); open(r.transaction_id); }}>{person(r.customer_name)}</button><small>{r.transaction_id}{r.case_alerts > 1 ? `, ${r.case_alerts} alerts in this case` : ""}</small></td>
              <td>{nice(r.alert_primary_pattern)}</td><td>{nice(r.channel)}</td><td className="r">{usd(r.amount_usd_equiv)}</td><td>{nice(r.case_status)}</td><td>{nice(r.analyst_queue)}</td>
            </tr>))}</tbody>
        </table>{!d.queue.length && <p className="empty">No open cases match these filters.</p>}</div>
      </Panel>

      <div className="grid g-3-2">
        <Panel title="Alerts per week" note="Weeks start on Monday. The first and last week can be shorter.">
          <ResponsiveContainer width="100%" height={270}>
            <BarChart data={weeks} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="#E4E3DE" /><XAxis dataKey="day" tickFormatter={day} tickLine={false} axisLine={{ stroke: "#C9C7BF" }} minTickGap={18} /><YAxis allowDecimals={false} tickLine={false} axisLine={false} />
              <Tooltip cursor={{ fill: "#F1F0EB" }} labelFormatter={(l) => `Week of ${day(String(l))}`} /><Legend iconType="circle" iconSize={9} itemSorter={null} />
              <Bar isAnimationActive={false} stackId="a" dataKey="critical" name="Critical" fill="#B3141B" stroke="#fff" strokeWidth={1.5} maxBarSize={24} />
              <Bar isAnimationActive={false} stackId="a" dataKey="high" name="High" fill="#E8730C" stroke="#fff" strokeWidth={1.5} maxBarSize={24} />
              <Bar isAnimationActive={false} stackId="a" dataKey="other" name="Medium, low and control" fill="#A9A69B" stroke="#fff" strokeWidth={1.5} maxBarSize={24} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>
        <Panel title="Suspected patterns" right={<div className="seg"><button className={by === "alerts" ? "on" : ""} onClick={() => setBy("alerts")}>Alerts</button><button className={by === "exposure" ? "on" : ""} onClick={() => setBy("exposure")}>Exposure</button></div>}>
          <Bars rows={[...d.patterns].sort((a: Row, b: Row) => b[by] - a[by]).map((p: Row) => ({ key: p.pattern, label: nice(p.pattern), value: p[by], tip: `${p.alerts} alerts, ${usd(p.exposure)} exposure` }))} format={by === "alerts" ? num : short} onPick={(p) => go(`pattern=${p}`)} />
        </Panel>
      </div>

      <div className="grid g-3-2">
        <Panel title="Channels" note="Which channels create the most alerts for their size?">
          <div className="scroll"><table><thead><tr><th>Channel</th><th className="r">Transactions</th><th className="r">Alerts</th><th>Alert rate</th><th className="r">Exposure</th></tr></thead>
            <tbody>{d.channels.map((c: Row) => <tr key={c.channel} className="click" onClick={() => setFilter("channel", c.channel)}><td><button className="link">{nice(c.channel)}</button></td><td className="r">{num(c.txns)}</td><td className="r">{num(c.alerts)}</td><td><span className="mini"><i style={{ width: `${Math.min(100, (c.rate / Math.max(0.01, ...d.channels.map((x: Row) => x.rate))) * 100)}%` }} /></span>{pct(c.rate)}</td><td className="r">{short(c.exposure)}</td></tr>)}</tbody></table></div>
        </Panel>
        <div className="stack">
          <Panel title="When alerts happen" note="Darker red means more alerts."><Heat rows={d.hours} /></Panel>
          <Panel title="Activity outside DR Congo"><Bars rows={d.abroad.slice(0, 5).map((c: Row) => ({ key: c.country, label: COUNTRY[c.country], value: c.alerts, tip: `${c.alerts} alerts in ${c.txns} transactions` }))} format={(n) => `${n}`} /></Panel>
        </div>
      </div>
    </>
  );
}
