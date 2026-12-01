import { api } from "../api.js";
import { deltaHtml, esc, skeletonHtml } from "../utils.js";

export async function renderMapsView(root, ctx) {
  root.innerHTML = skeletonHtml(2);
  const data = await api.maps();

  if (!data.maps.length) {
    root.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">🗺️</div>
        <div class="empty-title">Нет статистики по картам</div>
        <div class="empty-desc">Синхронизируйте реальные матчи из ClutchCS2, чтобы увидеть разбор пула карт и сторон CT/T.</div>
      </div>
    `;
    return;
  }

  const best = data.strongest[0];
  const worst = data.weakest[0];

  root.innerHTML = `
    <div class="two-col">
      ${best ? `
        <div class="card" style="border-color:rgba(34,197,94,0.4)">
          <div class="kpi-label" style="color:var(--win)">Сильная карта</div>
          <div style="font-size:20px;font-weight:900;margin:4px 0">${esc(best.display_name)}</div>
          <div class="card-meta">WR <b>${best.win_rate.toFixed(1)}%</b> · K/D <b>${best.kd_ratio.toFixed(2)}</b> · ${esc(best.record_display)}</div>
        </div>
      ` : ""}
      ${worst ? `
        <div class="card" style="border-color:rgba(239,68,68,0.4)">
          <div class="kpi-label" style="color:var(--loss)">Слабая карта</div>
          <div style="font-size:20px;font-weight:900;margin:4px 0">${esc(worst.display_name)}</div>
          <div class="card-meta">WR <b>${worst.win_rate.toFixed(1)}%</b> · K/D <b>${worst.kd_ratio.toFixed(2)}</b> · ${esc(worst.record_display)}</div>
        </div>
      ` : ""}
    </div>

    ${data.maps.map((m) => `
      <div class="card map-stat-card" data-map-key="${esc(m.map_key)}" style="cursor:pointer;border-left:4px solid ${esc(m.accent_hex)}">
        <div class="card-header" style="margin-bottom:8px">
          <div>
            <span style="font-size:16px;font-weight:800">${esc(m.display_name)}</span>
            <span class="card-meta" style="margin-left:8px">${esc(m.record_display)} (${m.matches_played})</span>
          </div>
          <span class="badge ${m.win_rate >= 50 ? "badge-win" : "badge-loss"}">WR ${m.win_rate.toFixed(1)}%</span>
        </div>

        <div class="bar-track" style="margin-bottom:10px">
          <div class="bar-fill" style="width:${Math.min(100, Math.max(4, m.win_rate))}%;background:${esc(m.accent_hex)}"></div>
        </div>

        <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:10px;font-variant-numeric:tabular-nums">
          <div>
            <div class="kpi-label">K/D</div>
            <div style="font-weight:800;font-size:14px">${m.kd_ratio.toFixed(2)} <span style="font-size:11px">(${deltaHtml(m.kd_delta_vs_overall, "", 2)})</span></div>
          </div>
          <div>
            <div class="kpi-label">ADR</div>
            <div style="font-weight:800;font-size:14px">${m.adr.toFixed(1)}</div>
          </div>
          <div>
            <div class="kpi-label">KAST</div>
            <div style="font-weight:800;font-size:14px">${m.kast.toFixed(0)}%</div>
          </div>
          <div>
            <div class="kpi-label">HS%</div>
            <div style="font-weight:800;font-size:14px">${m.hs_percentage.toFixed(0)}%</div>
          </div>
        </div>

        <div style="display:flex;gap:8px;flex-wrap:wrap;padding-top:8px;border-top:1px solid rgba(38,38,58,0.6);font-size:12px">
          <span class="badge badge-ct">CT: ${esc(m.ct_display)}</span>
          <span class="badge badge-t">T: ${esc(m.t_display)}</span>
        </div>
      </div>
    `).join("")}
  `;

  root.querySelectorAll(".map-stat-card").forEach((el) => {
    el.addEventListener("click", () => ctx.navigate("matches", { map: el.dataset.mapKey }));
  });
}
