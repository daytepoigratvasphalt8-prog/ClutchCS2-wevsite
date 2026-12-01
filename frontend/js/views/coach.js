import { api } from "../api.js";
import { esc, skeletonHtml } from "../utils.js";

export async function renderCoachView(root, ctx) {
  root.innerHTML = skeletonHtml(2);
  const data = await api.coach();
  const stat = data.statistical_report;
  const plan = data.training_plan;
  const gSum = data.grenades_summary;

  let activeTab = data.analyzed_demo_matches > 0 ? "demo" : "stats";

  root.innerHTML = `
    <div class="tabs" id="coach-tabs">
      <button class="tab-btn ${activeTab === "demo" ? "active" : ""}" data-t="demo">Coach .dem (${data.analyzed_demo_matches})</button>
      <button class="tab-btn ${activeTab === "stats" ? "active" : ""}" data-t="stats">Диагностика</button>
      <button class="tab-btn ${activeTab === "grenades" ? "active" : ""}" data-t="grenades">Гранаты (${gSum.total})</button>
    </div>
    <div id="coach-panel"></div>
  `;

  const panel = root.querySelector("#coach-panel");

  function renderInsightList(items, emptyText) {
    if (!items || !items.length) return `<div class="card-meta">${esc(emptyText)}</div>`;
    return items.map((i) => `
      <div class="finding-card sev-${esc((i.severity_label || "info").toLowerCase())}">
        <div style="display:flex;justify-content:space-between;gap:8px;margin-bottom:4px">
          <span class="finding-title" style="margin:0">${esc(i.title)}</span>
          <span class="badge badge-purple">${esc(i.category)}</span>
        </div>
        <div class="finding-text">${esc(i.evidence)}</div>
        ${i.recommendation ? `<div class="finding-rec">→ ${esc(i.recommendation)}</div>` : ""}
      </div>
    `).join("");
  }

  function showTab(t) {
    if (t === "stats") {
      panel.innerHTML = `
        <div class="card card-hero">
          <div style="font-weight:800;font-size:15px">${esc(stat.provider_name)}</div>
          <div class="card-meta" style="margin-top:4px">${esc(stat.status_message)}</div>
        </div>
        <div class="card">
          <div class="card-header"><h3 class="card-title">Слабые стороны</h3></div>
          ${renderInsightList(stat.weaknesses, "Нет данных для расчёта.")}
        </div>
        <div class="card">
          <div class="card-header"><h3 class="card-title">Повторяющиеся проблемы</h3></div>
          ${renderInsightList(stat.recurring_issues, "Явных повторяющихся просадок не выявлено.")}
        </div>
        <div class="card">
          <div class="card-header"><h3 class="card-title">Тренды и рекомендации</h3></div>
          ${renderInsightList([...(stat.trends || []), ...(stat.recommendations || [])], "Нет рекомендаций.")}
        </div>
      `;
    } else if (t === "demo") {
      if (data.analyzed_demo_matches === 0) {
        panel.innerHTML = `
          <div class="empty-state">
            <div class="empty-icon">🧠</div>
            <div class="empty-title">Нет проанализированных .dem-матчей</div>
            <div class="empty-desc">
              Импортируйте файлы <code>.dem</code> в десктопном ClutchCS2 v1.8+ и синхронизируйте базу.
              Здесь появятся повторяющиеся ошибки (смерти без размена, изоляция, опасные K-Means-зоны) и персональный план тренировок.
            </div>
          </div>
        `;
        return;
      }

      const mistakes = (data.findings || []).filter((f) => f.kind === 0);
      panel.innerHTML = `
        <div class="card card-hero">
          <div class="card-header" style="margin-bottom:6px">
            <h3 class="card-title">Персональный план тренировок</h3>
            <span class="badge badge-cyan">${plan.analyzed_matches} матчей .dem</span>
          </div>
          ${(plan.notes || []).map((n) => `<div class="card-meta" style="margin-bottom:6px">${esc(n)}</div>`).join("")}
          ${(plan.tasks || []).map((task) => `
            <div class="finding-card sev-warning">
              <div class="finding-title">${esc(task.title)}</div>
              <div class="finding-text">${esc(task.description)}</div>
              <div class="finding-rec">Цель: ${esc(task.target)}</div>
            </div>
          `).join("")}
          ${(plan.fixed || []).length
            ? `<div style="margin-top:10px">
                <div class="kpi-label" style="color:var(--win);margin-bottom:6px">Исправленные ошибки</div>
                ${plan.fixed.map((fx) => `<div class="badge badge-win" style="margin:0 6px 6px 0">✓ ${esc(fx.title)}</div>`).join("")}
              </div>`
            : ""}
          ${(plan.weak_maps || []).length || (plan.side_notes || []).length
            ? `<div style="margin-top:10px;display:flex;flex-wrap:wrap;gap:6px">
                ${(plan.side_notes || []).map((s) => `<span class="badge badge-purple">${esc(s)}</span>`).join("")}
                ${(plan.weak_maps || []).map((w) => `<span class="badge badge-loss">${esc(w)}</span>`).join("")}
              </div>`
            : ""}
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Последние ошибки из .dem (${mistakes.length})</h3>
          </div>
          ${mistakes.length
            ? mistakes.slice(0, 40).map((f) => `
              <div class="finding-card sev-${f.severity === 2 ? "major" : "minor"}">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px">
                  <span class="finding-title" style="margin:0">${esc(f.title)}</span>
                  <div style="display:flex;gap:6px;align-items:center">
                    <span class="badge badge-loss">${esc(f.map_name)} · ${esc(f.time_display)}</span>
                    <button class="btn btn-secondary btn-sm btn-go-m" data-mid="${f.match_record_id}">Открыть</button>
                  </div>
                </div>
                <div class="finding-text">${esc(f.what_happened)}</div>
                <div class="finding-rec">→ ${esc(f.better_play)}</div>
              </div>
            `).join("")
            : `<div class="card-meta">Ошибок в последних разборах не обнаружено.</div>`}
        </div>
      `;

      panel.querySelectorAll(".btn-go-m").forEach((btn) => {
        btn.addEventListener("click", () => ctx.openMatch(Number(btn.dataset.mid)));
      });
    } else if (t === "grenades") {
      if (gSum.total === 0) {
        panel.innerHTML = `<div class="empty-state"><div class="empty-title">Нет данных по гранатам</div><div class="empty-desc">Grenade Review заполняется после импорта .dem в ClutchCS2 v1.8+.</div></div>`;
        return;
      }
      panel.innerHTML = `
        <div class="kpi-grid">
          <div class="kpi-card"><div class="kpi-label">Эффективно</div><div class="kpi-value" style="color:var(--win)">${gSum.effective}</div></div>
          <div class="kpi-card"><div class="kpi-label">Нейтрально</div><div class="kpi-value">${gSum.neutral}</div></div>
          <div class="kpi-card"><div class="kpi-label">Неэффективно</div><div class="kpi-value" style="color:var(--warn)">${gSum.ineffective}</div></div>
          <div class="kpi-card"><div class="kpi-label">Вред союзникам</div><div class="kpi-value" style="color:var(--loss)">${gSum.harmful}</div></div>
        </div>
        <div class="card">
          <div class="card-header"><h3 class="card-title">История бросков (${data.grenades.length})</h3></div>
          ${data.grenades.map((g) => {
            const sevCls = g.verdict === "Effective" ? "sev-good" : g.verdict === "Harmful" ? "sev-major" : g.verdict === "Ineffective" ? "sev-minor" : "sev-info";
            const badgeCls = g.verdict === "Effective" ? "badge-win" : g.verdict === "Harmful" ? "badge-loss" : g.verdict === "Ineffective" ? "badge-warn" : "badge-tie";
            return `
              <div class="finding-card ${sevCls}">
                <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:4px">
                  <span class="finding-title" style="margin:0">${esc(g.map_name)} · ${esc(g.title)}</span>
                  <span class="badge ${badgeCls}">${esc(g.verdict_label)}</span>
                </div>
                <div class="finding-text">${esc(g.effect)} — ${esc(g.comment)}</div>
                <div class="finding-rec">→ ${esc(g.alternative)}</div>
              </div>
            `;
          }).join("")}
        </div>
      `;
    }
  }

  root.querySelectorAll("#coach-tabs .tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      root.querySelectorAll("#coach-tabs .tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      showTab(btn.dataset.t);
    });
  });

  showTab(activeTab);
}
