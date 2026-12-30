"""Check the supported native layout profile inside the render sandbox."""

import ctypes
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# Native layout and font revisions are part of reproducibility, not versions
# selected by the Python or JavaScript package managers.
LAYOUT = (
    ("Pango", "libpango-1.0.so.0", "pango_version_string", "1.57.0"),
    ("HarfBuzz", "libharfbuzz.so.0", "hb_version_string", "12.3.2"),
)
FONTS = (
    ("Noto Sans", "131334", "Regular", "Bold", "Italic", "Bold Italic"),
    ("Liberation Sans", "137625", "Regular", "Bold", "Italic", "Bold Italic"),
    ("Liberation Sans Narrow", "70123", "Regular"),
    ("DejaVu Sans Mono", "155320", "Book", "Bold", "Oblique", "Bold Oblique"),
)


def verify_node():
    node = "/usr/bin/node"
    supported = f"{node} must be Node.js 18.19 or newer within 18.x, or 20.x or newer"
    if not os.access(node, os.X_OK):
        raise ValueError(supported)
    found = subprocess.check_output([node, "--version"], encoding="utf-8").strip()
    version = re.fullmatch(r"v(\d+)\.(\d+)\.\d+", found)
    if version is None:
        raise ValueError(f"{supported}; found {found}")
    major, minor = map(int, version.groups())
    if major < 20 and not (major == 18 and minor >= 19):
        raise ValueError(f"{supported}; found {found}")


def verify(browser, pdf):
    for name, library, symbol, version in LAYOUT:
        get_version = getattr(ctypes.CDLL(library), symbol)
        get_version.restype = ctypes.c_char_p
        found = get_version().decode()
        if found != version:
            raise ValueError(f"expected {name} {version}, found {found}")
    for family, version, *styles in FONTS:
        for style in styles:
            found = subprocess.check_output(
                ["/usr/bin/fc-match", "-f", "%{family}|%{style}|%{fontversion}", f"{family}:style={style}"],
                encoding="utf-8",
            )
            if found != f"{family}|{style}|{version}":
                raise ValueError(f"expected {family} {style} at revision {version}, found {found}")
    if browser:
        verify_node()
        for package, version in (("@mermaid-js/mermaid-cli", "11.4.2"), ("puppeteer", "23.11.1")):
            manifest = Path("/toolchain/render-js/node_modules") / package / "package.json"
            found = json.loads(manifest.read_bytes())["version"]
            if found != version:
                raise ValueError(f"expected {package} {version}, found {found}")
        if not os.access(browser, os.X_OK):
            raise ValueError(f"missing executable managed Chromium: {browser}")
    if pdf:
        found = subprocess.check_output(["/toolchain/pandoc/bin/pandoc", "--version"], encoding="utf-8")
        if found.splitlines()[0] != "pandoc 3.1.11":
            raise ValueError(f"expected Pandoc 3.1.11, found {found.splitlines()[0]}")


if __name__ == "__main__":
    try:
        verify(*sys.argv[1:])
    except (OSError, ValueError, AttributeError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit(f"unsupported blueprint native rendering profile: {exc}")
