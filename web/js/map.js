// Envoltorio de Leaflet. Mantiene tres capas: alertas, ubicación y borrador.

import { CONFIG } from "./config.js?v=3";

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

export function createMapController(element) {
  const cfg = CONFIG;
  L.Icon.Default.imagePath = "/vendor/leaflet/images/";

  const map = L.map(element, {
    zoomControl: false,
    attributionControl: true,
    preferCanvas: true,
  }).setView(cfg.defaultCenter, cfg.defaultZoom);

  L.tileLayer(cfg.tileUrl, {
    maxZoom: 19,
    attribution: cfg.tileAttribution,
  }).addTo(map);

  L.control.zoom({ position: "bottomright" }).addTo(map);

  const alertsLayer = L.layerGroup().addTo(map);
  const userLayer = L.layerGroup().addTo(map);
  const draftLayer = L.layerGroup().addTo(map);

  return { map, alertsLayer, userLayer, draftLayer };
}

export function renderAlerts(controller, alerts, onSelect) {
  controller.alertsLayer.clearLayers();

  for (const alert of alerts) {
    const color = KIND_COLORS[alert.kind] || KIND_COLORS.otro;
    const latlng = [alert.latitude, alert.longitude];

    const circle = L.circle(latlng, {
      radius: alert.radius_m,
      color,
      weight: 2,
      opacity: 0.9,
      fillColor: color,
      fillOpacity: 0.14,
    }).addTo(controller.alertsLayer);

    const dot = L.circleMarker(latlng, {
      radius: 6,
      color: "#fff",
      weight: 2,
      fillColor: color,
      fillOpacity: 1,
    }).addTo(controller.alertsLayer);

    const text =
      alert.description.length > MAX_TOOLTIP
        ? `${alert.description.slice(0, MAX_TOOLTIP - 1)}…`
        : alert.description;

    for (const layer of [circle, dot]) {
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

export function setUserMarker(controller, lat, lon) {
  controller.userLayer.clearLayers();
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
