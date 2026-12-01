export function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 10);
  return d.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit", year: "2-digit" });
}

export function fmtDateTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString("ru-RU", {
    day: "2-digit", month: "2-digit", year: "2-digit",
    hour: "2-digit", minute: "2-digit"
  });
}

export function fmtDuration(seconds) {
  const s = Number(seconds || 0);
  if (s <= 0) return "—";
  const m = Math.floor(s / 60);
  return `${m} мин`;
}

export function deltaHtml(val, suffix = "", digits = 2) {
  const n = Number(val || 0);
  if (Math.abs(n) < 0.005) return `<span class="delta-flat">0${suffix}</span>`;
  const sign = n > 0 ? "+" : "";
  const cls = n > 0 ? "delta-up" : "delta-down";
  return `<span class="${cls}">${sign}${n.toFixed(digits)}${suffix}</span>`;
}

export function outcomeClass(outcome) {
  if (outcome === 0) return "win";
  if (outcome === 1) return "loss";
  return "tie";
}

export function toast(message, type = "info") {
  const box = document.getElementById("toast-container");
  if (!box) return;
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  box.appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

export function skeletonHtml(count = 4) {
  let html = `<div class="kpi-grid">`;
  for (let i = 0; i < count; i++) {
    html += `<div class="skeleton" style="height:86px"></div>`;
  }
  html += `</div><div class="skeleton" style="height:200px;margin-bottom:14px"></div>`;
  html += `<div class="skeleton" style="height:140px"></div>`;
  return html;
}
