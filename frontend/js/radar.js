/**
 * Interactive HTML5 Canvas Radar viewer for ClutchCS2 DemoTimeline data
 * (MapCalibration normalized coordinates u,v in [0..1]).
 */
export function mountRadar(container, radarData) {
  if (!container || !radarData) return;

  if (!radarData.supported) {
    container.innerHTML = `<div class="card-meta">Калибровка координат для карты ${radarData.map_name} не поддерживается.</div>`;
    return;
  }

  let selectedRound = "all";
  let showTracks = true;
  let showKills = true;
  let showGrenades = true;
  let showZones = true;
  let bgImage = null;

  const roundOptions = [
    `<option value="all">Все раунды</option>`,
    ...(radarData.rounds || []).map((r) => `<option value="${r}">Раунд ${r}</option>`),
  ].join("");

  container.innerHTML = `
    <div class="radar-controls">
      <select class="select radar-round-sel">${roundOptions}</select>
      <label class="chip active"><input type="checkbox" class="rad-opt" data-k="tracks" checked style="display:none"/> Маршрут</label>
      <label class="chip active"><input type="checkbox" class="rad-opt" data-k="kills" checked style="display:none"/> Убийства/Смерти</label>
      <label class="chip active"><input type="checkbox" class="rad-opt" data-k="grenades" checked style="display:none"/> Гранаты</label>
      <label class="chip active"><input type="checkbox" class="rad-opt" data-k="zones" checked style="display:none"/> Зоны</label>
      <label class="btn btn-secondary btn-sm" style="cursor:pointer">
        PNG радара
        <input type="file" accept="image/png,image/jpeg,image/webp" class="rad-img-input" style="display:none"/>
      </label>
    </div>
    <div class="radar-wrap">
      <canvas class="radar-canvas" width="640" height="640"></canvas>
    </div>
    <div class="form-hint" style="margin-top:8px">
      Зелёные точки — убийства, красные кресты — смерти, фиолетовые линии — маршрут игрока, оранжевые круги — опасные K-Means-зоны.
      Подложка радара Valve не включена в репозиторий; можно подгрузить свой ${radarData.map_key}.png локально кнопкой выше.
    </div>
  `;

  const canvas = container.querySelector(".radar-canvas");
  const ctx = canvas.getContext("2d");

  function draw() {
    const W = canvas.width;
    const H = canvas.height;
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = "#0D0E16";
    ctx.fillRect(0, 0, W, H);

    if (bgImage) {
      ctx.globalAlpha = 0.85;
      ctx.drawImage(bgImage, 0, 0, W, H);
      ctx.globalAlpha = 1.0;
    } else {
      // Tactical grid when radar PNG is not provided
      ctx.strokeStyle = "rgba(139, 92, 246, 0.14)";
      ctx.lineWidth = 1;
      for (let i = 1; i < 8; i++) {
        const p = (W / 8) * i;
        ctx.beginPath(); ctx.moveTo(p, 0); ctx.lineTo(p, H); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(0, p); ctx.lineTo(W, p); ctx.stroke();
      }
      ctx.fillStyle = "rgba(158, 158, 184, 0.45)";
      ctx.font = "600 13px Inter, sans-serif";
      ctx.fillText(radarData.map_name.toUpperCase() + " (координатная сетка)", 14, 24);
    }

    const rMatch = (r) => selectedRound === "all" || Number(r) === Number(selectedRound);

    // 1. K-Means Danger Zones
    if (showZones && radarData.zones) {
      for (const z of radarData.zones) {
        if (z.radar_u == null || z.radar_v == null) continue;
        const x = z.radar_u * W;
        const y = z.radar_v * H;
        const rad = 22 + Math.min(28, z.deaths * 4);
        ctx.beginPath();
        ctx.arc(x, y, rad, 0, Math.PI * 2);
        ctx.fillStyle = z.is_dangerous ? "rgba(239, 68, 68, 0.22)" : "rgba(245, 158, 11, 0.16)";
        ctx.fill();
        ctx.strokeStyle = z.is_dangerous ? "rgba(239, 68, 68, 0.8)" : "rgba(245, 158, 11, 0.6)";
        ctx.lineWidth = 1.5;
        ctx.stroke();
        ctx.fillStyle = "#F4F4FA";
        ctx.font = "700 11px Inter, sans-serif";
        ctx.fillText(`${z.label} (${z.deaths}D)`, x - 22, y + 4);
      }
    }

    // 2. Player Tracks
    if (showTracks && radarData.tracks) {
      for (const tr of radarData.tracks) {
        if (!rMatch(tr.round_number) || !tr.points || tr.points.length < 2) continue;
        ctx.beginPath();
        tr.points.forEach((pt, idx) => {
          const x = pt[1] * W;
          const y = pt[2] * H;
          if (idx === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
        ctx.strokeStyle = tr.side === "CT" ? "rgba(56, 189, 248, 0.55)" : "rgba(167, 139, 250, 0.55)";
        ctx.lineWidth = selectedRound === "all" ? 1.5 : 2.6;
        ctx.stroke();
      }
    }

    // 3. Grenades
    if (showGrenades && radarData.grenades) {
      for (const g of radarData.grenades) {
        if (!rMatch(g.round_number)) continue;
        const x = g.u * W;
        const y = g.v * H;
        ctx.beginPath();
        ctx.arc(x, y, 5, 0, Math.PI * 2);
        ctx.fillStyle = g.kind === "Flashbang" ? "#FDE047" : g.kind === "Smoke" ? "#94A3B8" : "#FB923C";
        ctx.fill();
      }
    }

    // 4. Kills & Deaths
    if (showKills && radarData.kills) {
      for (const k of radarData.kills) {
        if (!rMatch(k.round_number)) continue;
        const x = k.u * W;
        const y = k.v * H;
        if (k.type === "kill") {
          ctx.beginPath();
          ctx.arc(x, y, 6, 0, Math.PI * 2);
          ctx.fillStyle = "#22C55E";
          ctx.fill();
          ctx.strokeStyle = "#0B0B11";
          ctx.lineWidth = 1.5;
          ctx.stroke();
        } else {
          ctx.strokeStyle = "#EF4444";
          ctx.lineWidth = 2.4;
          ctx.beginPath();
          ctx.moveTo(x - 5, y - 5); ctx.lineTo(x + 5, y + 5);
          ctx.moveTo(x + 5, y - 5); ctx.lineTo(x - 5, y + 5);
          ctx.stroke();
        }
      }
    }
  }

  container.querySelector(".radar-round-sel").addEventListener("change", (e) => {
    selectedRound = e.target.value;
    draw();
  });

  container.querySelectorAll(".rad-opt").forEach((inp) => {
    inp.addEventListener("change", () => {
      const k = inp.dataset.k;
      inp.parentElement.classList.toggle("active", inp.checked);
      if (k === "tracks") showTracks = inp.checked;
      if (k === "kills") showKills = inp.checked;
      if (k === "grenades") showGrenades = inp.checked;
      if (k === "zones") showZones = inp.checked;
      draw();
    });
  });

  container.querySelector(".rad-img-input").addEventListener("change", (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const img = new Image();
    img.onload = () => { bgImage = img; draw(); };
    img.src = URL.createObjectURL(file);
  });

  draw();
}
