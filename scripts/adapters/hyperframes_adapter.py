#!/usr/bin/env python3
"""Lightweight zero-MCP local HyperFrames / WebGL HTML-to-MP4 adapter (pure Python stdlib).

Invokes an already-installed local `hyperframes` CLI (`hyperframes render <folder> --output <mp4>`)
to deterministically render HTML/WebGL/Three.js compositions into MP4 without paid cloud render fees.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters.base import AdapterCapabilities, BaseAdapter, ShotRequest, ShotResult
from core.paths import safe_rel_path, to_posix_rel
from core.tools import find_tool, launcher_command, tool_environment


def find_hyperframes_cli() -> str | None:
    """Return path to locally installed `hyperframes` CLI if available on PATH."""
    return find_tool("hyperframes", launchers=True)


def _node_command(launcher: Path) -> list[str] | None:
    """The Node.js program behind an npm launcher, as [node, script], or None for other installs."""
    folder = launcher.parent
    package = (folder.parent if folder.name == ".bin" else folder / "node_modules") / "hyperframes"
    try:
        entry = json.loads((package / "package.json").read_text(encoding="utf-8"))["bin"]
        script = safe_rel_path(package, entry if isinstance(entry, str) else entry["hyperframes"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    beside = folder / "node.exe"
    node = str(beside) if beside.is_file() else find_tool("node")
    return [node, str(script)] if node and script.is_file() else None


def command_for(exe: str, args: list[str]) -> list[str] | str:
    """How to start the CLI. On Windows npm installs a .cmd launcher, not a program."""
    kind = Path(exe).suffix.lower()
    if sys.platform != "win32":
        return [exe, *args]
    if not Path(exe).is_absolute() or kind not in (".exe", ".cmd", ".bat"):
        raise RuntimeError("HYPERFRAMES_LAUNCHER_UNSUPPORTED")
    if kind == ".exe":
        return [exe, *args]
    direct = _node_command(Path(exe))
    return [*direct, *args] if direct else launcher_command(exe, args)


class HyperFramesAdapter(BaseAdapter):
    """Drives local HyperFrames CLI to render HTML/WebGL compositions as M2_3D_RENDER shots."""

    def __init__(
        self,
        base_dir: Path = Path("."),
        ledger=None,
        composition_path: Path | str | None = None,
        hyperframes_exe: str | None = None,
        timeout_s: float = 300.0,
    ):
        super().__init__(base_dir=base_dir, ledger=ledger)
        self.composition_path = Path(composition_path) if composition_path else None
        self.hyperframes_exe = hyperframes_exe or find_hyperframes_cli()
        self.timeout_s = float(timeout_s)

    def capabilities(self):
        return AdapterCapabilities(
            name="hyperframes",
            kind="video",
            offline=True,
            requires_network=False,
            requires_api_key=False,
            max_duration_s=60.0,
            supported_aspects=("16:9", "9:16", "1:1", "2.39:1"),
            supports_native_audio=True,
            supports_ref_images=True,
            supports_first_last_frame=False,
            network_scope="none",
            motion_class="M2_3D_RENDER",
        )

    def estimate_cost(self, req: ShotRequest):
        return 0.0

    def _render(self, req: ShotRequest, path: Path) -> ShotResult:
        if not self.hyperframes_exe:
            raise RuntimeError("HYPERFRAMES_NOT_INSTALLED")
        if not self.composition_path:
            raise ValueError("COMPOSITION_HTML_REQUIRED")
        safe_html = safe_rel_path(self.base, str(self.composition_path), allow_exts=(".html", ".htm"))
        if not safe_html.is_file():
            raise ValueError("COMPOSITION_HTML_NOT_FOUND")

        path.parent.mkdir(parents=True, exist_ok=True)
        # The CLI takes the composition's folder. index.html is its default and works with every version.
        other_name = [] if safe_html.name == "index.html" else [f"--composition={safe_html.name}"]
        cmd = command_for(str(self.hyperframes_exe),
                          ["render", str(safe_html.parent), *other_name, "--output", str(path)])
        # Output stays bytes: the CLI prints UTF-8, which a Windows code page may not decode.
        r = subprocess.run(cmd, capture_output=True, timeout=self.timeout_s, env=tool_environment())
        if r.returncode != 0:
            raise RuntimeError(f"HYPERFRAMES_RENDER_FAILED rc={r.returncode}")

        return ShotResult(
            ok=True,
            shot_id=req.shot_id,
            adapter="hyperframes",
            model_version="hyperframes-local-cli",
            output_path=Path(to_posix_rel(self.base, path)),
            actual_duration_s=req.duration_s,
            resolution="1280x720",
            cost_usd=0.0,
            seed_used=req.seed,
            degraded=False,
            motion_class="M2_3D_RENDER",
            provenance={
                "backend": "hyperframes_webgl_cli",
                "composition": to_posix_rel(self.base, safe_html),
                "motion_class": "M2_3D_RENDER",
            },
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--composition", required=True, help="Relative path to HyperFrames/WebGL HTML composition.")
    parser.add_argument("--shot-id", default="s01")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--duration", type=float, default=4.0)
    parser.add_argument("--aspect", default="16:9")
    parser.add_argument("--output", default="hyperframes_shot.mp4")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        adapter = HyperFramesAdapter(base_dir=Path(args.base_dir), composition_path=Path(args.composition))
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
