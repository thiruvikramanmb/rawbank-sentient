"use client";
import { useState } from "react";
import { nice, num, short, type Row } from "@/lib/api";
import { DRC_PATH, DRC_VIEW, project } from "@/lib/drc";

// label position for the biggest cities, so names do not cover each other
const LABEL: Record<string, [number, number, "start" | "end" | "middle"]> = {
  KINSHASA: [14, -10, "start"], LUBUMBASHI: [-14, 16, "end"], GOMA: [-12, -6, "end"], KOLWEZI: [-12, -6, "end"], BUKAVU: [-12, 12, "end"], MATADI: [2, 22, "middle"], KISANGANI: [-10, -8, "end"], MBUJI_MAYI: [10, -8, "start"], BUNIA: [-12, -4, "end"], KANANGA: [-10, 14, "end"],
};

export default function CongoMap({ places, pick }: { places: Row[]; pick: (province: string) => void }) {
  const [hot, setHot] = useState<Row | null>(null);
  const max = Math.max(1, ...places.map((p) => p.alerts));
  const shown = places.filter((p) => p.lat != null);
  return (
    <figure className="map">
      <svg viewBox={`-8 -6 ${DRC_VIEW.width + 16} ${DRC_VIEW.height + 12}`} role="img" aria-label="Map of alerts by city in DR Congo">
        <path d={DRC_PATH} className="land" />
        {shown.map((p) => {
          const { x, y } = project(p.lat, p.lon);
          const r = p.alerts ? 4 + 22 * Math.sqrt(p.alerts / max) : 2.5;
          const l = LABEL[p.city];
          return (
            <g key={p.city} transform={`translate(${x} ${y})`} className={`city ${hot?.city === p.city ? "hot" : ""}`} onMouseEnter={() => setHot(p)} onMouseLeave={() => setHot(null)} onClick={() => pick(p.province)}>
              <circle r={Math.max(14, r)} className="hit" /><circle r={r} className={p.alerts ? "bub" : "nil"} />
              {l && <text x={l[0] < 0 ? Math.min(l[0], -r * 0.75) : l[0]} y={l[1]} textAnchor={l[2]}>{nice(p.city)}</text>}
            </g>);
        })}
      </svg>
      <figcaption>{hot ? <><b>{nice(hot.city)}</b> {num(hot.alerts)} alerts in {num(hot.txns)} transactions, {short(hot.exposure)} exposure</> : <>Circle size shows the number of alerts. Select a city to filter by its province.</>}</figcaption>
    </figure>
  );
}
