// Configuración del cliente. En producción la app y la API comparten origen,
// así que `apiBase` queda vacío y las peticiones van a `/auth`, `/alerts`, etc.
// Si algún día el cliente vive en otro dominio, poné aquí la URL de la API y
// agregá CORS en el backend.
export const CONFIG = Object.freeze({
  apiBase: "",
  defaultCenter: [-34.6037, -58.3816],
  defaultZoom: 13,
  nearbyRadiusM: 5000,
  nearbyLimit: 100,
  tileUrl: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
  tileAttribution:
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
});
