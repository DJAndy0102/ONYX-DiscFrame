#!/usr/bin/env python3
"""Zero-MCP local ComfyUI HTTP API adapter (V1, pure Python stdlib, loopback-only).

Implements a schema-driven workflow contract (workflow.json + schema.json + deps_check + run)
with hardware-adaptive parameter overrides (width, height, fps, steps, model_file) and
structured OOM error detection so the orchestrator can step down resolution/frames automatically.

Security: strictly restricted to loopback URLs (127.0.0.1 / localhost / ::1) by default.
"""
import argparse
import copy
import json
import mimetypes
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters.base import AdapterCapabilities, BaseAdapter, ShotRequest, ShotResult
from core.paths import safe_rel_path, to_posix_rel

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def validate_loopback_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("INVALID_COMFY_URL")
    if (parsed.hostname or "").lower() not in LOOPBACK_HOSTS:
        raise PermissionError("NON_LOOPBACK_URL_BLOCKED")
    return url.rstrip("/")


def _http_json(url: str, payload: dict | None = None, timeout: float = 15.0) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _upload_image_multipart(base_url: str, image_path: Path, timeout: float = 30.0) -> str:
    """Upload a local image to ComfyUI /upload/image using pure stdlib multipart/form-data."""
    boundary = f"----ONYXBoundary{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
    file_bytes = image_path.read_bytes()
    body = b"".join([
        f"--{boundary}\r\n".encode("utf-8"),
        f'Content-Disposition: form-data; name="image"; filename="{image_path.name}"\r\n'.encode("utf-8"),
        f"Content-Type: {mime}\r\n\r\n".encode("utf-8"),
        file_bytes,
        b"\r\n",
        f"--{boundary}\r\n".encode("utf-8"),
        b'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n',
        f"--{boundary}--\r\n".encode("utf-8"),
    ])
    req = urllib.request.Request(
        f"{base_url}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        info = json.loads(resp.read().decode("utf-8", errors="replace"))
    name = info.get("name")
    if not name:
        raise RuntimeError("COMFYUI_UPLOAD_FAILED")
    return str(name)


def apply_schema_args(workflow: dict, schema: dict, args: dict) -> dict:
    """Inject validated parameter values into an API-format ComfyUI workflow graph."""
    graph = copy.deepcopy(workflow)
    params = schema.get("parameters") or {}
    for param_name, spec in params.items():
        if param_name not in args or args[param_name] is None:
            continue
        node_id = str(spec["node_id"])
        field = str(spec["field"])
        if node_id not in graph or not isinstance(graph[node_id], dict):
            raise ValueError(f"Workflow missing mapped node_id={node_id} for param={param_name}")
        graph[node_id].setdefault("inputs", {})[field] = args[param_name]
    return graph


def _extract_required_choices(obj_info: dict, class_type: str, field: str) -> list[str] | None:
    spec = (obj_info.get(class_type) or {}).get("input", {}).get("required", {}).get(field)
    if isinstance(spec, list) and spec and isinstance(spec[0], list):
        return [str(x) for x in spec[0] if isinstance(x, str)]
    return None


def _lineage_signature(filename: str) -> dict:
    """Extract strict family, major.minor version, and parameter scale from a model/VAE/CLIP filename."""
    low = Path(str(filename or "")).name.lower()
    family = None
    for fam in ("umt5", "wan", "ltx", "gemma", "t5", "clip"):
        if fam == "t5" and "umt5" in low:
            continue
        if fam in low:
            family = fam
            break
    ver_match = re.search(r"(?:wan|ltx)[-_]?(\d+[._]\d+|\d{2})(?![0-9])", low)
    version = None
    if ver_match:
        raw_v = ver_match.group(1).replace("_", ".")
        if "." not in raw_v and len(raw_v) == 2:
            raw_v = f"{raw_v[0]}.{raw_v[1]}"
        version = raw_v
    scales = set(re.findall(r"(?<![a-z0-9])(\d+(?:\.\d+)?b)(?![a-z0-9])", low))
    return {"family": family, "version": version, "scales": scales}


def _pick_strict_loader_option(current: str, options: list[str] | None) -> str:
    """Pick an option from /object_info ONLY if it shares exact family, version, and parameter scale (F2.3)."""
    if not options or current in options:
        return current
    target = _lineage_signature(current)
    if not target["family"]:
        return current
    for opt in options:
        if not isinstance(opt, str):
            continue
        cand = _lineage_signature(opt)
        if cand["family"] != target["family"]:
            continue
        if target["version"] is not None and cand["version"] != target["version"]:
            continue
        if target["scales"] and cand["scales"] != target["scales"]:
            continue
        return opt
    return current


_LOADER_FIELDS = (
    ("UNETLoader", "unet_name"),
    ("UnetLoaderGGUF", "unet_name"),
    ("CheckpointLoaderSimple", "ckpt_name"),
    ("CLIPLoader", "clip_name"),
    ("VAELoader", "vae_name"),
)


def find_incompatible_workflow_models(workflow: dict, obj_info: dict) -> list[str]:
    """Return 'ClassType:filename' entries whose selected file is absent from live /object_info choices."""
    incompatible: list[str] = []
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        cls = str(node.get("class_type") or "")
        inputs = node.get("inputs") or {}
        for loader_cls, field in _LOADER_FIELDS:
            if cls == loader_cls and field in inputs:
                choices = _extract_required_choices(obj_info, loader_cls, field)
                selected = str(inputs.get(field) or "")
                if choices is not None and selected not in choices:
                    incompatible.append(f"{loader_cls}:{selected}")
    return incompatible


def adapt_workflow_to_server(workflow: dict, obj_info: dict, model_file: str | None = None) -> dict:
    """Adapt loader nodes strictly within /object_info choices without cross-version substitution (F2.3)."""
    graph = copy.deepcopy(workflow)
    is_gguf = isinstance(model_file, str) and model_file.lower().endswith(".gguf")
    for node in graph.values():
        if not isinstance(node, dict):
            continue
        cls = node.get("class_type")
        inputs = node.setdefault("inputs", {})
        if cls == "UNETLoader":
            unet_name = str(model_file or inputs.get("unet_name") or "")
            if (is_gguf or unet_name.lower().endswith(".gguf")) and "UnetLoaderGGUF" in obj_info:
                node["class_type"] = "UnetLoaderGGUF"
                inputs.pop("weight_dtype", None)
                gguf_choices = _extract_required_choices(obj_info, "UnetLoaderGGUF", "unet_name")
                inputs["unet_name"] = _pick_strict_loader_option(unet_name, gguf_choices)
            else:
                unet_choices = _extract_required_choices(obj_info, "UNETLoader", "unet_name")
                picked = _pick_strict_loader_option(unet_name, unet_choices)
                if unet_choices and picked not in unet_choices and "UnetLoaderGGUF" in obj_info:
                    gguf_choices = _extract_required_choices(obj_info, "UnetLoaderGGUF", "unet_name")
                    gguf_picked = _pick_strict_loader_option(unet_name, gguf_choices)
                    if gguf_choices and gguf_picked in gguf_choices and gguf_picked.lower().endswith(".gguf"):
                        node["class_type"] = "UnetLoaderGGUF"
                        inputs.pop("weight_dtype", None)
                        inputs["unet_name"] = gguf_picked
                        continue
                inputs["unet_name"] = picked
        elif cls == "CheckpointLoaderSimple" and "ckpt_name" in inputs:
            ckpt_name = str(model_file or inputs.get("ckpt_name") or "")
            choices = _extract_required_choices(obj_info, "CheckpointLoaderSimple", "ckpt_name")
            inputs["ckpt_name"] = _pick_strict_loader_option(ckpt_name, choices)
        elif cls == "CLIPLoader" and "clip_name" in inputs:
            choices = _extract_required_choices(obj_info, "CLIPLoader", "clip_name")
            inputs["clip_name"] = _pick_strict_loader_option(str(inputs["clip_name"]), choices)
        elif cls == "VAELoader" and "vae_name" in inputs:
            choices = _extract_required_choices(obj_info, "VAELoader", "vae_name")
            inputs["vae_name"] = _pick_strict_loader_option(str(inputs["vae_name"]), choices)
    return graph


def check_workflow_deps(
    base_url: str,
    workflow: dict,
    timeout: float = 10.0,
    model_file: str | None = None,
    require_gguf: bool = False,
) -> dict:
    """Verify every class_type and loader model in the (server-adapted) workflow exists on the local ComfyUI server."""
    base_url = validate_loopback_url(base_url)
    obj_info = _http_json(f"{base_url}/object_info", timeout=timeout)
    has_gguf_loader = "UnetLoaderGGUF" in obj_info
    needs_gguf = bool(require_gguf or (isinstance(model_file, str) and model_file.lower().endswith(".gguf")))
    adapted = adapt_workflow_to_server(workflow, obj_info, model_file=model_file)
    required_classes = sorted({
        str(node.get("class_type"))
        for node in adapted.values()
        if isinstance(node, dict) and node.get("class_type")
    })
    missing = [cls for cls in required_classes if cls not in obj_info]
    if needs_gguf and not has_gguf_loader and "UnetLoaderGGUF" not in missing:
        missing.append("UnetLoaderGGUF")
    missing_models = find_incompatible_workflow_models(adapted, obj_info)
    return {
        "ok": len(missing) == 0 and len(missing_models) == 0,
        "has_gguf_loader": has_gguf_loader,
        "required_nodes": required_classes,
        "missing_nodes": missing,
        "missing_models": missing_models,
        "adapted_workflow": adapted,
    }


def _extract_first_media_ref(history_entry: dict) -> dict | None:
    outputs = history_entry.get("outputs") or {}
    for _nid, node_out in outputs.items():
        if not isinstance(node_out, dict):
            continue
        for key in ("videos", "gifs", "images"):
            items = node_out.get(key)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("filename"):
                        return {
                            "filename": item["filename"],
                            "subfolder": item.get("subfolder", ""),
                            "type": item.get("type", "output"),
                            "kind": key,
                        }
    return None


def _classify_history_error(status: dict) -> str:
    """Distinguish VRAM OOM errors from general ComfyUI execution failures."""
    blob = json.dumps(status, ensure_ascii=False).lower()
    if any(tok in blob for tok in ("out of memory", "oom", "cuda out of memory", "hip out of memory", "alloc")):
        return "COMFYUI_OOM_ERROR"
    return "COMFYUI_EXECUTION_ERROR"


class ComfyUIAdapter(BaseAdapter):
    """Drives a local loopback ComfyUI instance to produce M3_NEURAL_VIDEO shots."""

    def __init__(
        self,
        base_dir: Path = Path("."),
        ledger=None,
        server_url: str = "http://127.0.0.1:8188",
        workflow_path: Path | str | None = None,
        schema_path: Path | str | None = None,
        poll_interval_s: float = 1.0,
        timeout_s: float | None = None,
        override_params: dict | None = None,
    ):
        super().__init__(base_dir=base_dir, ledger=ledger)
        self.server_url = validate_loopback_url(server_url)
        self.workflow_path = Path(workflow_path) if workflow_path else None
        self.schema_path = Path(schema_path) if schema_path else None
        self.poll_interval_s = float(poll_interval_s)
        self._explicit_timeout_s = float(timeout_s) if timeout_s is not None else None
        self.timeout_s = float(timeout_s) if timeout_s is not None else 600.0
        self.override_params = dict(override_params or {})

    def capabilities(self):
        return AdapterCapabilities(
            name="comfyui",
            kind="video",
            offline=True,
            requires_network=False,
            requires_api_key=False,
            max_duration_s=15.0,
            supported_aspects=("16:9", "9:16", "1:1", "2.39:1"),
            supports_native_audio=True,
            supports_ref_images=True,
            supports_first_last_frame=True,
            network_scope="loopback",
            motion_class="M3_NEURAL_VIDEO",
        )

    def estimate_cost(self, req: ShotRequest):
        return 0.0

    def deps_check(self, require_gguf: bool = False) -> dict:
        if not self.workflow_path or not self.workflow_path.is_file():
            raise ValueError("WORKFLOW_NOT_FOUND")
        workflow = json.loads(self.workflow_path.read_text(encoding="utf-8"))
        model_file = self.override_params.get("model_file")
        if self.schema_path and self.schema_path.is_file():
            schema = json.loads(self.schema_path.read_text(encoding="utf-8"))
            if "model_file" in (schema.get("parameters") or {}):
                workflow = apply_schema_args(workflow, schema, {"model_file": model_file})
                model_file = None
        res = check_workflow_deps(
            self.server_url,
            workflow,
            model_file=model_file,
            require_gguf=require_gguf,
        )
        return {k: v for k, v in res.items() if k != "adapted_workflow"}

    def _render(self, req: ShotRequest, path: Path) -> ShotResult:
        if not self.workflow_path or not self.workflow_path.is_file():
            raise ValueError("WORKFLOW_NOT_FOUND")
        if not self.schema_path or not self.schema_path.is_file():
            raise ValueError("SCHEMA_NOT_FOUND")

        workflow = json.loads(self.workflow_path.read_text(encoding="utf-8"))
        schema = json.loads(self.schema_path.read_text(encoding="utf-8"))
        model_spec = (schema.get("parameters") or {}).get("model_file")
        model_file = self.override_params.get("model_file")
        if model_spec:
            workflow = apply_schema_args(workflow, schema, {"model_file": model_file})

        deps = check_workflow_deps(self.server_url, workflow, model_file=None if model_spec else model_file)
        if not deps["ok"]:
            if deps.get("missing_nodes"):
                raise RuntimeError("MISSING_COMFY_NODES")
            raise RuntimeError("INCOMPATIBLE_COMFY_MODELS")
        workflow = deps.get("adapted_workflow") or workflow
        if model_spec:
            model_file = workflow[str(model_spec["node_id"])]["inputs"].get(str(model_spec["field"]))

        effective_timeout_s = (
            self._explicit_timeout_s
            if self._explicit_timeout_s is not None
            else float(schema.get("default_timeout_s") or self.timeout_s or 600.0)
        )

        fps = int(self.override_params.get("fps") or schema.get("default_fps", 24))
        frames = int(self.override_params.get("frames") or max(9, int(round(req.duration_s * fps)) + 1))
        args = {
            "prompt": req.prompt,
            "seed": req.seed if req.seed is not None else int(uuid.uuid4().int % (2**31 - 1)),
            "frames": frames,
            "fps": fps,
        }
        for key in ("width", "height", "steps", "negative_prompt"):
            if key in self.override_params and self.override_params[key] is not None:
                args[key] = self.override_params[key]

        extra_negative = str(self.override_params.get("negative_prompt_extra") or "").strip()
        negative_spec = (schema.get("parameters") or {}).get("negative_prompt")
        if extra_negative and negative_spec:
            node = workflow.get(str(negative_spec["node_id"])) or {}
            current = args.get("negative_prompt") or (node.get("inputs") or {}).get(str(negative_spec["field"])) or ""
            args["negative_prompt"] = ", ".join(x for x in (str(current), extra_negative) if x)

        # Upload first reference/start frame if provided
        if req.ref_files:
            first_ref = next(iter(req.ref_files.values()))
            safe_ref = safe_rel_path(self.base, str(first_ref))
            args["image"] = _upload_image_multipart(self.server_url, safe_ref)

        graph = apply_schema_args(workflow, schema, args)
        client_id = f"onyx-{uuid.uuid4().hex[:12]}"
        submitted = _http_json(f"{self.server_url}/prompt", {"prompt": graph, "client_id": client_id})
        prompt_id = submitted.get("prompt_id")
        if not prompt_id:
            raise RuntimeError("COMFYUI_SUBMIT_FAILED")

        deadline = time.monotonic() + effective_timeout_s
        media_ref = None
        while time.monotonic() < deadline:
            try:
                hist = _http_json(
                    f"{self.server_url}/history/{prompt_id}",
                    timeout=min(15.0, max(0.01, deadline - time.monotonic())),
                )
            except TimeoutError:
                hist = {}
            except urllib.error.URLError as exc:
                if not isinstance(exc.reason, TimeoutError):
                    raise
                hist = {}
            entry = hist.get(prompt_id)
            if isinstance(entry, dict):
                status = entry.get("status") or {}
                if status.get("status_str") == "error":
                    raise RuntimeError(_classify_history_error(status))
                media_ref = _extract_first_media_ref(entry)
                if media_ref:
                    break
            time.sleep(self.poll_interval_s)

        if not media_ref:
            try:
                _http_json(f"{self.server_url}/interrupt", payload={}, timeout=5.0)
            except Exception:
                pass
            raise RuntimeError("COMFYUI_TIMEOUT_OR_NO_OUTPUT")

        query = urllib.parse.urlencode({
            "filename": media_ref["filename"],
            "subfolder": media_ref["subfolder"],
            "type": media_ref["type"],
        })
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(f"{self.server_url}/view?{query}", timeout=60.0) as resp:
            path.write_bytes(resp.read())

        res_str = (
            f"{args['width']}x{args['height']}"
            if ("width" in args and "height" in args)
            else str(schema.get("default_resolution", "unknown"))
        )
        actual_duration_s = frames / float(fps)
        shortened = actual_duration_s < (req.duration_s - 1e-6)
        provenance = {
            "backend": "comfyui_http_loopback",
            "server_url": self.server_url,
            "workflow": self.workflow_path.name,
            "prompt_id": prompt_id,
            "fps": fps,
            "frames": frames,
            "resolution": res_str,
            "motion_class": "M3_NEURAL_VIDEO",
        }
        if shortened:
            provenance["requested_duration_s"] = req.duration_s
            provenance["duration_shortfall_s"] = round(req.duration_s - actual_duration_s, 4)
        return ShotResult(
            ok=True,
            shot_id=req.shot_id,
            adapter="comfyui",
            model_version=str(model_file or schema.get("model_name", "comfyui-workflow")),
            output_path=Path(to_posix_rel(self.base, path)),
            actual_duration_s=actual_duration_s,
            resolution=res_str,
            cost_usd=0.0,
            seed_used=args["seed"],
            degraded=shortened,
            motion_class="M3_NEURAL_VIDEO",
            provenance=provenance,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--server-url", default="http://127.0.0.1:8188")
    parser.add_argument("--workflow", required=True)
    parser.add_argument("--schema", required=True)
    parser.add_argument("--deps-check", action="store_true", help="Only verify required ComfyUI nodes exist (including UnetLoaderGGUF status).")
    parser.add_argument("--require-gguf", action="store_true", help="Require UnetLoaderGGUF in --deps-check.")
    parser.add_argument("--shot-id", default="s01")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--duration", type=float, default=4.0)
    parser.add_argument("--aspect", default="16:9")
    parser.add_argument("--output", default="shot.mp4")
    parser.add_argument("--start-image", default=None)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--fps", type=int, default=None)
    parser.add_argument("--steps", type=int, default=None)
    parser.add_argument("--model-file", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        overrides = {
            k: v
            for k, v in (
                ("width", args.width),
                ("height", args.height),
                ("fps", args.fps),
                ("steps", args.steps),
                ("model_file", args.model_file),
            )
            if v is not None
        }
        adapter = ComfyUIAdapter(
            base_dir=Path(args.base_dir),
            server_url=args.server_url,
            workflow_path=Path(args.workflow),
            schema_path=Path(args.schema),
            override_params=overrides,
        )
        if args.deps_check:
            print(json.dumps(adapter.deps_check(require_gguf=args.require_gguf), ensure_ascii=False, indent=2))
            return 0
        refs = {"start_frame": Path(args.start_image)} if args.start_image else {}
        req = ShotRequest(
            shot_id=args.shot_id,
            prompt=args.prompt,
            duration_s=args.duration,
            aspect_ratio=args.aspect,
            output_path=Path(args.output),
            ref_files=refs,
            seed=args.seed,
            dry_run=args.dry_run,
        )
        out = adapter.generate(req)
        print(json.dumps(out.to_dict(), ensure_ascii=False, indent=2))
        return 0 if out.ok else 1
    except (OSError, ValueError, RuntimeError, PermissionError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
