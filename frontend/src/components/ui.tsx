"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { nice } from "@/lib/api";

export function Severity({ level, control }: { level: string; control?: boolean }) {
  const key = control ? "control" : level.toLowerCase();
  return <span className={`sev ${key}`}><i />{control ? "Control" : level === "NONE" ? "No alert" : nice(level)}</span>;
}

export function Panel({ title, note, right, children, className = "" }: { title: string; note?: string; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`panel ${className}`}>
      <header><div><h2>{title}</h2>{note && <p>{note}</p>}</div>{right}</header>
      {children}
    </section>
  );
}

/** Simple horizontal bars. One colour, because the bars show one kind of thing. */
export function Bars({ rows, format = String, onPick }: { rows: { key: string; label: string; value: number; tip?: string }[]; format?: (n: number) => string; onPick?: (key: string) => void }) {
  const max = Math.max(1e-9, ...rows.map((r) => r.value));
  return (
    <div className="bars">
      {rows.map((r) => {
        const body = <><span className="bar-label">{r.label}</span><span className="bar-track"><i style={{ width: `${(r.value / max) * 100}%` }} /></span><b>{format(r.value)}</b></>;
        return onPick
          ? <button key={r.key} title={r.tip} onClick={() => onPick(r.key)}>{body}</button>
          : <div key={r.key} title={r.tip}>{body}</div>;
      })}
      {!rows.length && <Empty>Nothing matches these filters.</Empty>}
    </div>
  );
}

export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>;

export function State({ error, retry, loading }: { error: string | null; retry: () => void; loading: boolean }) {
  if (error) return <div className="notice error"><span>{error}</span><button className="btn" onClick={retry}>Try again</button></div>;
  if (loading) return <div className="notice"><span className="spin" />Loading data</div>;
  return null;
}

export function Pager({ page, pages, total, go }: { page: number; pages: number; total: number; go: (p: number) => void }) {
  return (
    <div className="pager">
      <span>{total.toLocaleString("en-US")} results</span>
      <button className="btn" disabled={page <= 1} onClick={() => go(page - 1)}>Previous</button>
      <span>Page {page} of {pages}</span>
      <button className="btn" disabled={page >= pages} onClick={() => go(page + 1)}>Next</button>
    </div>
  );
}

export function Pick({ label, value, set, options, all = "All" }: { label: string; value: string; set: (v: string) => void; options: string[]; all?: string }) {
  return (
    <label className="field"><span>{label}</span>
      <select value={value} onChange={(e) => set(e.target.value)}>
        <option value="">{all}</option>
        {options.map((o) => <option key={o} value={o}>{nice(o)}</option>)}
      </select>
    </label>
  );
}

export const copilotUrl = (type: string, id: string) => `/copilot?type=${type}&id=${id}`;
export const Investigate = ({ type, id, children }: { type: string; id: string; children?: ReactNode }) => <Link className="link" href={copilotUrl(type, id)}>{children ?? id}</Link>;
