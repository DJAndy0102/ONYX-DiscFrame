"""Find the local programs this skill runs. Standard library only.

Programs are started by full path, found the same way on every platform and Python version:
in the absolute folders on PATH. System programs come from the folder the operating system
reports. Use these helpers instead of shutil.which() or a bare program name.
"""
import ntpath
import os
import sys


def _search_folders() -> list[str]:
    raw = os.environ.get("PATH")
    entries = (os.defpath if raw is None else raw).split(os.pathsep)
    folders = [entry.strip('"') if sys.platform == "win32" else entry for entry in entries]
    if sys.platform == "win32":
        # A drive or a network share is needed as well: "\tools" depends on the current drive.
        return [f for f in folders if ntpath.splitdrive(f)[0] and ntpath.splitdrive(f)[1][:1] in ("\\", "/")]
    return [f for f in folders if f.startswith("/")]


def find_tool(name: str, *, launchers: bool = False) -> str | None:
    """Full path of an installed program, or None.

    On Windows only NAME.exe counts. With launchers=True, NAME.cmd and NAME.bat count too;
    the caller must then start the result through launcher_command().
    """
    names = [name]
    if sys.platform == "win32":
        names = [name + ext for ext in ((".exe", ".cmd", ".bat") if launchers else (".exe",))]
    for folder in _search_folders():
        for candidate in names:
            path = os.path.join(folder, candidate)
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return path
    return None


def require_tool(name: str) -> str:
    """Like find_tool(), for callers that cannot go on without the program."""
    path = find_tool(name)
    if path is None:
        raise FileNotFoundError(f"{name} not found on PATH")
    return path


def _windows_system_folder() -> str | None:
    import ctypes
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer))
    return buffer.value if 0 < size < len(buffer) else None


def system_tool(name: str) -> str | None:
    """Full path of a program that ships with the operating system, or None."""
    if sys.platform == "win32":
        folder = _windows_system_folder()
        relative = {"powershell": ("WindowsPowerShell", "v1.0", "powershell.exe"), "cmd": ("cmd.exe",)}[name]
        path = os.path.join(folder, *relative) if folder else ""
    elif sys.platform == "darwin":
        path = {"say": "/usr/bin/say", "afconvert": "/usr/bin/afconvert"}[name]
    else:
        return None
    return path if os.path.isfile(path) else None


# Characters a launcher may not pass on unchanged.
_LAUNCHER_UNSAFE = frozenset('"%!^&|<>')


def launcher_command(launcher: str, args: list[str]) -> str:
    """Command line that runs a Windows .cmd or .bat launcher with every part quoted.

    A part that cannot reach the launcher unchanged is refused, never rewritten.
    """
    parts = [str(launcher), *map(str, args)]
    if any(_LAUNCHER_UNSAFE & set(p) or any(ord(c) < 32 for c in p) or p.endswith("\\") for p in parts):
        raise ValueError("LAUNCHER_PATH_UNSUPPORTED")
    interpreter = system_tool("cmd")
    if interpreter is None:
        raise RuntimeError("WINDOWS_COMMAND_INTERPRETER_NOT_FOUND")
    return f'"{interpreter}" /d /v:off /s /c "' + " ".join(f'"{p}"' for p in parts) + '"'


def tool_environment() -> dict:
    """Environment for a launcher that starts further programs by bare name."""
    return {**os.environ, "NoDefaultCurrentDirectoryInExePath": "1"}
