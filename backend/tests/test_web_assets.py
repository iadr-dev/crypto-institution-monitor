"""Module preloads, the import map and long-term caching of versioned web assets."""

import json
import re
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import REPO_ROOT, Settings
from app.main import create_app
from app.web_assets import asset_version, module_graph

WEB = REPO_ROOT / "web"
IMMUTABLE = "public, max-age=31536000, immutable"


@pytest.fixture(name="client")
def fixture_client():
    with TestClient(create_app(Settings(demo_mode=True, telegram_bot_token=""))) as client:
        yield client


def import_map(html: str) -> dict[str, str]:
    return json.loads(re.search(r'<script type="importmap">(.*?)</script>', html).group(1))["imports"]


def preloads(html: str) -> list[str]:
    return re.findall(r'<link rel="modulepreload" href="([^"]+)"', html)


def test_graph_follows_multiline_reexported_and_transitive_imports_only(tmp_path: Path):
    (tmp_path / "lib").mkdir()
    (tmp_path / "app.js").write_text('import {\n  a,\n} from "./lib/a.js";\n// import "./no.js";\n', encoding="utf-8")
    (tmp_path / "lib" / "a.js").write_text(
        'export { b } from "./b.js";\nimport "./c.js";\nconst lazy = () => import("./lazy.js");\n', encoding="utf-8"
    )
    (tmp_path / "lib" / "b.js").write_text('import { a } from "./a.js";\nexport const b = "./x.js";\n', encoding="utf-8")
    (tmp_path / "lib" / "c.js").write_text("", encoding="utf-8")
    assert module_graph("/app.js", tmp_path, tmp_path) == ["/app.js", "/lib/a.js", "/lib/b.js", "/lib/c.js"]


def test_web_page_preloads_and_maps_the_whole_graph(client):
    html = client.get("/").text
    version = asset_version(WEB)
    graph = module_graph("/app.js", WEB, REPO_ROOT / "mobile")
    assert {"/app.js", "/shared/i18n.js", "/shared/sparkline.js"} <= set(graph)
    assert preloads(html) == [f"{url}?v={version}" for url in graph]
    mapped = import_map(html)
    assert {url: mapped[url] for url in graph} == {url: f"{url}?v={version}" for url in graph}
    assert mapped["/shared/i18n/zh-TW.js"] == f"/shared/i18n/zh-TW.js?v={version}"
    assert html.index('type="importmap"') < html.index('rel="modulepreload"')


def test_both_pages_inline_the_language_preload_ahead_of_the_stylesheets(client):
    script = (WEB / "preload-language.js").read_text(encoding="utf-8")
    for path in ("/", "/m/"):
        html = client.get(path).text
        assert html.index(script) < html.index('rel="stylesheet"')
    web = client.get("/").text
    assert web.index('type="importmap"') < web.index(script)


def test_web_page_links_only_versioned_scripts_and_styles(client):
    html = client.get("/").text
    urls = re.findall(r'(?:href|src)="(/[^"]+\.(?:css|js)[^"]*)"', html)
    assert {url.partition("?v=")[2] for url in urls} == {asset_version(WEB)}


def test_mobile_page_preloads_plain_urls_without_an_import_map(client):
    html = client.get("/m/").text
    assert preloads(html) == module_graph("/m/app.js", WEB, REPO_ROOT / "mobile")
    assert '<script type="importmap">' not in html


@pytest.mark.parametrize("path", ["/", "/index.html", "/m/", "/m/index.html"])
def test_pages_are_revalidated_and_answer_304_when_unchanged(client, path):
    first = client.get(path)
    assert first.headers["cache-control"] == "no-cache"
    again = client.get(path, headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304


@pytest.mark.parametrize("path", ["/app.js", "/styles.css", "/shared/i18n/en.js"])
def test_only_the_current_version_is_immutable(client, path):
    version = asset_version(WEB)
    assert client.get(f"{path}?v={version}").headers["cache-control"] == IMMUTABLE
    assert client.get(path).headers["cache-control"] == "no-cache"
    assert client.get(f"{path}?v=000000000000").headers["cache-control"] == "no-cache"


def test_mobile_files_are_never_immutable(client):
    response = client.get(f"/m/app.js?v={asset_version(WEB)}")
    assert response.headers["cache-control"] == "no-cache"


def test_a_changed_file_changes_the_version_and_the_page(tmp_path: Path):
    web = shutil.copytree(WEB, tmp_path / "web")

    def page() -> str:
        app = create_app(Settings(demo_mode=True, telegram_bot_token="", web_dir=web))
        return TestClient(app).get("/").text

    before, old_version = page(), asset_version(web)
    with (web / "shared" / "views.js").open("a", encoding="utf-8") as file:
        file.write("// changed\n")
    assert asset_version(web) != old_version
    assert import_map(page())["/shared/views.js"] != import_map(before)["/shared/views.js"]


def test_editing_a_file_while_running_retires_the_old_version_without_a_restart(tmp_path: Path):
    """No stale immutable copy against new HTML, even in development where nobody restarts the server."""
    web = shutil.copytree(WEB, tmp_path / "web")
    app = create_app(Settings(demo_mode=True, telegram_bot_token="", web_dir=web))
    with TestClient(app) as client:
        old_url = import_map(client.get("/").text)["/shared/views.js"]
        assert client.get(old_url).headers["cache-control"] == IMMUTABLE

        with (web / "shared" / "views.js").open("a", encoding="utf-8") as file:
            file.write("// edited while running\n")

        new_url = import_map(client.get("/").text)["/shared/views.js"]
        assert new_url != old_url
        assert client.get(new_url).headers["cache-control"] == IMMUTABLE
        assert client.get(old_url).headers["cache-control"] == "no-cache"
