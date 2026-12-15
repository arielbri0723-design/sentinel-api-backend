// Envoltorio de Leaflet. Mantiene cuatro capas: zonas (círculos de radio),
// alertas (pines agrupados), ubicación y borrador.

import { CONFIG } from "./config.js?v=6";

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
  otro: "Otro",
});

const MAX_TOOLTIP = 90;

// El tipo llega del backend, pero se normaliza igual: solo se usa como clase
// CSS y nunca se interpola texto libre en el HTML del icono.
function kindOf(kind) {
  return Object.prototype.hasOwnProperty.call(KIND_COLORS, kind)
    ? kind
    : "otro";
}

function clusterIcon(cluster) {
  const count = cluster.getChildCount();
  const size = count >= 50 ? "lg" : count >= 10 ? "md" : "sm";
  return L.divIcon({
    className: `cluster-icon cluster-${size}`,
    html: `<span>${count}</span>`,
    iconSize: L.point(38, 38),
  });
}

export function createMapController(element) {
  const cfg = CONFIG;
  L.Icon.Default.imagePath = "/vendor/leaflet/images/";

  const map = L.map(element, {
    zoomControl: false,
    attributionControl: true,
    preferCanvas: true,
  }).setView(cfg.defaultCenter, cfg.defaultZoom);

  L.tileLayer(cfg.tileUrl, {
    maxZoom: cfg.tileMaxZoom,
    attribution: cfg.tileAttribution,
  }).addTo(map);

  L.control.zoom({ position: "bottomright" }).addTo(map);
  L.control
    .scale({ position: "bottomright", imperial: false, maxWidth: 110 })
    .addTo(map);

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

  return { map, alertsLayer, areasLayer, userLayer, draftLayer };
}

export function clearAlerts(controller) {
  controller.alertsLayer.clearLayers();
  controller.areasLayer.clearLayers();
}

export function renderAlerts(controller, alerts, onSelect) {
  clearAlerts(controller);

  for (const alert of alerts) {
    const kind = kindOf(alert.kind);
    const color = KIND_COLORS[kind];
    const latlng = [alert.latitude, alert.longitude];

    const circle = L.circle(latlng, {
      radius: alert.radius_m,
      color,
      weight: 2,
      opacity: 0.85,
      fillColor: color,
      fillOpacity: 0.1,
    }).addTo(controller.areasLayer);

    const marker = L.marker(latlng, {
      icon: L.divIcon({
        className: "alert-icon",
        html: `<span class="alert-dot dot-${kind}"></span>`,
        iconSize: L.point(24, 24),
        iconAnchor: L.point(12, 12),
      }),
      keyboard: true,
      riseOnHover: true,
      title: KIND_LABELS[kind],
    }).addTo(controller.alertsLayer);

    const text =
      alert.description.length > MAX_TOOLTIP
        ? `${alert.description.slice(0, MAX_TOOLTIP - 1)}…`
        : alert.description;

    for (const layer of [circle, marker]) {
      layer.bindTooltip(text, { direction: "top", opacity: 0.95 });
      layer.on("click", (event) => {
        L.DomEvent.stopPropagation(event);
        onSelect(alert.id);
      });
    }
  }
}

export function focusOn(controller, lat, lon, zoom) {
  controller.map.setView([lat, lon], zoom ?? controller.map.getZoom(), {
    animate: true,
  });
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
