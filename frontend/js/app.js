import { api, ApiError, getApiUrl } from "./api.js";
import { esc, fmtDateTime, toast } from "./utils.js";
import { renderAuthView } from "./views/auth.js";
import { renderCoachView } from "./views/coach.js";
import { renderClutchesView } from "./views/clutches.js";
import { renderDashboardView } from "./views/dashboard.js";
import { renderMapsView } from "./views/maps.js";
import { renderMatchDetailView, renderMatchesView } from "./views/matches.js";
import { renderProgressView } from "./views/progress.js";
import { renderSettingsView } from "./views/settings.js";

const NAV_ITEMS = [
  {
    id: "dashboard",
    label: "Главная",
    title: "Dashboard",
    icon: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="9" rx="2"/><rect x="14" y="3" width="7" height="5" rx="2"/><rect x="14" y="12" width="7" height="9" rx="2"/><rect x="3" y="16" width="7" height="5" rx="2"/></svg>`,
  },
  {
    id: "matches",
    label: "Матчи",
    title: "История матчей",
    icon: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/></svg>`,
  },
  {
    id: "clutches",
    label: "Клатчи",
    title: "Clutch Review",
    icon: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5"/></svg>`,
  },
  {
    id: "maps",
    label: "Карты",
    title: "Карты CS2",
    icon: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><polygon points="1 6 1 22 8 18 16 22 23 18 23 2 16 6 8 2 1 6"/><line x1="8" y1="2" x2="8" y2="18"/><line x1="16" y1="6" x2="16" y2="22"/></svg>`,
  },
  {
    id: "progress",
    label: "Прогресс",
    title: "Прогресс и тренды",
    icon: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>`,
  },
  {
    id: "coach",
    label: "Coach",
    title: "Ошибки и рекомендации",
    icon: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2a7 7 0 0 0-4 12.74V17a2 2 0 0 0 2 2h4a2 2 0 0 0 2-2v-2.26A7 7 0 0 0 12 2z"/><path d="M9 22h6"/></svg>`,
  },
];

const viewRoot = document.getElementById("view-root");
const sidebar = document.getElementById("sidebar");
const topbar = document.getElementById("topbar");
const bottomNav = document.getElementById("bottom-nav");
const sideNav = document.getElementById("side-nav");
const pageTitle = document.getElementById("page-title");
const pageSubtitle = document.getElementById("page-subtitle");
const btnBack = document.getElementById("btn-back");
const btnRefresh = document.getElementById("btn-refresh");
const btnSettings = document.getElementById("btn-settings");
const syncPillDesktop = document.getElementById("sync-pill-desktop");

let currentRoute = "dashboard";
let currentParams = {};
let previousRoute = "dashboard";

function buildNavs() {
  const htmlBottom = NAV_ITEMS.map(
    (item) => `<button class="bottom-nav-btn" data-nav="${item.id}">${item.icon}<span>${item.label}</span></button>`
  ).join("");
  bottomNav.innerHTML = htmlBottom;

  const htmlSide = NAV_ITEMS.map(
    (item) => `<button class="side-nav-btn" data-nav="${item.id}">${item.icon}<span>${item.title}</span></button>`
  ).join("");
  sideNav.innerHTML = htmlSide;

  document.querySelectorAll("[data-nav]").forEach((btn) => {
    btn.addEventListener("click", () => navigate(btn.dataset.nav));
  });
}

function setActiveNav(route) {
  const effective = route === "match-detail" ? "matches" : route;
  document.querySelectorAll("[data-nav]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.nav === effective);
  });
}

function setChromeVisible(visible) {
  sidebar.classList.toggle("hidden", !visible);
  topbar.classList.toggle("hidden", !visible);
  bottomNav.classList.toggle("hidden", !visible);
}

const ctx = {
  navigate,
  openMatch(matchId) {
    previousRoute = currentRoute === "match-detail" ? "matches" : currentRoute;
    navigate("match-detail", { id: matchId });
  },
  setHeader(title, subtitle = "") {
    pageTitle.textContent = title;
    pageSubtitle.textContent = subtitle;
  },
  updateSyncInfo(sync) {
    if (!sync || !syncPillDesktop) return;
    syncPillDesktop.innerHTML = `<b>${sync.total_matches}</b> матчей · <b>${sync.analyzed_demo_matches}</b> .dem<br/>Синк: ${esc(fmtDateTime(sync.last_synced_utc))}`;
  },
  showAuth() {
    setChromeVisible(false);
    renderAuthView(viewRoot, () => bootAuthenticated());
  },
};

async function navigate(route, params = {}) {
  currentRoute = route;
  currentParams = params;
  setChromeVisible(true);
  setActiveNav(route);

  const navItem = NAV_ITEMS.find((i) => i.id === route);
  btnBack.classList.toggle("hidden", route !== "match-detail" && route !== "settings");
  if (navItem) {
    ctx.setHeader(navItem.title, "");
  } else if (route === "settings") {
    ctx.setHeader("Настройки и синхронизация", "");
  }

  window.scrollTo({ top: 0, behavior: "instant" });

  try {
    if (route === "dashboard") await renderDashboardView(viewRoot, ctx);
    else if (route === "matches") await renderMatchesView(viewRoot, ctx, params);
    else if (route === "match-detail") await renderMatchDetailView(viewRoot, ctx, params.id);
    else if (route === "clutches") await renderClutchesView(viewRoot, ctx);
    else if (route === "maps") await renderMapsView(viewRoot, ctx);
    else if (route === "progress") await renderProgressView(viewRoot, ctx);
    else if (route === "coach") await renderCoachView(viewRoot, ctx);
    else if (route === "settings") await renderSettingsView(viewRoot, ctx);
  } catch (err) {
    if (err instanceof ApiError && (err.status === 401 || err.code === "no_api_url")) {
      ctx.showAuth();
      return;
    }
    viewRoot.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">⚠️</div>
        <div class="empty-title">Не удалось загрузить данные</div>
        <div class="empty-desc">${esc(err.message || "Неизвестная ошибка")}</div>
        <div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap">
          <button class="btn btn-primary btn-sm" id="btn-retry">Повторить</button>
          <button class="btn btn-secondary btn-sm" id="btn-err-settings">Настройки API</button>
        </div>
      </div>
    `;
    viewRoot.querySelector("#btn-retry").addEventListener("click", () => navigate(currentRoute, currentParams));
    viewRoot.querySelector("#btn-err-settings").addEventListener("click", () => ctx.showAuth());
  }
}

async function bootAuthenticated() {
  await navigate("dashboard");
}

async function init() {
  buildNavs();

  btnBack.addEventListener("click", () => navigate(previousRoute || "dashboard"));
  btnSettings.addEventListener("click", () => {
    previousRoute = currentRoute === "settings" ? "dashboard" : currentRoute;
    navigate("settings");
  });
  btnRefresh.addEventListener("click", async () => {
    btnRefresh.classList.add("spinning");
    await navigate(currentRoute, currentParams);
    setTimeout(() => btnRefresh.classList.remove("spinning"), 350);
    toast("Данные обновлены", "success");
  });

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("./sw.js").catch(() => {});
  }

  const baseUrl = getApiUrl();
  if (!baseUrl) {
    ctx.showAuth();
    return;
  }

  try {
    const status = await api.authStatus();
    if (status.authenticated) {
      await bootAuthenticated();
    } else {
      ctx.showAuth();
    }
  } catch {
    ctx.showAuth();
  }
}

init();
