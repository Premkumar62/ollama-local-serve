import { useState } from "react";
import { Send } from "lucide-react";
import { api, streamChat } from "../api.js";

const DEFAULT_SCHEMA = JSON.stringify(
  {
    type: "object",
    properties: {
      summary: { type: "string" },
      tags: { type: "array", items: { type: "string" } },
    },
    required: ["summary", "tags"],
  },
  null,
  2
);

export default function ChatPanel({ onRequestDone }) {
  const [model, setModel] = useState("auto");
  const [prompt, setPrompt] = useState("");
  const [structured, setStructured] = useState(false);
  const [schemaText, setSchemaText] = useState(DEFAULT_SCHEMA);
  const [messages, setMessages] = useState([]);
  const [meta, setMeta] = useState(null);
  const [busy, setBusy] = useState(false);

  const handleSend = async (e) => {
    e.preventDefault();
    if (!prompt.trim() || busy) return;
    const userMsg = { role: "user", content: prompt.trim() };
    const nextHistory = [...messages, userMsg];
    setMessages([...nextHistory, { role: "assistant", content: "" }]);
    setPrompt("");
    setBusy(true);

    try {
      if (structured) {
        const schema = JSON.parse(schemaText);
        const res = await api.structuredChat({ model, messages: nextHistory, format: schema });
        setMeta({
          selectedModel: res.model,
          routeReason: res.schema_valid ? "schema_valid" : "schema_invalid",
        });
        setMessages([
          ...nextHistory,
          { role: "assistant", content: JSON.stringify(res.response, null, 2) },
        ]);
      } else {
        await streamChat({
          model,
          messages: nextHistory,
          onMeta: setMeta,
          onChunk: (delta) =>
            setMessages((prev) => {
              const copy = [...prev];
              copy[copy.length - 1] = {
                role: "assistant",
                content: copy[copy.length - 1].content + delta,
              };
              return copy;
            }),
        });
      }
      onRequestDone?.();
    } catch (err) {
      setMessages([...nextHistory, { role: "assistant", content: `Error: ${err.message}` }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <label className="text-xs text-slate-400">
          Model:
          <input
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="ml-2 w-40 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 font-mono text-xs text-slate-100"
          />
        </label>
        <label className="inline-flex items-center gap-1.5 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={structured}
            onChange={(e) => setStructured(e.target.checked)}
            className="accent-emerald-500"
          />
          Structured JSON Schema
        </label>
        {meta && (
          <span className="ml-auto rounded-full bg-slate-800 px-2.5 py-1 font-mono text-[11px] text-emerald-300">
            routed → {meta.selectedModel} ({meta.routeReason})
          </span>
        )}
      </div>

      {structured && (
        <textarea
          value={schemaText}
          onChange={(e) => setSchemaText(e.target.value)}
          rows={5}
          className="w-full rounded-xl border border-slate-800 bg-slate-900 p-3 font-mono text-xs text-slate-200 outline-none focus:border-emerald-500"
        />
      )}

      <div className="min-h-[280px] max-h-[420px] space-y-2 overflow-y-auto rounded-xl border border-slate-800 bg-slate-900/50 p-4">
        {messages.length === 0 ? (
          <p className="text-sm text-slate-500">
            Try <span className="font-mono text-slate-300">model: &quot;auto&quot;</span> with a coding or reasoning prompt to watch routing in action.
          </p>
        ) : (
          messages.map((m, i) => (
            <div
              key={i}
              className={`rounded-lg px-3 py-2 text-sm whitespace-pre-wrap ${
                m.role === "user"
                  ? "ml-auto max-w-[80%] bg-emerald-600/20 text-emerald-100"
                  : "mr-auto max-w-[85%] bg-slate-800/80 text-slate-100"
              }`}
            >
              {m.content || (busy ? "..." : "")}
            </div>
          ))
        )}
      </div>

      <form onSubmit={handleSend} className="flex gap-2">
        <input
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="Ask anything..."
          className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm outline-none focus:border-emerald-500"
        />
        <button
          disabled={busy}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
        >
          <Send className="h-4 w-4" />
          Send
        </button>
      </form>
    </div>
  );
}
