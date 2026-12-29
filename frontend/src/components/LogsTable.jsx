import { useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import { api } from "../api.js";

export default function LogsTable({ refreshTick }) {
  const [logs, setLogs] = useState([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [modelFilter, setModelFilter] = useState("");

  const load = () =>
    api
      .logs({ limit: 100, model: modelFilter.trim(), status: statusFilter })
      .then((d) => setLogs(d.logs || []))
      .catch(() => {});

  useEffect(() => {
    load();
  }, [refreshTick, statusFilter]);

  const handleClear = async () => {
    await api.clearLogs();
    load();
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <input
          value={modelFilter}
          onChange={(e) => setModelFilter(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && load()}
          placeholder="Filter by model..."
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-sm outline-none focus:border-emerald-500"
        />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-sm outline-none"
        >
          <option value="">All statuses</option>
          <option value="success">Success</option>
          <option value="error">Error</option>
        </select>
        <button onClick={load} className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium hover:bg-slate-700">
          Apply
        </button>
        <button
          onClick={handleClear}
          className="ml-auto inline-flex items-center gap-1.5 rounded-lg border border-red-500/40 px-3 py-1.5 text-xs font-medium text-red-300 hover:bg-red-500/10"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Clear Logs
        </button>
      </div>

      <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/60">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 text-slate-400">
            <tr>
              <th className="px-3 py-2.5">Time</th>
              <th className="px-3 py-2.5">Endpoint</th>
              <th className="px-3 py-2.5">Model / Route</th>
              <th className="px-3 py-2.5">Status</th>
              <th className="px-3 py-2.5">Latency</th>
              <th className="px-3 py-2.5">Tokens</th>
              <th className="px-3 py-2.5">Prompt</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {logs.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-3 py-6 text-center text-slate-500">
                  No logs match the current filter.
                </td>
              </tr>
            ) : (
              logs.map((row) => (
                <tr key={row.id} className="hover:bg-slate-800/30">
                  <td className="whitespace-nowrap px-3 py-2 text-slate-400">
                    {new Date(row.timestamp).toLocaleTimeString()}
                  </td>
                  <td className="px-3 py-2 font-mono text-slate-300">{row.endpoint}</td>
                  <td className="px-3 py-2">
                    <span className="font-mono text-emerald-300">{row.selected_model}</span>
                    <span className="ml-1.5 text-slate-500">{row.route_reason}</span>
                    {row.fallback_used && (
                      <span className="ml-1.5 rounded bg-amber-500/20 px-1 py-0.5 text-[10px] text-amber-300">
                        fallback
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2">
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                        row.status === "success"
                          ? "bg-emerald-500/15 text-emerald-300"
                          : "bg-red-500/15 text-red-300"
                      }`}
                    >
                      {row.status}
                    </span>
                    {row.schema_valid === false && (
                      <span className="ml-1 rounded bg-red-500/15 px-1 py-0.5 text-[10px] text-red-300">
                        bad-json
                      </span>
                    )}
                    {row.tool_calls_count > 0 && (
                      <span className="ml-1 rounded bg-sky-500/15 px-1 py-0.5 text-[10px] text-sky-300">
                        {row.tool_calls_count} tools
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2 tabular-nums">{row.latency_ms} ms</td>
                  <td className="px-3 py-2 tabular-nums">{row.total_tokens}</td>
                  <td className="max-w-xs truncate px-3 py-2 text-slate-400">{row.prompt_preview}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
