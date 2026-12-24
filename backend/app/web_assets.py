"""Module preloads and content-versioned asset URLs for the two UIs, with no build step.

The HTML of both UIs carries a `<!-- modules -->` marker. At startup it is replaced with a
`modulepreload` link for every module the page imports, so the browser fetches them in parallel.
The web dashboard also gets `?v=<content hash>` URLs and an import map, so those files can be cached
forever; the mobile PWA keeps plain URLs because its service worker precaches them.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urljoin

from dataclasses import dataclass

from fastapi import Request
from fastapi.responses import HTMLResponse
from starlette.responses import Response

MARKER = "<!-- modules -->"
# Static `import ... from "./x.js"`, `import "./x.js"` and `export ... from`. Dynamic import() is left
# out on purpose: those (the translation tables) load on demand.
_STATIC_IMPORT = re.compile(r"""^\s*(?:import|export)\b(?:[^;"']*?\bfrom)?\s*["'](\.{1,2}/[^"']+)["']""", re.MULTILINE)
_ASSET_ATTRIBUTE = re.compile(r'\b(href|src)="(/[^"?]+\.(?:css|js))"')


def module_graph(entry_url: str, web_dir: Path, mobile_dir: Path) -> list[str]:
    """URLs of `entry_url` and every module it statically imports, directly or not."""
    urls = [entry_url]
    for url in urls:  # grows while we walk it
        file = mobile_dir / url.removeprefix("/m/") if url.startswith("/m/") else web_dir / url.lstrip("/")
        for specifier in _STATIC_IMPORT.findall(file.read_text(encoding="utf-8")):
            dependency = urljoin(url, specifier)
            if dependency not in urls:
                urls.append(dependency)
    return urls


def asset_version(web_dir: Path) -> str:
    """Short hash over the name and content of every file under `web_dir`."""
    digest = hashlib.sha256()
    for file in sorted(path for path in web_dir.rglob("*") if path.is_file()):
        content = file.read_bytes()
        digest.update(f"{file.relative_to(web_dir).as_posix()}\0{len(content)}\0".encode())
        digest.update(content)
    return digest.hexdigest()[:12]


def _preload(url: str) -> str:
    return f'<link rel="modulepreload" href="{url}" />'


def _fill_marker(html: str, tags: list[str]) -> str:
    return html.replace(MARKER, "\n    ".join(tags))


def _language_preload(web_dir: Path) -> str:
    """Inline script that preloads the translation table, which only the browser can choose."""
    return f"<script>\n{(web_dir / 'preload-language.js').read_text(encoding='utf-8')}    </script>"


def web_page(web_dir: Path, mobile_dir: Path, version: str) -> str:
    def versioned(url: str) -> str:
        return f"{url}?v={version}"

    scripts = sorted(f"/{path.relative_to(web_dir).as_posix()}" for path in web_dir.rglob("*.js"))
    import_map = json.dumps({"imports": {url: versioned(url) for url in scripts}}, separators=(",", ":"))
    preloads = [_preload(versioned(url)) for url in module_graph("/app.js", web_dir, mobile_dir)]
    html = (web_dir / "index.html").read_text(encoding="utf-8")
    html = _ASSET_ATTRIBUTE.sub(lambda match: f'{match[1]}="{versioned(match[2])}"', html)
    # The import map has to come before the first module request, preloads included.
    head = [f'<script type="importmap">{import_map}</script>', _language_preload(web_dir), *preloads]
    return _fill_marker(html, head)


def mobile_page(web_dir: Path, mobile_dir: Path) -> str:
    preloads = [_preload(url) for url in module_graph("/m/app.js", web_dir, mobile_dir)]
    html = (mobile_dir / "index.html").read_text(encoding="utf-8")
    return _fill_marker(html, [_language_preload(web_dir), *preloads])


@dataclass(frozen=True, slots=True)
class RenderedPages:
    version: str
    web_html: str
    mobile_html: str


class FrontendPages:
    """The rendered pages and asset version, rebuilt whenever a UI file changes.

    A cheap fingerprint (name, size, mtime of every file) is checked on each request; the content
    hash and the HTML are only recomputed when it differs. In production the files never change, so
    this is one stat pass per page load; in development an edited file gets a new version on the next
    reload, so a long-cached old copy can never be served against new HTML.
    """

    def __init__(self, web_dir: Path, mobile_dir: Path) -> None:
        self._web_dir = web_dir
        self._mobile_dir = mobile_dir
        self._fingerprint: tuple[tuple[str, int, int], ...] | None = None
        self._pages: RenderedPages | None = None

    def current(self) -> RenderedPages:
        fingerprint = self._stat_fingerprint()
        if self._pages is None or fingerprint != self._fingerprint:
            version = asset_version(self._web_dir)
            self._pages = RenderedPages(
                version=version,
                web_html=web_page(self._web_dir, self._mobile_dir, version),
                mobile_html=mobile_page(self._web_dir, self._mobile_dir),
            )
            self._fingerprint = fingerprint
        return self._pages

    def _stat_fingerprint(self) -> tuple[tuple[str, int, int], ...]:
        entries = []
        for root in (self._web_dir, self._mobile_dir):
            for path in sorted(p for p in root.rglob("*") if p.is_file()):
                stat = path.stat()
                entries.append((path.as_posix(), stat.st_size, stat.st_mtime_ns))
        return tuple(entries)


def page_response(request: Request, html: str) -> Response:
    """Serve a rendered page so the browser re-checks it on every load and gets a 304 when unchanged."""
    etag = f'"{hashlib.sha256(html.encode()).hexdigest()[:16]}"'
    headers = {"Cache-Control": "no-cache", "ETag": etag}
    if etag in request.headers.get("if-none-match", ""):
        return Response(status_code=304, headers=headers)
    return HTMLResponse(html, headers=headers)
