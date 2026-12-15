// Configuración del cliente. En producción la app y la API comparten origen,
// así que `apiBase` queda vacío y las peticiones van a `/auth`, `/alerts`, etc.
// Si algún día el cliente vive en otro dominio, poné aquí la URL de la API y
// agregá CORS en el backend.
export const CONFIG = Object.freeze({
  apiBase: "",
  // Piloto: sin permiso de ubicación, el mapa abre en Limpio y no en Buenos Aires.
  defaultCenter: [-25.1729, -57.4778],
  defaultZoom: 13,
  nearbyRadiusM: 5000,
  nearbyLimit: 100,
  // Tiles estándar de OpenStreetMap: el único proveedor sin API key que
  // respeta el uso de la app y ya estaba en el piloto. CARTO Voyager ahora
  // marca "API KEY REQUIRED" sin clave, y Stadia/MapTiler también piden una.
  // Para un estilo más lindo hace falta una key o tiles propios en el VPS.
  tileUrl: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
  tileMaxZoom: 19,
  tileAttribution:
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
});
