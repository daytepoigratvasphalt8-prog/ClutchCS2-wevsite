import { api } from "../api.js";
import { renderLineChart } from "../charts.js";
import { deltaHtml, esc, fmtDate, fmtDateTime, outcomeClass, skeletonHtml } from "../utils.js";

export async function renderDashboardView(root, ctx) {
  root.innerHTML = skeletonHtml(4);
  const data = await api.dashboard();
  const ov = data.overview;
  const comp = data.comparison;
  const prof = data.profile;
  const sync = data.sync_status;

  ctx.updateSyncInfo(sync);

  if (ov.total_matches === 0) {
    root.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">📡</div>
        <div class="empty-title">Реальные матчи ещё не синхронизированы</div>
        <div class="empty-desc">
          Веб-интерфейс не показывает фиктивные или демо-данные. Запустите <b>sync-agent/run_sync_once.bat</b>
          на вашем ПК с ClutchCS2 или загрузите экспортированный JSON-снапшот на странице настроек.
        </div>
        <button class="btn btn-primary" id="btn-go-settings">Открыть синхронизацию</button>
      </div>
    `;
    root.querySelector("#btn-go-settings").addEventListener("click", () => ctx.navigate("settings"));
    return;
  }

  const profileHtml = prof
    ? `
      <div class="card card-hero">
        <div class="profile-row">
          ${prof.avatar_url
            ? `<img class="avatar" src="${esc(prof.avatar_url)}" alt="" />`
            : `<div class="avatar">${esc((prof.persona_name || "C")[0].toUpperCase())}</div>`}
          <div style="min-width:0;flex:1">
            <div class="profile-name">${esc(prof.persona_name || prof.steam_id64)}</div>
            <div class="profile-tags">
              ${prof.premier_rating ? `<span class="badge badge-purple">Premier ${esc(prof.premier_rating)}</span>` : ""}
              ${prof.faceit_level ? `<span class="badge badge-warn">${esc(prof.faceit_level)}</span>` : ""}
              ${prof.cs2_playtime_hours ? `<span class="badge badge-cyan">${Number(prof.cs2_playtime_hours).toFixed(0)} ч CS2</span>` : ""}
              ${ov.current_win_streak >= 2 ? `<span class="badge badge-win">🔥 Серия ${ov.current_win_streak}W</span>` : ""}
            </div>
          </div>
        </div>
        ${prof.leetify && Object.values(prof.leetify).some((v) => v !== null && v !== undefined)
          ? `<div style="display:grid;grid-template-columns:repeat(5,1fr);gap:6px;margin-top:14px;padding-top:12px;border-top:1px solid rgba(255,255,255,0.07);text-align:center">
              ${[
                ["Aim", prof.leetify.aim],
                ["Pos", prof.leetify.positioning],
                ["Util", prof.leetify.utility],
                ["Clutch", prof.leetify.clutch],
                ["Open", prof.leetify.opening],
              ].map(([lbl, val]) => `
                <div>
                  <div style="font-size:10px;color:var(--text-muted)">${lbl}</div>
                  <div style="font-size:13px;font-weight:800;color:var(--purple-bright)">${val != null ? Number(val).toFixed(1) : "—"}</div>
                </div>
              `).join("")}
            </div>`
          : ""}
      </div>
    `
    : "";

  const weakSpotsHtml = (data.weak_spots || []).length
    ? `
      <div class="card">
        <div class="card-header">
          <h2 class="card-title">Что проседает</h2>
          <span class="card-meta">Локальная диагностика</span>
        </div>
        ${data.weak_spots.map((w) => `
          <div class="finding-card sev-${esc((w.severity_label || "warning").toLowerCase())}">
            <div class="finding-title">${esc(w.title)}</div>
            <div class="finding-text">${esc(w.evidence)}</div>
          </div>
        `).join("")}
      </div>
    `
    : "";

  root.innerHTML = `
    ${profileHtml}

    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Матчи</div>
        <div class="kpi-value">${ov.total_matches}</div>
        <div class="kpi-sub">
          <span class="delta-up">${ov.wins}W</span> ·
          <span class="delta-down">${ov.losses}L</span>
          ${ov.ties > 0 ? `· <span>${ov.ties}T</span>` : ""}
        </div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">Win Rate</div>
        <div class="kpi-value" style="color:${ov.win_rate >= 50 ? "var(--win)" : "var(--loss)"}">${ov.win_rate.toFixed(1)}%</div>
        <div class="kpi-sub">5 vs 5: ${deltaHtml(comp.win_rate_delta, "%", 1)}</div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">K/D Ratio</div>
        <div class="kpi-value" style="color:var(--cyan)">${ov.kd_ratio.toFixed(2)}</div>
        <div class="kpi-sub">5 vs 5: ${deltaHtml(comp.kd_delta, "", 2)}</div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">${ov.has_adr ? "ADR" : "Rating"}</div>
        <div class="kpi-value" style="color:var(--purple-bright)">${ov.has_adr ? ov.adr.toFixed(1) : ov.average_rating.toFixed(2)}</div>
        <div class="kpi-sub">${ov.has_adr ? `5 vs 5: ${deltaHtml(comp.adr_delta, "", 1)}` : `KAST ${ov.kast.toFixed(1)}%`}</div>
      </div>
    </div>

    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">KAST / HS%</div>
        <div class="kpi-value" style="font-size:19px">${ov.has_kast ? ov.kast.toFixed(1) + "%" : "—"} <span style="color:var(--text-muted);font-size:13px">/ ${ov.hs_percentage.toFixed(0)}%</span></div>
        <div class="kpi-sub">Clutch Rating: <b>${ov.average_rating.toFixed(2)}</b></div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">Клатчи 1vN</div>
        <div class="kpi-value" style="font-size:19px">${data.clutch_summary.total > 0 ? data.clutch_summary.win_rate.toFixed(0) + "%" : "—"}</div>
        <div class="kpi-sub">${data.clutch_summary.total > 0 ? `${data.clutch_summary.wins}/${data.clutch_summary.total} из .dem` : "Нужен импорт .dem"}</div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">Лучшая карта</div>
        <div class="kpi-value" style="font-size:18px;color:var(--win)">${esc(ov.best_map)}</div>
        <div class="kpi-sub">Слабая: ${esc(ov.weakest_map)}</div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">Opening WR</div>
        <div class="kpi-value" style="font-size:19px">${ov.opening_win_rate > 0 ? ov.opening_win_rate.toFixed(1) + "%" : "—"}</div>
        <div class="kpi-sub">Мультикиллов: ${ov.total_multikills}</div>
      </div>
    </div>

    <div class="card">
      <div class="card-header">
        <h2 class="card-title">Общий прогресс (последние матчи)</h2>
        <div class="chips" id="dash-metric-chips">
          <button class="chip active" data-m="kd">K/D</button>
          <button class="chip" data-m="adr">ADR</button>
          <button class="chip" data-m="rating">Rating</button>
        </div>
      </div>
      <div id="dash-chart"></div>
    </div>

    ${weakSpotsHtml}

    <div class="card">
      <div class="card-header">
        <h2 class="card-title">Последние матчи</h2>
        <button class="btn btn-secondary btn-sm" id="btn-all-matches">Все матчи</button>
      </div>
      <div class="match-list">
        ${data.recent_matches.map((m) => `
          <div class="match-card" data-match-id="${m.id}">
            <div class="match-bar ${outcomeClass(m.outcome)}"></div>
            <div>
              <div class="match-top">
                <span class="match-map">${esc(m.map_name)}</span>
                <span class="badge badge-${outcomeClass(m.outcome)}">${esc(m.outcome_label)}</span>
                <span class="match-score">${esc(m.score_display)}</span>
                ${m.has_coach_data ? `<span class="badge badge-cyan">.dem</span>` : ""}
              </div>
              <div class="match-sub">
                <span>${fmtDate(m.played_at_utc)}</span>
                <span>${esc(m.game_mode)}</span>
                <span>Rating ${m.rating.toFixed(2)}</span>
              </div>
            </div>
            <div class="match-metrics">
              <div class="match-kda">${esc(m.kda_display)}</div>
              <div class="match-adr">K/D ${m.kd_ratio.toFixed(2)} · ADR ${m.adr.toFixed(0)}</div>
            </div>
          </div>
        `).join("")}
      </div>
      <div class="form-hint" style="margin-top:10px;text-align:right">
        Обновлено: ${fmtDateTime(sync.last_synced_utc)} · режим: ${esc(sync.mode)}
      </div>
    </div>
  `;

  const chartBox = root.querySelector("#dash-chart");
  const drawDashChart = (metric) => {
    const cfg = {
      kd: { valueKey: "kd_ratio", rollingKey: "rolling_kd", color: "#22D3EE", rollingColor: "#A78BFA", digits: 2 },
      adr: { valueKey: "adr", rollingKey: "rolling_adr", color: "#8B5CF6", rollingColor: "#22D3EE", digits: 1 },
      rating: { valueKey: "rating", rollingKey: null, color: "#A78BFA", digits: 2 },
    }[metric];
    renderLineChart(chartBox, { points: data.progress_recent, ...cfg, height: 165 });
  };
  drawDashChart("kd");

  root.querySelectorAll("#dash-metric-chips .chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      root.querySelectorAll("#dash-metric-chips .chip").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      drawDashChart(btn.dataset.m);
    });
  });

  root.querySelector("#btn-all-matches").addEventListener("click", () => ctx.navigate("matches"));
  root.querySelectorAll(".match-card").forEach((card) => {
    card.addEventListener("click", () => ctx.openMatch(Number(card.dataset.matchId)));
  });
}
