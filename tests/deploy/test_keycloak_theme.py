"""The openit login theme (deploy/keycloak/themes/openit/), checked without a Docker daemon:
a child of Keycloak's `keycloak.v2` that adds one style sheet and two logos and overrides no
template; the realm file selects it and the bundle mounts it. Its colours, font and logos come
from the web app, and these tests hold them equal (design
docs/superpowers/specs/2026-11-30-login-theme-design.md). That Keycloak serves it is
test_keycloak_realm.py; how it looks, the screenshots of tests/browser/test_web_flow.py.
"""

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
THEME = ROOT / "deploy" / "keycloak" / "themes" / "openit"
LOGIN = THEME / "login"
SHEET = LOGIN / "resources" / "css" / "openit.css"
IMAGES = LOGIN / "resources" / "img"
REALM_FILE = ROOT / "deploy" / "keycloak" / "openit-realm.json"
COMPOSE_FILE = ROOT / "compose.yaml"
TOKENS = ROOT / "web" / "src" / "styles" / "tokens.css"
WEB_BRAND = ROOT / "web" / "src" / "assets" / "brand"

# Where Keycloak looks for a theme folder: the folder's name is the theme's name.
THEMES_IN_CONTAINER = "/opt/keycloak/themes"
# The product's name, as the app's top bar shows it (web/src/brand/BrandBar.tsx).
SERVICE_NAME = "건강 문진 도우미"
# The tokens the sheet must carry: every colour the login pages use, and the font.
REQUIRED_TOKENS = {
    "--color-accent",
    "--color-accent-text",
    "--color-surface",
    "--color-background",
    "--color-text",
    "--color-text-muted",
    "--color-focus",
    "--color-line",
    "--font-body",
}
_COLOUR_LITERAL = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(")


def _properties() -> dict[str, str]:
    """theme.properties as Keycloak reads it: `name=value` lines, `#` comments."""
    values: dict[str, str] = {}
    for line in (LOGIN / "theme.properties").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            name, _, value = line.partition("=")
            values[name.strip()] = value.strip()
    return values


def _realm() -> dict[str, Any]:
    realm: dict[str, Any] = json.loads(REALM_FILE.read_text(encoding="utf-8"))
    return realm


def _declarations(css: str) -> dict[str, str]:
    """The custom properties a sheet's `:root` blocks declare, by name."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    found: dict[str, str] = {}
    for block in re.findall(r":root\s*\{([^}]*)\}", css):
        for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", block):
            found[name] = " ".join(value.split())
    return found


def test_the_theme_extends_keycloak_v2_and_adds_its_sheet_last() -> None:
    properties = _properties()
    assert properties["parent"] == "keycloak.v2"
    assert properties["import"] == "common/keycloak"
    # The parent's sheet first, ours last, so ours overrides (Keycloak's theme guide).
    assert properties["styles"].split() == ["css/styles.css", "css/openit.css"]
    # The app has no dark look: the pages stay light whatever the device prefers.
    assert properties["darkMode"] == "false"


def test_the_theme_overrides_no_template_and_no_message() -> None:
    files = {path.relative_to(THEME).as_posix() for path in THEME.rglob("*") if path.is_file()}
    assert files == {
        "login/theme.properties",
        "login/resources/css/openit.css",
        "login/resources/img/yonsei-seal.png",
        "login/resources/img/openit-logo.png",
    }


def test_the_realm_selects_the_theme_and_names_the_service() -> None:
    realm = _realm()
    assert realm["loginTheme"] == THEME.name
    # The title above the card (displayNameHtml) and in the window's name (displayName).
    assert realm["displayName"] == SERVICE_NAME
    assert realm["displayNameHtml"] == SERVICE_NAME
    # Only the login pages: the account and admin consoles and the mails keep Keycloak's.
    assert {"accountTheme", "adminTheme", "emailTheme"}.isdisjoint(realm)


def test_the_bundle_mounts_the_theme_read_only_under_its_name() -> None:
    services = yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))["services"]
    mount = f"./{THEME.relative_to(ROOT).as_posix()}:{THEMES_IN_CONTAINER}/{THEME.name}:ro"
    assert mount in services["keycloak"]["volumes"]


def test_the_logos_are_the_web_apps_files() -> None:
    for name in ("yonsei-seal.png", "openit-logo.png"):
        assert (IMAGES / name).read_bytes() == (WEB_BRAND / name).read_bytes(), name


def test_the_openit_logo_has_the_size_the_sheet_scales_it_by() -> None:
    # openit.css draws the logo's box as height * 220 / 63; a redrawn logo must change both.
    header = (IMAGES / "openit-logo.png").read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")
    assert (width, height) == (220, 63)
    assert "* 220 / 63" in SHEET.read_text(encoding="utf-8")


def test_git_keeps_the_logos_byte_for_byte() -> None:
    """`deploy/** text eol=lf` (.gitattributes) would turn a CR LF inside a picture into LF in
    the repository, so a fresh clone would serve broken logos while this checkout looks fine."""
    paths = [str(path.relative_to(ROOT)) for path in sorted(IMAGES.iterdir())]
    shown = subprocess.run(
        ["git", "check-attr", "text", "--", *paths],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    ).stdout.splitlines()
    assert shown == [f"{path}: text: unset" for path in paths]


def test_the_sheet_takes_its_values_from_the_web_tokens() -> None:
    tokens = _declarations(TOKENS.read_text(encoding="utf-8"))
    declared = _declarations(SHEET.read_text(encoding="utf-8"))
    assert set(declared) >= REQUIRED_TOKENS, REQUIRED_TOKENS - set(declared)
    for name, value in declared.items():
        if name.startswith(("--pf-v5-", "--keycloak-")):
            continue  # PatternFly's or keycloak.v2's own, set from the copies
        # Anything else is a copy of a token, by its name and with its value.
        assert tokens.get(name) == value, name


def test_no_colour_is_written_outside_the_token_copies() -> None:
    css = re.sub(r"/\*.*?\*/", "", SHEET.read_text(encoding="utf-8"), flags=re.S)
    tokens = set(_declarations(TOKENS.read_text(encoding="utf-8")))
    for line in css.splitlines():
        declared = re.match(r"\s*(--[\w-]+)\s*:", line)
        if declared and declared[1] in tokens:
            continue
        assert not _COLOUR_LITERAL.search(line), line


def test_the_sheet_loads_only_the_themes_own_files() -> None:
    """Same origin and in the theme: the pages' policy and the proxy allow nothing else."""
    css = SHEET.read_text(encoding="utf-8")
    assert "@import" not in css
    urls = re.findall(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", css)
    assert urls
    for url in urls:
        assert url.startswith("../img/"), url
        assert (SHEET.parent / url).resolve().is_file(), url
