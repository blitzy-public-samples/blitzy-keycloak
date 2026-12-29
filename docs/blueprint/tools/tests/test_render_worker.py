"""Exercise namespace, file access and wall-time boundaries on Linux."""

import os
import selectors
import signal
import stat
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main, mock

from _render_worker import RenderError, run_worker


class WorkerTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.toolchain = self.root / 'tool:chain'
        self.inputs = self.root / 'inputs'
        self.output = self.root / 'output'
        self.component = self.root / 'tool-component'
        for path in (self.toolchain, self.inputs, self.output, self.component):
            path.mkdir()
            path.chmod(0o755)
        (self.toolchain / 'render-js').symlink_to(self.component)
        for directory, text in [(self.component, 'component'), (self.inputs, 'input')]:
            marker = directory / 'readme'
            marker.write_text(text)
            marker.chmod(0o644)
        (self.root / 'not-staged').write_text('host data')

    def invoke(self, script, **options):
        return run_worker([str(Path(sys.executable).resolve()), '-S', '-c', script], toolchain=self.toolchain,
                          inputs=self.inputs, output=self.output, name='test chart', **options)

    def test_isolated_mounts_identity_and_environment(self):
        host_net = os.readlink('/proc/self/ns/net')
        script = f'''
import os, pathlib, resource, subprocess
p = pathlib.Path
assert os.getcwd() == '/input'
assert os.path.realpath('/toolchain/render-js') == '/toolchain/render-js'
assert p('/input/readme').read_text() == 'input'
assert p('/toolchain/render-js/readme').read_text() == 'component'
assert not p({str(self.root / 'not-staged')!r}).exists()
assert os.readlink('/proc/self/ns/net') != {host_net!r}
assert os.getuid() == {65534 if os.geteuid() == 0 else os.getuid()}
assert os.getgid() == {65534 if os.geteuid() == 0 else os.getgid()}
assert os.environ['BLUEPRINT_PDF_SIBLINGS'] == '[]'
assert 'NOT_A_RENDER_SETTING' not in os.environ
assert 'PUPPETEER_EXECUTABLE_PATH' not in os.environ
assert resource.getrlimit(resource.RLIMIT_CPU) == (240, 245)
assert resource.getrlimit(resource.RLIMIT_AS) == (2**31, 2**31)
assert resource.getrlimit(resource.RLIMIT_DATA) == (2**31, 2**31)
assert resource.getrlimit(resource.RLIMIT_CORE) == (0, 0)
assert 'CapEff:\\t0000000000000000' in p('/proc/self/status').read_text()
for where in ('/input/new', '/toolchain/render-js/new'):
    try:
        p(where).write_text('no')
    except OSError as error:
        assert error.errno in (13, 30)
    else:
        raise AssertionError(where)
assert subprocess.check_output(['/usr/bin/unshare', '-Ur', '/usr/bin/id', '-u']).strip() == b'0'
p('/output/result').write_text('done')
p('/scratch/work').write_text('scratch')
assert os.statvfs('/dev').f_flag & os.ST_RDONLY
p('/dev/shm/work').write_text('shared memory')
print('isolated')
'''
        with mock.patch.dict(os.environ, NOT_A_RENDER_SETTING='ignored', PUPPETEER_EXECUTABLE_PATH='ignored'):
            result = self.invoke(script, env={'BLUEPRINT_PDF_SIBLINGS': '[]'})
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, 'isolated\n', ''))
        self.assertEqual(self.output.stat().st_uid, os.geteuid())
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o700)
        self.assertEqual(list(self.output.iterdir()), [])

    def verify_cleanup(self, behavior, artifact):
        launched, markers = [], []
        open_pid, read = os.pidfd_open, os.read

        def remember(pid):
            fd = open_pid(pid)
            launched.append(os.dup(fd))
            return fd

        def observe(fd, count):
            data = read(fd, count)
            if b'detached-started\n' in data:
                markers.append(data)
                if behavior == 'interrupt':
                    signal.raise_signal(signal.SIGINT)
            return data

        script = f'''import os, pathlib, time
if os.fork() == 0:
    os.setsid()
    print('detached-started', flush=True)
    pathlib.Path('/output/detached-started').touch()
    time.sleep(30)
else:
    while not pathlib.Path('/output/detached-started').exists():
        time.sleep(0.01)
    if {behavior!r} != 'exit':
        time.sleep(30)
    raise SystemExit(7)
'''
        try:
            with mock.patch('os.pidfd_open', side_effect=remember), mock.patch('os.read', side_effect=observe):
                if behavior == 'timeout':
                    with self.assertRaisesRegex(RenderError, 'test chart: render worker timed out'):
                        self.invoke(script, timeout=1, artifact=artifact)
                elif behavior == 'interrupt':
                    with self.assertRaises(KeyboardInterrupt):
                        self.invoke(script, timeout=5, artifact=artifact)
                else:
                    self.assertEqual(self.invoke(script, timeout=5, artifact=artifact).returncode, 7)
            self.assertEqual(len(markers), 1)
            self.assertEqual(list(self.output.iterdir()), [])
            self.assertEqual(len(launched), 1)
            with selectors.DefaultSelector() as wait:
                wait.register(launched[0], selectors.EVENT_READ)
                self.assertTrue(wait.select(0), 'PID namespace still alive during cleanup')
        finally:
            for fd in launched:
                os.close(fd)

    def test_namespace_reaped_on_failure_timeout_and_cancellation(self):
        for behavior in ('exit', 'timeout', 'interrupt'):
            for artifact in (None, 'result'):
                with self.subTest(behavior=behavior, artifact=artifact):
                    self.verify_cleanup(behavior, artifact)

    def test_output_tmpfs_capacity_and_selected_artifact(self):
        script = '''
import errno, os, pathlib, sys
root = pathlib.Path('/output')
assert os.statvfs(root).f_blocks * os.statvfs(root).f_frsize == 2 * 1024**2
assert not any(int(fd) > 2 for fd in os.listdir('/proc/self/fd') if os.path.exists('/proc/self/fd/' + fd))
assert not os.access('/proc/1/fd', os.R_OK)
(root / 'fill1').write_bytes(b'x' * 1024**2)
(root / 'fill2').write_bytes(b'x' * 1024**2)
try:
    (root / 'fill3').write_bytes(b'x')
except OSError as error:
    assert error.errno == errno.ENOSPC
else:
    raise AssertionError('output was not capped across files')
(root / 'fill1').unlink()
(root / 'result').write_bytes(bytes(range(256)))
print('stdout')
print('stderr', file=sys.stderr)
'''
        with mock.patch('_render_worker._OUTPUT_LIMIT', 2 * 1024**2):
            result = self.invoke(script, artifact='result')
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, 'stdout\n', 'stderr\n'))
        self.assertEqual([path.name for path in self.output.iterdir()], ['result'])
        self.assertEqual((self.output / 'result').read_bytes(), bytes(range(256)))

    def test_nonregular_or_oversized_artifacts_do_not_reach_host(self):
        for kind, action in [('FIFO', 'os.mkfifo(path)'), ('oversized', 'path.write_bytes(bytes(1025))')]:
            with self.subTest(kind=kind), mock.patch('_render_worker._ARTIFACT_LIMIT', 1024):
                result = self.invoke(f'import os, pathlib; path = pathlib.Path("/output/result"); {action}',
                                     artifact='result', timeout=3)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('expected a regular artifact of at most 1024 bytes', result.stderr)
                self.assertEqual(list(self.output.iterdir()), [])

    def test_diagnostic_limit_is_enforced_before_worker_exit(self):
        for channel, fd in [('stdout', 1), ('stderr', 2)]:
            with self.subTest(channel=channel), mock.patch('_render_worker._LOG_LIMIT', 256):
                with self.assertRaisesRegex(RenderError, rf'diagnostic output limit \({channel}\)'):
                    self.invoke(f'import os, time; os.write({fd}, bytes(4096)); time.sleep(30)', timeout=5)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_sampled_aggregate_resource_limits(self):
        cases = [
            ('process', '_PROCESS_LIMIT', 3, 4, ''),
            ('RSS', '_RSS_LIMIT', 75 * 1024**2, 3,
             'memory = bytearray(32 * 1024**2)\n        for i in range(0, len(memory), 4096): memory[i] = 1'),
            ('CPU', '_CPU_LIMIT', 0.3, 2,
             'until = time.process_time() + 0.2\n        while time.process_time() < until: pass'),
        ]
        for resource, constant, limit, children, task in cases:
            with self.subTest(resource=resource), mock.patch(f'_render_worker.{constant}', limit):
                script = f'''
import os, time
for _ in range({children}):
    if not os.fork():
        {task}
        time.sleep(30)
        os._exit(0)
time.sleep(30)
'''
                with self.assertRaisesRegex(RenderError, f'aggregate {resource} limit'):
                    self.invoke(script, timeout=5)

    def test_direct_and_staged_venv_mounts(self):
        venv = self.toolchain / 'venv'
        venv.mkdir()
        venv.chmod(0o755)
        script = '''
from pathlib import Path
venv = Path('/toolchain/venv')
assert (venv / 'bin' / 'marker').read_text() == 'bin'
assert (venv / 'lib' / 'marker').read_text() == 'lib'
assert (venv / 'pyvenv.cfg').read_text() == 'config'
'''
        for staged in (False, True):
            with self.subTest(staged=staged):
                actual = venv
                if staged:
                    private = self.toolchain / 'release'
                    private.mkdir(mode=0o700)
                    actual = venv.rename(private / 'venv')
                    (self.toolchain / 'current').symlink_to(private.name)
                    venv.mkdir()
                    for name in ('bin', 'lib', 'pyvenv.cfg'):
                        (venv / name).symlink_to(f'../current/venv/{name}')
                else:
                    for name in ('bin', 'lib'):
                        (actual / name).mkdir()
                        (actual / name).chmod(0o755)
                        (actual / name / 'marker').write_text(name)
                        (actual / name / 'marker').chmod(0o644)
                    (actual / 'pyvenv.cfg').write_text('config')
                    (actual / 'pyvenv.cfg').chmod(0o644)
                result = self.invoke(script)
                self.assertEqual(result.returncode, 0, result.stderr)
                if staged:
                    self.assertEqual(stat.S_IMODE(private.stat().st_mode), 0o700)

    def test_reject_disallowed_env_and_output_aliases(self):
        with self.assertRaisesRegex(RenderError, 'unsupported render environment overrides: PATH'):
            self.invoke('raise AssertionError()', env={'PATH': '/outside'})
        other = self.root / 'alias'
        other.symlink_to(self.output)
        self.output = other
        with self.assertRaisesRegex(RenderError, 'cannot open render directory'):
            self.invoke('raise AssertionError()')

    def test_missing_bubblewrap_fails_closed(self):
        with mock.patch('shutil.which', return_value=None):
            with self.assertRaisesRegex(RenderError, 'requires bwrap'):
                self.invoke('raise AssertionError()')

    def test_bubblewrap_setup_info_can_arrive_in_fragments(self):
        read = os.read
        fragments = []

        def fragment_setup(fd, size):
            if size != 4096:
                return read(fd, size)
            data = read(fd, 3)
            if data:
                fragments.append(data)
            return data

        with mock.patch('_render_worker.os.read', side_effect=fragment_setup):
            self.assertEqual(self.invoke("print('worker ready')").stdout, 'worker ready\n')
        self.assertGreater(len(fragments), 1)

    def test_failed_bubblewrap_setup_does_not_run_command(self):
        with mock.patch('shutil.which', return_value='/usr/bin/false'):
            with self.assertRaisesRegex(RenderError, 'bubblewrap could not isolate.*unprivileged'):
                self.invoke('raise AssertionError()')

    def test_root_tool_leaf_diagnostic(self):
        if os.geteuid() != 0:
            self.skipTest('requires root entry')
        self.component.chmod(0o700)
        with self.assertRaisesRegex(RenderError, 'tool-component.*unprivileged user'):
            self.invoke('raise AssertionError()')
        self.assertEqual(stat.S_IMODE(self.component.stat().st_mode), 0o700)


if __name__ == '__main__':
    main(verbosity=2)
