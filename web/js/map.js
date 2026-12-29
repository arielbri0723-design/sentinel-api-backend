// Envoltorio de Leaflet. Mantiene capas de cobertura, zonas (círculos de
// radio), alertas (pines agrupados), ubicación y borrador.

import { CONFIG } from "./config.js?v=10";

export const KIND_COLORS = Object.freeze({
  accidente: "#d9480f",
  obra: "#f08c00",
  cierre: "#1c7ed6",
  clima: "#0ca678",
  otro: "#7048e8",
});

export const KIND_LABELS = Object.freeze({
  accidente: "Accidente",
  obra: "Obra",
  cierre: "Cierre",
  clima: "Clima",
  otro: "Aviso",
});

const MAX_TOOLTIP = 90;
const QUIET_AFTER_FOCUS_MS = 1100;

// Iconos estáticos por tipo (sin datos del usuario): SVG blanco sobre el color
// del tipo. Nunca se interpola texto libre en este HTML.
const KIND_GLYPHS = Object.freeze({
  accidente:
    '<path d="M12 3.5 2.8 19.5h18.4L12 3.5Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M12 9.2v4.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="16.6" r="1.1" fill="currentColor"/>',
  obra: '<path d="M8.2 20h7.6l-1.9-9.6h-3.8L8.2 20Z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/><path d="M9.2 14.2h5.6" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/><path d="M7.2 20h9.6" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
  cierre:
    '<circle cx="12" cy="12" r="7.6" fill="none" stroke="currentColor" stroke-width="2"/><path d="M7.2 12h9.6" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>',
  clima:
    '<path d="M12 4.2v15.6M4.4 8.1l15.2 7.8M19.6 8.1 4.4 15.9" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/>',
  otro: '<circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 10.8v4.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="7.8" r="1.15" fill="currentColor"/>',
});

// El tipo llega del backend, pero se normaliza igual: solo se usa como clase
// CSS y nunca se interpola texto libre en el HTML del icono.
function kindOf(kind) {
  return Object.prototype.hasOwnProperty.call(KIND_COLORS, kind)
    ? kind
    : "otro";
}

function areaStyle(color, selected) {
  if (selected) {
    return {
      color,
      fillColor: color,
      weight: 2.5,
      opacity: 0.9,
      fillOpacity: 0.14,
      dashArray: null,
    };
  }
  return {
    color,
    fillColor: color,
    weight: 1,
    opacity: 0.32,
    fillOpacity: 0.03,
    dashArray: "4 6",
  };
}

function alertIcon(
  kind,
  { selected = false, mine = false, confirmed = false } = {},
) {
  const classes = ["alert-pin", `pin-${kind}`];
  if (selected) classes.push("is-selected");
  if (mine) classes.push("is-mine");
  if (confirmed) classes.push("has-confirmations");
  const badges = [
    confirmed ? '<span class="pin-check" aria-hidden="true">✓</span>' : "",
    mine ? '<span class="pin-mine" aria-hidden="true">★</span>' : "",
  ].join("");
  const svg = `<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" focusable="false">${KIND_GLYPHS[kind]}</svg>`;
  return L.divIcon({
    className: classes.join(" "),
    html: `<span class="alert-pin-inner pin-bg-${kind}">${svg}</span>${badges}`,
    iconSize: L.point(36, 36),
    iconAnchor: L.point(18, 18),
    tooltipAnchor: L.point(0, -18),
  });
}

function clusterIcon(cluster) {
  const counts = new Map();
  for (const marker of cluster.getAllChildMarkers()) {
    const kind = kindOf(marker.options.kind);
    counts.set(kind, (counts.get(kind) || 0) + 1);
  }
  let dominant = "otro";
  let best = 0;
  for (const [kind, count] of counts) {
    if (count > best) {
      dominant = kind;
      best = count;
    }
  }
  const count = cluster.getChildCount();
  const size = count >= 50 ? 48 : count >= 10 ? 42 : 36;
  const sizeClass = count >= 50 ? "lg" : count >= 10 ? "md" : "sm";
  return L.divIcon({
    className: `cluster-icon cluster-${sizeClass} cluster-kind-${dominant}`,
    html: `<span>${count}</span>`,
    iconSize: L.point(size, size),
  });
}

function agoText(iso) {
  const created = new Date(iso).getTime();
  if (!Number.isFinite(created)) return "";
  const minutes = Math.max(0, Math.floor((Date.now() - created) / 60000));
  if (minutes < 1) return "recién";
  if (minutes < 60) return `hace ${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `hace ${hours} h`;
  const days = Math.floor(hours / 24);
  return `hace ${days} ${days === 1 ? "día" : "días"}`;
}

function confirmationsText(count) {
  const n = Number(count) || 0;
  if (n === 0) return "Sin confirmaciones";
  return n === 1 ? "1 confirmación" : `${n} confirmaciones`;
}

function tipNode(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function tooltipContent(alert, { mine }) {
  const kind = kindOf(alert.kind);
  const wrapper = tipNode("div", "alert-tip");

  const head = tipNode("div", "alert-tip-head");
  head.append(
    tipNode("span", `dot dot-${kind}`),
    tipNode("span", "", KIND_LABELS[kind]),
  );
  if (mine) head.append(tipNode("span", "alert-tip-mine", "tuya"));
  wrapper.append(head);

  const description =
    alert.description.length > MAX_TOOLTIP
      ? `${alert.description.slice(0, MAX_TOOLTIP - 1)}…`
      : alert.description;
  wrapper.append(tipNode("p", "alert-tip-desc", description));

  const ago = agoText(alert.created_at);
  const meta = [ago, confirmationsText(alert.confirmations_count)]
    .filter(Boolean)
    .join(" · ");
  wrapper.append(tipNode("div", "alert-tip-meta", meta));
  return wrapper;
}

export function createMapController(element) {
  const cfg = CONFIG;
  L.Icon.Default.imagePath = "/vendor/leaflet/images/";

  const map = L.map(element, {
    zoomControl: false,
    attributionControl: true,
    preferCanvas: true,
  }).setView(cfg.defaultCenter, cfg.defaultZoom);

  const tileLayer = L.tileLayer(cfg.tileUrl, {
    maxZoom: cfg.tileMaxZoom,
    attribution: cfg.tileAttribution,
  }).addTo(map);

  L.control.zoom({ position: "bottomright" }).addTo(map);
  L.control
    .scale({ position: "bottomright", imperial: false, maxWidth: 110 })
    .addTo(map);

  // La cobertura punteada muestra el radio fijo de búsqueda (5 km) sobre el
  // centro que se consultó por última vez.
  const coverageLayer = L.layerGroup().addTo(map);
  // Los círculos de radio no se agrupan: se dibujan aparte para que el área
  // cubierta siga visible aunque el pin esté dentro de un grupo.
  const areasLayer = L.layerGroup().addTo(map);
  const alertsLayer = L.markerClusterGroup({
    maxClusterRadius: 48,
    disableClusteringAtZoom: 16,
    showCoverageOnHover: false,
    spiderfyOnMaxZoom: true,
    removeOutsideVisibleBounds: true,
    iconCreateFunction: clusterIcon,
  }).addTo(map);
  const userLayer = L.layerGroup().addTo(map);
  const draftLayer = L.layerGroup().addTo(map);

  return {
    map,
    tileLayer,
    coverageLayer,
    alertsLayer,
    areasLayer,
    userLayer,
    draftLayer,
    entries: new Map(),
    selectedId: null,
    myIds: new Set(),
    quietUntil: 0,
  };
}

export function clearAlerts(controller) {
  controller.alertsLayer.clearLayers();
  controller.areasLayer.clearLayers();
  controller.entries.clear();
}

export function renderAlerts(controller, alerts, onSelect, options = {}) {
  clearAlerts(controller);
  if (options.selectedId !== undefined) {
    controller.selectedId = options.selectedId;
  }
  if (options.myIds) controller.myIds = options.myIds;

  const selectedId = controller.selectedId;
  for (const alert of alerts) {
    const kind = kindOf(alert.kind);
    const color = KIND_COLORS[kind];
    const latlng = [alert.latitude, alert.longitude];
    const mine = controller.myIds.has(alert.id);
    const confirmed = (alert.confirmations_count || 0) > 0;
    const selected = alert.id === selectedId;

    const circle = L.circle(latlng, {
      radius: alert.radius_m,
      ...areaStyle(color, selected),
    }).addTo(controller.areasLayer);

    const marker = L.marker(latlng, {
      icon: alertIcon(kind, { selected, mine, confirmed }),
      keyboard: true,
      riseOnHover: true,
      title: mine ? `${KIND_LABELS[kind]} (tuya)` : KIND_LABELS[kind],
      kind,
      zIndexOffset: selected ? 1000 : 0,
    }).addTo(controller.alertsLayer);

    const tooltipOptions = {
      direction: "top",
      opacity: 0.95,
      className: "alert-tooltip",
    };
    const content = () => tooltipContent(alert, { mine });
    const select = (event) => {
      L.DomEvent.stopPropagation(event);
      // En táctil el toque abre el tooltip; al abrir el detalle sobra y puede
      // quedar tapando el panel.
      if (typeof marker.closeTooltip === "function") marker.closeTooltip();
      if (typeof circle.closeTooltip === "function") circle.closeTooltip();
      onSelect(alert.id);
    };
    marker.bindTooltip(content, tooltipOptions);
    circle.bindTooltip(content, tooltipOptions);
    marker.on("click", select);
    circle.on("click", select);
    if (selected) circle.bringToFront();

    controller.entries.set(alert.id, { alert, marker, circle, color });
  }
}

export function setSelectedAlert(controller, id) {
  const nextId = id || null;
  const previousId = controller.selectedId;
  if (previousId === nextId) return;
  controller.selectedId = nextId;

  for (const targetId of [previousId, nextId]) {
    if (!targetId) continue;
    const entry = controller.entries.get(targetId);
    if (!entry) continue;
    const selected = targetId === nextId;
    const kind = kindOf(entry.alert.kind);
    entry.marker.setIcon(
      alertIcon(kind, {
        selected,
        mine: controller.myIds.has(targetId),
        confirmed: (entry.alert.confirmations_count || 0) > 0,
      }),
    );
    entry.marker.setZIndexOffset(selected ? 1000 : 0);
    entry.circle.setStyle(areaStyle(entry.color, selected));
    if (selected) entry.circle.bringToFront();
  }
}

export function setSearchCoverage(controller, lat, lon, radiusM) {
  controller.coverageLayer.clearLayers();
  L.circle([lat, lon], {
    radius: radiusM,
    color: "#0b3b36",
    weight: 1.5,
    opacity: 0.3,
    dashArray: "6 8",
    fillColor: "#0b3b36",
    fillOpacity: 0.015,
    interactive: false,
  }).addTo(controller.coverageLayer);
}

export function clearCoverage(controller) {
  controller.coverageLayer.clearLayers();
}

export function focusOn(controller, lat, lon, zoom) {
  const targetZoom = zoom ?? controller.map.getZoom();
  // Que el movimiento programático no dispare la búsqueda automática al soltar.
  controller.quietUntil = Date.now() + QUIET_AFTER_FOCUS_MS;
  if (typeof controller.map.flyTo === "function") {
    controller.map.flyTo([lat, lon], targetZoom, {
      animate: true,
      duration: 0.6,
    });
  } else {
    controller.map.setView([lat, lon], targetZoom, { animate: true });
  }
}

export function setUserMarker(controller, lat, lon, accuracy) {
  controller.userLayer.clearLayers();

  // Precisión del GPS: un halo suave ayuda a entender por qué el punto baila.
  if (Number.isFinite(accuracy) && accuracy > 40) {
    L.circle([lat, lon], {
      radius: Math.min(accuracy, 2000),
      color: "#1c7ed6",
      weight: 1,
      opacity: 0.35,
      fillColor: "#1c7ed6",
      fillOpacity: 0.08,
      interactive: false,
    }).addTo(controller.userLayer);
  }

  L.circleMarker([lat, lon], {
    radius: 7,
    color: "#fff",
    weight: 3,
    fillColor: "#1c7ed6",
    fillOpacity: 1,
  })
    .bindTooltip("Estás acá", { direction: "top" })
    .addTo(controller.userLayer);
}

export function setDraft(controller, lat, lon) {
  controller.draftLayer.clearLayers();
  const marker = L.marker([lat, lon], { draggable: true }).addTo(
    controller.draftLayer,
  );
  marker.bindTooltip("Lugar de la alerta", { direction: "top" });
  return marker;
}

export function clearDraft(controller) {
  controller.draftLayer.clearLayers();
}

export function centerOf(controller) {
  const c = controller.map.getCenter();
  return [c.lat, c.lng];
}
