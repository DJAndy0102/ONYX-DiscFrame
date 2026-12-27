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


def _plain_form(text):
    """The ordinary spelling of an extended Windows path, or the text unchanged if none is equivalent."""
    if not text.startswith('\\\\?\\'):
        return text
    plain = '\\\\' + text[8:] if text.startswith('\\\\?\\UNC\\') else text[4:]
    names = PureWindowsPath(plain).parts[1:]
    if len(plain) >= 248 or any(n.endswith((' ', '.')) or reserved(n) for n in names):
        return text
    return plain


def _resolve(path):
    """Path.resolve() with one spelling per folder.

    On Windows resolve() leaves the extended prefix on when the folder is removed
    during the call, so a folder inside the base would look like an outside one.
    """
    for _ in range(10):
        real = Path(path).resolve()
        if '\\$Extend\\$Deleted\\' not in str(real):
            break  # Otherwise this names the removed folder itself; look again at what the path is now.
    return real if str(path).startswith('\\\\?\\') else Path(_plain_form(str(real)))


def safe_rel_path(base_dir, raw, *, allow_exts=None):
    base = _resolve(base_dir)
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
                or current.is_symlink() or not _resolve(current).is_relative_to(base)):
            raise ValueError('PATH_ESCAPE')
    if allow_exts and current.suffix.lower() not in allow_exts:
        raise ValueError('BAD_EXTENSION')
    return current


def is_file_stem(text):
    """True when text can be used inside one file name on every platform. Unicode and spaces are fine."""
    return (isinstance(text, str) and bool(text.strip()) and text not in ('.', '..')
            and not any(c in '/:' + chr(92) or unicodedata.category(c) in ('Cc', 'Cs') for c in text)
            and not reserved(text + '.mp4'))


def shot_file(folder, shot_id, suffix):
    """Path of a per-shot file directly inside folder, or ValueError."""
    if not is_file_stem(shot_id):
        raise ValueError('PATH_ESCAPE')
    return safe_rel_path(folder, shot_id + suffix)


def to_posix_rel(base_dir, path):
    return _resolve(path).relative_to(_resolve(base_dir)).as_posix()


def primary(args, name='shotlist'):
    raw = getattr(args, name)
    if args.base_dir:
        base = Path(args.base_dir).resolve(strict=True)
        return base, safe_rel_path(base, raw)
    path = Path(raw)
    base = path.parent.resolve(strict=True)
    return base, safe_rel_path(base, path.name)
