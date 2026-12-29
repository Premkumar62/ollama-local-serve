import { useEffect, useState } from "react";
import { Activity, Box, GitBranch, MessageSquare, RefreshCw, ScrollText } from "lucide-react";
import { api } from "./api.js";
import MetricsView from "./components/MetricsView.jsx";
import LogsTable from "./components/LogsTable.jsx";
import ModelsView from "./components/ModelsView.jsx";
import RouterView from "./components/RouterView.jsx";
import ChatPanel from "./components/ChatPanel.jsx";

const TABS = [
  { id: "overview", label: "Overview", icon: Activity },
  { id: "logs", label: "Logs", icon: ScrollText },
  { id: "models", label: "Models", icon: Box },
  { id: "router", label: "Router", icon: GitBranch },
  { id: "chat", label: "Chat", icon: MessageSquare },
];

export default function App() {
  const [tab, setTab] = useState("overview");
  const [health, setHealth] = useState(null);
  const [refreshTick, setRefreshTick] = useState(0);

  useEffect(() => {
    let active = true;
    const load = () =>
      api
        .health()
        .then((data) => active && setHealth(data))
        .catch(() => active && setHealth({ status: "degraded", ollama_reachable: false }));

    load();
    const id = setInterval(load, 10000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [refreshTick]);

  const healthy = health?.status === "healthy";

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/70 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-500/15 text-emerald-400">
              <Activity className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-sm font-semibold tracking-tight">Ollama Local Serve</h1>
              <p className="text-xs text-slate-400">
                Gateway · Router · {health?.storage_backend || "sqlite"}
                {health?.otel_enabled ? " · OTEL" : ""}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
                healthy
                  ? "bg-emerald-500/15 text-emerald-300"
                  : "bg-amber-500/15 text-amber-300"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${healthy ? "bg-emerald-400" : "bg-amber-400"}`}
              />
              {healthy ? "Healthy" : "Degraded"}
            </span>
            <button
              onClick={() => setRefreshTick((n) => n + 1)}
              className="rounded-lg border border-slate-700 p-1.5 text-slate-300 hover:bg-slate-800"
              title="Refresh"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
          </div>
        </div>

        <nav className="mx-auto flex max-w-6xl gap-1 px-4">
          {TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setTab(id)}
              className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-medium transition ${
                tab === id
                  ? "border-emerald-400 text-emerald-300"
                  : "border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </nav>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6">
        {tab === "overview" && <MetricsView refreshTick={refreshTick} />}
        {tab === "logs" && <LogsTable refreshTick={refreshTick} />}
        {tab === "models" && <ModelsView refreshTick={refreshTick} />}
        {tab === "router" && <RouterView refreshTick={refreshTick} />}
        {tab === "chat" && <ChatPanel onRequestDone={() => setRefreshTick((n) => n + 1)} />}
      </main>
    </div>
  );
}
