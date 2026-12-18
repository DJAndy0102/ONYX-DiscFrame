from contextlib import contextmanager, suppress
import os
import time
from pathlib import Path
import tempfile
import shutil
from .validation import canonical_json_dumps


class AtomicCommitUnsupportedError(RuntimeError):
    pass


@contextmanager
def staging_dir(parent):
    created = []
    try:
        for directory in [*reversed(parent.parents), parent]:
            if directory.is_dir():
                continue
            try:
                directory.mkdir()
            except FileExistsError:
                if not directory.is_dir():
                    raise
            else:
                created.append(directory)
        with tempfile.TemporaryDirectory(prefix=".onyx-discframe-", dir=parent) as temp:
            yield Path(temp)
    finally:
        for directory in reversed(created):
            with suppress(OSError):
                directory.rmdir()  # Only our own empty directories.


def replace_file(src, dst):
    """Short retry for Windows readers that temporarily deny replacement."""
    for delay in (0.01, 0.02, 0.04, 0.08, None):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            if delay is None or getattr(exc, 'winerror', None) not in (5, 32):
                raise
            time.sleep(delay)


def atomic_commit_file(tmp, dst, *, overwrite=False):
    if overwrite:
        replace_file(tmp, dst)
    else:
        try:
            os.link(tmp, dst)
        except FileExistsError:
            raise
        except OSError as e:
            raise AtomicCommitUnsupportedError('ATOMIC_COMMIT_UNSUPPORTED') from e


def publish(dst, data, overwrite=False):
    committed = False
    try:
        with staging_dir(dst.parent) as work:
            temp = work/'publish'
            with temp.open('xb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            atomic_commit_file(temp, dst, overwrite=overwrite)
            committed = True
    except OSError:
        # Post-commit cleanup cannot undo or invalidate publication.
        if not committed:
            raise



def commit_bundle_dir(work, root, files, metadata, *, overwrite=False):
    """Only the manifest publishes a build. Never remove a previously published build."""
    from .paths import safe_rel_path
    import hashlib
    builds = safe_rel_path(root, 'builds')
    manifest = safe_rel_path(root, 'manifest.json')
    # A failed first writer may remove its empty parent just as we enter.
    for attempt in range(4):
        builds.mkdir(parents=True, exist_ok=True)
        try:
            build = Path(tempfile.mkdtemp(dir=builds, prefix='b-'))
            break
        except FileNotFoundError:
            if attempt == 3:
                raise
    try:
        record = dict(metadata, schema_version='1.0.0', build_id=build.name, artifacts=[])
        for src in files:
            target = build/src.name
            os.replace(src, target)
            h = hashlib.sha256()
            with target.open('rb') as fh:
                for chunk in iter(lambda: fh.read(1048576), b''):
                    h.update(chunk)
            record['artifacts'].append(dict(path=target.relative_to(root).as_posix(),sha256=h.hexdigest()))
        publish(manifest, canonical_json_dumps(record).encode(), overwrite)
    except Exception:
        shutil.rmtree(build)
        with suppress(OSError):
            builds.rmdir()
        raise
    return record
