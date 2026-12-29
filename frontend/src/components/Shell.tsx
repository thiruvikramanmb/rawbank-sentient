"use client";
import { ArrowLeftRight, Bell, Database, LayoutDashboard, MessagesSquare, Network, Radar, Search } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { query, useApi, type Row } from "@/lib/api";
import Drawer from "./Drawer";
import { Pick } from "./ui";

export type Filters = { date_from: string; date_to: string; channel: string; customer_type: string; province: string; currency: string };
const NONE: Filters = { date_from: "", date_to: "", channel: "", customer_type: "", province: "", currency: "" };
type App = { filters: Filters; setFilter: (k: keyof Filters, v: string) => void; reset: () => void; qs: string; open: (id: string) => void; options: Row | null; health: Row | null };
const Ctx = createContext<App | null>(null);
export const useApp = () => useContext(Ctx)!;

const NAV = [
  ["/", "Command Centre", LayoutDashboard], ["/intelligence", "Fraud intelligence", Radar], ["/alerts", "Alert operations", Bell], ["/transactions", "Transactions", ArrowLeftRight],
  ["/entities", "Entities", Network], ["/copilot", "Investigation Copilot", MessagesSquare], ["/quality", "Data and rules", Database],
] as const;

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [filters, setFilters] = useState<Filters>(NONE);
  const [txn, setTxn] = useState<string | null>(null);
  const [find, setFind] = useState("");
  const { data: options } = useApi<Row>("/api/options");
  const { data: health, retry } = useApi<Row>("/api/health");
  useEffect(() => setTxn(null), [path]);
  useEffect(() => {      // look again while the search model is loading
    if (health?.search?.detail?.startsWith("Loading") || !health) {
      const t = setTimeout(retry, 5000);
      return () => clearTimeout(t);
    }
  }, [health, retry]);

  const app = useMemo<App>(() => ({
    filters, setFilter: (k, v) => setFilters((f) => ({ ...f, [k]: v })), reset: () => setFilters(NONE), qs: query(filters), open: setTxn, options, health,
  }), [filters, options, health]);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const q = find.trim();
    if (!q) return;
    const id = q.toUpperCase();
    if (/^TXN-SYN\d{7}$/.test(id)) setTxn(id);
    else if (/^(CUS|BEN|DEV)-\d{5}$/.test(id)) router.push(`/copilot?type=${{ CUS: "customer", BEN: "beneficiary", DEV: "device" }[id.slice(0, 3)]}&id=${id}`);
    else router.push(`/transactions?search=${encodeURIComponent(q)}`);
    setFind("");
  };
  const filtered = Object.values(filters).some(Boolean);
  const useFilters = ["/", "/intelligence", "/alerts", "/transactions"].includes(path);

  return (
    <Ctx.Provider value={app}>
      <div className="app">
        <nav className="side" aria-label="Main">
          <Link href="/" className="brand"><svg viewBox="0 0 32 32" aria-hidden><rect width="32" height="32" rx="7" /><circle cx="16" cy="16" r="8.5" /><path d="M16 3v6M16 23v6M3 16h6M23 16h6" /><circle className="dot" cx="16" cy="16" r="3" /></svg><span>Sentient<small>Fraud intelligence for Rawbank</small></span></Link>
          {NAV.map(([href, label, Icon]) => <Link key={href} href={href} className={path === href ? "on" : ""} aria-current={path === href ? "page" : undefined}><Icon size={18} />{label}</Link>)}
          <div className="side-foot">
            <p><i className={health?.ai?.ready ? "ok" : "idle"} />{health?.ai?.ready ? "AI writing is on" : "AI writing is off (no key)"}</p>
            <p><i className={health?.search?.mode === "semantic" ? "ok" : "idle"} />{health?.search?.mode === "semantic" ? "Meaning search is on" : health?.search?.detail?.startsWith("Loading") ? "Meaning search is loading" : "Keyword search is on"}</p>
            <small>Synthetic data. Academic prototype. Not a Rawbank system.</small>
          </div>
        </nav>
        <div className="main">
          {path !== "/copilot" && <div className="top">
            <form onSubmit={submit} className="find" role="search"><Search size={17} /><input id="find" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a transaction, customer or device" aria-label="Find a transaction, customer or device" /></form>
            {useFilters && options && <div className="filters">
              <label className="field"><span>From</span><input type="date" id="from" min={options.date_from} max={options.date_to} value={filters.date_from || options.date_from} onChange={(e) => app.setFilter("date_from", e.target.value)} /></label>
              <label className="field"><span>To</span><input type="date" id="to" min={options.date_from} max={options.date_to} value={filters.date_to || options.date_to} onChange={(e) => app.setFilter("date_to", e.target.value)} /></label>
              <Pick label="Channel" value={filters.channel} set={(v) => app.setFilter("channel", v)} options={options.channel} />
              <Pick label="Customer type" value={filters.customer_type} set={(v) => app.setFilter("customer_type", v)} options={options.customer_type} />
              <Pick label="Province" value={filters.province} set={(v) => app.setFilter("province", v)} options={options.province} />
              {filtered && <button className="btn" onClick={app.reset}>Clear</button>}
            </div>}
          </div>}
          <main className={path === "/copilot" ? "wide" : ""}>{children}</main>
        </div>
        {txn && <Drawer id={txn} close={() => setTxn(null)} open={setTxn} />}
      </div>
    </Ctx.Provider>
  );
}
