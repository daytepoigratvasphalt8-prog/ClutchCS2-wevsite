import { api } from "../api.js";
import { mountRadar } from "../radar.js";
import { esc, fmtDate, fmtDateTime, fmtDuration, outcomeClass, skeletonHtml } from "../utils.js";

export async function renderMatchesView(root, ctx, initialFilter = {}) {
  const state = {
    map: initialFilter.map || "all",
    outcome: initialFilter.outcome || "",
    sort: "date",
    search: "",
  };

  root.innerHTML = `
    <div class="filters-bar">
      <input id="m-search" class="input" style="flex:1;min-width:150px" placeholder="Поиск по карте, счёту, режиму..." />
      <select id="m-map" class="select"><option value="all">Все карты</option></select>
      <select id="m-outcome" class="select">
        <option value="">Все исходы</option>
        <option value="win">Победы</option>
        <option value="loss">Поражения</option>
        <option value="tie">Ничьи</option>
      </select>
      <select id="m-sort" class="select">
        <option value="date">Сначала новые</option>
        <option value="rating">По Rating</option>
        <option value="kd">По K/D</option>
        <option value="adr">По ADR</option>
        <option value="kast">По KAST</option>
        <option value="hs">По HS%</option>
        <option value="kills">По убийствам</option>
      </select>
    </div>
    <div id="matches-list-root">${skeletonHtml(2)}</div>
  `;

  const listRoot = root.querySelector("#matches-list-root");
  const mapSel = root.querySelector("#m-map");
  let mapsLoaded = false;

  async function load() {
    listRoot.innerHTML = `<div class="skeleton" style="height:76px;margin-bottom:8px"></div><div class="skeleton" style="height:76px"></div>`;
    const data = await api.matches(state);
    if (!mapsLoaded) {
      mapSel.innerHTML = `<option value="all">Все карты</option>` +
        (data.available_maps || []).map((m) => `<option value="${esc(m.key)}">${esc(m.name)}</option>`).join("");
      mapSel.value = state.map;
      mapsLoaded = true;
    }

    if (!data.matches.length) {
      listRoot.innerHTML = `
        <div class="empty-state">
          <div class="empty-title">Матчи не найдены</div>
          <div class="empty-desc">Измените фильтры или синхронизируйте реальные матчи из ClutchCS2.</div>
        </div>
      `;
      return;
    }

    listRoot.innerHTML = `
      <div class="card-meta" style="margin-bottom:10px">Показано матчей: <b>${data.total}</b></div>
      <div class="match-list">
        ${data.matches.map((m) => `
          <div class="match-card" data-match-id="${m.id}">
            <div class="match-bar ${outcomeClass(m.outcome)}"></div>
            <div>
              <div class="match-top">
                <span class="match-map">${esc(m.map_name)}</span>
                <span class="badge badge-${outcomeClass(m.outcome)}">${esc(m.outcome_label)}</span>
                <span class="match-score">${esc(m.score_display)}</span>
                ${m.has_coach_data ? `<span class="badge badge-cyan">Coach .dem</span>` : ""}
              </div>
              <div class="match-sub">
                <span>${fmtDate(m.played_at_utc)}</span>
                <span>${esc(m.game_mode)}</span>
                <span>${esc(m.source_label)}</span>
                ${m.rounds_count > 0 ? `<span>${m.rounds_count} раундов</span>` : ""}
              </div>
            </div>
            <div class="match-metrics">
              <div class="match-kda">${esc(m.kda_display)}</div>
              <div class="match-adr">K/D ${m.kd_ratio.toFixed(2)} · ADR ${m.adr.toFixed(0)} · HS ${m.hs_percentage.toFixed(0)}%</div>
            </div>
          </div>
        `).join("")}
      </div>
    `;

    listRoot.querySelectorAll(".match-card").forEach((el) => {
      el.addEventListener("click", () => ctx.openMatch(Number(el.dataset.matchId)));
    });
  }

  let debounce;
  root.querySelector("#m-search").addEventListener("input", (e) => {
    clearTimeout(debounce);
    state.search = e.target.value;
    debounce = setTimeout(load, 220);
  });
  mapSel.addEventListener("change", (e) => { state.map = e.target.value; load(); });
  root.querySelector("#m-outcome").addEventListener("change", (e) => { state.outcome = e.target.value; load(); });
  root.querySelector("#m-sort").addEventListener("change", (e) => { state.sort = e.target.value; load(); });

  await load();
}

export async function renderMatchDetailView(root, ctx, matchId) {
  root.innerHTML = skeletonHtml(4);
  const data = await api.matchDetail(matchId);
  const m = data.match;
  const ct = data.side_split[0];
  const t = data.side_split[1];
  const coach = data.coach_report;

  ctx.setHeader(`${m.map_name} · ${m.score_display}`, `${fmtDateTime(m.played_at_utc)} · ${m.game_mode}`);

  const hasDemoCoach = Boolean(coach);
  const tabHtml = `
    <div class="tabs" id="md-tabs">
      <button class="tab-btn active" data-t="overview">Обзор и раунды</button>
      <button class="tab-btn" data-t="players">Игроки (${data.scoreboard.length})</button>
      ${hasDemoCoach ? `<button class="tab-btn" data-t="coach">Разбор .dem</button>` : ""}
      ${data.radar && data.radar.supported ? `<button class="tab-btn" data-t="radar">Карта</button>` : ""}
    </div>
  `;

  root.innerHTML = `
    <div class="card card-hero">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
        <div>
          <div style="display:flex;align-items:center;gap:8px">
            <span class="badge badge-${outcomeClass(m.outcome)}">${esc(m.outcome_label)}</span>
            <span style="font-size:22px;font-weight:900">${esc(m.score_display)}</span>
            <span class="badge badge-purple">${esc(m.source_label)}</span>
          </div>
          <div class="card-meta" style="margin-top:6px">
            ${esc(m.map_name)} · ${m.total_rounds} раундов · ${fmtDuration(m.duration_seconds)}
          </div>
        </div>
        ${coach ? `<div style="text-align:right">
          <div class="kpi-label">Coach Score</div>
          <div style="font-size:24px;font-weight:900;color:var(--cyan)">${coach.score.toFixed(1)}<span style="font-size:12px;color:var(--text-muted)">/100</span></div>
        </div>` : ""}
      </div>
    </div>

    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">K / D / A</div>
        <div class="kpi-value" style="font-size:20px">${esc(m.kda_display)}</div>
        <div class="kpi-sub">K/D: <b>${m.kd_ratio.toFixed(2)}</b></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">ADR / Урон</div>
        <div class="kpi-value" style="font-size:20px;color:var(--cyan)">${m.adr.toFixed(1)}</div>
        <div class="kpi-sub">Всего: ${m.damage} dmg</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">KAST / HS%</div>
        <div class="kpi-value" style="font-size:20px;color:var(--purple-bright)">${m.kast.toFixed(1)}%</div>
        <div class="kpi-sub">HS: ${m.hs_percentage.toFixed(1)}% (${m.headshots})</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Rating / MVP</div>
        <div class="kpi-value" style="font-size:20px">${m.rating.toFixed(2)}</div>
        <div class="kpi-sub">MVP: ${m.mvps} · Open: ${m.opening_kills}/${m.opening_deaths}</div>
      </div>
    </div>

    ${tabHtml}
    <div id="md-panel"></div>
  `;

  const panel = root.querySelector("#md-panel");

  function showTab(tab) {
    if (tab === "overview") {
      panel.innerHTML = `
        <div class="two-col">
          <div class="card">
            <div class="card-header"><h3 class="card-title"><span class="badge badge-ct">CT</span> Защита</h3></div>
            ${ct.has_data
              ? `<div style="font-size:18px;font-weight:800">${ct.rounds_won}/${ct.rounds} раундов (${ct.round_win_rate.toFixed(0)}%)</div>
                 <div class="card-meta" style="margin-top:6px">K/D ${ct.kd_ratio.toFixed(2)} · ADR ${ct.adr.toFixed(1)} · KAST ${ct.kast.toFixed(0)}%</div>`
              : `<div class="card-meta">Нет пораундовых данных для CT</div>`}
          </div>
          <div class="card">
            <div class="card-header"><h3 class="card-title"><span class="badge badge-t">T</span> Атака</h3></div>
            ${t.has_data
              ? `<div style="font-size:18px;font-weight:800">${t.rounds_won}/${t.rounds} раундов (${t.round_win_rate.toFixed(0)}%)</div>
                 <div class="card-meta" style="margin-top:6px">K/D ${t.kd_ratio.toFixed(2)} · ADR ${t.adr.toFixed(1)} · KAST ${t.kast.toFixed(0)}%</div>`
              : `<div class="card-meta">Нет пораундовых данных для T</div>`}
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Раунды матча</h3>
            <span class="card-meta">${data.rounds.length} записей</span>
          </div>
          ${data.rounds.length
            ? `<div class="rounds-strip">
                ${data.rounds.map((r) => `
                  <div class="round-tile ${r.from_coach_timeline ? "" : r.won ? "won" : "lost"}" title="${esc(r.end_reason)}">
                    <div class="round-num">Р${r.round_number}</div>
                    <div class="round-meta">${esc(r.player_side !== "—" ? r.player_side : r.winner_side)}</div>
                    <div class="round-meta">${r.kills > 0 ? `${r.kills}K` : r.survived ? "выж." : "—"}</div>
                  </div>
                `).join("")}
              </div>`
            : `<div class="card-meta">Подробная история раундов не сохранена для этого источника данных (импортируйте .dem в ClutchCS2).</div>`}
        </div>

        <div class="card">
          <div class="card-header"><h3 class="card-title">Мультикиллы и утилити</h3></div>
          <div style="display:flex;flex-wrap:wrap;gap:8px">
            <span class="badge badge-purple">2K: ${m.multikills_2k}</span>
            <span class="badge badge-purple">3K: ${m.multikills_3k}</span>
            <span class="badge badge-cyan">4K: ${m.multikills_4k}</span>
            <span class="badge badge-win">5K: ${m.multikills_5k}</span>
            <span class="badge badge-warn">Урон гранатами: ${m.utility_damage}</span>
            <span class="badge badge-cyan">Ослеплено врагов: ${m.enemies_flashed}</span>
          </div>
        </div>
      `;
    } else if (tab === "players") {
      if (!data.scoreboard.length) {
        panel.innerHTML = `<div class="empty-state"><div class="empty-title">Таблица игроков отсутствует</div><div class="empty-desc">Источник матча не предоставил статистику всех 10 участников.</div></div>`;
        return;
      }
      panel.innerHTML = `
        <div class="card">
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Игрок</th><th>Команда</th><th>K/D/A</th><th>K/D</th><th>ADR</th><th>KAST</th><th>HS%</th><th>Rating</th>
                </tr>
              </thead>
              <tbody>
                ${data.scoreboard.map((p) => `
                  <tr class="${p.is_tracked_player ? "me-row" : ""}">
                    <td>${esc(p.player_name)}</td>
                    <td><span class="badge ${p.is_tracked_team ? "badge-cyan" : "badge-tie"}">${p.is_tracked_team ? "Свои" : "Враги"}</span></td>
                    <td>${p.kills}/${p.deaths}/${p.assists}</td>
                    <td>${p.kd_ratio.toFixed(2)}</td>
                    <td>${p.adr.toFixed(1)}</td>
                    <td>${p.kast.toFixed(0)}%</td>
                    <td>${p.hs_percentage.toFixed(0)}%</td>
                    <td><b>${p.rating.toFixed(2)}</b></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
      `;
    } else if (tab === "coach" && coach) {
      const mistakes = coach.findings.filter((f) => f.kind === 0);
      const goods = coach.findings.filter((f) => f.kind === 1);
      panel.innerHTML = `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Дуэли по дистанциям и размены</h3>
            <span class="card-meta">Open WR: ${coach.duels.opening_win_rate.toFixed(0)}%</span>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px">
            <span class="badge badge-win">Разменов (Trade K): ${coach.duels.trade_kills}</span>
            <span class="badge badge-cyan">Разменянных смертей: ${coach.duels.traded_deaths}</span>
            ${coach.duels.ranges.map((r) => `<span class="badge badge-purple">${esc(r.label)}: ${r.kills}K / ${r.deaths}D</span>`).join("")}
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h3 class="card-title">Ошибки (${mistakes.length})</h3></div>
          ${mistakes.length
            ? mistakes.map((f) => `
              <div class="finding-card sev-${f.severity === 2 ? "major" : "minor"}">
                <div style="display:flex;justify-content:space-between;gap:8px;margin-bottom:4px">
                  <span class="finding-title" style="margin:0">${esc(f.title)}</span>
                  <span class="badge badge-loss">${esc(f.time_display)}</span>
                </div>
                <div class="finding-text">${esc(f.what_happened)}</div>
                <div class="finding-text">${esc(f.why_it_matters)}</div>
                <div class="finding-rec">→ ${esc(f.better_play)}</div>
              </div>
            `).join("")
            : `<div class="card-meta">Критичных ошибок по правилам CoachEngine не найдено.</div>`}
        </div>

        <div class="card">
          <div class="card-header"><h3 class="card-title">Удачные решения (${goods.length})</h3></div>
          ${goods.length
            ? goods.map((f) => `
              <div class="finding-card sev-good">
                <div style="display:flex;justify-content:space-between;gap:8px;margin-bottom:4px">
                  <span class="finding-title" style="margin:0">${esc(f.title)}</span>
                  <span class="badge badge-win">${esc(f.time_display)}</span>
                </div>
                <div class="finding-text">${esc(f.what_happened)}</div>
              </div>
            `).join("")
            : `<div class="card-meta">Удачных событий не выделено.</div>`}
        </div>
      `;
    } else if (tab === "radar" && data.radar) {
      panel.innerHTML = `<div class="card"><div id="match-radar-host"></div></div>`;
      mountRadar(panel.querySelector("#match-radar-host"), data.radar);
    }
  }

  root.querySelectorAll("#md-tabs .tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      root.querySelectorAll("#md-tabs .tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      showTab(btn.dataset.t);
    });
  });

  showTab("overview");
}
