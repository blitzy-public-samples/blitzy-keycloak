#!/usr/bin/env bash
set -euo pipefail

fail() { printf 'Blueprint toolchain: %s\n' "$*" >&2; exit 1; }

[[ $# == 1 && -n $1 ]] || fail "usage: $0 <directory outside the repository>"
for cmd in python3 node npm curl tar sha256sum realpath fc-match; do
    command -v "$cmd" >/dev/null || fail "missing host command: $cmd"
done
[[ $(uname -sm) == 'Linux x86_64' ]] || fail 'the pinned Pandoc release requires Linux x86_64'
node -e 'process.exit(Number(process.versions.node.split(".")[0]) < 18 ? 1 : 0)' \
    || fail 'Node.js 18 or newer is required'
python3 - <<'PY' || fail 'install Python 3 with venv, Pango and HarfBuzz'
import ctypes
import venv

for library in ('libpango-1.0.so.0', 'libharfbuzz.so.0'):
    ctypes.CDLL(library)
PY

script=$(realpath -- "$0")
repo=$(realpath -- "$(dirname -- "$script")/../../..")
dest=$(realpath -m -- "$1")
case "$dest/" in
    "$repo/"*) fail 'installation directory must be outside the repository' ;;
esac
# Keep package managers and font caches out of the caller's home and checkout.
mkdir -p -- "$dest"/{home,tmp,xdg-cache,xdg-data,xdg-config,chrome,render-js,schemas}
export HOME="$dest/home" TMPDIR="$dest/tmp" XDG_CACHE_HOME="$dest/xdg-cache"
export XDG_DATA_HOME="$dest/xdg-data" XDG_CONFIG_HOME="$dest/xdg-config"
export PIP_CACHE_DIR="$dest/pip-cache" npm_config_cache="$dest/npm-cache"
export PUPPETEER_CACHE_DIR="$dest/chrome" CI=true
[[ $(fc-match -f '%{family}\n' 'Noto Sans') == 'Noto Sans' ]] || fail 'install the Noto Sans fonts'
unset PUPPETEER_EXECUTABLE_PATH PUPPETEER_SKIP_DOWNLOAD PUPPETEER_SKIP_CHROME_HEADLESS_SHELL_DOWNLOAD
stage=$(mktemp -d "$TMPDIR/setup.XXXXXXXX")
trap 'rm -r -- "$stage"' EXIT

verify() {
    printf '%s  %s\n' "$1" "$2" | sha256sum --check --status \
        || fail "SHA-256 mismatch for $(basename -- "$2")"
}

download() {
    curl --fail --silent --show-error --location --retry 2 --connect-timeout 15 --max-time 180 \
        --output "$2" "$1"
}

pandoc=3.1.11
if ! [[ -x "$dest/pandoc/bin/pandoc" ]] || ! "$dest/pandoc/bin/pandoc" --version | grep -Fxq "pandoc $pandoc"; then
    archive="pandoc-$pandoc-linux-amd64.tar.gz"
    download "https://github.com/jgm/pandoc/releases/download/$pandoc/$archive" "$stage/$archive"
    verify c573fc25bc0880879bfff9a929a2a9c6834a6c5e4d7d1669fb23eddeaef37937 "$stage/$archive"
    mkdir -p -- "$dest/pandoc"
    tar --extract --gzip --file "$stage/$archive" --strip-components=1 --directory "$dest/pandoc"
fi

schema() {
    local file="$dest/schemas/${1##*/}"
    if [[ ! -f "$file" ]]; then
        download "$1" "$stage/${1##*/}"
        verify "$2" "$stage/${1##*/}"
        mv -- "$stage/${1##*/}" "$file"
    else
        verify "$2" "$file"
    fi
}
schema https://cyclonedx.org/schema/bom-1.6.schema.json 1ebcb88a2c845ecb6ff7bee7aeabdff9422cb0347f3d6875b241bd444b7e098f
schema https://cyclonedx.org/schema/jsf-0.82.schema.json 2faf5eb3651f2ae5f46091a131770d8d847bbd121139d19c85fc7051bfa58c46
schema https://raw.githubusercontent.com/CycloneDX/specification/1.6/schema/spdx.schema.json baa9d3bd1ed57b6751b0887edead6b5063ff53ff7429cf85d476c6c94af0166e

[[ -x "$dest/venv/bin/python" ]] || python3 -m venv "$dest/venv" \
    || fail 'could not create a Python virtual environment; install Python venv support'
"$dest/venv/bin/python" -m pip --disable-pip-version-check --no-input install \
    weasyprint==62.3 pydyf==0.10.0 jsonschema==4.23.0 pypdfium2==4.30.0

cd -- "$dest/render-js"
[[ -f package.json ]] || npm init --yes >/dev/null
PUPPETEER_SKIP_CHROME_DOWNLOAD=true npm install --yes --save-exact --no-audit --no-fund \
    @mermaid-js/mermaid-cli@11.4.2 puppeteer@23.11.1 vega-lite@5.21.0 vega@5.33.0
browser=chrome-headless-shell@131.0.6778.204
./node_modules/.bin/puppeteer browsers install "$browser"
printf 'Set BLUEPRINT_TOOLCHAIN=%s\n' "$dest"
