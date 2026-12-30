"""Descriptor-anchored I/O for blueprint render artifacts on Linux."""

import errno
import fcntl
import os
import stat
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

_DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW
_MAX_ARTIFACT_BYTES = 16 * 1024 * 1024
_CHUNK_BYTES = 64 * 1024


def validate_output_path(out: Path) -> Path:
    """Make --out absolute without following links or accepting parent traversal."""
    out = Path(out)
    if out.anchor == "//" or ".." in out.parts or "\0" in os.fspath(out):
        raise ValueError(f"invalid output directory: {out}")
    return Path.cwd() / out


def _artifact_paths(outputs):
    paths = [Path(output) for output in outputs]
    selected = set(paths)
    if len(selected) != len(paths):
        raise ValueError("duplicate output artifact path")
    for path in paths:
        if (path.is_absolute() or not path.parts or ".." in path.parts
                or "\0" in os.fspath(path) or selected.intersection(path.parents)):
            raise ValueError(f"invalid output artifact path: {path}")
    return paths


@contextmanager
def _descriptor(fd):
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _directory_at(start, parts, *, create=False):
    with ExitStack() as stack:
        fd = start
        for part in parts:
            try:
                child = os.open(part, os.O_PATH | _DIRECTORY, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                with suppress(FileExistsError):
                    os.mkdir(part, dir_fd=fd)
                child = os.open(part, os.O_PATH | _DIRECTORY, dir_fd=fd)
            fd = stack.enter_context(_descriptor(child))
        yield fd


@contextmanager
def _absolute_directory(path, *, create=False):
    with _descriptor(os.open("/", os.O_PATH | _DIRECTORY)) as start:
        with _directory_at(start, path.parts[1:], create=create) as fd:
            yield fd


def _stat_at(directory_fd, name):
    try:
        return os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _identity(info):
    return None if info is None else (info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode))


def _copy_regular(directory_fd, name, target):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
    with _descriptor(fd):
        original = os.fstat(fd)
        if not stat.S_ISREG(original.st_mode):
            raise ValueError(f"artifact is not a regular file: {name}")
        if original.st_size > _MAX_ARTIFACT_BYTES:
            raise ValueError(f"artifact exceeds {_MAX_ARTIFACT_BYTES} bytes: {name}")
        remaining = _MAX_ARTIFACT_BYTES
        while chunk := os.read(fd, min(_CHUNK_BYTES, remaining + 1)):
            if len(chunk) > remaining:
                raise ValueError(f"artifact exceeds {_MAX_ARTIFACT_BYTES} bytes: {name}")
            target.write(chunk)
            remaining -= len(chunk)
        current = os.fstat(fd)
        if (_MAX_ARTIFACT_BYTES - remaining != original.st_size
                or current.st_mtime_ns != original.st_mtime_ns
                or current.st_ctime_ns != original.st_ctime_ns):
            raise ValueError(f"artifact changed during handoff: {name}")


@dataclass
class _Artifact:
    destination: Path
    parent_fd: int
    holding_fd: int
    holding_name: str
    original: os.stat_result | None
    keep_recovery: bool = False

    def check_destination(self):
        current = _stat_at(self.parent_fd, self.destination.name)
        if _identity(current) != _identity(self.original):
            raise OSError(f"output changed during publication: {self.destination}")

    def prepare(self, source_fd, source_name):
        if self.original is not None:
            os.link(self.destination.name, "old", src_dir_fd=self.parent_fd, dst_dir_fd=self.holding_fd,
                    follow_symlinks=False)
            if _identity(_stat_at(self.holding_fd, "old")) != _identity(self.original):
                raise OSError(f"output changed during publication: {self.destination}")
        opened = os.open("new", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o666, dir_fd=self.holding_fd)
        with _descriptor(opened) as fd, os.fdopen(fd, "wb", closefd=False) as target:
            _copy_regular(source_fd, source_name, target)
            target.flush()
            if self.original is not None:
                os.fchmod(target.fileno(), self.original.st_mode & 0o777)
            os.fsync(target.fileno())

    def install(self):
        self.check_destination()
        os.replace("new", self.destination.name, src_dir_fd=self.holding_fd, dst_dir_fd=self.parent_fd)

    def rollback(self):
        # A missing staged name means the atomic rename ran, even if it was interrupted.
        if _stat_at(self.holding_fd, "new") is not None:
            return
        if self.original is None:
            os.unlink(self.destination.name, dir_fd=self.parent_fd)
        else:
            os.replace("old", self.destination.name, src_dir_fd=self.holding_fd, dst_dir_fd=self.parent_fd)


@contextmanager
def _holding_area(parent_fd, destination):
    original = _stat_at(parent_fd, destination.name)
    if original is not None and not stat.S_ISREG(original.st_mode):
        raise ValueError(f"output is not a regular file: {destination}")
    while True:
        holding_name = f".blueprint-render-{uuid4().hex}"
        try:
            os.mkdir(holding_name, 0o700, dir_fd=parent_fd)
            break
        except FileExistsError:
            continue
    artifact = None
    try:
        with _descriptor(os.open(holding_name, os.O_PATH | _DIRECTORY, dir_fd=parent_fd)) as holding_fd:
            artifact = _Artifact(destination, parent_fd, holding_fd, holding_name, original)
            try:
                yield artifact
            finally:
                if not artifact.keep_recovery:
                    for name in ("new", "old"):
                        with suppress(FileNotFoundError):
                            os.unlink(name, dir_fd=holding_fd)
    finally:
        if artifact is None or not artifact.keep_recovery:
            os.rmdir(holding_name, dir_fd=parent_fd)


def copy_worker_output(directory_fd: int, name: str, destination: Path) -> None:
    """Copy a bounded regular artifact from a caller-owned, trusted worker directory FD.

    The destination is in the renderer's private stage and is installed only
    after the complete transfer. The caller retains ownership of directory_fd.
    """
    if not name or name in (".", "..") or "/" in name or "\0" in name:
        raise ValueError(f"invalid worker output name: {name!r}")
    if not stat.S_ISDIR(os.fstat(directory_fd).st_mode):
        raise NotADirectoryError("worker output descriptor is not a directory")
    destination = validate_output_path(destination)
    if not destination.name:
        raise ValueError("missing handoff destination filename")
    with _absolute_directory(destination.parent) as parent:
        with _holding_area(parent, destination) as artifact:
            artifact.prepare(directory_fd, name)
            artifact.install()


def publish(stage: Path, out: Path, outputs: list[Path | str]) -> None:
    """Replace selected artifacts under one directory lock, rolling back immediate errors.

    Each file replacement is atomic. Readers do not take the publisher lock, and
    the multi-file operation is not a crash transaction.
    """
    stage = validate_output_path(stage)
    out = validate_output_path(out)
    paths = _artifact_paths(outputs)
    if not paths:
        return

    with ExitStack() as stack:
        staged = stack.enter_context(_absolute_directory(stage))
        anchored = stack.enter_context(_absolute_directory(out, create=True))
        root = stack.enter_context(_descriptor(os.open(".", os.O_RDONLY | _DIRECTORY, dir_fd=anchored)))
        fcntl.flock(root, fcntl.LOCK_EX)
        prepared = []
        for path in paths:
            parent = stack.enter_context(_directory_at(root, path.parts[:-1], create=True))
            artifact = stack.enter_context(_holding_area(parent, out / path))
            with _directory_at(staged, path.parts[:-1]) as staged_parent:
                artifact.prepare(staged_parent, path.name)
            prepared.append(artifact)

        try:
            for artifact in prepared:
                artifact.install()
        except BaseException as failure:
            recovery = []
            for artifact in reversed(prepared):
                try:
                    artifact.rollback()
                except OSError as error:
                    artifact.keep_recovery = True
                    recovery.append(f"{artifact.destination.parent / artifact.holding_name}: {error}")
            if recovery:
                raise OSError(errno.EIO, "artifact rollback failed; recovery directories retained: "
                              + "; ".join(recovery)) from failure
            raise
