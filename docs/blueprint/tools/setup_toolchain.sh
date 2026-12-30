#!/usr/bin/env bash
set -euo pipefail

fail() { printf 'Blueprint toolchain: %s\n' "$*" >&2; exit 1; }

usage() {
    printf 'Usage: %s [--] <directory outside the repository>\n       %s -h|--help\n' "$0" "$0"
}

case ${1-} in
    -h|--help)
        (( $# == 1 )) || fail 'help does not take arguments'
        usage
        exit 0
        ;;
    --) shift ;;
    -*) fail "unknown option: $1 (see --help)" ;;
esac
if [[ $# != 1 || -z $1 ]]; then
    usage >&2
    exit 1
fi
for cmd in python3 node npm curl tar sha256sum realpath fc-match flock; do
    command -v "$cmd" >/dev/null || fail "missing host command: $cmd"
done
[[ $(uname -sm) == 'Linux x86_64' ]] || fail 'the pinned toolchain requires Linux x86_64'
python=$(realpath -s -- "$(type -P python3)")
node=$(realpath -s -- "$(type -P node)")
npm=$(realpath -s -- "$(type -P npm)")
curl=$(realpath -s -- "$(type -P curl)")
clean=(env -i "PATH=$(dirname -- "$node"):/usr/bin:/bin" LANG=C.UTF-8)
"${clean[@]}" "$node" -e '
    const [major, minor] = process.versions.node.split(".").map(Number);
    const stable = !process.version.split("+", 1)[0].includes("-");
    const supported = (major === 18 && minor >= 19) || major >= 20;
    process.exit(stable && supported ? 0 : 1);
' || fail 'Node.js ^18.19 or >=20.0 is required'
"${clean[@]}" "$python" -I -B - <<'PY' || fail 'install CPython 3.13 with venv, Pango and HarfBuzz'
import ctypes
import sys
import venv

assert sys.implementation.name == 'cpython' and sys.version_info[:2] == (3, 13)
for library in ('libpango-1.0.so.0', 'libharfbuzz.so.0'):
    ctypes.CDLL(library)
PY

script=$(realpath -- "$0")
repo=$(realpath -- "$(dirname -- "$script")/../../..")
locks="${script%/*}/toolchain"
[[ $1 != *$'\n'* ]] || fail 'installation directory cannot contain a newline'
dest=$(realpath -m -- "$1")
[[ $dest != / && $dest/ != "$repo/"* && $repo/ != "$dest/"* ]] \
    || fail 'installation directory must be disjoint from the repository and cannot be /'
[[ $dest == "$(realpath -ms -- "$1")" ]] || fail 'installation path must not traverse symlinks'
parent=${dest%/*}
parent=${parent:-/}

# A writable ancestor can let another user replace the directory behind its lock.
ancestor=$parent
while :; do
    [[ -d $ancestor ]] || fail "create the parent directory first: $parent"
    read -r owner mode < <(stat -c '%u %a' -- "$ancestor")
    (( (owner == 0 || owner == EUID) && ((8#$mode & 0022) == 0 || (8#$mode & 01000) != 0) )) \
        || fail "unsafe installation ancestor: $ancestor"
    [[ $ancestor != / ]] || break
    ancestor=${ancestor%/*}
    ancestor=${ancestor:-/}
done
if (( EUID == 0 )); then
    "${clean[@]}" "$python" -I -B - "$parent" <<'PY' \
        || fail "choose a parent traversable by nobody for sandboxed rendering: $parent"
import os
import pwd
import sys

nobody = pwd.getpwnam('nobody')
os.setgroups([])
os.setgid(nobody.pw_gid)
os.setuid(nobody.pw_uid)
sys.exit(0 if os.access(sys.argv[1], os.X_OK) else 1)
PY
fi

umask 077
[[ -e $dest || -L $dest ]] || mkdir -m 700 -- "$dest" || [[ -d $dest ]]
owned_dir() {
    local owner mode
    [[ -d $1 && ! -L $1 ]] || fail "not a real directory: $1; choose a fresh directory"
    read -r owner mode < <(stat -c '%u %a' -- "$1")
    (( owner == EUID && (8#$mode & 0022) == 0 )) \
        || fail "unsafe ownership or permissions: $1; choose a fresh directory"
}
owned_dir "$dest"
# Lock the directory inode itself, without opening or creating an untrusted child file.
exec {lock_fd}<"$dest"
flock -x "$lock_fd"

state_name=.blueprint-toolchain-v1
state="$dest/$state_name"
views=(pandoc render-js chrome schemas)
venv_entries=(bin lib lib64 pyvenv.cfg)
runtime_dirs=(home tmp xdg-cache xdg-data xdg-config)
shopt -s dotglob nullglob
entries=("$dest"/*)
if [[ ! -e $state && ! -L $state ]]; then
    (( ${#entries[@]} == 0 )) || fail 'not a dedicated toolchain destination; choose a fresh directory'
    mkdir -- "$state"
fi
owned_dir "$state"
for entry in "${entries[@]}"; do
    case ${entry##*/} in
        "$state_name"|current|venv|pandoc|render-js|chrome|schemas|home|tmp|xdg-cache|xdg-data|xdg-config) ;;
        *) fail "unexpected destination entry: $entry; choose a fresh directory" ;;
    esac
done

exact_link() {
    local target
    [[ -L $1 ]] && IFS= read -r -d '' target < <(readlink -z -- "$1") && [[ $target == "$2" ]]
}
check_view() {
    if [[ -e $1 || -L $1 ]]; then
        exact_link "$1" "$2" || fail "unsafe toolchain link: $1; choose a fresh directory"
    fi
}
for name in "${views[@]}"; do
    check_view "$dest/$name" "current/$name"
done
for name in venv "${runtime_dirs[@]}"; do
    if [[ -e $dest/$name || -L $dest/$name ]]; then
        owned_dir "$dest/$name"
    fi
done
for entry in "$dest/venv"/*; do
    case ${entry##*/} in
        bin|lib|lib64|pyvenv.cfg) check_view "$entry" "../current/venv/${entry##*/}" ;;
        *) fail "unexpected venv entry: $entry; choose a fresh directory" ;;
    esac
done

inventory_root() { LC_ALL=C printf 'generation-root: %q\n' "$1"; }

# Bind completed generations to the installer and the exact tool-only locks.
release=$(cat -- "$script" "$locks/requirements.txt" "$locks/package.json" "$locks/package-lock.json" | sha256sum)
release=${release%% *}
active=
if [[ -e $dest/current || -L $dest/current ]]; then
    if [[ ! -L $dest/current ]] || ! IFS= read -r -d '' active < <(readlink -z -- "$dest/current") \
        || [[ ! $active =~ ^\.blueprint-toolchain-v1/release-[0-9a-f]{64}\.[[:alnum:]]{8}/tools$ ]]; then
        fail 'unsafe current release; choose a fresh directory'
    fi
    tree="$dest/$active"
    owned_dir "${tree%/tools}"
    owned_dir "$tree"
    manifest="${tree%/tools}/inventory"
    [[ -f $manifest && ! -L $manifest ]] || fail 'current release is incomplete; choose a fresh directory'
    if ! IFS= read -r bound_root < "$manifest" || [[ $bound_root != "$(inventory_root "$tree")" ]]; then
        fail 'current release has a different or missing installation path; choose a fresh directory'
    fi
fi

stage=$(mktemp -d -- "$state/work.XXXXXXXX")
generation=
cleanup() {
    rm -rf -- "$stage"
    if [[ -n $generation ]] && ! exact_link "$dest/current" "$state_name/${generation##*/}/tools"; then
        rm -rf -- "$generation"
    fi
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir -- "$stage"/{home,tmp,xdg-cache,xdg-data,xdg-config}
: > "$stage/npm-user.conf"
: > "$stage/npm-global.conf"
cd -- "$stage"
clean+=("HOME=$stage/home" "TMPDIR=$stage/tmp" "XDG_CACHE_HOME=$stage/xdg-cache"
        "XDG_DATA_HOME=$stage/xdg-data" "XDG_CONFIG_HOME=$stage/xdg-config" CI=true PYTHONDONTWRITEBYTECODE=1)
run() { "${clean[@]}" "$@"; }
[[ $(run fc-match -f '%{family}\n' 'Noto Sans') == 'Noto Sans' ]] || fail 'install the Noto Sans fonts'

verify() {
    local digest
    [[ -f $2 && ! -L $2 ]] || fail "missing regular file: $2"
    digest=$(sha256sum < "$2")
    [[ ${digest%% *} == "$1" ]] || fail "SHA-256 mismatch for ${2##*/}"
}

download() {
    run "$curl" -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
        --retry 2 --connect-timeout 15 --max-time 180 --output "$2" "$1"
    verify "$3" "$2"
}

# Hash all installed files, modes and internal links, not just the version-reporting binaries.
# Bind the inventory to the absolute generation path used by venv console scripts.
# Do not follow symlinks while walking, and allow only links within the generation.
inventory() {
    inventory_root "$1"
    run "$python" -I -B - "$1" <<'PY'
import hashlib
import json
import os
import stat
import sys
from pathlib import Path

root = Path(sys.argv[1])

def walk(path):
    info = path.lstat()
    mode = info.st_mode
    if info.st_uid != os.geteuid() or (not stat.S_ISLNK(mode) and mode & 0o7022):
        sys.exit(f'Unsafe permissions or ownership: {path}')
    data = ''
    if stat.S_ISLNK(mode):
        data = os.readlink(path)
        if not path.resolve(strict=True).is_relative_to(root):
            sys.exit(f'Link escapes toolchain generation: {path}')
    elif stat.S_ISREG(mode) and info.st_nlink == 1:
        with path.open('rb') as stream:
            data = hashlib.file_digest(stream, 'sha256').hexdigest()
    elif not stat.S_ISDIR(mode):
        sys.exit(f'Unexpected file type or shared inode: {path}')
    print(json.dumps([str(path.relative_to(root)), mode, data]))
    if stat.S_ISDIR(mode):
        for child in sorted(path.iterdir()):
            walk(child)

walk(root)
PY
}

browser=131.0.6778.204
browser_dir="chrome/chrome-headless-shell/linux-$browser"
browser_bin="$browser_dir/chrome-headless-shell-linux64/chrome-headless-shell"
browser_digest=3322de65fc1097b3b727a7d88ed5d88b1c46dcc4c172ae6e1de6cbacaa3b0063
pandoc=3.1.11
schema_urls=(
    https://cyclonedx.org/schema/bom-1.6.schema.json
    https://cyclonedx.org/schema/jsf-0.82.schema.json
    https://raw.githubusercontent.com/CycloneDX/specification/1.6/schema/spdx.schema.json
)
schema_digests=(
    1ebcb88a2c845ecb6ff7bee7aeabdff9422cb0347f3d6875b241bd444b7e098f
    2faf5eb3651f2ae5f46091a131770d8d847bbd121139d19c85fc7051bfa58c46
    baa9d3bd1ed57b6751b0887edead6b5063ff53ff7429cf85d476c6c94af0166e
)

pip_local() {
    run PIP_CONFIG_FILE=/dev/null "$tree/venv/bin/python" -B -Im pip --isolated --require-virtualenv \
        --disable-pip-version-check --no-input --no-cache-dir "$@"
}
npm_local() (
    cd -- "$tree/render-js"
    run PUPPETEER_SKIP_DOWNLOAD=true "$npm" --prefix="$PWD" --global=false --workspaces=false \
        --userconfig="$stage/npm-user.conf" --globalconfig="$stage/npm-global.conf" --cache="$stage/npm-cache" \
        --registry=https://registry.npmjs.org/ --strict-ssl=true --ignore-scripts --no-audit --no-fund "$@"
)

check_tools() {
    local i name version
    verify "$browser_digest" "$tree/$browser_bin"
    [[ -x $tree/$browser_bin && -x $tree/render-js/node_modules/.bin/mmdc && -x $tree/render-js/node_modules/.bin/vl2svg ]] \
        || fail 'missing executable browser or chart renderer'
    version=$(run "$tree/pandoc/bin/pandoc" --version)
    [[ ${version%%$'\n'*} == "pandoc $pandoc" ]] || fail 'unexpected Pandoc version'
    for i in "${!schema_urls[@]}"; do
        name=${schema_urls[i]##*/}
        verify "${schema_digests[i]}" "$tree/schemas/$name"
    done
    pip_local check
    run "$tree/venv/bin/python" -I -B - "$tree" "$locks/requirements.txt" <<'PY'
import json
import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

import jsonschema
import pydyf
import pypdf
import pypdfium2
import weasyprint
import yaml

root, requirements = map(Path, sys.argv[1:])
venv = root / 'venv'
site = Path(sysconfig.get_path('purelib')).resolve()
if Path(sys.prefix) != venv or not site.is_relative_to(venv):
    sys.exit('Python install is outside the generation')
for line in requirements.read_text().splitlines():
    if line and not line.startswith('#'):
        package, expected = line.split()[0].split('==')
        installed = distribution(package)
        if installed.version != expected or installed.locate_file('').resolve() != site:
            sys.exit(f'Unusable locked Python package: {package}')
for schema in (root / 'schemas').glob('*.json'):
    if not json.loads(schema.read_text())['$id']:
        sys.exit(f'Missing schema identifier: {schema}')
PY
    run "$tree/venv/bin/weasyprint" --version >/dev/null \
        || fail 'WeasyPrint console script is unusable; choose a fresh directory'
    run "$node" - "$tree/render-js" "$tree/chrome" "$browser" "$tree/$browser_bin" <<'JS'
const fs = require('node:fs');
const path = require('node:path');
const [project, cacheDir, buildId, executable] = process.argv.slice(2);
const local = require('node:module').createRequire(path.join(project, 'package.json'));
const modules = path.join(project, 'node_modules');
if (fs.realpathSync(modules) !== modules) throw new Error('npm install is outside the generation');
for (const [name, version] of Object.entries(local('./package.json').dependencies)) {
    const installed = path.join(modules, name);
    if (fs.realpathSync(installed) !== installed ||
        local(path.join(installed, 'package.json')).version !== version) {
        throw new Error(`Unusable locked npm package: ${name}`);
    }
}
const browsers = local('@puppeteer/browsers');
const actual = browsers.computeExecutablePath({cacheDir, browser: browsers.Browser.CHROMEHEADLESSSHELL, buildId});
if (actual !== executable) throw new Error('Chrome is outside the expected Puppeteer layout');
JS
}

if [[ -n $active ]]; then
    inventory "$tree" > "$stage/inventory" || fail 'current release is unsafe; choose a fresh directory'
    cmp -s -- "$stage/inventory" "$manifest" || fail 'current release has changed; choose a fresh directory'
fi

if [[ $active == "$state_name/release-$release."*/tools ]]; then
    check_tools
    printf 'Reused verified toolchain.\n'
else
    generation=$(mktemp -d -- "$state/release-$release.XXXXXXXX")
    tree="$generation/tools"
    mkdir -m 711 -- "$tree"
    mkdir -m 755 -- "$tree"/{chrome,pandoc,render-js}
    mkdir -- "$tree/schemas"
    archive="pandoc-$pandoc-linux-amd64.tar.gz"
    download "https://github.com/jgm/pandoc/releases/download/$pandoc/$archive" "$stage/$archive" \
        c573fc25bc0880879bfff9a929a2a9c6834a6c5e4d7d1669fb23eddeaef37937
    (umask 022; run tar --extract --gzip --file "$stage/$archive" --strip-components=1 --directory "$tree/pandoc" \
        --no-same-owner --no-same-permissions)
    for i in "${!schema_urls[@]}"; do
        download "${schema_urls[i]}" "$tree/schemas/${schema_urls[i]##*/}" "${schema_digests[i]}"
    done
    # Keep Puppeteer's cache layout, but verify the publisher archive before extraction.
    archive=chrome-headless-shell-linux64.zip
    download "https://storage.googleapis.com/chrome-for-testing-public/$browser/linux64/$archive" "$stage/$archive" \
        afaac86e302c4874245991a3d509d529c50ecdd447affff0cdc2b08520906c32
    run "$python" -I -B - "$stage/$archive" "$tree/$browser_dir" <<'PY'
import shutil
import stat
import sys
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

archive, target = map(Path, sys.argv[1:])
with ZipFile(archive) as browser:
    for member in browser.infolist():
        name = PurePosixPath(member.filename)
        mode = member.external_attr >> 16
        if name.parts[:1] != ('chrome-headless-shell-linux64',) or '..' in name.parts:
            sys.exit(f'Unexpected Chrome archive path: {member.filename}')
        output = target.joinpath(*name.parts)
        directory = member.is_dir()
        if (directory and not stat.S_ISDIR(mode)) or (not directory and not stat.S_ISREG(mode)):
            sys.exit(f'Unexpected Chrome archive member type: {member.filename}')
        output.parent.mkdir(parents=True, exist_ok=True)
        if directory:
            output.mkdir(exist_ok=True)
        else:
            with browser.open(member) as stream, output.open('xb') as file:
                shutil.copyfileobj(stream, file)
            output.chmod(0o644 | (mode & 0o111))
for directory, _, _ in target.parent.walk():
    directory.chmod(0o755)
PY
    (umask 022; run "$python" -I -B -m venv --copies "$tree/venv") \
        || fail 'could not create a Python virtual environment; install Python venv support'
    (umask 022; pip_local install --index-url https://pypi.org/simple/ --no-user \
        --require-hashes --only-binary=:all: --requirement "$locks/requirements.txt")
    install -m 644 -- "$locks/package.json" "$locks/package-lock.json" "$tree/render-js/"
    (umask 022; npm_local ci)
    inventory "$tree" > "$stage/inventory"
    check_tools
    mv -- "$stage/inventory" "$generation/inventory"
fi

# The validator compares sys.prefix with the literal venv path. Keep that directory
# real, but point each entry through the same selector as the other public paths.
for name in venv "${runtime_dirs[@]}"; do
    [[ -d $dest/$name ]] || mkdir -- "$dest/$name"
done
for name in "${views[@]}"; do
    [[ -L $dest/$name ]] || ln -s -- "current/$name" "$dest/$name"
done
for name in "${venv_entries[@]}"; do
    [[ -L $dest/venv/$name ]] || ln -s -- "../current/venv/$name" "$dest/venv/$name"
done
if (( EUID == 0 )); then
    # The renderer drops to nobody. Allow traversal to its work directory and tools,
    # without granting listing or write access to their parent directories.
    chmod 711 -- "$dest" "$dest/tmp" "$dest/venv" "$state" "${tree%/tools}"
fi
if [[ -n $generation ]]; then
    ln -s -- "$state_name/${generation##*/}/tools" "$stage/current"
    run "$python" -I -B -c 'import os, sys; os.replace(*sys.argv[1:])' "$stage/current" "$dest/current"
    printf 'Activated verified toolchain.\n'
fi
printf 'Set BLUEPRINT_TOOLCHAIN=%s\n' "$dest"
