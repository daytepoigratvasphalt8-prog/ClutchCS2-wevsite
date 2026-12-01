import { esc } from "./utils.js";

/**
 * Renders a responsive interactive SVG line + area chart with optional rolling average overlay.
 */
export function renderLineChart(container, config) {
  const {
    points = [],
    valueKey,
    rollingKey = null,
    color = "#8B5CF6",
    rollingColor = "#22D3EE",
    unit = "",
    digits = 2,
    height = 175,
    minFloor = null,
    maxCeil = null,
  } = config;

  if (!container) return;
  if (!points.length) {
    container.innerHTML = `<div class="card-meta" style="padding:20px 0;text-align:center">Недостаточно данных для графика</div>`;
    return;
  }

  const W = 560;
  const H = height;
  const padL = 38;
  const padR = 14;
  const padT = 14;
  const padB = 26;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const vals = points.map((p) => Number(p[valueKey] ?? 0));
  const rollVals = rollingKey ? points.map((p) => Number(p[rollingKey] ?? 0)) : [];
  const allVals = vals.concat(rollVals);

  let minV = minFloor !== null ? minFloor : Math.min(...allVals);
  let maxV = maxCeil !== null ? maxCeil : Math.max(...allVals);
  if (minV === maxV) {
    minV = Math.max(0, minV - 1);
    maxV = maxV + 1;
  } else {
    const pad = (maxV - minV) * 0.12;
    if (minFloor === null) minV = Math.max(0, minV - pad);
    if (maxCeil === null) maxV = maxV + pad;
  }

  const xAt = (i) => (points.length === 1 ? padL + plotW / 2 : padL + (i / (points.length - 1)) * plotW);
  const yAt = (v) => padT + plotH - ((v - minV) / (maxV - minV)) * plotH;

  const mainCoords = points.map((p, i) => [xAt(i), yAt(Number(p[valueKey] ?? 0))]);
  const linePath = mainCoords.map((c, i) => `${i === 0 ? "M" : "L"}${c[0].toFixed(1)},${c[1].toFixed(1)}`).join(" ");
  const areaPath = `${linePath} L${mainCoords[mainCoords.length - 1][0].toFixed(1)},${(padT + plotH).toFixed(1)} L${mainCoords[0][0].toFixed(1)},${(padT + plotH).toFixed(1)} Z`;

  let rollPath = "";
  if (rollingKey && points.length > 1) {
    rollPath = points
      .map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(Number(p[rollingKey] ?? 0)).toFixed(1)}`)
      .join(" ");
  }

  const gradId = `grad_${Math.random().toString(36).slice(2, 8)}`;
  const gridSteps = 3;
  let gridSvg = "";
  for (let s = 0; s <= gridSteps; s++) {
    const v = minV + ((maxV - minV) * s) / gridSteps;
    const y = yAt(v);
    gridSvg += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="#26263A" stroke-dasharray="3,4" stroke-width="1"/>`;
    gridSvg += `<text x="${padL - 6}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="#767694" font-size="10">${v.toFixed(digits === 0 ? 0 : 1)}</text>`;
  }

  // X-axis sparse labels
  const step = Math.max(1, Math.ceil(points.length / 6));
  let xLabelsSvg = "";
  points.forEach((p, i) => {
    if (i % step === 0 || i === points.length - 1) {
      xLabelsSvg += `<text x="${xAt(i).toFixed(1)}" y="${H - 6}" text-anchor="middle" fill="#767694" font-size="10">${esc(p.label || `#${i + 1}`)}</text>`;
    }
  });

  const dotsSvg = mainCoords
    .map((c, i) => {
      const p = points[i];
      const dotFill = p.outcome === 0 ? "#22C55E" : p.outcome === 1 ? "#EF4444" : color;
      return `<circle class="chart-dot" data-idx="${i}" cx="${c[0].toFixed(1)}" cy="${c[1].toFixed(1)}" r="4" fill="${dotFill}" stroke="#0B0B11" stroke-width="1.5" style="cursor:pointer"/>`;
    })
    .join("");

  container.innerHTML = `
    <div class="chart-box">
      <svg class="chart-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${color}" stop-opacity="0.32"/>
            <stop offset="100%" stop-color="${color}" stop-opacity="0.01"/>
          </linearGradient>
        </defs>
        ${gridSvg}
        <path d="${areaPath}" fill="url(#${gradId})"/>
        <path d="${linePath}" fill="none" stroke="${color}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
        ${rollPath ? `<path d="${rollPath}" fill="none" stroke="${rollingColor}" stroke-width="2" stroke-dasharray="5,4" stroke-linecap="round"/>` : ""}
        ${dotsSvg}
        ${xLabelsSvg}
      </svg>
      <div class="chart-tooltip hidden"></div>
    </div>
  `;

  const tip = container.querySelector(".chart-tooltip");
  const box = container.querySelector(".chart-box");

  const showTip = (idx, ev) => {
    const p = points[idx];
    if (!p || !tip) return;
    const val = Number(p[valueKey] ?? 0).toFixed(digits);
    const rollTxt = rollingKey ? `<div>Среднее 5: <b style="color:${rollingColor}">${Number(p[rollingKey] ?? 0).toFixed(digits)}${unit}</b></div>` : "";
    tip.innerHTML = `
      <div style="font-weight:700;margin-bottom:2px">${esc(p.map_name || "")} · ${esc(p.label || "")}</div>
      <div>Значение: <b>${val}${unit}</b> ${p.score_display ? `(${esc(p.score_display)})` : ""}</div>
      ${rollTxt}
    `;
    tip.classList.remove("hidden");
    const rect = box.getBoundingClientRect();
    const clientX = ev.touches ? ev.touches[0].clientX : ev.clientX;
    const x = Math.min(rect.width - tip.offsetWidth - 6, Math.max(6, clientX - rect.left - tip.offsetWidth / 2));
    tip.style.left = `${x}px`;
    tip.style.top = `6px`;
  };

  container.querySelectorAll(".chart-dot").forEach((dot) => {
    const idx = Number(dot.dataset.idx);
    dot.addEventListener("mouseenter", (e) => showTip(idx, e));
    dot.addEventListener("click", (e) => showTip(idx, e));
    dot.addEventListener("touchstart", (e) => showTip(idx, e), { passive: true });
  });
  box.addEventListener("mouseleave", () => tip && tip.classList.add("hidden"));
}
