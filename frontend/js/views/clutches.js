import { api } from "../api.js";
import { esc, fmtDate, skeletonHtml } from "../utils.js";

export async function renderClutchesView(root, ctx) {
  const state = { type: "", result: "" };

  async function load() {
    root.innerHTML = skeletonHtml(2);
    const data = await api.clutches(state);

    if (!data.has_demo_data) {
      root.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">🎯</div>
          <div class="empty-title">Нет данных .dem для Clutch Review</div>
          <div class="empty-desc">
            Ситуации <b>1v1–1v5</b> восстанавливаются ядром <b>CoachEngine</b> из событий демозаписей
            (<code>CoachRounds</code> + <code>CoachKills</code> + <code>CoachTracks</code>).
            Импортируйте хотя бы один файл <code>.dem</code> в ClutchCS2 v1.8+ и выполните синхронизацию.
          </div>
          ${data.leetify_clutch_rating != null
            ? `<div style="margin-top:12px"><span class="badge badge-purple">Leetify Clutch Rating: ${Number(data.leetify_clutch_rating).toFixed(2)}</span></div>`
            : ""}
        </div>
      `;
      return;
    }

    const s = data.summary;
    root.innerHTML = `
      <div class="card card-hero">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
          <div>
            <div class="kpi-label">Общий процент побед в клатчах</div>
            <div style="font-size:32px;font-weight:900;color:var(--cyan);line-height:1.1;margin-top:4px">${s.win_rate.toFixed(1)}%</div>
            <div class="card-meta" style="margin-top:4px">
              Успешных: <b style="color:var(--win)">${s.wins}</b> · Неудачных: <b style="color:var(--loss)">${s.losses}</b> · Всего: <b>${s.attempts}</b>
            </div>
          </div>
          <div style="text-align:right">
            <span class="badge badge-purple">Разобрано .dem: ${data.analyzed_demo_matches}</span>
            ${data.leetify_clutch_rating != null
              ? `<div class="card-meta" style="margin-top:6px">Leetify Clutch: <b>${Number(data.leetify_clutch_rating).toFixed(2)}</b></div>`
              : ""}
          </div>
        </div>
      </div>

      <div class="clutch-grid">
        ${data.breakdown.map((b) => `
          <div class="clutch-box ${state.type === b.type ? "active" : ""}" data-ctype="${b.type}">
            <div class="clutch-type">${b.type}</div>
            <div class="clutch-wr" style="color:${b.attempts === 0 ? "var(--text-muted)" : b.win_rate >= 50 ? "var(--win)" : "var(--text-primary)"}">
              ${b.attempts > 0 ? b.win_rate.toFixed(0) + "%" : "—"}
            </div>
            <div class="clutch-cnt">${b.wins}W / ${b.losses}L</div>
          </div>
        `).join("")}
      </div>

      <div class="chips" style="margin-bottom:14px">
        <button class="chip ${state.type === "" ? "active" : ""}" data-clear-type="1">Все 1vN</button>
        <button class="chip ${state.result === "" ? "active" : ""}" data-res="">Любой исход</button>
        <button class="chip ${state.result === "won" ? "active" : ""}" data-res="won">Только выигранные</button>
        <button class="chip ${state.result === "lost" ? "active" : ""}" data-res="lost">Только проигранные</button>
      </div>

      ${data.history.length
        ? data.history.map((c) => `
          <div class="finding-card ${c.won ? "sev-good" : "sev-major"}">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px">
              <div style="display:flex;align-items:center;gap:7px">
                <span class="badge ${c.won ? "badge-win" : "badge-loss"}">${esc(c.clutch_type)} ${c.won ? "WIN" : "LOSS"}</span>
                <span style="font-weight:800;font-size:14px">${esc(c.map_name)} · Р${c.round_number}</span>
                <span class="badge ${c.side === "CT" ? "badge-ct" : "badge-t"}">${esc(c.side)}</span>
              </div>
              <button class="btn btn-secondary btn-sm btn-open-match" data-mid="${c.match_record_id}">
                Матч · ${fmtDate(c.played_at_utc)}
              </button>
            </div>
            <div class="finding-text">${esc(c.summary)}</div>
            ${(c.done_well || []).length ? `<div class="finding-text" style="color:var(--win)">✓ ${esc(c.done_well.join(" "))}</div>` : ""}
            ${(c.mistakes || []).length ? `<div class="finding-text" style="color:#FCA5A5">✕ ${esc(c.mistakes.join(" "))}</div>` : ""}
            ${(c.improve || []).length ? `<div class="finding-rec">→ ${esc(c.improve.join(" "))}</div>` : ""}
          </div>
        `).join("")
        : `<div class="empty-state"><div class="empty-title">Нет клатчей по выбранному фильтру</div></div>`}
    `;

    root.querySelectorAll(".clutch-box").forEach((box) => {
      box.addEventListener("click", () => {
        state.type = state.type === box.dataset.ctype ? "" : box.dataset.ctype;
        load();
      });
    });
    const clr = root.querySelector("[data-clear-type]");
    if (clr) clr.addEventListener("click", () => { state.type = ""; load(); });
    root.querySelectorAll("[data-res]").forEach((btn) => {
      btn.addEventListener("click", () => { state.result = btn.dataset.res; load(); });
    });
    root.querySelectorAll(".btn-open-match").forEach((btn) => {
      btn.addEventListener("click", () => ctx.openMatch(Number(btn.dataset.mid)));
    });
  }

  await load();
}
