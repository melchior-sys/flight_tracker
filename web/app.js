const state = {
  mode: "current", // current | reality | audit
  markers: [],
  validIndex: 0,
  knownIndex: 0,
  map: null,
  mapLayer: null,
};

const NODE_COLORS = {
  Flight: "#38bdf8",
  Aircraft: "#a78bfa",
  Airport: "#34d399",
  Gate: "#fbbf24",
  Terminal: "#fb923c",
  Booking: "#f472b6",
  Passenger: "#e879f9",
  Airline: "#60a5fa",
};

async function api(path, options = {}) {
  const res = await fetch(path, options);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function formatDelay(minutes) {
  return `${minutes > 0 ? "+" : ""}${minutes}m`;
}

function currentQueryUrl() {
  if (state.mode === "current" || state.markers.length === 0) return "/api/graph";
  const v = state.markers[state.validIndex];
  if (state.mode === "reality") {
    return `/api/graph?valid_at=${encodeURIComponent(v)}`;
  }
  const k = state.markers[state.knownIndex];
  return `/api/graph?valid_at=${encodeURIComponent(v)}&known_at=${encodeURIComponent(k)}`;
}

function updateScrubberUI() {
  const validGroup = document.getElementById("validSliderGroup");
  const knownGroup = document.getElementById("knownSliderGroup");
  const validSlider = document.getElementById("validSlider");
  const knownSlider = document.getElementById("knownSlider");
  const readout = document.getElementById("scrubberReadout");

  const maxIdx = Math.max(0, state.markers.length - 1);
  validSlider.max = maxIdx;
  knownSlider.max = maxIdx;
  if (state.validIndex > maxIdx) state.validIndex = maxIdx;
  if (state.knownIndex > maxIdx) state.knownIndex = maxIdx;
  validSlider.value = state.validIndex;
  knownSlider.value = state.knownIndex;

  validGroup.hidden = state.mode === "current";
  knownGroup.hidden = state.mode !== "audit";

  const vTs = state.markers[state.validIndex] || "—";
  const kTs = state.markers[state.knownIndex] || "—";
  document.getElementById("validLabel").textContent = vTs;
  document.getElementById("knownLabel").textContent = kTs;

  if (state.mode === "current") {
    readout.textContent = "Mode: Current Truth (Latest Knowledge)";
  } else if (state.mode === "reality") {
    readout.textContent = `Mode: As-Of Reality @ ${vTs}`;
  } else {
    readout.textContent = `Mode: Audit — Reality @ ${vTs} as believed @ ${kTs}`;
  }
}

function renderStats(stats) {
  const bar = document.getElementById("statsBar");
  bar.innerHTML = `
    <span class="stat-pill">Entities: <strong>${stats.entities || 0}</strong></span>
    <span class="stat-pill">Active Facts: <strong>${stats.active_edges || 0}</strong></span>
    <span class="stat-pill">History / Superseded: <strong>${stats.historical_or_superseded_edges || 0}</strong></span>
    <span class="stat-pill">Episodes: <strong>${stats.episodes || 0}</strong></span>
    <span class="stat-pill">Telemetry Pts: <strong>${stats.telemetry_points || 0}</strong></span>
  `;
}

function renderConnections(connections) {
  const container = document.getElementById("connectionsList");
  if (!connections.length) {
    container.innerHTML = `<div class="risk-card">No multi-leg connections yet. Seed demo or paste a multi-leg ticket!</div>`;
    return;
  }
  container.innerHTML = connections
    .map(
      (c) => `
      <div class="risk-card risk-${c.risk_level}">
        <div><strong>${c.inbound_flight.replace("Flight:", "")} → ${c.outbound_flight.replace("Flight:", "")}</strong> @ <strong>${c.hub || `${c.inbound_arrival_airport || "?"} ≠ ${c.outbound_departure_airport || "?"}`}</strong></div>
        <div style="margin-top:4px;color:#cbd5e1;">
          Risk: <strong>${c.risk_level}</strong>
          ${c.layover_minutes !== null ? `(${c.layover_minutes} min buffer)` : ""}
        </div>
        ${c.reason ? `<div style="margin-top:4px;font-size:0.78rem;color:#fca5a5;">${c.reason}</div>` : ""}
        <div style="margin-top:4px;font-size:0.75rem;color:#94a3b8;">
          In (${c.inbound_arrival_type}): ${c.inbound_arrival || "—"} | Out (${c.outbound_departure_type}): ${c.outbound_departure || "—"}
        </div>
      </div>`
    )
    .join("");
}

function renderFlights(flights) {
  const tbody = document.querySelector("#flightsTable tbody");
  if (!flights.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="color:#8ea1c7;">No flights tracked yet. Click "Seed Demo Scenario" or paste a ticket above.</td></tr>`;
    return;
  }
  tbody.innerHTML = flights
    .map((f) => {
      const depStr = [
        f.scheduled_departure ? `S: ${f.scheduled_departure.slice(11, 16)}Z` : "",
        f.estimated_departure ? `E: ${f.estimated_departure.slice(11, 16)}Z` : "",
        f.actual_departure ? `A: ${f.actual_departure.slice(11, 16)}Z` : "",
      ]
        .filter(Boolean)
        .join(" / ");
      return `
        <tr data-flight-id="${f.flight_id}">
          <td><strong>${f.flight_number}</strong><div style="font-size:0.72rem;color:#8ea1c7;">${f.flight_date || ""} ${f.callsign ? "· " + f.callsign : ""}</div></td>
          <td>${f.origin || "?"} → ${f.destination || "?"}</td>
          <td><span class="pill pill-${f.status || "Unknown"}">${f.status || "Unknown"}</span></td>
          <td>${f.aircraft || "—"}</td>
          <td>${[f.departure_terminal, f.departure_gate].filter(Boolean).join(" / ") || "—"}</td>
          <td style="font-family:monospace;font-size:0.76rem;">${depStr || "—"}</td>
          <td>${f.delay_minutes != null ? formatDelay(f.delay_minutes) : "—"}</td>
          <td>${f.revisions_recorded}</td>
        </tr>`;
    })
    .join("");

  tbody.querySelectorAll("tr[data-flight-id]").forEach((tr) => {
    tr.addEventListener("click", () => loadDossier(tr.dataset.flightId));
  });
}

function renderMap(routes, telemetry) {
  const container = document.getElementById("mapContainer");
  if (typeof window.L !== "undefined") {
    if (!state.map) {
      state.map = L.map(container).setView([26, 55], 3);
      L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
        attribution: "&copy; OpenStreetMap &copy; CARTO",
        maxZoom: 18,
      }).addTo(state.map);
      state.mapLayer = L.layerGroup().addTo(state.map);
    }
    state.mapLayer.clearLayers();
    const bounds = [];

    routes.forEach((r) => {
      const p1 = [r.origin.lat, r.origin.lon];
      const p2 = [r.destination.lat, r.destination.lon];
      bounds.push(p1, p2);
      L.polyline([p1, p2], { color: "#38bdf8", weight: 2, dashArray: "6 6" }).addTo(state.mapLayer);
      L.circleMarker(p1, { radius: 5, color: "#34d399", fillOpacity: 0.9 })
        .bindTooltip(`${r.origin.code} (${r.origin.city})`)
        .addTo(state.mapLayer);
      L.circleMarker(p2, { radius: 5, color: "#34d399", fillOpacity: 0.9 })
        .bindTooltip(`${r.destination.code} (${r.destination.city})`)
        .addTo(state.mapLayer);
    });

    telemetry.forEach((tp) => {
      const pos = [tp.lat, tp.lon];
      bounds.push(pos);
      L.circleMarker(pos, { radius: 7, color: "#fbbf24", fillColor: "#f59e0b", fillOpacity: 1 })
        .bindPopup(
          `<strong>${tp.callsign || tp.icao24}</strong><br/>Alt: ${tp.altitude_m ?? "ground"}m<br/>Speed: ${tp.velocity_ms ?? "?"} m/s<br/>Observed: ${tp.observed_at}`
        )
        .addTo(state.mapLayer);
    });

    if (bounds.length) {
      state.map.fitBounds(bounds, { padding: [30, 30], maxZoom: 6 });
    }
    return;
  }

  // Offline SVG fallback map
  document.getElementById("mapBadge").textContent = "Offline SVG World Projection";
  const proj = (lat, lon) => [((lon + 180) / 360) * 900, ((90 - lat) / 180) * 300];
  let svg = `<svg viewBox="0 0 900 300" style="width:100%;height:100%;">`;
  routes.forEach((r) => {
    const [x1, y1] = proj(r.origin.lat, r.origin.lon);
    const [x2, y2] = proj(r.destination.lat, r.destination.lon);
    svg += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#38bdf8" stroke-width="2" stroke-dasharray="5,5"/>`;
    svg += `<circle cx="${x1}" cy="${y1}" r="5" fill="#34d399"/><text x="${x1 + 7}" y="${y1 + 4}" fill="#e6edf7" font-size="11">${r.origin.code}</text>`;
    svg += `<circle cx="${x2}" cy="${y2}" r="5" fill="#34d399"/><text x="${x2 + 7}" y="${y2 + 4}" fill="#e6edf7" font-size="11">${r.destination.code}</text>`;
  });
  telemetry.forEach((tp) => {
    const [x, y] = proj(tp.lat, tp.lon);
    svg += `<circle cx="${x}" cy="${y}" r="6" fill="#fbbf24"/><text x="${x + 8}" y="${y - 4}" fill="#fde68a" font-size="11">${tp.callsign || tp.icao24}</text>`;
  });
  svg += `</svg>`;
  container.innerHTML = svg;
}

function renderGraph(nodes, edges) {
  const svg = document.getElementById("graphSvg");
  const entityEdges = edges.filter((e) => e.object_id);
  document.getElementById("graphBadge").textContent = `${nodes.length} nodes / ${edges.length} active facts`;

  if (!nodes.length) {
    svg.innerHTML = `<text x="480" y="180" text-anchor="middle" fill="#8ea1c7" font-size="14">No temporal graph entities yet.</text>`;
    return;
  }

  // Group nodes in columns by entity type for a crisp readable layout
  const order = ["Passenger", "Booking", "Flight", "Aircraft", "Airport", "Terminal", "Gate", "Airline"];
  const columns = new Map();
  nodes.forEach((n) => {
    const col = order.includes(n.type) ? n.type : "Other";
    if (!columns.has(col)) columns.set(col, []);
    columns.get(col).push(n);
  });

  const activeCols = [...columns.keys()];
  const coords = new Map();
  const W = 960, H = 360;
  activeCols.forEach((colName, cIdx) => {
    const colNodes = columns.get(colName);
    const x = 80 + (activeCols.length === 1 ? 400 : (cIdx * (W - 160)) / (activeCols.length - 1));
    colNodes.forEach((node, nIdx) => {
      const y = ((nIdx + 1) * H) / (colNodes.length + 1);
      coords.set(node.id, { x, y, node });
    });
  });

  let html = `<defs><marker id="arrow" viewBox="0 0 10 10" refX="22" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#475569"/></marker></defs>`;

  entityEdges.forEach((e) => {
    const a = coords.get(e.subject_id);
    const b = coords.get(e.object_id);
    if (!a || !b) return;
    const mx = (a.x + b.x) / 2;
    const my = (a.y + b.y) / 2 - 6;
    const stroke = e.predicate === "includes_flight" ? "#f472b6" : "#475569";
    html += `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="${stroke}" stroke-width="1.5" marker-end="url(#arrow)"/>`;
    html += `<text x="${mx}" y="${my}" text-anchor="middle" fill="#94a3b8" font-size="9">${e.predicate}</text>`;
  });

  coords.forEach(({ x, y, node }) => {
    const color = NODE_COLORS[node.type] || "#94a3b8";
    html += `<g style="cursor:pointer" data-node="${node.id}">
      <circle cx="${x}" cy="${y}" r="14" fill="${color}" fill-opacity="0.2" stroke="${color}" stroke-width="2"/>
      <text x="${x}" y="${y + 26}" text-anchor="middle" fill="#e6edf7" font-size="10">${node.name}</text>
      <text x="${x}" y="${y + 3}" text-anchor="middle" fill="${color}" font-size="8" font-weight="bold">${node.type.slice(0, 3).toUpperCase()}</text>
    </g>`;
  });
  svg.innerHTML = html;
}

async function loadDossier(flightId) {
  const data = await api(`/api/flights/${encodeURIComponent(flightId)}`);
  const card = document.getElementById("dossierCard");
  card.hidden = false;
  document.getElementById("dossierTitle").textContent = `Temporal Dossier — ${data.flight.name}`;

  const historyHtml = Object.entries(data.history_by_predicate)
    .map(
      ([pred, items]) => `
      <div class="timeline-item">
        <strong>${pred}</strong>
        ${items
          .map(
            (i) =>
              `<div style="font-size:0.74rem;color:#cbd5e1;">→ ${i.value} <span style="color:#8ea1c7;">[${i.valid_from.slice(11, 16)}Z .. ${i.valid_to.startsWith("9999") ? "∞" : i.valid_to.slice(11, 16) + "Z"}] (rec ${i.recorded_at.slice(11, 16)}Z)</span></div>`
          )
          .join("")}
      </div>`
    )
    .join("");

  const causalHtml = data.causal_aircraft_chain.length
    ? data.causal_aircraft_chain
        .map(
          (c) =>
            `<div class="timeline-item">Shared Aircraft <strong>${c.shared_aircraft}</strong> ← <strong>${c.related_flight_id.replace("Flight:", "")}</strong> (${c.route})<br/><span style="color:#fbbf24;">Status: ${c.status || "?"} ${c.delay_minutes ? formatDelay(c.delay_minutes) : ""} ${c.delay_reason ? "— " + c.delay_reason : ""}</span></div>`
        )
        .join("")
    : `<div style="color:#8ea1c7;">No shared inbound aircraft rotation detected yet.</div>`;

  const retroHtml = data.retroactive_corrections.length
    ? data.retroactive_corrections
        .map(
          (r) =>
            `<div class="timeline-item"><strong>${r.predicate} = ${r.value}</strong><br/><span style="color:#f472b6;">Valid from ${r.valid_from} but reported ${r.reporting_lag_minutes}m later at ${r.recorded_at}</span></div>`
        )
        .join("")
    : `<div style="color:#8ea1c7;">No retroactive corrections logged for this flight.</div>`;

  document.getElementById("dossierContent").innerHTML = `
    <div class="dossier-box"><h3>Predicate History (Bi-Temporal)</h3>${historyHtml}</div>
    <div class="dossier-box"><h3>Inbound Aircraft Causal Chain</h3>${causalHtml}<h3 style="margin-top:1rem;">Retroactive Corrections Detected</h3>${retroHtml}</div>
  `;
}

async function refresh() {
  const snap = await api(currentQueryUrl());
  if (snap.timeline_markers && snap.timeline_markers.length) {
    const prevLen = state.markers.length;
    state.markers = snap.timeline_markers;
    if (prevLen === 0) {
      state.validIndex = state.markers.length - 1;
      state.knownIndex = state.markers.length - 1;
    }
  } else {
    state.markers = [];
  }
  updateScrubberUI();
  renderStats(snap.stats);
  renderConnections(snap.connection_risks);
  renderFlights(snap.flights);
  renderMap(snap.routes, snap.telemetry);
  renderGraph(snap.nodes, snap.edges);
}

// Event Listeners
document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    btn.classList.add("active");
    state.mode = btn.dataset.mode;
    updateScrubberUI();
    refresh();
  });
});

document.getElementById("validSlider").addEventListener("input", (e) => {
  state.validIndex = Number(e.target.value);
  updateScrubberUI();
  refresh();
});

document.getElementById("knownSlider").addEventListener("input", (e) => {
  state.knownIndex = Number(e.target.value);
  updateScrubberUI();
  refresh();
});

document.getElementById("btnIngest").addEventListener("click", async () => {
  const text = document.getElementById("ticketInput").value.trim();
  const valid_from = document.getElementById("validFromInput").value.trim() || undefined;
  const out = document.getElementById("ingestResult");
  if (!text) return;
  try {
    const res = await api("/api/ingest/ticket", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, valid_from }),
    });
    out.hidden = false;
    out.textContent = JSON.stringify(res, null, 2);
    await refresh();
  } catch (err) {
    out.hidden = false;
    out.textContent = `Error: ${err.message}`;
  }
});

document.getElementById("btnSeedDemo").addEventListener("click", async () => {
  await api("/api/demo/seed", { method: "POST" });
  state.markers = [];
  await refresh();
});

document.getElementById("btnPollLive").addEventListener("click", async () => {
  const res = await api("/api/poll", { method: "POST" });
  const out = document.getElementById("ingestResult");
  out.hidden = false;
  out.textContent = JSON.stringify(res, null, 2);
  await refresh();
});

document.getElementById("btnReset").addEventListener("click", async () => {
  await api("/api/reset", { method: "POST" });
  state.markers = [];
  document.getElementById("dossierCard").hidden = true;
  await refresh();
});

document.getElementById("btnCloseDossier").addEventListener("click", () => {
  document.getElementById("dossierCard").hidden = true;
});

refresh();
