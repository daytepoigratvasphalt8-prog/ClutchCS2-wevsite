const STORAGE_URL = "clutch_api_url";
const STORAGE_TOKEN = "clutch_access_token";
const STORAGE_USER = "clutch_username";

export function getApiUrl() {
  const saved = (localStorage.getItem(STORAGE_URL) || "").trim();
  if (saved) return saved.replace(/\/+$/, "");
  const cfg = (window.CLUTCH_CONFIG && window.CLUTCH_CONFIG.DEFAULT_API_URL || "").trim();
  if (cfg) return cfg.replace(/\/+$/, "");
  // If hosted on the same backend server (direct mode or Docker), use origin; on GitHub Pages return empty
  if (location.hostname.endsWith("github.io")) return "";
  return location.origin.replace(/\/+$/, "");
}

export function setApiUrl(url) {
  const cleaned = String(url || "").trim().replace(/\/+$/, "");
  if (cleaned) localStorage.setItem(STORAGE_URL, cleaned);
  else localStorage.removeItem(STORAGE_URL);
}

export function getToken() {
  return localStorage.getItem(STORAGE_TOKEN) || "";
}

export function setSession(token, username) {
  if (token) localStorage.setItem(STORAGE_TOKEN, token);
  if (username) localStorage.setItem(STORAGE_USER, username);
}

export function clearSession() {
  localStorage.removeItem(STORAGE_TOKEN);
  localStorage.removeItem(STORAGE_USER);
}

export function getUsername() {
  return localStorage.getItem(STORAGE_USER) || "";
}

export class ApiError extends Error {
  constructor(message, status = 0, code = "network") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function apiRequest(path, options = {}) {
  const base = options.baseUrl !== undefined ? options.baseUrl.replace(/\/+$/, "") : getApiUrl();
  if (!base) {
    throw new ApiError("Не указан URL backend-сервера ClutchCS2.", 0, "no_api_url");
  }
  const url = `${base}${path}`;
  const headers = Object.assign({ "Accept": "application/json" }, options.headers || {});
  const token = getToken();
  if (token && !headers["Authorization"]) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  if (options.body && typeof options.body === "object" && !(options.body instanceof ArrayBuffer)) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.body);
  }

  let resp;
  try {
    resp = await fetch(url, {
      method: options.method || "GET",
      headers,
      body: options.body,
    });
  } catch (err) {
    throw new ApiError(`Сервер недоступен (${base}). Проверьте URL, CORS или запуск backend.`, 0, "network");
  }

  let data = null;
  const ct = resp.headers.get("Content-Type") || "";
  if (ct.includes("application/json")) {
    data = await resp.json().catch(() => null);
  }
  if (!resp.ok) {
    const msg = (data && data.error) || `Ошибка сервера (HTTP ${resp.status})`;
    const code = (data && data.code) || "http_error";
    if (resp.status === 401 && code === "unauthorized") {
      clearSession();
    }
    throw new ApiError(msg, resp.status, code);
  }
  return data;
}

export const api = {
  health: (baseUrl) => apiRequest("/api/health", { baseUrl }),
  authStatus: (baseUrl) => apiRequest("/api/auth/status", { baseUrl }),
  login: (username, password, baseUrl) =>
    apiRequest("/api/auth/login", { method: "POST", body: { username, password }, baseUrl }),
  dashboard: () => apiRequest("/api/dashboard"),
  matches: (params = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && String(v).trim() !== "") q.set(k, String(v));
    });
    const qs = q.toString();
    return apiRequest(`/api/matches${qs ? `?${qs}` : ""}`);
  },
  matchDetail: (id) => apiRequest(`/api/matches/${encodeURIComponent(id)}`),
  clutches: (params = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && String(v).trim() !== "") q.set(k, String(v));
    });
    const qs = q.toString();
    return apiRequest(`/api/clutches${qs ? `?${qs}` : ""}`);
  },
  maps: () => apiRequest("/api/maps"),
  progress: (last = "all") => apiRequest(`/api/progress?last=${encodeURIComponent(last)}`),
  coach: () => apiRequest("/api/coach"),
  syncStatus: () => apiRequest("/api/sync/status"),
  uploadSnapshot: (snapshotObj) =>
    apiRequest("/api/sync/upload", { method: "POST", body: snapshotObj }),
};
