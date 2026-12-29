import * as api from "./api.js?v=10";
import { CONFIG } from "./config.js?v=10";
import {
  KIND_COLORS,
  KIND_LABELS,
  centerOf,
  clearAlerts,
  clearCoverage,
  clearDraft,
  createMapController,
  focusOn,
  renderAlerts,
  setDraft,
  setSearchCoverage,
  setSelectedAlert,
  setUserMarker,
} from "./map.js?v=10";

const CFG = CONFIG;

const STATUS_LABELS = {
  active: "Activa",
  expired: "Vencida",
  closed: "Cerrada",
};

const REPORT_REASONS = [
  ["falsa", "Información falsa"],
  ["duplicada", "Duplicada"],
  ["peligrosa", "Peligrosa"],
  ["spam", "Spam"],
  ["otro", "Otro motivo"],
];

// El backend sigue llamando "otro" a este tipo; en la interfaz se muestra
// como «Aviso» y se explica al crear para que no parezca una categoría de descarte.
const KIND_HELP = Object.freeze({
  otro: "Avisos generales: servicios, albergues, obstáculos o peligros que no entran en accidente, obra, cierre o clima.",
});

// El filtro por tipo se recuerda entre visitas: si alguien mira solo obras,
// no tiene que volver a elegirlo cada vez que abre la app.
const KIND_FILTER_KEY = "sentinel.kindFilter.v1";
const ALL_KINDS = "todas";

// Enlace para la camada nueva de probadores: misma app, distinta entrada.
// Así se puede compartir un link "nuevo" sin tocar la URL ni la PWA instalada.
const NEWCOMER_PATH = "/nuevos";
const WELCOME_NOTICE =
  "Bienvenido al piloto de Sentinel. Creá tu cuenta con tu correo y una clave de 12 caracteres o más; después aceptá la ubicación y las notificaciones.";

// El aviso de instalación se puede posponer una semana; la guía de bienvenida
// se muestra una sola vez, al terminar el registro.
const INSTALL_DISMISS_KEY = "sentinel.installDismissed.v1";
const INSTALL_DISMISS_MS = 7 * 24 * 60 * 60 * 1000;
const ONBOARDING_KEY = "sentinel.onboarding.v1";

function knownKind(kind) {
  return Object.prototype.hasOwnProperty.call(KIND_LABELS, kind);
}

const els = {
  boot: document.getElementById("boot"),
  authView: document.getElementById("auth-view"),
  appView: document.getElementById("app-view"),
  tabLogin: document.getElementById("tab-login"),
  tabRegister: document.getElementById("tab-register"),
  authCardTitle: document.getElementById("auth-card-title"),
  authCardSubtitle: document.getElementById("auth-card-subtitle"),
  authForm: document.getElementById("auth-form"),
  authEmail: document.getElementById("auth-email"),
  authPassword: document.getElementById("auth-password"),
  passwordHint: document.getElementById("password-hint"),
  authError: document.getElementById("auth-error"),
  authNotice: document.getElementById("auth-notice"),
  authSubmit: document.getElementById("auth-submit"),
  authForgot: document.getElementById("auth-forgot"),
  authInstall: document.getElementById("auth-install"),
  authInstallText: document.getElementById("auth-install-text"),
  btnInstallAuth: document.getElementById("btn-install-auth"),
  resetView: document.getElementById("reset-view"),
  resetForm: document.getElementById("reset-form"),
  resetPassword: document.getElementById("reset-password"),
  resetError: document.getElementById("reset-error"),
  resetSubmit: document.getElementById("reset-submit"),
  resetCancel: document.getElementById("reset-cancel"),
  btnMine: document.getElementById("btn-mine"),
  btnLogout: document.getElementById("btn-logout"),
  map: document.getElementById("map"),
  mapFilters: document.getElementById("map-filters"),
  btnNotifications: document.getElementById("btn-notifications"),
  btnLocate: document.getElementById("btn-locate"),
  btnList: document.getElementById("btn-list"),
  btnCreate: document.getElementById("btn-create"),
  btnSearchArea: document.getElementById("btn-search-area"),
  mapStatus: document.getElementById("map-status"),
  locHint: document.getElementById("loc-hint"),
  locHintText: document.getElementById("loc-hint-text"),
  locRetry: document.getElementById("loc-retry"),
  offlineNote: document.getElementById("offline-note"),
  installBanner: document.getElementById("install-banner"),
  installTitle: document.getElementById("install-title"),
  installText: document.getElementById("install-text"),
  btnInstall: document.getElementById("btn-install"),
  btnInstallDismiss: document.getElementById("btn-install-dismiss"),
  panel: document.getElementById("panel"),
  panelTitle: document.getElementById("panel-title"),
  panelClose: document.getElementById("panel-close"),
  panelBody: document.getElementById("panel-body"),
  onboarding: document.getElementById("onboarding"),
  onboardingClose: document.getElementById("onboarding-close"),
  onboardingStart: document.getElementById("onboarding-start"),
  toast: document.getElementById("toast"),
};

const state = {
  tab: "login",
  user: null,
  controller: null,
  position: null,
  alerts: [],
  mine: [],
  myIds: new Set(),
  confirmedIds: new Set(),
  pendingAlertId: null,
  pendingPushClick: false,
  appOpenTracked: false,
  justRegistered: false,
  onboardingOpen: false,
  resetToken: null,
  selectedId: null,
  nearbySeq: 0,
  searchTimer: null,
  locationError: null,
  tileOffline: false,
  tileErrorTimer: null,
  panel: null,
  creating: false,
  createLocation: null,
  createMarker: null,
  createCoordsEl: null,
  mineFilter: null,
  kindFilter: loadKindFilter(),
  accuracy: null,
  push: {
    config: null,
    enabled: false,
    endpoint: null,
    lastSync: 0,
  },
  install: {
    deferred: null,
    accepted: false,
    installed: false,
    dismissed: loadInstallDismissed(),
  },
  toastTimer: null,
};

// ---------- Utilidades de DOM ----------

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function spinner() {
  return el("div", "spinner");
}

function setBusy(button, busy, label) {
  if (!button) return;
  if (busy) {
    if (!button.dataset.label) button.dataset.label = button.textContent;
    button.disabled = true;
    if (label) button.textContent = label;
  } else {
    button.disabled = false;
    if (button.dataset.label) {
      button.textContent = button.dataset.label;
      delete button.dataset.label;
    }
  }
}

function toast(message, type = "") {
  els.toast.textContent = message;
  els.toast.className = `toast ${type}`.trim();
  els.toast.hidden = false;
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => {
    els.toast.hidden = true;
  }, 4200);
}

function formatDate(iso) {
  try {
    return new Intl.DateTimeFormat("es-AR", {
      dateStyle: "short",
      timeStyle: "short",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

function formatRadius(meters) {
  return meters < 1000 ? `${meters} m` : `${meters / 1000} km`;
}

function formatDistance(meters) {
  if (typeof meters !== "number") return "—";
  return meters < 1000 ? `${Math.round(meters)} m` : `${(meters / 1000).toFixed(1)} km`;
}

// ---------- Avisos del mapa ----------

function setMapStatus(message) {
  if (!els.mapStatus) return;
  if (!message) {
    els.mapStatus.hidden = true;
    els.mapStatus.textContent = "";
    return;
  }
  els.mapStatus.textContent = message;
  els.mapStatus.hidden = false;
}

function showLocHint(text, { retry = false } = {}) {
  if (!els.locHint) return;
  if (els.locHintText) els.locHintText.textContent = text;
  if (els.locRetry) els.locRetry.hidden = !retry;
  els.locHint.hidden = false;
}

function hideLocHint() {
  if (!els.locHint) return;
  els.locHint.hidden = true;
  if (els.locRetry) els.locRetry.hidden = true;
}

function locationFailureMessage(error) {
  if (error && error.code === 1) {
    return "Ubicación bloqueada. Habilitala en el navegador o tocá «Reintentar».";
  }
  if (error && error.code === 3) {
    return "La ubicación tardó demasiado. Tocá «Reintentar» o movete por el mapa.";
  }
  return "No pudimos ubicarte. Tocá «Reintentar» o movete por el mapa.";
}

function refreshOfflineNotice() {
  if (!els.offlineNote) return;
  if (!navigator.onLine) {
    els.offlineNote.textContent =
      "Sin conexión: el mapa puede no cargar, pero la lista sigue disponible.";
    els.offlineNote.hidden = false;
    return;
  }
  if (state.tileOffline) {
    els.offlineNote.textContent =
      "El mapa no pudo cargar. La lista de alertas sigue disponible.";
    els.offlineNote.hidden = false;
    return;
  }
  els.offlineNote.hidden = true;
}

function nearbyRadiusLabel() {
  const km = CFG.nearbyRadiusM / 1000;
  return `${Number.isInteger(km) ? km : km.toFixed(1)} km`;
}

function updateMapStatus() {
  const total = state.alerts.length;
  const visible = visibleAlerts().length;
  const radius = nearbyRadiusLabel();
  if (!total) {
    setMapStatus(`No hay alertas en ${radius} a la redonda`);
    return;
  }
  if (visible === total) {
    const word = total === 1 ? "alerta" : "alertas";
    setMapStatus(`Mostrando ${total} ${word} en ${radius} a la redonda`);
    return;
  }
  setMapStatus(
    `Mostrando ${visible} de ${total} alertas en ${radius} a la redonda`,
  );
}

function drawAlerts() {
  if (!state.controller) return;
  renderAlerts(
    state.controller,
    visibleAlerts(),
    (id) => openDetail(id),
    { myIds: state.myIds, selectedId: state.selectedId },
  );
}

// ---------- Piloto medido ----------
// Solo se registra el hecho (abrió la app, vio una alerta, tocó un push): sin
// datos personales extra. Si el evento falla, la app sigue funcionando igual.

function trackAppOpen() {
  if (state.appOpenTracked) return;
  state.appOpenTracked = true;
  api.recordEvent("app_open").catch(() => {});
}

function recordPushClickOnce() {
  if (!state.pendingPushClick) return;
  state.pendingPushClick = false;
  api.recordEvent("push_click").catch(() => {});
  // Sacar la marca de la barra de direcciones para que un refresco no cuente doble.
  const url = new URL(location.href);
  if (url.searchParams.get("from") === "push") {
    url.searchParams.delete("from");
    history.replaceState(null, "", url.pathname + url.search + url.hash);
  }
}

function trackAlertView(id) {
  api.recordEvent("alert_view", id).catch(() => {});
}

// ---------- Enlaces directos y compartir ----------

// Cada alerta se comparte como /a/<id>: Caddy devuelve el shell y la app abre
// ese detalle. Solo se aceptan UUID para no interpretar cualquier ruta.
function deepLinkAlertId() {
  const match = location.pathname.match(
    /^\/a\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\/?$/i,
  );
  return match ? match[1] : null;
}

function alertShareUrl(id) {
  return `${location.origin}/a/${encodeURIComponent(id)}`;
}

async function shareAlert(alert) {
  const url = alertShareUrl(alert.id);
  const kind = KIND_LABELS[alert.kind] || "Alerta";
  const text = `${kind} cerca de acá: ${alert.description}`;

  if (navigator.share) {
    try {
      await navigator.share({ title: "Sentinel", text, url });
      return;
    } catch (error) {
      if (error.name === "AbortError") return;
    }
  }

  // Sin hoja nativa (o si falla): WhatsApp con el texto y el enlace.
  const mensaje = `${text}\n${url}`;
  try {
    await navigator.clipboard.writeText(url);
  } catch {
    // El portapapeles puede estar bloqueado; igual abrimos WhatsApp.
  }
  window.open(
    `https://wa.me/?text=${encodeURIComponent(mensaje)}`,
    "_blank",
    "noopener",
  );
  toast("Enlace copiado. Abriendo WhatsApp…", "info");
}

// ---------- Notificaciones push ----------

function pushSupported() {
  return (
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}

function swReady(timeoutMs = 10000) {
  return new Promise((resolve, reject) => {
    if (!("serviceWorker" in navigator)) {
      reject(new Error("El navegador no soporta service workers"));
      return;
    }
    const timer = setTimeout(
      () => reject(new Error("El service worker no está listo")),
      timeoutMs,
    );
    navigator.serviceWorker.ready.then(
      (registration) => {
        clearTimeout(timer);
        resolve(registration);
      },
      (error) => {
        clearTimeout(timer);
        reject(error);
      },
    );
  });
}

function base64urlToBytes(value) {
  const normalized = value.replace(/-/g, "+").replace(/_/g, "/");
  const padded = normalized.padEnd(
    Math.ceil(normalized.length / 4) * 4,
    "=",
  );
  const raw = atob(padded);
  return Uint8Array.from(raw, (char) => char.charCodeAt(0));
}

function updatePushButton() {
  const button = els.btnNotifications;
  if (!button) return;
  button.hidden = !state.push.config;
  if (!state.push.config) return;

  button.textContent = state.push.enabled ? "🔔" : "🔕";
  button.classList.toggle("is-on", state.push.enabled);
  const label = state.push.enabled
    ? "Notificaciones activadas. Tocá para desactivarlas."
    : "Activar notificaciones de alertas cercanas";
  button.title = label;
  button.setAttribute("aria-label", label);
  button.setAttribute("aria-pressed", String(state.push.enabled));
}

async function initPush() {
  if (!els.btnNotifications) return;
  els.btnNotifications.hidden = true;
  if (!pushSupported()) return;

  try {
    const config = await api.pushConfig();
    if (!config.enabled || !config.public_key) return;
    state.push.config = config;

    const registration = await swReady();
    const subscription = await registration.pushManager.getSubscription();
    state.push.enabled = Boolean(subscription);
    state.push.endpoint = subscription ? subscription.endpoint : null;

    if (subscription) {
      // Refresca la fila del servidor: claves, endpoint y zona actual.
      await api.subscribePush(subscription.toJSON(), state.position);
      state.push.lastSync = Date.now();
    }
    updatePushButton();
  } catch (error) {
    // Sin push la app sigue funcionando: el botón queda oculto.
    console.warn("Notificaciones no disponibles:", error);
    els.btnNotifications.hidden = true;
  }
}

async function enablePush() {
  if (!state.push.config) return;

  if (Notification.permission === "denied") {
    toast(
      "Las notificaciones están bloqueadas. Habilitalas en los ajustes del navegador.",
      "error",
    );
    return;
  }

  const permission =
    Notification.permission === "granted"
      ? "granted"
      : await Notification.requestPermission();
  if (permission !== "granted") {
    toast("No se activaron las notificaciones.", "info");
    return;
  }

  const registration = await swReady();
  let subscription = await registration.pushManager.getSubscription();
  if (!subscription) {
    subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: base64urlToBytes(state.push.config.public_key),
    });
  }

  await api.subscribePush(subscription.toJSON(), state.position);
  state.push.enabled = true;
  state.push.endpoint = subscription.endpoint;
  state.push.lastSync = Date.now();
  updatePushButton();

  try {
    await api.testPush();
    toast(
      "Notificaciones activadas. Te enviamos una notificación de prueba.",
      "ok",
    );
  } catch {
    toast("Notificaciones activadas.", "ok");
  }
}

async function disablePush({ silent = false } = {}) {
  if (!state.push.enabled) {
    updatePushButton();
    return;
  }

  const registration = await swReady().catch(() => null);
  const subscription = registration
    ? await registration.pushManager.getSubscription()
    : null;

  if (subscription) {
    // Si la baja en el servidor falla, igual se corta el permiso local: el
    // próximo envío recibe 410 y la fila se limpia sola.
    try {
      await api.unsubscribePush(subscription.endpoint);
    } catch {
      // Sin conexión: se resuelve en el siguiente envío.
    }
    try {
      await subscription.unsubscribe();
    } catch {
      // El navegador ya la había dado de baja.
    }
  }

  state.push.enabled = false;
  state.push.endpoint = null;
  updatePushButton();
  if (!silent) toast("Notificaciones desactivadas.", "info");
}

async function onNotificationsClick() {
  setBusy(els.btnNotifications, true);
  try {
    if (state.push.enabled) {
      await disablePush();
    } else {
      await enablePush();
    }
  } catch (error) {
    handleError(error);
  } finally {
    setBusy(els.btnNotifications, false);
    updatePushButton();
  }
}

async function syncPushLocation(position) {
  if (!state.push.enabled || !position) return;
  // Una sincronización cada cinco minutos alcanza para seguir la zona.
  if (Date.now() - state.push.lastSync < 5 * 60 * 1000) return;

  try {
    const registration = await swReady();
    const subscription = await registration.pushManager.getSubscription();
    if (!subscription) return;
    await api.subscribePush(subscription.toJSON(), position);
    state.push.lastSync = Date.now();
  } catch {
    // La ubicación es opcional: sin ella se reciben todos los avisos.
  }
}

function kindBadge(kind) {
  const badge = el("span", "badge");
  const dot = el("span", "dot");
  dot.style.background = KIND_COLORS[kind] || KIND_COLORS.otro;
  badge.append(dot, document.createTextNode(KIND_LABELS[kind] || "Aviso"));
  return badge;
}

function statusBadge(status) {
  return el("span", `badge status-${status}`, STATUS_LABELS[status] || status);
}

function detailItem(label, value) {
  const item = el("li");
  item.append(el("span", "", label), el("span", "", value));
  return item;
}

function messageFor(error) {
  if (error instanceof api.ApiError) {
    if (error.status === 429 && error.retryAfter) {
      return `${error.message} Probá en ${error.retryAfter} s.`;
    }
    return error.message;
  }
  return "Algo salió mal. Reintentá.";
}

function handleError(error) {
  if (error instanceof api.ApiError && error.status === 401) {
    toast("Tu sesión venció. Volvé a entrar.", "error");
    logoutLocal();
    return;
  }
  console.error(error);
  toast(messageFor(error), "error");
}

// ---------- Instalación de la PWA ----------

function isStandalone() {
  return (
    window.matchMedia("(display-mode: standalone)").matches ||
    window.navigator.standalone === true
  );
}

function isIOSDevice() {
  return (
    /iphone|ipad|ipod/i.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)
  );
}

function loadInstallDismissed() {
  try {
    const until = Number(localStorage.getItem(INSTALL_DISMISS_KEY) || 0);
    return until > Date.now();
  } catch {
    return false;
  }
}

function dismissInstallPrompt() {
  state.install.dismissed = true;
  try {
    localStorage.setItem(
      INSTALL_DISMISS_KEY,
      String(Date.now() + INSTALL_DISMISS_MS),
    );
  } catch {
    // Si no se puede guardar, el aviso se oculta solo en esta visita.
  }
  updateInstallPrompts();
}

function installMode() {
  if (state.install.installed || state.install.accepted || isStandalone()) {
    return "none";
  }
  if (state.install.deferred) return "android";
  if (isIOSDevice()) return "ios";
  return "none";
}

function updateInstallPrompts() {
  const mode = installMode();

  if (els.authInstall) {
    els.authInstall.hidden = mode === "none";
    if (els.authInstallText) {
      els.authInstallText.textContent =
        mode === "ios"
          ? "En iPhone: tocá Compartir → «Agregar a pantalla de inicio» y abrí Sentinel desde el ícono."
          : "Instalá Sentinel en tu celular y abrila como una app.";
    }
    if (els.btnInstallAuth) els.btnInstallAuth.hidden = mode !== "android";
  }

  if (!els.installBanner) return;
  const showBanner =
    mode !== "none" && !state.install.dismissed && !els.appView.hidden;
  els.installBanner.hidden = !showBanner;
  if (!showBanner) return;

  if (els.installTitle) {
    els.installTitle.textContent =
      mode === "ios" ? "Agregala a tu pantalla de inicio" : "Instalá Sentinel";
  }
  if (els.installText) {
    els.installText.textContent =
      mode === "ios"
        ? "Tocá Compartir → «Agregar a pantalla de inicio» para recibir avisos."
        : "Abrila desde tu ícono y activá la campana.";
  }
  if (els.btnInstall) els.btnInstall.hidden = mode !== "android";
  if (els.btnInstallDismiss) {
    els.btnInstallDismiss.textContent =
      mode === "ios" ? "Entendido" : "Ahora no";
  }
}

function onBeforeInstallPrompt(event) {
  event.preventDefault();
  state.install.deferred = event;
  updateInstallPrompts();
}

function onAppInstalled() {
  state.install.installed = true;
  state.install.accepted = true;
  state.install.deferred = null;
  updateInstallPrompts();
  if (state.user) {
    toast(
      "Sentinel instalada. Ya podés abrirla desde tu pantalla de inicio.",
      "ok",
    );
  }
}

async function promptInstall() {
  const deferred = state.install.deferred;
  if (!deferred) {
    updateInstallPrompts();
    return;
  }
  const buttons = [els.btnInstall, els.btnInstallAuth].filter(Boolean);
  for (const button of buttons) setBusy(button, true, "Abriendo…");
  try {
    deferred.prompt();
    const choice = await deferred.userChoice;
    state.install.deferred = null;
    if (choice && choice.outcome === "accepted") {
      state.install.accepted = true;
      updateInstallPrompts();
      if (state.user) {
        toast(
          "Instalación iniciada. Buscá Sentinel en tu pantalla de inicio.",
          "info",
        );
      }
    } else {
      dismissInstallPrompt();
    }
  } catch {
    state.install.deferred = null;
    updateInstallPrompts();
  } finally {
    for (const button of buttons) setBusy(button, false);
    updateInstallPrompts();
  }
}

// ---------- Guía rápida de bienvenida ----------

function onboardingSeen() {
  try {
    return localStorage.getItem(ONBOARDING_KEY) === "1";
  } catch {
    return false;
  }
}

function markOnboardingSeen() {
  try {
    localStorage.setItem(ONBOARDING_KEY, "1");
  } catch {
    // Sin localStorage la guía se puede volver a mostrar.
  }
}

function openOnboarding() {
  if (!els.onboarding) return;
  state.onboardingOpen = true;
  els.onboarding.hidden = false;
  if (els.onboardingStart) els.onboardingStart.focus();
}

function closeOnboarding() {
  if (!els.onboarding || !state.onboardingOpen) return;
  state.onboardingOpen = false;
  els.onboarding.hidden = true;
  markOnboardingSeen();
}

function maybeShowOnboarding() {
  if (!state.justRegistered) return;
  state.justRegistered = false;
  if (onboardingSeen()) return;
  openOnboarding();
}

// ---------- Autenticación ----------

function setTab(tab) {
  state.tab = tab;
  const isLogin = tab === "login";
  els.tabLogin.classList.toggle("is-active", isLogin);
  els.tabRegister.classList.toggle("is-active", !isLogin);
  els.tabLogin.setAttribute("aria-selected", String(isLogin));
  els.tabRegister.setAttribute("aria-selected", String(!isLogin));
  els.authSubmit.textContent = isLogin ? "Entrar" : "Crear cuenta";
  els.authPassword.autocomplete = isLogin ? "current-password" : "new-password";
  els.passwordHint.hidden = isLogin;
  if (els.authCardTitle) {
    els.authCardTitle.textContent = isLogin
      ? "Entrá a tu cuenta"
      : "Creá tu cuenta";
  }
  if (els.authCardSubtitle) {
    els.authCardSubtitle.textContent = isLogin
      ? "¿Primera vez? Tocá «Crear cuenta»."
      : "Usá tu email real y una clave de 12 caracteres o más.";
  }
  hideAuthError();
  hideNotice();
}

function showAuthError(message) {
  els.authError.textContent = message;
  els.authError.hidden = false;
  els.authNotice.hidden = true;
}

function hideAuthError() {
  els.authError.hidden = true;
  els.authError.textContent = "";
}

function showNotice(message) {
  els.authError.hidden = true;
  els.authNotice.textContent = message;
  els.authNotice.hidden = false;
}

function hideNotice() {
  els.authNotice.hidden = true;
  els.authNotice.textContent = "";
}

async function onAuthSubmit(event) {
  event.preventDefault();
  hideAuthError();

  const email = els.authEmail.value.trim();
  const password = els.authPassword.value;

  if (!email || !password) {
    showAuthError("Completá email y contraseña.");
    return;
  }
  if (state.tab === "register" && password.length < 12) {
    showAuthError("La contraseña debe tener al menos 12 caracteres.");
    return;
  }

  const label = state.tab === "login" ? "Entrando…" : "Creando cuenta…";
  setBusy(els.authSubmit, true, label);

  try {
    const registering = state.tab === "register";
    if (registering) {
      await api.register(email, password);
    }
    await api.login(email, password);
    state.user = await api.me();
    state.justRegistered = registering;
    els.authForm.reset();
    showApp();
  } catch (error) {
    if (error instanceof api.ApiError && error.status === 409) {
      showAuthError("Ese email ya está registrado. Probá entrando.");
    } else {
      showAuthError(messageFor(error));
    }
  } finally {
    setBusy(els.authSubmit, false);
  }
}

function showAuth(notice = "") {
  els.appView.hidden = true;
  els.resetView.hidden = true;
  els.authView.hidden = false;
  els.boot.hidden = true;
  setPanel(null);
  setTab("login");
  hideAuthError();
  if (notice) showNotice(notice);
  else hideNotice();
  updateInstallPrompts();
}

// ---------- Recuperación de contraseña ----------

function resetTokenFromUrl() {
  if (window.location.pathname !== "/restablecer") return null;
  const token = new URLSearchParams(window.location.search).get("token");
  return token && token.length >= 16 ? token : null;
}

function showReset(token) {
  state.resetToken = token;
  els.appView.hidden = true;
  els.authView.hidden = true;
  els.boot.hidden = true;
  els.resetView.hidden = false;
  els.resetForm.reset();
  els.resetError.hidden = true;
  els.resetError.textContent = "";
  els.resetPassword.focus();
}

async function onForgot(event) {
  event?.preventDefault();
  hideAuthError();
  hideNotice();

  const email = els.authEmail.value.trim();
  if (!email) {
    showAuthError("Escribí tu email para mandarte el enlace.");
    els.authEmail.focus();
    return;
  }

  setBusy(els.authForgot, true, "Enviando…");
  try {
    await api.forgotPassword(email);
    showNotice(
      "Si ese email está registrado, te llega un enlace en unos minutos. Revisá también el correo no deseado.",
    );
  } catch (error) {
    showAuthError(messageFor(error));
  } finally {
    setBusy(els.authForgot, false);
  }
}

async function onResetSubmit(event) {
  event.preventDefault();
  els.resetError.hidden = true;
  els.resetError.textContent = "";

  const password = els.resetPassword.value;
  if (password.length < 12) {
    els.resetError.textContent = "La contraseña debe tener al menos 12 caracteres.";
    els.resetError.hidden = false;
    return;
  }
  if (!state.resetToken) {
    els.resetError.textContent = "El enlace no es válido. Pedí uno nuevo.";
    els.resetError.hidden = false;
    return;
  }

  setBusy(els.resetSubmit, true, "Guardando…");
  try {
    await api.resetPassword(state.resetToken, password);
    api.clearSession();
    // El token ya no sirve: no dejarlo en la barra de direcciones ni en el historial.
    window.history.replaceState(null, "", "/");
    state.resetToken = null;
    showAuth("Contraseña actualizada. Entrá con tu clave nueva.");
  } catch (error) {
    els.resetError.textContent = messageFor(error);
    els.resetError.hidden = false;
  } finally {
    setBusy(els.resetSubmit, false);
  }
}

function showApp() {
  els.authView.hidden = true;
  els.resetView.hidden = true;
  els.appView.hidden = false;
  els.boot.hidden = true;

  trackAppOpen();
  recordPushClickOnce();

  if (!state.controller) {
    try {
      state.controller = createMapController(els.map);
      state.controller.map.on("click", onMapClick);
      // Al mover o acercar el mapa se recargan las alertas de la nueva zona
      // con un pequeño retraso; los movimientos programáticos se ignoran.
      state.controller.map.on("moveend", onMapMoveEnd);
      const tiles = state.controller.tileLayer;
      if (tiles) {
        tiles.on("tileerror", () => {
          if (state.tileErrorTimer) return;
          state.tileErrorTimer = setTimeout(() => {
            state.tileErrorTimer = null;
            state.tileOffline = true;
            refreshOfflineNotice();
          }, 1200);
        });
        tiles.on("tileload", () => {
          if (state.tileErrorTimer) {
            clearTimeout(state.tileErrorTimer);
            state.tileErrorTimer = null;
          }
          if (state.tileOffline) {
            state.tileOffline = false;
            refreshOfflineNotice();
          }
        });
      }
    } catch (error) {
      console.error(error);
      toast("No pudimos cargar el mapa. Recargá la página.", "error");
    }
  }

  if (state.controller) {
    requestAnimationFrame(() => state.controller.map.invalidateSize());
  }

  if (state.pendingAlertId) {
    const id = state.pendingAlertId;
    state.pendingAlertId = null;
    startWithDeepLink(id);
  } else {
    loadInitial();
  }

  initPush();
  updateInstallPrompts();
  maybeShowOnboarding();
}

async function startWithDeepLink(id) {
  // Un enlace compartido manda: no se espera al permiso de ubicación ni al
  // centro por defecto. Si la alerta ya no está disponible, se abre la vista
  // normal para que la app no quede en un callejón sin salida.
  await loadMine();
  const opened = await openDetail(id, { focus: true });
  if (!opened) loadInitial();
}

// ---------- Sesión ----------

function logoutLocal() {
  api.clearSession();
  state.user = null;
  // Si otra cuenta inicia sesión en la misma pestaña, su apertura también se mide.
  state.appOpenTracked = false;
  state.justRegistered = false;
  state.position = null;
  state.alerts = [];
  state.mine = [];
  state.myIds = new Set();
  state.confirmedIds = new Set();
  state.selectedId = null;
  state.locationError = null;
  state.nearbySeq += 1;
  clearTimeout(state.searchTimer);
  state.searchTimer = null;

  if (state.controller) {
    clearAlerts(state.controller);
    setSelectedAlert(state.controller, null);
    clearCoverage(state.controller);
    state.controller.userLayer.clearLayers();
    clearDraft(state.controller);
  }
  state.createMarker = null;
  renderFilters();
  updateListButton();
  els.btnSearchArea.hidden = true;
  setMapStatus("");
  hideLocHint();

  // Que un enlace de alerta no quede en la barra después de salir.
  if (location.pathname !== "/") history.replaceState(null, "", "/");

  setPanel(null);
  closeOnboarding();
  els.authForm.reset();
  els.appView.hidden = true;
  els.authView.hidden = false;
  setTab("login");
  updateInstallPrompts();
}

async function logout() {
  // Se corta el push antes de borrar la sesión: el dispositivo deja de recibir
  // avisos de esta cuenta y la fila del servidor se elimina con el token.
  try {
    await disablePush({ silent: true });
  } catch {
    // Aunque falle, la sesión local se borra igual.
  }
  try {
    await api.logout();
  } catch {
    // Aunque el servidor falle, la sesión local se borra igual.
  }
  logoutLocal();
}

// ---------- Filtro por tipo ----------

function loadKindFilter() {
  try {
    const value = localStorage.getItem(KIND_FILTER_KEY);
    if (value === ALL_KINDS) return ALL_KINDS;
    if (value && knownKind(value)) return value;
  } catch {
    // Sin localStorage (modo privado viejo) se arranca sin filtro.
  }
  return ALL_KINDS;
}

function saveKindFilter(value) {
  try {
    localStorage.setItem(KIND_FILTER_KEY, value);
  } catch {
    // El filtro es una comodidad: si no se puede guardar, sigue andando.
  }
}

function visibleAlerts() {
  if (state.kindFilter === ALL_KINDS) return state.alerts;
  return state.alerts.filter(
    (alert) =>
      (knownKind(alert.kind) ? alert.kind : "otro") === state.kindFilter,
  );
}

function buildFilterChips() {
  const alerts = state.alerts || [];
  const counts = new Map();
  for (const alert of alerts) {
    const kind = knownKind(alert.kind) ? alert.kind : "otro";
    counts.set(kind, (counts.get(kind) || 0) + 1);
  }

  const options = [[ALL_KINDS, "Todas", alerts.length]];
  for (const [kind, label] of Object.entries(KIND_LABELS)) {
    const count = counts.get(kind) || 0;
    // Los tipos sin alertas se ocultan, salvo el que está elegido: así el
    // filtro se puede destrabar aunque la zona se haya quedado sin ellos.
    if (!count && state.kindFilter !== kind) continue;
    options.push([kind, label, count]);
  }

  const row = el("div", "chip-row");
  for (const [value, label, count] of options) {
    const active = state.kindFilter === value;
    const chip = el("button", `chip ${active ? "is-active" : ""}`);
    chip.type = "button";
    chip.setAttribute("aria-pressed", String(active));
    if (value !== ALL_KINDS) {
      const dot = el("span", "dot");
      dot.style.background = KIND_COLORS[value] || KIND_COLORS.otro;
      chip.append(dot);
    }
    chip.append(el("span", "", `${label} (${count})`));
    chip.addEventListener("click", () => setKindFilter(value));
    row.append(chip);
  }
  return row;
}

function renderFilters() {
  if (!els.mapFilters) return;
  if (!state.alerts.length) {
    els.mapFilters.hidden = true;
    els.mapFilters.replaceChildren();
    return;
  }
  els.mapFilters.replaceChildren(buildFilterChips());
  els.mapFilters.hidden = false;
}

function updateListButton() {
  if (!els.btnList) return;
  const total = state.alerts.length;
  const visible = visibleAlerts().length;
  if (!total) {
    els.btnList.textContent = "Lista";
  } else if (state.kindFilter === ALL_KINDS || visible === total) {
    els.btnList.textContent = `Lista (${total})`;
  } else {
    els.btnList.textContent = `Lista (${visible}/${total})`;
  }
}

function setKindFilter(value) {
  state.kindFilter = value;
  saveKindFilter(value);
  renderFilters();
  updateListButton();
  drawAlerts();
  updateMapStatus();
  if (state.panel === "list") renderList();
}

// ---------- Ubicación y alertas cercanas ----------

function onMapMoveEnd() {
  const controller = state.controller;
  if (!controller) return;
  if (Date.now() < (controller.quietUntil || 0)) return;
  if (state.panel === "create" || state.creating) return;

  clearTimeout(state.searchTimer);
  els.btnSearchArea.hidden = true;
  setMapStatus("Buscando alertas en esta zona…");
  state.searchTimer = setTimeout(() => {
    state.searchTimer = null;
    if (!state.controller) return;
    const [lat, lon] = centerOf(state.controller);
    loadNearbyAt(lat, lon, { auto: true });
  }, 650);
}

function requestLocation({ silent = false } = {}) {
  return new Promise((resolve) => {
    if (!navigator.geolocation) {
      state.locationError = { code: 0 };
      if (!silent) {
        toast("Este dispositivo no permite ubicación. Tocá el mapa.", "info");
      }
      resolve(null);
      return;
    }

    navigator.geolocation.getCurrentPosition(
      (position) => {
        state.locationError = null;
        const lat = position.coords.latitude;
        const lon = position.coords.longitude;
        state.position = [lat, lon];
        state.accuracy = position.coords.accuracy ?? null;
        if (state.controller) {
          setUserMarker(state.controller, lat, lon, state.accuracy);
        }
        resolve(state.position);
      },
      (error) => {
        state.locationError = error || { code: 0 };
        if (!silent) {
          toast(
            "No pudimos obtener tu ubicación. Tocá el mapa para elegir un punto.",
            "info",
          );
        }
        resolve(null);
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 },
    );
  });
}

async function locateUser() {
  if (!navigator.geolocation) {
    state.locationError = { code: 0 };
    showLocHint(locationFailureMessage(state.locationError), { retry: false });
    return;
  }

  setBusy(els.btnLocate, true);
  clearTimeout(state.searchTimer);
  state.searchTimer = null;
  els.btnSearchArea.hidden = true;
  showLocHint("Buscando tu ubicación…");

  const position = await requestLocation({ silent: true });
  setBusy(els.btnLocate, false);
  if (!position) {
    showLocHint(locationFailureMessage(state.locationError), { retry: true });
    return;
  }

  hideLocHint();
  if (state.controller) {
    focusOn(state.controller, position[0], position[1], 16);
    await loadNearbyAt(position[0], position[1]);
  }
  syncPushLocation(position);
}

async function loadNearbyAt(lat, lon, { focus = false, zoom } = {}) {
  const seq = ++state.nearbySeq;
  els.btnSearchArea.hidden = true;
  setMapStatus("Buscando alertas en esta zona…");
  try {
    const alerts = await api.nearby(
      lat,
      lon,
      CFG.nearbyRadiusM,
      CFG.nearbyLimit,
    );
    if (seq !== state.nearbySeq) return true;
    state.alerts = alerts;
    updateListButton();
    renderFilters();
    if (state.panel === "list") renderList();
    if (state.controller) {
      if (focus) focusOn(state.controller, lat, lon, zoom);
      drawAlerts();
      setSearchCoverage(state.controller, lat, lon, CFG.nearbyRadiusM);
    }
    updateMapStatus();
    return true;
  } catch (error) {
    if (seq !== state.nearbySeq) return false;
    handleError(error);
    setMapStatus("No se pudieron cargar las alertas de esta zona.");
    els.btnSearchArea.hidden = false;
    return false;
  }
}

async function refreshNearby() {
  // Se recarga la zona que el usuario está mirando, no su ubicación real:
  // así puede revisar otra ciudad después de mover el mapa.
  const [lat, lon] = state.controller
    ? centerOf(state.controller)
    : CFG.defaultCenter;
  return loadNearbyAt(lat, lon);
}

async function loadMine() {
  try {
    const mine = await api.mine(null, 100, 0);
    state.mine = mine;
    const nextIds = new Set(mine.map((alert) => alert.id));
    const changed =
      nextIds.size !== state.myIds.size ||
      [...nextIds].some((id) => !state.myIds.has(id));
    state.myIds = nextIds;
    if (changed && state.controller && state.alerts.length) drawAlerts();
  } catch (error) {
    handleError(error);
  }
}

async function loadInitial() {
  // Primero se muestra lo que hay alrededor del centro del mapa: no se espera
  // al permiso de ubicación, que en algunos navegadores tarda varios segundos.
  const [lat, lon] = state.controller
    ? centerOf(state.controller)
    : CFG.defaultCenter;
  await Promise.all([loadMine(), loadNearbyAt(lat, lon)]);

  const position = await requestLocation({ silent: true });
  if (position) {
    hideLocHint();
    await loadNearbyAt(position[0], position[1], { focus: true, zoom: 15 });
    syncPushLocation(position);
  } else {
    showLocHint(locationFailureMessage(state.locationError), { retry: true });
  }
}

// ---------- Panel ----------

function setPanel(kind) {
  state.panel = kind;

  // Al salir del detalle, la barra de direcciones vuelve a la raíz. Si el
  // usuario llegó por un enlace compartido, refrescar no reabre el detalle.
  if (state.user && kind !== "detail" && location.pathname.startsWith("/a/")) {
    history.replaceState(null, "", "/");
  }

  if (kind !== "detail") {
    state.selectedId = null;
    if (state.controller) setSelectedAlert(state.controller, null);
  }

  if (!kind) {
    els.panel.hidden = true;
    state.creating = false;
    state.createCoordsEl = null;
    if (state.controller) clearDraft(state.controller);
    state.createMarker = null;
    hideLocHint();
    return;
  }

  els.panel.hidden = false;
  els.panelBody.scrollTop = 0;

  if (kind !== "create") {
    state.creating = false;
    state.createCoordsEl = null;
    if (state.controller) clearDraft(state.controller);
    state.createMarker = null;
    hideLocHint();
  }
}

function onMapClick(event) {
  if (state.panel === "create" && state.creating) {
    setCreateLocation(event.latlng.lat, event.latlng.lng);
  }
}

// ---------- Detalle ----------

async function openDetail(id, { focus = false } = {}) {
  state.selectedId = id;
  setPanel("detail");
  if (state.controller) setSelectedAlert(state.controller, id);
  els.panelTitle.textContent = "Detalle";
  els.panelBody.replaceChildren(spinner());

  try {
    const detail = await api.alertDetail(id);
    if (state.selectedId !== id) return false;
    if (detail.is_confirmed_by_me) {
      state.confirmedIds.add(id);
    } else {
      state.confirmedIds.delete(id);
    }
    trackAlertView(id);
    // El enlace del detalle queda en la barra: se puede copiar y compartir.
    history.replaceState(null, "", `/a/${id}`);
    if (focus) {
      // Zona de la alerta compartida: carga los pines de alrededor y centra.
      await loadNearbyAt(detail.latitude, detail.longitude, {
        focus: true,
        zoom: 16,
      });
      if (state.selectedId !== id) return false;
    } else if (state.controller) {
      // Abierta desde la lista o «Mis alertas»: llevar el mapa al pin sin
      // alejar demasiado lo que el usuario ya estaba mirando. A zoom 16 se
      // desactiva el agrupado y el pin resaltado queda visible.
      const zoom = Math.max(state.controller.map.getZoom(), 16);
      focusOn(state.controller, detail.latitude, detail.longitude, zoom);
    }
    renderDetail(detail);
    return true;
  } catch (error) {
    if (state.selectedId !== id) return false;
    handleError(error);
    setPanel(null);
    return false;
  }
}

// ---------- Lista de alertas cercanas ----------

function openList() {
  state.selectedId = null;
  setPanel("list");
  renderList();
}

function renderList() {
  els.panelTitle.textContent = "Alertas cercanas";
  const body = els.panelBody;
  body.replaceChildren();

  if (state.alerts.length) body.append(buildFilterChips());

  const alerts = visibleAlerts();
  if (!alerts.length) {
    body.append(
      el(
        "p",
        "form-note",
        state.alerts.length
          ? "No hay alertas de ese tipo cerca. Probá con «Todas»."
          : "No hay alertas cerca. Mové el mapa y tocá «Buscar en esta zona».",
      ),
    );
    return;
  }

  const ul = el("ul", "nearby-list");
  for (const alert of alerts) {
    const mine = state.myIds.has(alert.id);
    const li = el("li", "nearby-item");

    const main = el("div", "nearby-main");
    main.tabIndex = 0;
    main.setAttribute("role", "button");
    main.setAttribute("aria-label", `Ver detalle de ${alert.description}`);
    main.append(kindBadge(alert.kind));

    main.append(el("p", "nearby-desc", alert.description));

    const confirmaciones =
      alert.confirmations_count === 1
        ? "1 confirmación"
        : `${alert.confirmations_count} confirmaciones`;
    main.append(
      el(
        "p",
        "nearby-meta",
        `${formatDistance(alert.distance_m)} · ${confirmaciones}${mine ? " · tuya" : ""}`,
      ),
    );

    const open = () => openDetail(alert.id);
    main.addEventListener("click", open);
    main.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        open();
      }
    });
    li.append(main);

    if (!mine) {
      if (state.confirmedIds.has(alert.id)) {
        li.append(el("span", "nearby-done", "✓ Confirmada"));
      } else {
        const confirm = el("button", "btn", "Confirmar");
        confirm.type = "button";
        confirm.addEventListener("click", async (event) => {
          event.stopPropagation();
          setBusy(confirm, true, "…");
          try {
            await api.confirmAlert(alert.id);
            state.confirmedIds.add(alert.id);
            toast("Gracias por confirmar.", "ok");
            await refreshNearby();
          } catch (error) {
            setBusy(confirm, false);
            handleError(error);
          }
        });
        li.append(confirm);
      }
    }

    ul.append(li);
  }

  body.append(ul);
}

function renderDetail(alert) {
  els.panelTitle.textContent = "Detalle";
  const body = els.panelBody;
  body.replaceChildren();

  const meta = el("div", "alert-meta");
  meta.append(kindBadge(alert.kind), statusBadge(alert.status));
  body.append(meta);

  body.append(el("p", "alert-description", alert.description));

  const list = el("ul", "detail-list");
  list.append(detailItem("Radio", formatRadius(alert.radius_m)));
  list.append(detailItem("Publicada", formatDate(alert.created_at)));
  list.append(detailItem("Vence", formatDate(alert.expires_at)));
  list.append(detailItem("Confirmaciones", String(alert.confirmations_count)));

  const nearbyAlert = state.alerts.find((item) => item.id === alert.id);
  if (nearbyAlert) {
    list.append(detailItem("Distancia", formatDistance(nearbyAlert.distance_m)));
  }
  body.append(list);

  const actions = el("div", "actions");
  const isMine = state.myIds.has(alert.id);

  if (!isMine && alert.status === "active") {
    const confirm = el(
      "button",
      "btn primary",
      alert.is_confirmed_by_me ? "Quitar confirmación" : "Confirmar alerta",
    );
    confirm.type = "button";
    confirm.addEventListener("click", () => {
      runAndRefresh(
        confirm,
        async () => {
          if (alert.is_confirmed_by_me) {
            await api.unconfirmAlert(alert.id);
          } else {
            await api.confirmAlert(alert.id);
          }
        },
        alert.is_confirmed_by_me
          ? "Confirmación retirada."
          : "Gracias por confirmar.",
      );
    });
    actions.append(confirm);
  }

  if (alert.status === "active") {
    const share = el("button", "btn", "Compartir");
    share.type = "button";
    share.addEventListener("click", () => shareAlert(alert));
    actions.append(share);
  }

  if (!isMine) {
    const report = el("button", "btn ghost", "Reportar alerta");
    report.type = "button";
    actions.append(buildReportForm(alert, report));
  }

  if (isMine && alert.status === "active") {
    const row = el("div", "actions row");

    const extend = el("button", "btn", "Extender 24 h");
    extend.type = "button";
    extend.addEventListener("click", () => {
      const expiresAt = new Date(Date.now() + 24 * 3600 * 1000).toISOString();
      runAndRefresh(
        extend,
        () => api.updateAlert(alert.id, { expires_at: expiresAt }),
        "Vigencia extendida.",
      );
    });

    const close = el("button", "btn", "Cerrar alerta");
    close.type = "button";
    close.addEventListener("click", () => {
      runAndRefresh(
        close,
        () => api.updateAlert(alert.id, { is_active: false }),
        "Alerta cerrada.",
      );
    });

    row.append(extend, close);
    actions.append(row);
  }

  if (isMine) {
    actions.append(buildDeleteButton(alert));
  }

  body.append(actions);
}

function buildReportForm(alert, toggleButton) {
  const wrapper = el("div");
  wrapper.hidden = true;

  const form = el("form");
  form.noValidate = true;

  const reasonField = el("label", "field");
  reasonField.append(el("span", "", "Motivo"));
  const reason = el("select");
  for (const [value, label] of REPORT_REASONS) {
    const option = el("option", "", label);
    option.value = value;
    reason.append(option);
  }
  reasonField.append(reason);
  form.append(reasonField);

  const commentField = el("label", "field");
  commentField.append(el("span", "", "Comentario (opcional)"));
  const comment = el("textarea");
  comment.maxLength = 500;
  comment.placeholder = "Contanos por qué esta alerta no debería estar.";
  commentField.append(comment);
  form.append(commentField);

  const error = el("p", "error");
  error.hidden = true;
  form.append(error);

  const submit = el("button", "btn primary block", "Enviar reporte");
  submit.type = "submit";
  form.append(submit);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.hidden = true;
    setBusy(submit, true, "Enviando…");
    try {
      await api.reportAlert(alert.id, reason.value, comment.value);
      wrapper.hidden = true;
      toggleButton.textContent = "Reporte enviado";
      toast("Gracias. El reporte es privado para quien publicó.", "ok");
    } catch (err) {
      error.textContent = messageFor(err);
      error.hidden = false;
    } finally {
      setBusy(submit, false);
    }
  });

  wrapper.append(form);
  toggleButton.addEventListener("click", () => {
    wrapper.hidden = !wrapper.hidden;
    if (!wrapper.hidden) {
      reason.focus();
    }
  });

  const container = el("div");
  container.append(toggleButton, wrapper);
  return container;
}

function buildDeleteButton(alert) {
  const button = el("button", "btn danger", "Eliminar alerta");
  button.type = "button";
  let armed = false;

  button.addEventListener("click", async () => {
    if (!armed) {
      armed = true;
      button.textContent = "¿Eliminar definitivamente?";
      setTimeout(() => {
        if (armed) {
          armed = false;
          button.textContent = "Eliminar alerta";
        }
      }, 4000);
      return;
    }

    setBusy(button, true, "Eliminando…");
    try {
      await api.deleteAlert(alert.id);
      state.selectedId = null;
      setPanel(null);
      await Promise.all([refreshNearby(), loadMine()]);
      toast("Alerta eliminada.", "ok");
    } catch (error) {
      handleError(error);
      setBusy(button, false);
    }
  });

  return button;
}

async function runAndRefresh(button, action, successMessage) {
  setBusy(button, true, "Guardando…");
  try {
    await action();
    if (state.selectedId) {
      await Promise.all([refreshNearby(), loadMine()]);
      await openDetail(state.selectedId);
    }
    if (successMessage) toast(successMessage, "ok");
  } catch (error) {
    handleError(error);
  } finally {
    setBusy(button, false);
  }
}

// ---------- Crear alerta ----------

function updateCreateCoords() {
  if (!state.createCoordsEl || !state.createLocation) return;
  const [lat, lon] = state.createLocation;
  state.createCoordsEl.textContent = `Punto: ${lat.toFixed(5)}, ${lon.toFixed(5)}`;
}

function setCreateLocation(lat, lon, { focus = false } = {}) {
  state.createLocation = [lat, lon];

  if (state.controller) {
    if (!state.createMarker) {
      state.createMarker = setDraft(state.controller, lat, lon);
      state.createMarker.on("dragend", () => {
        const point = state.createMarker.getLatLng();
        state.createLocation = [point.lat, point.lng];
        updateCreateCoords();
      });
    } else {
      state.createMarker.setLatLng([lat, lon]);
    }
    if (focus) focusOn(state.controller, lat, lon, 15);
  }

  updateCreateCoords();
}

function openCreate() {
  state.creating = true;
  const start = state.position
    ? [...state.position]
    : state.controller
      ? centerOf(state.controller)
      : [...CFG.defaultCenter];
  state.createLocation = start;

  setPanel("create");
  els.panelTitle.textContent = "Nueva alerta";
  showLocHint("Tocá el mapa para mover el punto de la alerta.");

  els.panelBody.replaceChildren();

  const note = el(
    "p",
    "form-note",
    "La alerta será visible para las personas cerca del punto elegido. No incluyas datos personales.",
  );

  const form = el("form");
  form.noValidate = true;

  const kindField = el("label", "field");
  kindField.append(el("span", "", "Tipo"));
  const kind = el("select");
  for (const [value, label] of Object.entries(KIND_LABELS)) {
    const option = el("option", "", label);
    option.value = value;
    kind.append(option);
  }
  kindField.append(kind);
  form.append(kindField);

  const kindHelp = el("p", "field-help", KIND_HELP.otro);
  kindHelp.hidden = kind.value !== "otro";
  kind.addEventListener("change", () => {
    kindHelp.hidden = kind.value !== "otro";
  });
  form.append(kindHelp);

  const descriptionField = el("label", "field");
  descriptionField.append(el("span", "", "Descripción"));
  const description = el("textarea");
  description.maxLength = 500;
  description.placeholder = "Ej.: árbol caído sobre la calle, tránsito cortado.";
  description.required = true;
  descriptionField.append(description);
  form.append(descriptionField);

  const row = el("div", "field-row");

  const radiusField = el("label", "field");
  radiusField.append(el("span", "", "Radio"));
  const radius = el("select");
  for (const meters of [100, 250, 500, 1000, 2000]) {
    const option = el("option", "", formatRadius(meters));
    option.value = String(meters);
    if (meters === 500) option.selected = true;
    radius.append(option);
  }
  radiusField.append(radius);
  row.append(radiusField);

  const durationField = el("label", "field");
  durationField.append(el("span", "", "Vigencia"));
  const duration = el("select");
  for (const hours of [6, 12, 24, 48, 72]) {
    const option = el("option", "", `${hours} h`);
    option.value = String(hours);
    if (hours === 24) option.selected = true;
    duration.append(option);
  }
  durationField.append(duration);
  row.append(durationField);

  form.append(row);

  const coords = el("p", "coords");
  state.createCoordsEl = coords;
  form.append(coords);

  const locate = el("button", "btn block", "Usar mi ubicación");
  locate.type = "button";
  locate.addEventListener("click", async () => {
    setBusy(locate, true, "Buscando…");
    const position = await requestLocation({ silent: false });
    setBusy(locate, false);
    if (position) {
      setCreateLocation(position[0], position[1], { focus: true });
    }
  });
  form.append(locate);

  const error = el("p", "error");
  error.hidden = true;
  form.append(error);

  const submit = el("button", "btn primary block", "Publicar alerta");
  submit.type = "submit";
  form.append(submit);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.hidden = true;

    const text = description.value.trim();
    if (text.length < 5) {
      error.textContent = "La descripción debe tener al menos 5 caracteres.";
      error.hidden = false;
      description.focus();
      return;
    }
    if (!state.createLocation) {
      error.textContent = "Elegí un punto en el mapa.";
      error.hidden = false;
      return;
    }

    const payload = {
      kind: kind.value,
      description: text,
      latitude: state.createLocation[0],
      longitude: state.createLocation[1],
      radius_m: Number(radius.value),
      expires_at: new Date(
        Date.now() + Number(duration.value) * 3600 * 1000,
      ).toISOString(),
    };

    setBusy(submit, true, "Publicando…");
    try {
      const created = await api.createAlert(payload);
      // La alerta recién publicada tiene que verse aunque hubiera un filtro
      // de otro tipo activo.
      state.kindFilter = ALL_KINDS;
      saveKindFilter(ALL_KINDS);
      setPanel(null);
      await Promise.all([refreshNearby(), loadMine()]);
      toast("Alerta publicada.", "ok");
      if (created?.id) openDetail(created.id);
    } catch (err) {
      error.textContent = messageFor(err);
      error.hidden = false;
      setBusy(submit, false);
    }
  });

  els.panelBody.append(note, form);

  if (state.controller) {
    state.createMarker = null;
    setCreateLocation(start[0], start[1], { focus: true });
  }
  updateCreateCoords();
}

// ---------- Mis alertas ----------

async function openMine() {
  setPanel("mine");
  els.panelTitle.textContent = "Mis alertas";
  els.panelBody.replaceChildren(spinner());
  await loadMine();
  renderMine();
}

function renderMine() {
  const body = els.panelBody;
  body.replaceChildren();

  const filters = el("div", "filter-tabs");
  const options = [
    [null, "Todas"],
    ["active", "Activas"],
    ["expired", "Vencidas"],
    ["closed", "Cerradas"],
  ];

  for (const [value, label] of options) {
    const button = el(
      "button",
      `tab ${state.mineFilter === value ? "is-active" : ""}`,
      label,
    );
    button.type = "button";
    button.addEventListener("click", () => {
      state.mineFilter = value;
      renderMine();
    });
    filters.append(button);
  }
  body.append(filters);

  const filtered = state.mine.filter(
    (alert) => !state.mineFilter || alert.status === state.mineFilter,
  );

  if (!filtered.length) {
    body.append(
      el(
        "p",
        "empty",
        state.mineFilter
          ? "No hay alertas en este estado."
          : "Todavía no publicaste alertas.",
      ),
    );
    return;
  }

  const list = el("ul", "alert-list");
  for (const alert of filtered) {
    const item = el("li");
    const button = el("button", "alert-item");
    button.type = "button";

    const top = el("div", "item-top");
    top.append(kindBadge(alert.kind), statusBadge(alert.status));
    button.append(top);
    button.append(el("p", "item-desc", alert.description));

    const sub = el("p", "item-sub");
    sub.textContent = `${alert.confirmations_count} confirmaciones · ${alert.reports_count} reportes · vence ${formatDate(alert.expires_at)}`;
    button.append(sub);

    button.addEventListener("click", () => openDetail(alert.id));
    item.append(button);
    list.append(item);
  }
  body.append(list);
}

// ---------- Eventos ----------

function wire() {
  els.tabLogin.addEventListener("click", () => setTab("login"));
  els.tabRegister.addEventListener("click", () => setTab("register"));
  els.authForm.addEventListener("submit", onAuthSubmit);
  els.authForgot.addEventListener("click", onForgot);
  els.resetForm.addEventListener("submit", onResetSubmit);
  els.resetCancel.addEventListener("click", () => {
    window.history.replaceState(null, "", "/");
    state.resetToken = null;
    showAuth();
  });

  if (els.btnInstall) els.btnInstall.addEventListener("click", promptInstall);
  if (els.btnInstallAuth) {
    els.btnInstallAuth.addEventListener("click", promptInstall);
  }
  if (els.btnInstallDismiss) {
    els.btnInstallDismiss.addEventListener("click", dismissInstallPrompt);
  }
  if (els.onboardingClose) {
    els.onboardingClose.addEventListener("click", closeOnboarding);
  }
  if (els.onboardingStart) {
    els.onboardingStart.addEventListener("click", closeOnboarding);
  }
  if (els.onboarding) {
    els.onboarding.addEventListener("click", (event) => {
      if (event.target === els.onboarding) closeOnboarding();
    });
  }
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.onboardingOpen) {
      closeOnboarding();
    }
  });
  window.addEventListener("beforeinstallprompt", onBeforeInstallPrompt);
  window.addEventListener("appinstalled", onAppInstalled);

  els.btnMine.addEventListener("click", openMine);
  els.btnLogout.addEventListener("click", logout);
  els.btnNotifications.addEventListener("click", onNotificationsClick);
  els.btnCreate.addEventListener("click", openCreate);
  els.btnList.addEventListener("click", openList);
  els.panelClose.addEventListener("click", () => setPanel(null));

  els.btnLocate.addEventListener("click", locateUser);
  if (els.locRetry) els.locRetry.addEventListener("click", locateUser);

  els.btnSearchArea.addEventListener("click", async () => {
    if (!state.controller) return;
    clearTimeout(state.searchTimer);
    state.searchTimer = null;
    const [lat, lon] = centerOf(state.controller);
    els.btnSearchArea.hidden = true;
    setBusy(els.btnSearchArea, true, "Buscando…");
    await loadNearbyAt(lat, lon);
    setBusy(els.btnSearchArea, false);
  });

  window.addEventListener("online", () => {
    refreshOfflineNotice();
    toast("Conexión restablecida.", "info");
  });
  window.addEventListener("offline", () => {
    refreshOfflineNotice();
    toast("Sin conexión. Las acciones no se guardarán.", "error");
  });
  refreshOfflineNotice();
}

function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      // Sin service worker la app sigue funcionando en línea.
    });
  });
}

function isNewcomerLink() {
  return location.pathname.replace(/\/+$/, "") === NEWCOMER_PATH;
}

// En /nuevos conviene arrancar en "Crear cuenta", no en "Entrar".
function showEntry() {
  showAuth();
  if (!isNewcomerLink()) return;
  setTab("register");
  showNotice(WELCOME_NOTICE);
}

async function init() {
  wire();
  registerServiceWorker();

  // El enlace de recuperación manda: no se intenta abrir la app ni un alerta.
  const resetToken = resetTokenFromUrl();
  if (resetToken) {
    showReset(resetToken);
    els.boot.hidden = true;
    return;
  }
  if (window.location.pathname === "/restablecer") {
    showAuth("El enlace no es válido o venció. Pedí uno nuevo.");
    els.boot.hidden = true;
    return;
  }

  state.pendingAlertId = deepLinkAlertId();
  state.pendingPushClick =
    new URLSearchParams(location.search).get("from") === "push";

  try {
    if (api.hasSession()) {
      state.user = await api.me();
      showApp();
    } else {
      showEntry();
    }
  } catch {
    api.clearSession();
    showEntry();
  } finally {
    els.boot.hidden = true;
  }
}

init();
