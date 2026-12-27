#!/usr/bin/env python3
"""Zero-MCP local Blender headless CLI adapter (M2_3D_RENDER, pure Python stdlib).

Executes a Blender Python (`bpy`) shot script via `blender -b --factory-startup --python-exit-code 1`
to render real 3D camera moves, skeletal animation, lighting, and physics into an MP4 file.
The script can read the whole shot as JSON from the path in the ONYX_SHOT_CONTEXT environment variable.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters.base import AdapterCapabilities, BaseAdapter, ShotRequest, ShotResult
from core.paths import safe_rel_path, to_posix_rel
from core.tools import find_tool
from core.validation import plain


def find_blender_executable() -> str | None:
    exe = find_tool("blender")
    if exe:
        return exe
    if sys.platform == "win32":
        base = Path("C:/Program Files/Blender Foundation")
        if base.is_dir():
            matches = sorted(base.glob("Blender */blender.exe"), reverse=True)
            if matches:
                return str(matches[0])
    return None


class BlenderAdapter(BaseAdapter):
    """Drives local Blender headless CLI to render M2_3D_RENDER video shots."""

    def __init__(
        self,
        base_dir: Path = Path("."),
        ledger=None,
        script_path: Path | str | None = None,
        blender_exe: str | None = None,
        timeout_s: float = 600.0,
    ):
        super().__init__(base_dir=base_dir, ledger=ledger)
        self.script_path = Path(script_path) if script_path else None
        self.blender_exe = blender_exe or find_blender_executable()
        self.timeout_s = float(timeout_s)

    def capabilities(self):
        return AdapterCapabilities(
            name="blender",
            kind="video",
            offline=True,
            requires_network=False,
            requires_api_key=False,
            max_duration_s=30.0,
            supported_aspects=("16:9", "9:16", "1:1", "2.39:1"),
            supports_native_audio=False,
            supports_ref_images=False,
            supports_first_last_frame=False,
            network_scope="none",
            motion_class="M2_3D_RENDER",
        )

    def estimate_cost(self, req: ShotRequest):
        return 0.0

    def _render(self, req: ShotRequest, path: Path) -> ShotResult:
        if not self.blender_exe:
            raise RuntimeError("BLENDER_NOT_INSTALLED")
        program = Path(self.blender_exe)
        if sys.platform == "win32" and not (program.is_absolute() and program.suffix.lower() == ".exe"):
            raise RuntimeError("BLENDER_EXE_REQUIRED")
        if not self.script_path:
            raise ValueError("BLENDER_SCRIPT_REQUIRED")
        safe_script = safe_rel_path(self.base, str(self.script_path), allow_exts=(".py",))
        if not safe_script.is_file():
            raise ValueError("BLENDER_SCRIPT_NOT_FOUND")

        path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            self.blender_exe,
            "-b",
            "--factory-startup",
            "--python-exit-code", "1",
            "-P", str(safe_script),
            "--",
            "--output", str(path),
            "--duration", str(req.duration_s),
            "--aspect", req.aspect_ratio,
            # A prompt that starts with "-" would read as another option; "=" keeps it a value.
            *([f"--prompt={req.prompt}"] if req.prompt.startswith("-") else ["--prompt", req.prompt]),
        ]
        env = dict(os.environ)
        env.pop("ONYX_SHOT_CONTEXT", None)
        if req.shot_context:
            # An environment variable, not a flag: scripts with a strict argument parser keep working.
            context_path = path.with_suffix(".shot.json")
            context_path.write_text(json.dumps(plain(req.shot_context), ensure_ascii=False, indent=2), encoding="utf-8")
            env["ONYX_SHOT_CONTEXT"] = str(context_path)
        # Output stays bytes: Blender prints file names that a Windows code page may not decode.
        r = subprocess.run(cmd, capture_output=True, timeout=self.timeout_s, env=env)
        if r.returncode != 0:
            raise RuntimeError(f"BLENDER_RENDER_FAILED rc={r.returncode}")

        return ShotResult(
            ok=True,
            shot_id=req.shot_id,
            adapter="blender",
            model_version="blender-headless",
            output_path=Path(to_posix_rel(self.base, path)),
            actual_duration_s=req.duration_s,
            resolution="1280x720",
            cost_usd=0.0,
            seed_used=req.seed,
            degraded=False,
            motion_class="M2_3D_RENDER",
            provenance={
                "backend": "blender_headless_cli",
                "script": to_posix_rel(self.base, safe_script),
                "motion_class": "M2_3D_RENDER",
            },
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--script", required=True, help="Relative path to Blender Python (.py) shot script.")
    parser.add_argument("--shot-id", default="s01")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--duration", type=float, default=4.0)
    parser.add_argument("--aspect", default="16:9")
    parser.add_argument("--output", default="blender_shot.mp4")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        adapter = BlenderAdapter(base_dir=Path(args.base_dir), script_path=Path(args.script))
        req = ShotRequest(
            shot_id=args.shot_id,
            prompt=args.prompt,
            duration_s=args.duration,
            aspect_ratio=args.aspect,
            output_path=Path(args.output),
            dry_run=args.dry_run,
        )
        out = adapter.generate(req)
        print(json.dumps(out.to_dict(), ensure_ascii=False, indent=2))
        return 0 if out.ok else 1
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
