import json
import sys
from enum import Enum
from .validation import canonical_json_dumps

EXIT_OK, EXIT_FAIL, EXIT_INPUT = range(3)
ErrorCode = Enum('ErrorCode', {k:k for k in """
OUTPUT_EXISTS WRITE_FAILED ATOMIC_COMMIT_UNSUPPORTED STALE_VALIDATION
INVALID_INPUT INVALID_JSON PATH_ESCAPE BAD_EXTENSION BAD_PARAMS INVALID_SHOTLIST
FFMPEG_MISSING FFMPEG_FAILED VERIFY_FAILED DURATION_LIMIT_EXCEEDED
NETWORK_NOT_AUTHORIZED API_KEY_MISSING BUDGET_GATE_BLOCKED COST_UNKNOWN
UNSUPPORTED_ASPECT DURATION_OUT_OF_RANGE INVALID_REQUEST UNTRUSTED_ADAPTER_OUTPUT
GENERATION_FAILED VALIDATION_FAILED SRT_REQUIRED
""".split()}, type=str)


def cli(fn):
    try:
        result, status = fn()
        sys.stdout.buffer.write((canonical_json_dumps(result)+'\n').encode())
        return status
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        status = 1
        if isinstance(exc, FileExistsError):
            code = 'OUTPUT_EXISTS'
        elif isinstance(exc, (ValueError, TypeError, KeyError, OverflowError, RecursionError, FileNotFoundError)):
            status = 2
            code = 'INVALID_JSON' if isinstance(exc,json.JSONDecodeError) else 'INVALID_INPUT'
        else:
            code = 'WRITE_FAILED'
        key = str(exc).split(':')[0]
        if key in ErrorCode.__members__:
            code = key
        print(json.dumps(dict(error=code, detail=str(exc))), file=sys.stderr)
        return status
