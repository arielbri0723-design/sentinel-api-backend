#!/usr/bin/env python3
"""Validaciones estáticas del cliente web, sin Node ni navegador.

Comprueba que el manifiesto, los iconos y los recursos referenciados existan,
que los PNG tengan el tamaño declarado y que el HTML no use scripts ni estilos
inline (la CSP no los permite). También verifica la vista previa del enlace
(Open Graph/Twitter) y que la CSP de Caddy habilite los tiles de OpenStreetMap
y el Referer que esos tiles exigen.
"""

from __future__ import annotations

import json
import re
import struct
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
INDEX = WEB / "index.html"
MANIFEST = WEB / "manifest.webmanifest"
SERVICE_WORKER = WEB / "sw.js"
CADDYFILES = [ROOT / "deploy" / "Caddyfile", WEB / "Caddyfile.dev"]
CONFIG_JS = WEB / "js" / "config.js"

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class AssetParser(HTMLParser):
    """Recolecta recursos locales y detecta contenido inline."""

    def __init__(self) -> None:
        super().__init__()
        self.assets: list[str] = []
        self.inline_scripts: list[str] = []
        self.inline_styles: list[str] = []
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "meta":
            key = values.get("property") or values.get("name")
            content = values.get("content")
            if key and content is not None:
                self.meta[key] = content
        if tag == "script":
            if values.get("src"):
                self.assets.append(values["src"])
            else:
                self.inline_scripts.append(tag)
        if tag == "link" and values.get("href"):
            self.assets.append(values["href"])
        if tag == "img" and values.get("src"):
            self.assets.append(values["src"])
        if "style" in values:
            self.inline_styles.append(tag)


def local_asset(url: str) -> Path | None:
    """Traduce una URL absoluta del sitio a un archivo del repo."""
    if not url.startswith("/"):
        return None
    clean = url.split("?", 1)[0].split("#", 1)[0]
    if clean == "/":
        return INDEX
    return WEB / clean.lstrip("/")


def png_size(path: Path) -> tuple[int, int]:
    """Lee ancho y alto del IHDR de un PNG."""
    header = path.read_bytes()[:24]
    if header[:8] != PNG_SIGNATURE:
        raise ValueError(f"{path} no es un PNG válido")
    return struct.unpack(">II", header[16:24])


def check(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)


def main() -> int:
    errors: list[str] = []

    # --- Manifiesto e iconos ---
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    config_js = CONFIG_JS.read_text(encoding="utf-8")
    check(manifest.get("start_url") == "/", "manifest: start_url debe ser /", errors)
    check(manifest.get("display") == "standalone", "manifest: display debe ser standalone", errors)

    icons = manifest.get("icons", [])
    check(len(icons) >= 3, "manifest: faltan iconos", errors)
    for icon in icons:
        src = icon.get("src", "")
        size = icon.get("sizes", "")
        path = local_asset(src)
        check(path is not None and path.is_file(), f"manifest: falta {src}", errors)
        if path is None or not path.is_file():
            continue
        try:
            width, height = png_size(path)
        except ValueError as error:
            errors.append(str(error))
            continue
        check(
            size == f"{width}x{height}",
            f"manifest: {src} declara {size} pero mide {width}x{height}",
            errors,
        )

    # --- HTML: recursos locales y ausencia de inline ---
    parser = AssetParser()
    parser.feed(INDEX.read_text(encoding="utf-8"))
    for asset in parser.assets:
        path = local_asset(asset)
        check(path is not None and path.is_file(), f"index.html: falta {asset}", errors)
    check(not parser.inline_scripts, "index.html: hay <script> sin src", errors)
    check(not parser.inline_styles, "index.html: hay atributos style inline", errors)

    # --- Vista previa del enlace (Open Graph / Twitter) ---
    for key in (
        "og:title",
        "og:description",
        "og:url",
        "og:image",
        "og:image:width",
        "og:image:height",
        "twitter:card",
        "twitter:image",
    ):
        check(bool(parser.meta.get(key)), f"index.html: falta meta {key}", errors)

    og_url = urlparse(parser.meta.get("og:url", ""))
    check(og_url.path == "/nuevos", "index.html: og:url debe apuntar a /nuevos", errors)
    og_image = urlparse(parser.meta.get("og:image", ""))
    check(
        og_image.scheme == "https" and bool(og_image.netloc),
        "index.html: og:image debe ser una URL absoluta https",
        errors,
    )
    check(
        og_image.netloc == og_url.netloc,
        "index.html: og:image debe estar en el mismo sitio que og:url",
        errors,
    )
    image_path = local_asset(og_image.path)
    check(
        image_path is not None and image_path.is_file(),
        f"index.html: falta la imagen OG {og_image.path}",
        errors,
    )
    if image_path is not None and image_path.is_file():
        try:
            width, height = png_size(image_path)
        except ValueError as error:
            errors.append(str(error))
        else:
            check(
                parser.meta.get("og:image:width") == str(width),
                "index.html: og:image:width no coincide con la imagen",
                errors,
            )
            check(
                parser.meta.get("og:image:height") == str(height),
                "index.html: og:image:height no coincide con la imagen",
                errors,
            )
    check(
        urlparse(parser.meta.get("twitter:image", "")).path == og_image.path,
        "index.html: twitter:image debe usar la misma imagen que og:image",
        errors,
    )

    # --- Service worker: el shell debe existir ---
    worker = SERVICE_WORKER.read_text(encoding="utf-8")
    match = re.search(r"const APP_SHELL = \[(.*?)\];", worker, re.DOTALL)
    check(match is not None, "sw.js: no se encontró APP_SHELL", errors)
    if match:
        for asset in re.findall(r'"([^"]+)"', match.group(1)):
            path = local_asset(asset)
            check(path is not None and path.is_file(), f"sw.js: falta {asset}", errors)

    # --- CSP: los tiles necesitan host y Referer ---
    tile_host = "tile.openstreetmap.org"
    check(tile_host in config_js, "config.js: falta el host de tiles de OSM", errors)
    for caddyfile in CADDYFILES:
        text = caddyfile.read_text(encoding="utf-8")
        name = caddyfile.relative_to(ROOT)
        check(tile_host in text, f"{name}: CSP sin tiles de OSM", errors)
        check(
            'Referrer-Policy "strict-origin-when-cross-origin"' in text,
            f"{name}: Referer incompatible con los tiles",
            errors,
        )
        check("'unsafe-eval'" not in text, f"{name}: CSP permite unsafe-eval", errors)
        check(
            re.search(r"@api path[^\n]*/events(?:\s|$)", text) is not None,
            f"{name}: el proxy de la API no incluye /events",
            errors,
        )

    # --- JS: sin eval ni Function, que la CSP bloquearía ---
    for script in sorted(WEB.rglob("*.js")):
        text = script.read_text(encoding="utf-8")
        name = script.relative_to(ROOT)
        check("eval(" not in text, f"{name}: usa eval()", errors)
        check("new Function(" not in text, f"{name}: usa new Function()", errors)

    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 1

    print("cliente web OK: manifiesto, iconos, recursos, CSP y JS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
