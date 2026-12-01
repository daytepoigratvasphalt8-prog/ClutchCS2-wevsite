import { api } from "../api.js";
import { renderLineChart } from "../charts.js";
import { deltaHtml, esc, skeletonHtml } from "../utils.js";

export async function renderProgressView(root) {
  let range = "20";

  async function load() {
    root.innerHTML = skeletonHtml(2);
    const data = await api.progress(range);

    if (!data.series.length) {
      root.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">📈</div>
          <div class="empty-title">Нет данных для графиков прогресса</div>
          <div class="empty-desc">После синхронизации матчей здесь появятся динамика K/D, ADR и Win Rate.</div>
        </div>
      `;
      return;
    }

    const c = data.comparison;

    root.innerHTML = `
      <div class="chips" style="margin-bottom:14px">
        ${[["10", "Последние 10"], ["20", "Последние 20"], ["50", "Последние 50"], ["all", `Все (${data.total_matches})`]]
          .map(([val, lbl]) => `<button class="chip ${range === val ? "active" : ""}" data-range="${val}">${lbl}</button>`)
          .join("")}
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Последние ${c.sample_size} vs предыдущие ${c.sample_size} матчей</h3>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr><th>Метрика</th><th>Недавние</th><th>Предыдущие</th><th>Δ Изменение</th></tr>
            </thead>
            <tbody>
              <tr><td>K/D</td><td><b>${c.recent_kd.toFixed(2)}</b></td><td>${c.previous_kd.toFixed(2)}</td><td>${deltaHtml(c.kd_delta, "", 2)}</td></tr>
              <tr><td>ADR</td><td><b>${c.recent_adr.toFixed(1)}</b></td><td>${c.previous_adr.toFixed(1)}</td><td>${deltaHtml(c.adr_delta, "", 1)}</td></tr>
              <tr><td>Win Rate</td><td><b>${c.recent_win_rate.toFixed(1)}%</b></td><td>${c.previous_win_rate.toFixed(1)}%</td><td>${deltaHtml(c.win_rate_delta, "%", 1)}</td></tr>
              <tr><td>KAST</td><td><b>${c.recent_kast.toFixed(1)}%</b></td><td>${c.previous_kast.toFixed(1)}%</td><td>${deltaHtml(c.kast_delta, "%", 1)}</td></tr>
              <tr><td>HS%</td><td><b>${c.recent_hs.toFixed(1)}%</b></td><td>${c.previous_hs.toFixed(1)}%</td><td>${deltaHtml(c.hs_delta, "%", 1)}</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Динамика K/D</h3>
          <span class="card-meta">пунктир — среднее за 5</span>
        </div>
        <div id="chart-kd"></div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Динамика ADR</h3>
          <span class="card-meta">пунктир — среднее за 5</span>
        </div>
        <div id="chart-adr"></div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Накопленный Win Rate %</h3>
        </div>
        <div id="chart-wr"></div>
      </div>
    `;

    renderLineChart(root.querySelector("#chart-kd"), {
      points: data.series, valueKey: "kd_ratio", rollingKey: "rolling_kd",
      color: "#22D3EE", rollingColor: "#A78BFA", digits: 2, height: 175
    });
    renderLineChart(root.querySelector("#chart-adr"), {
      points: data.series, valueKey: "adr", rollingKey: "rolling_adr",
      color: "#8B5CF6", rollingColor: "#22D3EE", digits: 1, height: 175
    });
    renderLineChart(root.querySelector("#chart-wr"), {
      points: data.series, valueKey: "cumulative_win_rate",
      color: "#22C55E", unit: "%", digits: 1, height: 165, minFloor: 0, maxCeil: 100
    });

    root.querySelectorAll("[data-range]").forEach((btn) => {
      btn.addEventListener("click", () => { range = btn.dataset.range; load(); });
    });
  }

  await load();
}
