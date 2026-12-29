import { useEffect, useState } from "react";
import { Download, Trash2 } from "lucide-react";
import { api } from "../api.js";

export default function ModelsView({ refreshTick }) {
  const [models, setModels] = useState([]);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const load = () =>
    api
      .models()
      .then((d) => setModels(d.models || []))
      .catch((err) => setMessage(err.message));

  useEffect(() => {
    load();
  }, [refreshTick]);

  const handlePull = async (e) => {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setMessage(`Pulling ${name.trim()}...`);
    try {
      await api.pullModel(name.trim());
      setName("");
      setMessage("Model pulled.");
      load();
    } catch (err) {
      setMessage(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (modelName) => {
    try {
      await api.deleteModel(modelName);
      load();
    } catch (err) {
      setMessage(err.message);
    }
  };

  return (
    <div className="space-y-4">
      <form onSubmit={handlePull} className="flex gap-2">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Pull model (e.g. llama3.2, qwen2.5-coder)"
          className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm outline-none focus:border-emerald-500"
        />
        <button
          disabled={busy}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
        >
          <Download className="h-4 w-4" />
          Pull
        </button>
      </form>
      {message && <p className="text-xs text-slate-400">{message}</p>}

      <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
        {models.length === 0 ? (
          <p className="text-sm text-slate-500">No models found in Ollama.</p>
        ) : (
          models.map((m) => (
            <div key={m.name} className="flex items-start justify-between rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div>
                <p className="font-mono text-sm text-emerald-300">{m.name}</p>
                <p className="mt-1 text-xs text-slate-400">
                  {((m.size || 0) / 1024 ** 3).toFixed(2)} GB
                  {m.details?.quantization_level ? ` · ${m.details.quantization_level}` : ""}
                </p>
              </div>
              <button
                onClick={() => handleDelete(m.name)}
                className="rounded p-1 text-slate-500 hover:bg-red-500/10 hover:text-red-300"
                title="Delete model"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
