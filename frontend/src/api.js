const BASE = "/api";

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json();
}

export const api = {
  health: () => request("/health"),
  summary: (hours = 24) => request(`/stats/summary?hours=${hours}`),
  timeseries: (hours = 24, bucketMinutes = 5) =>
    request(`/stats/timeseries?hours=${hours}&bucket_minutes=${bucketMinutes}`),
  logs: ({ limit = 50, model = "", status = "" } = {}) => {
    const q = new URLSearchParams({ limit: String(limit) });
    if (model) q.set("model", model);
    if (status) q.set("status", status);
    return request(`/stats/logs?${q}`);
  },
  clearLogs: () => request("/stats/logs", { method: "DELETE" }),
  models: () => request("/models"),
  pullModel: (name) => request("/models/pull", { method: "POST", body: JSON.stringify({ name }) }),
  deleteModel: (name) => request(`/models/${encodeURIComponent(name)}`, { method: "DELETE" }),
  routerConfig: () => request("/router/config"),
  updateRouterConfig: (cfg) =>
    request("/router/config", { method: "PUT", body: JSON.stringify(cfg) }),
  routerStats: (hours = 24) => request(`/router/stats?hours=${hours}`),
  structuredChat: (body) =>
    request("/chat/structured", { method: "POST", body: JSON.stringify(body) }),
};

export async function streamChat({ model, messages, onChunk, onMeta }) {
  const res = await fetch(`${BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model, messages, stream: true }),
  });
  if (!res.ok) {
    throw new Error(await res.text());
  }
  if (onMeta) {
    onMeta({
      selectedModel: res.headers.get("X-Selected-Model") || model,
      routeReason: res.headers.get("X-Route-Reason") || "explicit",
    });
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() || "";
    for (const line of lines) {
      if (!line.trim()) continue;
      const chunk = JSON.parse(line);
      if (chunk.error) throw new Error(chunk.error);
      const text = chunk?.message?.content || "";
      if (text) onChunk(text);
    }
  }
}
