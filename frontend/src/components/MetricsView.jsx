import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api.js";

function Card({ label, value, sub }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
      <p className="text-xs text-slate-400">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-50">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </div>
  );
}

export default function MetricsView({ refreshTick }) {
  const [summary, setSummary] = useState(null);
  const [series, setSeries] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api.summary(24), api.timeseries(24, 5)])
      .then(([s, ts]) => {
        setSummary(s);
        setSeries(
          (ts.points || []).map((p) => ({
            ...p,
            time: new Date(p.bucket).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
          }))
        );
        setError("");
      })
      .catch((err) => setError(err.message));
  }, [refreshTick]);

  if (error) {
    return <p className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">{error}</p>;
  }
  if (!summary) {
    return <p className="text-sm text-slate-400">Loading metrics...</p>;
  }

  const models = Object.entries(summary.by_model || {});

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <Card label="Requests (24h)" value={summary.total_requests} sub={`Backend: ${summary.storage_backend}`} />
        <Card label="Total Tokens" value={summary.total_tokens.toLocaleString()} sub={`${summary.tokens_per_second} tok/s`} />
        <Card label="Avg Latency" value={`${summary.avg_latency_ms} ms`} sub={`P50: ${summary.p50_latency_ms} ms`} />
        <Card label="P95 Latency" value={`${summary.p95_latency_ms} ms`} />
        <Card label="Error Rate" value={`${summary.error_rate_percent}%`} sub={`${summary.error_count} failed`} />
        <Card
          label="Schema Valid"
          value={summary.structured_total ? `${summary.structured_validation_rate}%` : "—"}
          sub={`${summary.structured_valid}/${summary.structured_total} · ${summary.total_tool_calls} tool calls`}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-400">Requests / Bucket</h2>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={series}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} allowDecimals={false} />
                <Tooltip contentStyle={{ background: "#0f172a", border: "1px solid #334155" }} />
                <Bar dataKey="requests" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-400">Avg Latency (ms)</h2>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={series}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} />
                <Tooltip contentStyle={{ background: "#0f172a", border: "1px solid #334155" }} />
                <Line type="monotone" dataKey="avg_latency_ms" stroke="#38bdf8" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-400">Per-Model Usage</h2>
        {models.length === 0 ? (
          <p className="text-sm text-slate-500">No requests logged yet. Send one from the Chat tab.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 text-xs text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Model</th>
                  <th className="py-2 pr-4">Requests</th>
                  <th className="py-2 pr-4">Tokens</th>
                  <th className="py-2 pr-4">Avg Latency</th>
                  <th className="py-2">Error Rate</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {models.map(([name, info]) => (
                  <tr key={name}>
                    <td className="py-2 pr-4 font-mono text-xs text-emerald-300">{name}</td>
                    <td className="py-2 pr-4 tabular-nums">{info.requests}</td>
                    <td className="py-2 pr-4 tabular-nums">{info.tokens.toLocaleString()}</td>
                    <td className="py-2 pr-4 tabular-nums">{info.avg_latency_ms} ms</td>
                    <td className="py-2 tabular-nums">{info.error_rate_percent}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
