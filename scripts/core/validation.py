import hashlib
import json
import math
from collections.abc import Mapping
from types import MappingProxyType
from pathlib import Path


def freeze_value(x):
    if isinstance(x, Mapping):
        return MappingProxyType({k: freeze_value(v) for k, v in x.items()})
    if isinstance(x, (list, tuple)):
        return tuple(map(freeze_value, x))
    if isinstance(x, (set, frozenset)):
        return frozenset(map(freeze_value, x))
    if isinstance(x, (str, int, float, bool, Path, type(None))):
        return x
    raise TypeError('unsupported mutable value')


def plain(x):
    if isinstance(x, Mapping):
        return {k: plain(v) for k,v in x.items()}
    if isinstance(x, (list, tuple)):
        return list(map(plain, x))
    if isinstance(x, (set, frozenset)):
        return sorted(map(plain, x), key=canonical_json_dumps)
    if isinstance(x, Path):
        return x.as_posix()
    return x


def canonical_json_dumps(obj):
    return json.dumps(plain(obj), sort_keys=True, allow_nan=False,
                      ensure_ascii=False, separators=(',', ':'))


def sha256_canonical(obj):
    return hashlib.sha256(canonical_json_dumps(obj).encode()).hexdigest()


def unique(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError('duplicate JSON key')
    return out


def read_json(path):
    if path.stat().st_size > 16*1024**2:
        raise ValueError('input exceeds 16 MiB')
    data = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique)
    canonical_json_dumps(data).encode()  # Reject nonfinite numbers and lone surrogates.
    return data


def check(data, name):
    from schema_check import issues
    schema = Path(__file__).resolve().parents[2]/'schemas'/(name+'.schema.json')
    bad = next(issues(data, read_json(schema)), None)
    if bad:
        raise ValueError(f'{name}: {bad}')
    return data
