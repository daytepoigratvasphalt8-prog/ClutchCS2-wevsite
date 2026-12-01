import { api, clearSession, getApiUrl, getUsername, setApiUrl } from "../api.js";
import { esc, fmtDateTime, skeletonHtml, toast } from "../utils.js";

export async function renderSettingsView(root, ctx) {
  root.innerHTML = skeletonHtml(2);
  let status = null;
  try {
    status = await api.syncStatus();
  } catch (e) {
    status = null;
  }

  root.innerHTML = `
    <div class="card card-hero">
      <div class="card-header"><h3 class="card-title">Статус синхронизации</h3></div>
      ${status
        ? `<div style="display:grid;gap:6px;font-size:13px">
            <div>Режим сервера: <span class="badge badge-cyan">${esc(status.mode)}</span></div>
            <div>Последняя синхронизация: <b>${fmtDateTime(status.last_synced_utc)}</b></div>
            <div>Реальных матчей: <b>${status.total_matches}</b> · с разбором .dem: <b>${status.analyzed_demo_matches}</b></div>
            <div>Раундов в БД: <b>${status.rounds_count}</b> · SteamID64: <b>${esc(status.tracked_steam_id64 || "—")}</b></div>
            ${status.last_source_host ? `<div>ПК-источник: <b>${esc(status.last_source_host)}</b></div>` : ""}
          </div>`
        : `<div class="card-meta">Не удалось получить статус сервера.</div>`}
    </div>

    ${status && status.mode === "cloud" ? `
      <div class="card">
        <div class="card-header"><h3 class="card-title">Ручной импорт снапшота (.json)</h3></div>
        <div class="card-meta" style="margin-bottom:10px">
          Если на ПК не запущен фоновый <code>run_sync_watch.bat</code>, выполните
          <code>python clutch_sync.py --export snapshot.json</code> и загрузите файл здесь.
        </div>
        <label class="btn btn-secondary btn-full" style="cursor:pointer">
          Выбрать snapshot.json и загрузить
          <input id="snap-file-input" type="file" accept=".json,application/json" style="display:none"/>
        </label>
      </div>
    ` : ""}

    <div class="card">
      <div class="card-header"><h3 class="card-title">Подключение и аккаунт</h3></div>
      <div class="form-group">
        <label class="form-label">Текущий URL API</label>
        <input id="set-api-url" class="input input-full" value="${esc(getApiUrl())}" />
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button id="btn-save-url" class="btn btn-primary btn-sm">Сохранить URL</button>
        <button id="btn-logout" class="btn btn-danger btn-sm">Выйти (${esc(getUsername() || "аккаунт")})</button>
      </div>
    </div>
  `;

  const snapInput = root.querySelector("#snap-file-input");
  if (snapInput) {
    snapInput.addEventListener("change", async (e) => {
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      try {
        const text = await file.text();
        const obj = JSON.parse(text);
        const res = await api.uploadSnapshot(obj);
        toast(`Загружено: новых ${res.matches_imported}, обновлено ${res.matches_updated}`, "success");
        renderSettingsView(root, ctx);
      } catch (err) {
        toast(`Ошибка импорта: ${err.message}`, "error");
      }
    });
  }

  root.querySelector("#btn-save-url").addEventListener("click", () => {
    const val = root.querySelector("#set-api-url").value.trim();
    setApiUrl(val);
    toast("URL сервера обновлён", "success");
    ctx.navigate("dashboard");
  });

  root.querySelector("#btn-logout").addEventListener("click", () => {
    clearSession();
    ctx.showAuth();
  });
}
