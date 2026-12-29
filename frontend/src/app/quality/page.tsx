"use client";
import { CircleCheck, CircleX } from "lucide-react";
import { useApp } from "@/components/Shell";
import { Panel, State } from "@/components/ui";
import { num, useApi, type Row } from "@/lib/api";

const KIND: Record<string, [string, string]> = { FRAUD: ["Fraud rules", "Each rule adds points. A score of 35 or more creates an alert."], CONTROL: ["Product controls", "A broken limit needs a review. It is not proof of fraud, so it adds no points."], COUNTER: ["Counter-evidence", "Good signs take points away."] };

export default function Quality() {
  const { health } = useApp();
  const { data: d, error, loading, retry } = useApi<Row>("/api/quality");
  if (!d) return <State error={error} retry={retry} loading={loading} />;
  const groups = [...new Set<string>(d.checks.map((c: Row) => c.group))];
  const ok = d.checks.filter((c: Row) => c.passed).length;
  return (
    <>
      <h1 className="page-title">Data and rules</h1>
      <p className="lead">{ok} of {d.checks.length} data checks passed. The checks run again each time the backend starts.</p>
      {health && <Panel title="System">
        <dl className="sys"><div><dt>Data file</dt><dd>RAWBANK_SENTIENT_KB.csv, {num(health.rows)} rows, {health.columns} columns</dd></div><div><dt>File fingerprint (SHA-256)</dt><dd>{health.sha256.slice(0, 24)}</dd></div><div><dt>AI model</dt><dd>{health.ai.model}: {health.ai.ready ? "key found" : "no key, answers are written by rules"}{health.ai.last_error ? `. ${health.ai.last_error}` : ""}</dd></div><div><dt>Search by meaning</dt><dd>{health.search.detail}</dd></div></dl>
      </Panel>}
      <div className="grid g-2">{groups.map((g) => <Panel key={g} title={g}><ul className="checks">{d.checks.filter((c: Row) => c.group === g).map((c: Row) => <li key={c.name}>{c.passed ? <CircleCheck size={18} className="good" aria-label="Passed" /> : <CircleX size={18} className="bad" aria-label="Failed" />}<div>{c.name}<small>{c.detail}</small></div></li>)}</ul></Panel>)}</div>
      {Object.entries(KIND).map(([k, [title, note]]) => <Panel key={k} title={title} note={note}><div className="scroll"><table><thead><tr><th>Code</th><th>Rule</th><th>Condition</th><th className="r">Points</th></tr></thead><tbody>{d.rules.filter((r: Row) => r.kind === k).map((r: Row) => <tr key={r.code}><td><b>{r.code}</b></td><td>{r.name}{r.hard && <small>Always creates an alert</small>}</td><td>{r.description}</td><td className="r">{r.weight > 0 ? "+" : ""}{r.weight}</td></tr>)}</tbody></table></div></Panel>)}
      <p className="muted">These are synthetic workshop rules. They are not Rawbank&apos;s real rules.</p>
    </>
  );
}
