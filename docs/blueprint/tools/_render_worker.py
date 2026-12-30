"""Run blueprint rendering tools in a private Linux mount, network and PID namespace."""

import json
import math
import os
import selectors
import shutil
import signal
import stat
import struct
import subprocess
import sys
import time
from contextlib import ExitStack, suppress
from pathlib import Path


class RenderError(Exception):
    """A rendering input, tool or output failed validation."""


_SYSTEM_PATH = "/usr/bin:/bin"
_COMPONENTS = ("venv", "pandoc", "render-js", "chrome")
_ENV_OVERRIDES = {"FONTCONFIG_FILE", "XDG_DATA_HOME", "BLUEPRINT_PDF_SIBLINGS"}
_NOBODY = 65534
_MIB = 1024**2
_LOG_LIMIT = 4 * _MIB
_OUTPUT_LIMIT = 32 * _MIB
_ARTIFACT_LIMIT = 16 * _MIB
_FRAME = struct.Struct('!Q')
_IO_CHUNK = 65536
_CPU_LIMIT = 240  # Aggregate CPU seconds, in addition to the per-process rlimit.
_RSS_LIMIT = 2048 * _MIB
_PROCESS_LIMIT = 96
_THREAD_LIMIT = 384
_SAMPLE_INTERVAL = 0.05
_ARTIFACT_HELPER = Path(__file__).with_name('_render_worker_artifact.py')


def _system_tool(name):
    path = shutil.which(name, path=_SYSTEM_PATH)
    if path is None:
        raise RenderError(f"Linux render isolation requires {name} in {_SYSTEM_PATH}")
    return path


def _directory_fd(stack, path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as exc:
        raise RenderError(f"cannot open render directory {path}: {exc}") from exc
    stack.callback(os.close, fd)
    return fd


def _check_root_readable(fd, path):
    info = os.fstat(fd)
    shift = 6 if info.st_uid == _NOBODY else 3 if info.st_gid == _NOBODY else 0
    if (info.st_mode >> shift) & 0o5 != 0o5:
        raise RenderError(f"{path}: sandbox UID {_NOBODY} needs read and search access to this leaf; "
                          "run the renderer as an unprivileged user who can read it")


def _prepare_output(fd, path):
    if os.fstat(fd).st_uid != os.geteuid() or os.listdir(fd):
        raise RenderError(f"{path}: worker output must be a new, empty private directory owned by the caller")
    os.fchmod(fd, stat.S_IRWXU)


def _worker_environment(overrides):
    overrides = dict(overrides or {})
    if unexpected := overrides.keys() - _ENV_OVERRIDES:
        raise RenderError(f"unsupported render environment overrides: {', '.join(sorted(unexpected))}")
    return dict({
        "PATH": _SYSTEM_PATH, "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "TZ": "UTC",
        "SOURCE_DATE_EPOCH": "0", "HOME": "/scratch", "TMPDIR": "/tmp",
        "XDG_CACHE_HOME": "/scratch/cache", "XDG_CONFIG_HOME": "/scratch/config",
        "XDG_DATA_HOME": "/scratch/data", "PUPPETEER_CACHE_DIR": "/toolchain/chrome",
        "PYTHONDONTWRITEBYTECODE": "1", "NODE_OPTIONS": "--max-old-space-size=768",
        "OPENSSL_CONF": "/dev/null",
    }, **overrides)


def _sandbox_command(root, mounts, command, env):
    args = [_system_tool("bwrap"), "--die-with-parent", "--clearenv", "--cap-drop", "ALL"]
    if root:
        # bwrap --uid alone maps the chosen UID to host root. Mount as root, then
        # setpriv changes to the real unprivileged UID before any application executes.
        args += ["--unshare-pid", "--unshare-net", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup"]
        for capability in ("CAP_SETUID", "CAP_SETGID", "CAP_SETPCAP"):
            args += ["--cap-add", capability]
    else:
        args += ["--unshare-all", "--unshare-user"]
    args += ["--hostname", "blueprint-render", "--ro-bind", "/usr", "/usr",
             "--symlink", "usr/bin", "/bin", "--symlink", "usr/sbin", "/sbin",
             "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
             "--dir", "/etc", "--ro-bind-try", "/etc/fonts", "/etc/fonts",
             "--proc", "/proc", "--dev", "/dev"]
    for path, size in (("/scratch", 128 * _MIB), ("/tmp", 256 * _MIB),
                       ("/dev/shm", 128 * _MIB), ("/output", _OUTPUT_LIMIT)):
        args += ["--size", str(size), "--tmpfs", path, "--chmod", "01777", path]
    args += ["--remount-ro", "/dev", "--dir", "/toolchain"]
    for option, fd, path in mounts:
        args += [option, str(fd), path]
    for key, value in env.items():
        args += ["--setenv", key, value]
    args += ["--chdir", "/input"]

    executable = Path(command[0]).name
    # Chromium reserves a very large virtual address range. Node's JS heap has
    # a separate, much lower bound; Python and Pandoc do not need the browser limit.
    address_space = (2 * 1024**4 if executable in {"node", "mmdc", "vl2svg", "chrome-headless-shell"}
                     else 2 * 1024**3)
    data_space = 2 * 1024**3
    entry = [_system_tool("prlimit"), "--cpu=240:245", f"--as={address_space}:{address_space}",
             f"--data={data_space}:{data_space}", f"--fsize={128 * _MIB}:{128 * _MIB}", "--core=0:0", "--"]
    if root:
        entry += [_system_tool("setpriv"), "--reuid", str(_NOBODY), "--regid", str(_NOBODY),
                  "--clear-groups", "--inh-caps=-all", "--bounding-set=-all", "--no-new-privs", "--"]
    return args, entry


def _pipe(stack):
    read, write = os.pipe()
    return (stack.enter_context(os.fdopen(read, "rb", buffering=0)),
            stack.enter_context(os.fdopen(write, "wb", buffering=0)))


def _ready(fd, deadline=None):
    with selectors.DefaultSelector() as selector:
        selector.register(fd, selectors.EVENT_READ)
        return bool(selector.select(None if deadline is None else max(0, deadline - time.monotonic())))


def _terminate(process, namespace):
    if namespace is not None:
        # Killing PID 1 tears down its entire namespace, including descendants
        # that changed their session or process group. Wait on the kernel pidfd.
        with suppress(ProcessLookupError):
            signal.pidfd_send_signal(namespace, signal.SIGKILL)
    if process.returncode is None:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    process.wait()
    if namespace is not None:
        _ready(namespace)


def _sample_resources(pid, proc_fd, name):
    # Use the known namespace init's subtree, including children forked by
    # non-leader threads. These are samples, not kernel-enforced aggregate limits.
    pending = [(pid, None)]
    seen = set()
    ticks = rss_pages = threads = 0
    while pending:
        child, parent = pending.pop()
        if child in seen:
            continue
        process = Path('/proc/self/fd') / str(proc_fd) if child == pid else Path('/proc') / str(child)
        try:
            fields = (process / 'stat').read_bytes().rsplit(b')', 1)[1].split()
        except (FileNotFoundError, ProcessLookupError):
            continue
        if parent is not None and int(fields[1]) != parent:
            continue  # This PID exited or was reparented during the sample.
        seen.add(child)
        if len(seen) > _PROCESS_LIMIT:
            raise RenderError(f'{name}: render worker exceeded its aggregate process limit')
        # Include CPU already reaped by each still-live parent.
        ticks += sum(map(int, fields[11:15]))
        rss_pages += int(fields[21])
        try:
            with os.scandir(process / 'task') as tasks:
                for task in tasks:
                    threads += 1
                    if threads > _THREAD_LIMIT:
                        raise RenderError(f'{name}: render worker exceeded its aggregate thread limit')
                    task_path = Path(task.path)
                    try:
                        with (task_path / 'children').open('rb') as children:
                            descendants = children.read((_PROCESS_LIMIT + 1) * 16 + 1).split()
                    except (FileNotFoundError, ProcessLookupError):
                        if task_path.is_dir():
                            raise RenderError(f'{name}: aggregate limits require Linux procfs task children')
                        continue
                    if len(descendants) > _PROCESS_LIMIT:
                        raise RenderError(f'{name}: render worker exceeded its aggregate process limit')
                    pending.extend((int(descendant), child) for descendant in descendants)
        except (FileNotFoundError, ProcessLookupError):
            continue
    if ticks > _CPU_LIMIT * os.sysconf('SC_CLK_TCK'):
        raise RenderError(f'{name}: render worker exceeded its aggregate CPU limit')
    if rss_pages * os.sysconf('SC_PAGE_SIZE') > _RSS_LIMIT:
        raise RenderError(f'{name}: render worker exceeded its aggregate RSS limit')


def _publish_artifact(output_fd, artifact, data, name):
    if (len(data) < _FRAME.size or _FRAME.unpack_from(data)[0] != len(data) - _FRAME.size
            or len(data) > _FRAME.size + _ARTIFACT_LIMIT):
        raise RenderError(f'{name}: incomplete or oversized worker artifact: {artifact}')
    fd = os.open(artifact, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=output_fd)
    try:
        with os.fdopen(fd, 'wb') as target:
            target.write(memoryview(data)[_FRAME.size:])
    except BaseException:
        os.unlink(artifact, dir_fd=output_fd)
        raise


def _execute(args, entry, command, fds, output_fd, name, timeout, artifact):
    deadline = time.monotonic() + timeout
    with ExitStack() as stack:
        logs = {'stdout': bytearray(), 'stderr': bytearray()}
        setup = bytearray()
        ready, announce = _pipe(stack)
        release, start = _pipe(stack)
        artifact_buffer = bytearray()
        with ExitStack() as parent_close:
            parent_close.enter_context(announce)
            parent_close.enter_context(release)
            if artifact is not None:
                reader, transport = _pipe(stack)
                parent_close.enter_context(transport)
                helper_fd = os.open(_ARTIFACT_HELPER, os.O_RDONLY | os.O_NOFOLLOW)
                parent_close.callback(os.close, helper_fd)
                args = [*args, '--as-pid-1', '--perms', '0444', '--ro-bind-data',
                        str(helper_fd), '/worker-artifact.py']
                entry = [*entry, '/usr/bin/python3', '-ISB', '/worker-artifact.py',
                         str(transport.fileno()), artifact, str(_ARTIFACT_LIMIT)]
                fds = [*fds, helper_fd, transport.fileno()]
            process = subprocess.Popen(
                [*args, '--remount-ro', '/', '--info-fd', str(announce.fileno()),
                 '--block-fd', str(release.fileno()), '--', *entry, *command],
                env={}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                start_new_session=True, bufsize=0, pass_fds=(*fds, announce.fileno(), release.fileno()),
            )
        namespace = pid = proc_fd = None
        try:
            selector = stack.enter_context(selectors.DefaultSelector())
            selector.register(ready, selectors.EVENT_READ, 'setup')
            selector.register(stack.enter_context(process.stdout), selectors.EVENT_READ, 'stdout')
            selector.register(stack.enter_context(process.stderr), selectors.EVENT_READ, 'stderr')
            if artifact is not None:
                selector.register(reader, selectors.EVENT_READ, 'artifact')
            next_sample = 0
            while selector.get_map():
                now = time.monotonic()
                if now >= deadline:
                    raise subprocess.TimeoutExpired(command, timeout)
                if pid is not None and now >= next_sample:
                    if not _ready(namespace, now):
                        _sample_resources(pid, proc_fd, name)
                    next_sample = now + _SAMPLE_INTERVAL
                wait_until = min(deadline, next_sample) if pid is not None else deadline
                for key, _ in selector.select(max(0, wait_until - time.monotonic())):
                    label = key.data
                    if label == 'exit':
                        selector.unregister(key.fd)
                        pid = None
                        continue
                    chunk = os.read(key.fd, 4096 if label == 'setup' else _IO_CHUNK)
                    if label == 'setup':
                        if chunk:
                            setup.extend(chunk)
                            if len(setup) > 4096:
                                raise RenderError(f'{name}: oversized bubblewrap namespace information')
                            continue
                        # Bubblewrap can split its JSON across writes. Its info fd
                        # closes before the gate releases the worker.
                        selector.unregister(ready)
                        if setup:
                            pid = json.loads(setup)['child-pid']
                            namespace = os.pidfd_open(pid)
                            stack.callback(os.close, namespace)
                            proc_fd = os.open(f'/proc/{pid}', os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
                            stack.callback(os.close, proc_fd)
                            selector.register(namespace, selectors.EVENT_READ, 'exit')
                            start.write(b'1')
                        start.close()
                    elif not chunk:
                        selector.unregister(key.fd)
                    elif label == 'artifact':
                        if len(artifact_buffer) + len(chunk) > _FRAME.size + _ARTIFACT_LIMIT:
                            raise RenderError(f'{name}: render worker exceeded its artifact limit')
                        artifact_buffer.extend(chunk)
                    else:
                        if len(logs[label]) + len(chunk) > _LOG_LIMIT:
                            raise RenderError(f'{name}: render worker exceeded its diagnostic output limit ({label})')
                        logs[label].extend(chunk)
            status = process.wait(timeout=max(0, deadline - time.monotonic()))
        except BaseException:
            _terminate(process, namespace)
            raise
        diagnostic = logs['stderr'].decode('utf-8', errors='replace')
        if namespace is None:
            raise RenderError(f'{name}: bubblewrap could not isolate the render worker: {diagnostic.strip()}; '
                              'check Linux namespace support or run as an unprivileged user')
        if artifact is not None and status == 0:
            _publish_artifact(output_fd, artifact, artifact_buffer, name)
        return subprocess.CompletedProcess(command, status, logs['stdout'].decode('utf-8', errors='replace'), diagnostic)


def _component_target(path):
    if path.name == 'venv':
        # The staged installer may expose bin, lib and pyvenv.cfg as links to
        # a release under current/. Mount the release, not that link farm.
        bin_dir = path / 'bin'
        try:
            bin_dir.lstat()
        except FileNotFoundError:
            pass  # Partial toolchains need not provide a Python runtime.
        else:
            return bin_dir.resolve(strict=True).parent
    return path.resolve(strict=True)


def run_worker(command, *, toolchain, inputs, output, name, timeout=300, env=None,
               artifact=None, components=_COMPONENTS) -> subprocess.CompletedProcess[str]:
    """Run with read-only inputs and a size-limited, private /output tmpfs.

    Only the selected toolchain components are mounted. On success, the requested
    artifact, if any, is copied to the caller-owned empty output directory.
    Timeouts, isolation and resource limit failures raise RenderError; exit
    statuses and bounded diagnostics return.
    """
    if sys.platform != "linux" or not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        raise RenderError(f"{name}: render isolation requires Linux with pidfd support")
    if not command or not math.isfinite(timeout) or timeout <= 0:
        raise RenderError(f"{name}: a render command and a finite positive timeout are required")
    if (artifact is not None and (not isinstance(artifact, str) or '/' in artifact
                                  or '\0' in artifact or artifact in {'', '.', '..'})):
        raise RenderError(f'{name}: worker artifact must be a single filename')
    components = tuple(components)
    if any(component not in _COMPONENTS for component in components):
        raise RenderError(f'{name}: unknown toolchain component')
    root = os.geteuid() == 0
    try:
        with ExitStack() as stack:
            input_fd = _directory_fd(stack, inputs)
            output_fd = _directory_fd(stack, output)
            input_path, output_path = inputs.resolve(), output.resolve()
            toolchain = toolchain.resolve(strict=True)
            # The toolchain can contain caller scratch space, but the output
            # cannot overlap the inputs or any individually mounted component.
            if (input_path.is_relative_to(output_path) or output_path.is_relative_to(input_path)
                    or toolchain.is_relative_to(output_path)):
                raise RenderError(f"{name}: worker output must be separate from inputs and toolchain mounts")
            mounts = [("--ro-bind-fd", input_fd, "/input")]
            if root:
                _check_root_readable(input_fd, inputs)
            for name_part in components:
                path = toolchain / name_part
                try:
                    path.lstat()
                except FileNotFoundError:
                    continue
                target = _component_target(path)
                if output_path.is_relative_to(target) or target.is_relative_to(output_path):
                    raise RenderError(f"{output}: worker output overlaps toolchain component {path}")
                fd = _directory_fd(stack, target)
                if root:
                    _check_root_readable(fd, target)
                mounts.append(("--ro-bind-fd", fd, f"/toolchain/{name_part}"))
            args, entry = _sandbox_command(root, mounts, command, _worker_environment(env))
            _prepare_output(output_fd, output)
            result = _execute(args, entry, command, [fd for _, fd, _ in mounts], output_fd, name, timeout, artifact)
            if root and result.returncode and "Permission denied" in result.stderr:
                result.stderr += (f"\nCheck read and search access to staged inputs and toolchain leaves under "
                                  f"{toolchain}; if needed, run the renderer as an unprivileged user who can read them.\n")
            return result
    except subprocess.TimeoutExpired as exc:
        raise RenderError(f"{name}: render worker timed out after {timeout:g} seconds") from exc
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        raise RenderError(f"{name}: could not run isolated render worker: {exc}") from exc
