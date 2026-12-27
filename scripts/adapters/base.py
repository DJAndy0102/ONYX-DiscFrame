"""Trusted adapters only. This interface does not sandbox Python code."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Literal, Mapping
import math
from core.paths import safe_rel_path, to_posix_rel
from core.policy import BudgetLedger, authorize_network
from core.validation import freeze_value, plain


class Frozen:
    def __post_init__(self):
        for f in fields(self):
            object.__setattr__(self, f.name, freeze_value(getattr(self, f.name)))


@dataclass(frozen=True)
class AdapterCapabilities(Frozen):
    name: str
    kind: Literal['video','image','audio','animatic']
    offline: bool
    requires_network: bool
    requires_api_key: bool
    max_duration_s: float
    supported_aspects: tuple[str,...]
    supports_native_audio: bool = False
    supports_ref_images: bool = False
    supports_first_last_frame: bool = False
    network_scope: Literal['none','loopback','internet'] = 'none'
    motion_class: Literal['M3_NEURAL_VIDEO','M2_3D_RENDER','M1_ANIMATIC_STILLS'] = 'M1_ANIMATIC_STILLS'

    def __post_init__(self):
        super().__post_init__()
        if self.offline and (self.requires_network or self.requires_api_key):
            raise ValueError('incompatible offline capabilities')
        if self.network_scope == 'internet' and self.offline:
            raise ValueError('incompatible offline capabilities')


@dataclass(frozen=True)
class ShotRequest(Frozen):
    shot_id: str
    prompt: str
    duration_s: float
    aspect_ratio: str
    output_path: Path
    asset_refs: tuple[str,...] = ()
    ref_files: Mapping[str,Path] = field(default_factory=dict)
    dialogue: str = ''
    sound_design: Mapping[str,str] = field(default_factory=dict)
    seed: int | None = None
    dry_run: bool = False
    allow_network: bool = False
    budget_remaining: float | None = None
    # The formal shot as data, for engines driven by a script instead of a prompt.
    shot_context: Mapping[str,object] = field(default_factory=dict)


@dataclass(frozen=True)
class ShotResult(Frozen):
    ok: bool
    shot_id: str
    adapter: str
    model_version: str = '1.0.0'
    output_path: Path | None = None
    actual_duration_s: float | None = None
    resolution: str | None = None
    cost_usd: float | None = None
    seed_used: int | None = None
    degraded: bool = False
    error_code: str | None = None
    error_message: str | None = None
    provenance: Mapping[str,object] = field(default_factory=dict)
    motion_class: Literal['M3_NEURAL_VIDEO','M2_3D_RENDER','M1_ANIMATIC_STILLS'] = 'M1_ANIMATIC_STILLS'

    def to_dict(self):
        return plain(vars(self))


def safe_output_path(base_dir,rel_path,overwrite=False):
    path=safe_rel_path(base_dir,str(rel_path),allow_exts=('.mp4',))
    if path.exists() and not overwrite:
        raise FileExistsError(path)
    return path


def verify_result(result,base_dir):
    try:
        if not result.ok or result.output_path is None:
            raise ValueError()
        path=safe_rel_path(base_dir,str(result.output_path),allow_exts=('.mp4',))
        if not path.is_file() or not path.stat().st_size:
            raise ValueError()
    except (ValueError,OSError) as exc:
        raise ValueError('UNTRUSTED_ADAPTER_OUTPUT') from exc
    return result


class BaseAdapter(ABC):
    def __init__(self,base_dir=Path('.'),ledger=None):
        self.base=Path(base_dir).resolve(strict=True)
        self.ledger=ledger or BudgetLedger(0)

    @abstractmethod
    def capabilities(self): ...

    @abstractmethod
    def estimate_cost(self,req): ...

    @abstractmethod
    def _render(self,req,path): ...

    def validate_request(self,req):
        caps=self.capabilities()
        problems=[]
        if not isinstance(req.shot_id,str) or not req.shot_id.strip():
            problems.append('INVALID_REQUEST')
        if req.aspect_ratio not in caps.supported_aspects:
            problems.append('UNSUPPORTED_ASPECT')
        if type(req.duration_s) not in (float,int) or not 0<req.duration_s<=caps.max_duration_s:
            problems.append('DURATION_OUT_OF_RANGE')
        for path in req.ref_files.values():
            if not safe_rel_path(self.base,str(path)).is_file():
                problems.append('INVALID_REQUEST')
        return problems

    def generate(self,req):
        caps=self.capabilities()
        token=None
        def fail(code, message=None):
            return ShotResult(False,req.shot_id,caps.name,error_code=code,
                              error_message=(message or code.replace("_"," ").lower())[:300],
                              motion_class=caps.motion_class)
        try:
            authorize_network(caps,req.allow_network)
            problems=self.validate_request(req)
            if problems:
                return fail(problems[0])
            path=safe_output_path(self.base,req.output_path)
            cost=self.estimate_cost(req)
            if cost is None:
                return fail('COST_UNKNOWN')
            if req.budget_remaining is not None and cost>req.budget_remaining:
                return fail('BUDGET_GATE_BLOCKED')
            if caps.requires_network or cost!=0 or caps.requires_api_key or caps.network_scope=='internet':
                return fail('BUDGET_GATE_BLOCKED')
            token=self.ledger.reserve(cost)
            if req.dry_run:
                return ShotResult(True,req.shot_id,caps.name,cost_usd=0,
                                  motion_class=caps.motion_class,
                                  provenance={'dry_run':True,'motion_class':caps.motion_class})
            out=self._render(req,path)
            if out.shot_id!=req.shot_id or out.output_path!=Path(to_posix_rel(self.base,path)):
                return fail('UNTRUSTED_ADAPTER_OUTPUT')
            verify_result(out,self.base)
            self.ledger.settle(token,out.cost_usd)
            token=None
            return out
        except FileExistsError:
            return fail('OUTPUT_EXISTS')
        except (PermissionError,ValueError) as exc:
            return fail(str(exc) if str(exc).isupper() else 'INVALID_REQUEST')
        except (RuntimeError,OSError,TypeError,AttributeError) as exc:
            # Keep safe uppercase error codes or process status; never forward arbitrary stderr or local credentials.
            import re
            msg = str(exc)
            if re.fullmatch(r'[A-Z0-9_]{3,64}', msg):
                return fail(msg)
            status = re.search(r'rc=-?[0-9]+', msg)
            detail = 'Render program failed: '+status.group() if status else type(exc).__name__+' during generation'
            return fail('GENERATION_FAILED',detail)
        finally:
            if token is not None:
                self.ledger.release(token)
