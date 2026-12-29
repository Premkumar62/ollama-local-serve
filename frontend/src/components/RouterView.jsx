import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import { api } from "../api.js";

export default function RouterView({ refreshTick }) {
  const [config, setConfig] = useState(null);
  const [stats, setStats] = useState(null);
  const [saved, setSaved] = useState("");

  useEffect(() => {
    Promise.all([api.routerConfig(), api.routerStats(24)])
      .then(([cfg, st]) => {
        setConfig(cfg);
        setStats(st);
      })
      .catch(() => {});
  }, [refreshTick]);

  const toggleStrategy = async (strategy) => {
    const next = await api.updateRouterConfig({ ...config, strategy });
    setConfig(next);
    setSaved(`Saved strategy: ${strategy}`);
    setTimeout(() => setSaved(""), 2500);
  };

  if (!config) return <p className="text-sm text-slate-400">Loading router config...</p>;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <div>
          <p className="text-sm font-medium">
            Routing Strategy:{" "}
            <span className="font-mono text-emerald-300">{config.strategy}</span>
          </p>
          <p className="mt-1 text-xs text-slate-400">
            Default: <span className="font-mono">{config.default_model}</span> · Fallback chain:{" "}
            <span className="font-mono">{(config.fallback_chain || []).join(" → ") || "none"}</span>
          </p>
        </div>
        <div className="flex items-center gap-2">
          {["priority", "round-robin"].map((mode) => (
            <button
              key={mode}
              onClick={() => toggleStrategy(mode)}
              className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium ${
                config.strategy === mode
                  ? "bg-emerald-600 text-white"
                  : "border border-slate-700 text-slate-300 hover:bg-slate-800"
              }`}
            >
              <Save className="h-3 w-3" />
              {mode}
            </button>
          ))}
        </div>
      </div>
      {saved && <p className="text-xs text-emerald-400">{saved}</p>}

      <div className="grid gap-3 md:grid-cols-3">
        {(config.rules || []).map((rule) => (
          <div key={rule.task_type} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-sky-300">{rule.task_type}</p>
            <p className="mt-2 text-xs text-slate-400">Models</p>
            <p className="font-mono text-xs text-slate-200">{rule.models.join(", ")}</p>
            <p className="mt-3 text-xs text-slate-400">Keywords</p>
            <div className="mt-1 flex flex-wrap gap-1">
              {rule.keywords.map((kw) => (
                <span key={kw} className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-300">
                  {kw}
                </span>
              ))}
            </div>
          </div>
        ))}
      </div>

      {stats && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">
            Routing Decisions (24h) — {stats.total_decisions} total · Fallback rate {stats.fallback_rate_percent}%
          </h2>
          <pre className="overflow-x-auto rounded-lg bg-slate-950 p-3 text-xs text-slate-300">
            {JSON.stringify(stats, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
