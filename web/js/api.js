// Cliente HTTP mínimo para la API de Sentinel.
// La sesión es un token Bearer: se guarda en localStorage con vencimiento y se
// borra ante un 401. En producción todo comparte origen, así que no hay CORS.

import { CONFIG } from "./config.js?v=10";

const TOKEN_KEY = "sentinel.session.v1";

// La API renueva la sesión con el uso (30 días desde la última petición).
// El cliente hace lo mismo con su copia local para no cerrar sesión solo.
const SESSION_TTL_MS = 30 * 24 * 60 * 60 * 1000;

export class ApiError extends Error {
  constructor(status, message, retryAfter = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

function apiBase() {
  return CONFIG.apiBase || "";
}

function readSession() {
  try {
    const raw = localStorage.getItem(TOKEN_KEY);
    if (!raw) return null;
    const data = JSON.parse(raw);
    if (!data || typeof data.token !== "string") return null;
    if (data.expiresAt && Date.now() >= data.expiresAt) {
      localStorage.removeItem(TOKEN_KEY);
      return null;
    }
    return data;
  } catch {
    return null;
  }
}

function saveSession(tokenResponse) {
  // Se descuentan 15 segundos para no usar un token en el borde del vencimiento.
  const ttl = Math.max(0, Number(tokenResponse.expires_in) || 0);
  const expiresAt = Date.now() + Math.max(0, ttl - 15) * 1000;
  localStorage.setItem(
    TOKEN_KEY,
    JSON.stringify({ token: tokenResponse.access_token, expiresAt }),
  );
}

export function hasSession() {
  return readSession() !== null;
}

// Estira el vencimiento local cada vez que la API confirma que la sesión vale.
function touchSession() {
  let data;
  try {
    data = JSON.parse(localStorage.getItem(TOKEN_KEY) || "null");
  } catch {
    return;
  }
  if (!data || typeof data.token !== "string") return;
  data.expiresAt = Date.now() + SESSION_TTL_MS;
  localStorage.setItem(TOKEN_KEY, JSON.stringify(data));
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
}

function formatDetail(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === "string") return item;
        const field = Array.isArray(item.loc)
          ? item.loc.filter((part) => part !== "body").join(".")
          : "";
        const message = item.msg || "valor inválido";
        return field ? `${field}: ${message}` : message;
      })
      .join("; ");
  }
  return null;
}

async function request(path, { method = "GET", body, auth = true, signal } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";

  const session = auth ? readSession() : null;
  if (session) headers.Authorization = `Bearer ${session.token}`;

  let response;
  try {
    response = await fetch(`${apiBase()}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
      credentials: "same-origin",
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError(0, "Sin conexión con el servidor. Reintentá.");
  }

  if (response.status === 204) return null;

  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    if (response.status === 401 && auth) clearSession();
    const message =
      formatDetail(data?.detail) || data?.message || `Error ${response.status}.`;
    throw new ApiError(response.status, message, response.headers.get("Retry-After"));
  }

  if (auth && session) touchSession();
  return data;
}

export function register(email, password) {
  return request("/auth/register", {
    method: "POST",
    body: { email, password },
    auth: false,
  });
}

export async function login(email, password) {
  const token = await request("/auth/login", {
    method: "POST",
    body: { email, password },
    auth: false,
  });
  saveSession(token);
  return token;
}

export function logout() {
  return request("/auth/logout", { method: "POST" });
}

export function me() {
  return request("/auth/me");
}

export function forgotPassword(email) {
  return request("/auth/forgot-password", {
    method: "POST",
    body: { email },
    auth: false,
  });
}

export function resetPassword(token, password) {
  return request("/auth/reset-password", {
    method: "POST",
    body: { token, password },
    auth: false,
  });
}

export function nearby(lat, lon, radiusM, limit) {
  const params = new URLSearchParams({
    lat: String(lat),
    lon: String(lon),
    radius_m: String(radiusM),
    limit: String(limit),
  });
  return request(`/alerts/nearby?${params.toString()}`);
}

export function mine(status = null, limit = 100, offset = 0) {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (status) params.set("status", status);
  return request(`/alerts/mine?${params.toString()}`);
}

export function alertDetail(id) {
  return request(`/alerts/${encodeURIComponent(id)}`);
}

export function createAlert(payload) {
  return request("/alerts", { method: "POST", body: payload });
}

export function updateAlert(id, payload) {
  return request(`/alerts/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: payload,
  });
}

export function deleteAlert(id) {
  return request(`/alerts/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function confirmAlert(id) {
  return request(`/alerts/${encodeURIComponent(id)}/confirmations`, {
    method: "POST",
  });
}

export function unconfirmAlert(id) {
  return request(`/alerts/${encodeURIComponent(id)}/confirmations`, {
    method: "DELETE",
  });
}

export function reportAlert(id, reason, comment) {
  return request(`/alerts/${encodeURIComponent(id)}/reports`, {
    method: "POST",
    body: { reason, comment: comment?.trim() ? comment.trim() : null },
  });
}

export function unreportAlert(id) {
  return request(`/alerts/${encodeURIComponent(id)}/reports`, {
    method: "DELETE",
  });
}

export function pushConfig() {
  return request("/push/config");
}

export function subscribePush(subscription, location = null) {
  const body = { endpoint: subscription.endpoint, keys: subscription.keys };
  if (location) {
    body.latitude = location[0];
    body.longitude = location[1];
  }
  return request("/push/subscriptions", { method: "POST", body });
}

export function unsubscribePush(endpoint) {
  return request("/push/subscriptions", {
    method: "DELETE",
    body: { endpoint },
  });
}

export function testPush() {
  return request("/push/test", { method: "POST" });
}

// Eventos del piloto medido: la API decide qué se registra y con qué hora.
export function recordEvent(type, alertId = null) {
  const body = alertId ? { type, alert_id: alertId } : { type };
  return request("/events", { method: "POST", body });
}
