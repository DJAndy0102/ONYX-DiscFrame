"""Project-relative paths for a trusted, stable local workspace."""
from pathlib import Path, PureWindowsPath
import unicodedata
import ntpath


def reserved(part):
    if any(c in '<>"|?*' for c in part):
        return True
    if hasattr(ntpath, 'isreserved'):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


def _without_prefix(path):
    """Drop the Windows extended prefix, which resolve() keeps when a folder vanishes mid-check."""
    text = str(path)
    if text.startswith('\\\\?\\UNC\\'):
        return type(path)('\\\\' + text[8:])
    return type(path)(text[4:]) if text.startswith('\\\\?\\') else path


def _inside(path, base):
    return _without_prefix(path).is_relative_to(_without_prefix(base))


def safe_rel_path(base_dir, raw, *, allow_exts=None):
    base = Path(base_dir).resolve()
    if (not isinstance(raw, str) or not raw.strip() or ':' in raw
            or any(unicodedata.category(c) == 'Cc' for c in raw)
            or PureWindowsPath(raw).anchor):
        raise ValueError('PATH_ESCAPE')
    path = Path(raw.replace(chr(92), '/'))
    if not path.parts or '..' in path.parts:
        raise ValueError('PATH_ESCAPE')
    current = base
    for part in path.parts:
        current /= part
        if (part.endswith((' ', '.')) or reserved(part)
                or current.is_symlink() or not _inside(current.resolve(), base)):
            raise ValueError('PATH_ESCAPE')
    if allow_exts and current.suffix.lower() not in allow_exts:
        raise ValueError('BAD_EXTENSION')
    return current


def to_posix_rel(base_dir, path):
    return _without_prefix(Path(path).resolve()).relative_to(_without_prefix(Path(base_dir).resolve())).as_posix()


def primary(args, name='shotlist'):
    raw = getattr(args, name)
    if args.base_dir:
        base = Path(args.base_dir).resolve(strict=True)
        return base, safe_rel_path(base, raw)
    path = Path(raw)
    base = path.parent.resolve(strict=True)
    return base, safe_rel_path(base, path.name)
