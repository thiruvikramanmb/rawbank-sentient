"use client";
import { MessagesSquare, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { COUNTRY, day, nice, person, time, useApi, usd, type Evidence, type Event, type Row } from "@/lib/api";
import { copilotUrl, Severity, State } from "./ui";

/** The four rules with the most points. FR-02 already includes FR-01. */
const strongest = (rules: Evidence[]) => rules.filter((e) => e.weight && !(e.code === "FR-01" && rules.some((r) => r.code === "FR-02"))).sort((a, b) => b.weight! - a.weight!).slice(0, 4);
const yes = (v: unknown) => (v == null ? "Not recorded" : v ? "Yes" : "No");

export function Timeline({ events, open }: { events: Event[]; open?: (id: string) => void }) {
  return (
    <ol className="timeline">
      {events.map((e, i) => (
        <li key={i} className={e.kind}><time>{time(e.ts)}</time>
          <div>{e.id && open && e.kind !== "current" ? <button className="link" onClick={() => open(e.id!)}>{e.label}</button> : <b>{e.label}</b>}<small>{e.detail}</small></div>
        </li>
      ))}
    </ol>
  );
}

function Facts({ title, rows }: { title: string; rows: [string, React.ReactNode][] }) {
  return <div className="facts"><h4>{title}</h4><dl>{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></div>;
}

/** The investigation panel: everything about one transaction. */
export default function Drawer({ id, close, open }: { id: string; close: () => void; open: (id: string) => void }) {
  const { data: d, error, loading, retry } = useApi<Row>(`/api/transactions/${id}`);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    box.current?.focus();
    const key = (e: KeyboardEvent) => e.key === "Escape" && close();
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("keydown", key); before?.focus(); };
  }, [close]);
  useEffect(() => { box.current?.scrollTo(0, 0); }, [id]);
  const r: Row | null = d && d.row.transaction_id === id ? d.row : null;
  const ev: Evidence[] = d?.evidence ?? [];
  const get = (s: string) => ev.filter((e) => e.section === s);
  const scored = ev.filter((e) => e.code && e.weight !== 0);
  const control = ev.filter((e) => e.code?.startsWith("CTL"));
  const link = (type: string, value: string, text = value) => (value === "NONE" ? "None" : <Link className="link" href={copilotUrl(type, value)}>{text}</Link>);

  return (
    <div className="veil" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={`Transaction ${id}`} tabIndex={-1} ref={box}>
        <button className="close" onClick={close} aria-label="Close"><X size={20} /></button>
        <State error={error} retry={retry} loading={loading && !r} />
        {r && d && <>
          <header className="d-head">
            <p>{r.transaction_id}, {time(r.event_timestamp_local)}</p>
            <h2>{usd(r.amount_usd_equiv, 2)} <span>{nice(r.channel_action)}</span></h2>
            <div className="row"><Severity level={r.alert_severity} control={d.control_only} /><span className="chip">{nice(r.transaction_status)}</span>{r.case_id !== "NONE" && <span className="chip">{r.case_id}, {nice(r.case_status).toLowerCase()}</span>}<span className="chip">{nice(r.analyst_queue)} queue</span></div>
            <p className="verdict">{d.conclusion}</p>
            <p className="muted">Evidence strength: <b>{d.strength.level}</b>. {d.strength.why}</p>
            <Link className="btn main" href={copilotUrl("transaction", id)}><MessagesSquare size={17} />Investigate in the Copilot</Link>
          </header>

          <section><h3>Why the score is {d.score} of 100</h3>
            {scored.length ? <ul className="score">{scored.map((e) => <li key={e.id} className={e.weight! < 0 ? "minus" : ""}><b>{e.weight! > 0 ? "+" : "−"}{Math.abs(e.weight!)}</b><div><strong>{e.code}</strong> {e.text}</div></li>)}</ul> : <p className="muted">No fraud rule or counter-rule applies.</p>}
            {control.map((e) => <div key={e.id} className="notice control">{e.text}</div>)}
          </section>

          <section className="two">
            <div><h3>Supports the suspicion</h3><ul className="plain">{[...strongest(get("rules")), ...get("support")].map((e) => <li key={e.id}>{e.text}</li>)}{!get("rules").length && !get("support").length && <li className="muted">Nothing found.</li>}</ul></div>
            <div><h3>Weakens the suspicion</h3><ul className="plain">{get("counter").map((e) => <li key={e.id}>{e.text}</li>)}{!get("counter").length && <li className="muted">Nothing found.</li>}</ul></div>
          </section>

          <section><h3>Amounts in the last 90 days</h3>
            <div className="chart-sm"><ResponsiveContainer width="100%" height={170}>
              <BarChart data={d.history} margin={{ top: 14, right: 4, left: 0, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke="#E4E3DE" /><XAxis dataKey="ts" tickFormatter={day} minTickGap={40} tickLine={false} axisLine={{ stroke: "#C9C7BF" }} />
                <YAxis width={58} tickFormatter={(v) => usd(v)} tickLine={false} axisLine={false} />
                <Tooltip cursor={{ fill: "#F1F0EB" }} formatter={(v) => [usd(Number(v), 2), "Amount"]} labelFormatter={(l) => time(String(l))} />
                {r.customer_median_txn_usd_90d > 0 && <ReferenceLine y={r.customer_median_txn_usd_90d} stroke="#5E5C55" strokeWidth={1.5} strokeDasharray="6 4" />}
                <Bar dataKey="usd" maxBarSize={14} radius={[3, 3, 0, 0]} isAnimationActive={false}>{d.history.map((h: Row) => <Cell key={h.id} fill={h.current ? "#B3141B" : "#A9A69B"} />)}</Bar>
              </BarChart></ResponsiveContainer></div>
            <p className="muted">Red is this transaction.{r.customer_median_txn_usd_90d > 0 ? ` The dashed line is the median, ${usd(r.customer_median_txn_usd_90d, 2)}.` : " There is not enough history for a median."}</p>
          </section>

          <section><h3>24 hours before, 2 hours after</h3><Timeline events={d.timeline} open={open} /></section>

          <section className="fact-grid">
            <Facts title="Customer" rows={[["Name", link("customer", r.customer_id, person(r.customer_name))], ["Segment", nice(r.customer_segment)], ["Home", r.home_city ? nice(r.home_city) : COUNTRY[r.home_country]], ["With the bank", `${(r.relationship_tenure_days / 365).toFixed(1)} years`], ["KYC risk band", nice(r.kyc_risk_band)], ["Monthly inflow", usd(r.monthly_inflow_usd_equiv)], ["Activity", `${d.customer_totals.txns} transactions, ${d.customer_totals.alerts} alerts`]]} />
            <Facts title="Account and product" rows={[["Account", r.account_id], ["Type", `${nice(r.account_type)}, ${r.account_currency}`], ["Package", nice(r.product_package)], ["Card", nice(r.card_product)], ["Balance before", usd(r.available_balance_before_usd, 2)], ["Balance after", usd(r.available_balance_after_usd, 2)]]} />
            <Facts title="Transaction" rows={[["Original amount", `${r.currency} ${r.amount.toLocaleString("en-US")}`], ["Channel", nice(r.channel)], ["Rail", nice(r.payment_rail)], ["Memo", r.narration], ["Failure reason", nice(r.failure_reason)], ["Recurring", yes(r.recurring_or_scheduled_flag)], ["Approvals", r.approvals_required ? `${r.approvals_completed} of ${r.approvals_required}` : "Not needed"]]} />
            <Facts title="Beneficiary or merchant" rows={r.beneficiary_id !== "NONE" ? [["Name", link("beneficiary", r.beneficiary_id, person(r.beneficiary_name))], ["Relationship", nice(r.beneficiary_relationship)], ["Known for", `${r.beneficiary_age_days} days`], ["Earlier payments", r.beneficiary_prior_txn_count], ["Senders in 30 days", r.beneficiary_distinct_sender_count_30d]] : [["Merchant", r.merchant_id === "NONE" ? "None" : person(r.merchant_name)], ["Category", nice(r.merchant_category)], ["Card entry", nice(r.card_entry_mode)], ["Terminal", r.touchpoint_id]]} />
            <Facts title="Device and login" rows={[["Device", link("device", r.device_id)], ["System", r.device_os === "NONE" ? "Not recorded" : r.device_os], ["Trusted", yes(r.device_trusted_flag)], ["First seen", r.device_first_seen_days == null ? "Not recorded" : `${r.device_first_seen_days} days ago`], ["Accounts in 30 days", r.device_accounts_seen_30d ?? "Not recorded"], ["Failed logins", r.login_failures_30m ?? "Not recorded"], ["Password reset", r.password_reset_hours_ago == null ? "None recorded" : `${r.password_reset_hours_ago} hours before`], ["SIM change", r.sim_swap_days_ago == null ? "None recorded" : `${r.sim_swap_days_ago} days before`]]} />
            <Facts title="Location" rows={[["Place", r.origin_country === "CD" ? nice(r.txn_city) : COUNTRY[r.origin_country]], ["Destination", COUNTRY[r.destination_country]], ["Distance from home", `${Math.round(r.geo_distance_from_home_km).toLocaleString("en-US")} km`], ["Previous place", nice(r.previous_txn_city)], ["Impossible travel", yes(r.impossible_travel_flag)], ["IP country", COUNTRY[r.ip_country] ?? "Not recorded"], ["VPN or proxy", yes(r.vpn_proxy_flag)]]} />
          </section>

          <section><h3>What is still unknown</h3><ul className="plain">{get("gaps").map((e) => <li key={e.id}>{e.text}</li>)}{!get("gaps").length && <li className="muted">No gaps found.</li>}</ul></section>

          {(["beneficiary", "device", "case"] as const).map((k) => d.related[k].length > 0 && (
            <section key={k}><h3>{{ beneficiary: "Other customers who paid this beneficiary", device: "Other customers on this device", case: "Same case" }[k]}</h3>
              <div className="scroll"><table><tbody>{d.related[k].map((x: Row) => <tr key={x.transaction_id} className="click" onClick={() => open(x.transaction_id)}><td><button className="link" onClick={(e) => { e.stopPropagation(); open(x.transaction_id); }}>{x.transaction_id}</button></td><td>{time(x.ts)}</td><td>{person(x.customer_name)}</td><td className="r">{usd(x.usd)}</td><td className="r">{x.score}</td></tr>)}</tbody></table></div>
            </section>))}
        </>}
      </aside>
    </div>
  );
}
