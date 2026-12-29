"""Trusted PID 1 for a render that exports one file from private tmpfs."""

import ctypes
import os
import stat
import struct
import subprocess
import sys

_PR_SET_DUMPABLE = 4


def export_artifact(transport, name, limit):
    directory = os.open('/output', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    finally:
        os.close(directory)
    with os.fdopen(fd, 'rb', buffering=0) as source:
        original = os.fstat(fd)
        if not stat.S_ISREG(original.st_mode) or original.st_size > limit:
            raise ValueError(f'{name}: expected a regular artifact of at most {limit} bytes')
        transport.write(struct.pack('!Q', original.st_size))
        remaining = original.st_size
        while remaining:
            chunk = source.read(min(65536, remaining))
            if not chunk:
                raise ValueError(f'{name}: artifact shortened during handoff')
            transport.write(chunk)
            remaining -= len(chunk)
        current = os.fstat(fd)
        if (current.st_size, current.st_mtime_ns, current.st_ctime_ns) != (
                original.st_size, original.st_mtime_ns, original.st_ctime_ns):
            raise ValueError(f'{name}: artifact changed during handoff')


def main():
    descriptor, name, limit, *command = sys.argv[1:]
    # A same-UID native process must not be able to reopen PID 1's private pipe
    # through procfs. It receives only stdin, stdout and stderr on exec.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(_PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
        errno = ctypes.get_errno()
        raise OSError(errno, os.strerror(errno))
    with os.fdopen(int(descriptor), 'wb') as transport:
        result = subprocess.run(command, close_fds=True, check=False)
        if result.returncode:
            return result.returncode if result.returncode > 0 else 128 - result.returncode
        export_artifact(transport, name, int(limit))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError) as exc:
        sys.exit(f'worker artifact handoff: {exc}')
