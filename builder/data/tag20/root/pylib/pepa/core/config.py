"""Machine-specific paths, hosts and external programs for every pepa tool.

    from pepa.core import config
    cores = config.retro_cores()
    bios  = config.bios_dir()
    host  = config.need("MISTER_HOST", "pushing a build to the MiSTer")
    gcc   = config.mips_prefix() + "gcc"
    xd    = config.tool("XDELTA")          # resolved path of xdelta3, or None

Lookup order for a key (first hit wins):
  1. environment variable KEY (also PEPA_KEY)
  2. the project's local_paths.json: nearest ancestor of the current directory
     (or of PEPA_PROJECT) holding one; git-ignored, per project
  3. the user config: ~/.pepa/config.json (or PEPA_CONFIG); machine-wide
  4. the default given by the caller

No tool in pepa names a machine path itself; everything goes through here.

Known keys (see docs/config.md):
  RETRO_CORES  libretro cores folder      BIOS_DIR     console BIOS folder
  MIPS_PREFIX  e.g. /opt/ps1dev/gcc/bin/mipsel-none-elf-
  ARM_PREFIX   e.g. /opt/devkitpro/devkitARM/bin/arm-none-eabi-
  CHDMAN XDELTA JAVA JPSXDEC FFMPEG       executables
  MISTER_HOST  user@address               DUCKSTATION PCSX_REDUX MESEN BIZHAWK
  ARES MELONDS MGBA BLASTEM RETROARCH     emulator executables
  SGDK DEVKITPRO                          SDK roots
  ...and per-area keys listed in docs/config.md
Legacy lower-case keys from older projects ("mips", "chdman", "xdelta") are
accepted as aliases.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

_ALIASES = {"MIPS_PREFIX": ("mips",), "CHDMAN": ("chdman",), "XDELTA": ("xdelta",)}

# Executable name to try on PATH when a tool key is not configured.
_PATH_NAMES = {
    "CHDMAN": "chdman", "XDELTA": "xdelta3", "JAVA": "java", "FFMPEG": "ffmpeg",
    "DUCKSTATION": "duckstation-qt", "PCSX_REDUX": "pcsx-redux", "MESEN": "Mesen",
    "ARES": "ares", "MELONDS": "melonDS", "MGBA": "mGBA", "BLASTEM": "blastem", "RETROARCH": "retroarch",
    "NODE": "node", "GH": "gh",
}

_cache: dict[str, dict] = {}


def _read_json(path: Path) -> dict:
    key = str(path)
    if key not in _cache:
        try:
            _cache[key] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except (OSError, ValueError) as e:
            sys.stderr.write(f"pepa.config: cannot read {path}: {e}\n")
            _cache[key] = {}
    return _cache[key]


def project_root(start: str | os.PathLike | None = None) -> Path | None:
    """Nearest ancestor of start (default PEPA_PROJECT or cwd) with local_paths.json,
    local_paths.example.json or a .git folder."""
    p = Path(start or os.environ.get("PEPA_PROJECT") or os.getcwd()).resolve()
    for d in (p, *p.parents):
        if (d / "local_paths.json").is_file() or (d / "local_paths.example.json").is_file() \
                or (d / ".git").exists():
            return d
    return None


def project_file() -> Path | None:
    root = project_root()
    return root / "local_paths.json" if root else None


def user_file() -> Path:
    return Path(os.environ.get("PEPA_CONFIG") or Path.home() / ".pepa" / "config.json")


def _lookup(conf: dict, key: str):
    if conf.get(key):
        return conf[key]
    for alias in _ALIASES.get(key, ()):
        if conf.get(alias):
            return conf[alias]
    return None


def get(key: str, default=None):
    for env in (key, "PEPA_" + key):
        if os.environ.get(env):
            return os.environ[env]
    pf = project_file()
    if pf:
        v = _lookup(_read_json(pf), key)
        if v:
            return v
    v = _lookup(_read_json(user_file()), key)
    return v if v else default


def need(key: str, what: str):
    v = get(key)
    if not v:
        sys.exit(f"{what} needs {key}: set it in the environment, in the project's "
                 f"local_paths.json or in {user_file()}")
    return v


def tool(key: str, required: str | None = None) -> str | None:
    """Path of an external program: configured value, else its usual name on PATH.
    With required="what for", exits with a clear message when not found."""
    k = key.upper()
    v = get(k) or (shutil.which(_PATH_NAMES[k]) if k in _PATH_NAMES else None)
    if not v and required:
        need(k, required)
    return v


def mips_prefix() -> str:
    """MIPS cross-toolchain prefix (ending in 'mipsel-none-elf-' or similar)."""
    v = get("MIPS_PREFIX")
    if v:
        return v
    for p in ("mipsel-none-elf-", "mipsel-linux-gnu-"):
        if shutil.which(p + "gcc"):
            return p
    return "mipsel-none-elf-"


def arm_prefix() -> str:
    """ARM cross-toolchain prefix (ending in 'arm-none-eabi-' or similar)."""
    v = get("ARM_PREFIX")
    if v:
        return v
    if shutil.which("arm-none-eabi-gcc"):
        return "arm-none-eabi-"
    cands = []
    dk_arm = get("DEVKITARM")
    if dk_arm:
        cands.append(os.path.join(dk_arm, "bin", "arm-none-eabi-"))
    dkp = get("DEVKITPRO")
    if dkp:
        cands.append(os.path.join(dkp, "devkitARM", "bin", "arm-none-eabi-"))
    for p in cands:
        if os.path.isfile(p + "gcc") or os.path.isfile(p + "gcc.exe"):
            return p
    return "arm-none-eabi-"


def pepa_home() -> Path:
    """~/.pepa (or PEPA_HOME): where `pepa setup` puts cores, BIOS and cores.lock."""
    return Path(os.environ.get("PEPA_HOME") or Path.home() / ".pepa")


def _retroarch_cores() -> str:
    appdata = os.environ.get("APPDATA", "")
    return (os.path.join(appdata, "emudeck", "Emulators", "RetroArch", "cores") if appdata
            else os.path.expanduser("~/.config/retroarch/cores"))


def core_dirs() -> list[str]:
    """Folders searched for libretro cores: RETRO_CORES alone when configured; else
    ~/.pepa/cores (filled by `pepa setup`) when it exists, then the EmuDeck / RetroArch default."""
    d = get("RETRO_CORES")
    if d:
        return [d]
    own = pepa_home() / "cores"
    return ([str(own)] if own.is_dir() else []) + [_retroarch_cores()]


def retro_cores() -> str:
    """libretro cores folder: RETRO_CORES, else ~/.pepa/cores if it exists, else the
    EmuDeck / RetroArch default."""
    return core_dirs()[0]


def core_file(name: str) -> str:
    """File name of a core: 'mednafen_psx' -> 'mednafen_psx_libretro.dll' (.so, .dylib)."""
    ext = ".dll" if os.name == "nt" else (".dylib" if sys.platform == "darwin" else ".so")
    return name if name.endswith(ext) else name + ("" if name.endswith("_libretro") else "_libretro") + ext


def core_path(name: str) -> str:
    """Full path of a libretro core by base name, e.g. core_path('mednafen_psx'): the first
    core_dirs() folder that has it (else the path it would have in the first)."""
    if os.path.isabs(name) and os.path.exists(name):
        return name
    base = core_file(name)
    dirs = core_dirs()
    for d in dirs:
        p = os.path.join(d, base)
        if os.path.exists(p):
            return p
    return os.path.join(dirs[0], base)


def bios_dir() -> str:
    return get("BIOS_DIR") or os.path.join(str(project_root() or os.getcwd()), "bios")


def dump() -> dict:
    """Every known key with its resolved value (for `pepa config`)."""
    keys = ["RETRO_CORES", "BIOS_DIR", "MIPS_PREFIX", "ARM_PREFIX", "CHDMAN", "XDELTA", "JAVA", "JPSXDEC",
            "FFMPEG", "MISTER_HOST", "DUCKSTATION", "PCSX_REDUX", "MESEN", "BIZHAWK", "ARES",
            "MELONDS", "MGBA", "BLASTEM", "RETROARCH", "SGDK", "DEVKITPRO", "FONTS_DIR", "JMDICT",
            "DSI_FTP", "N3DS_FTP", "SD_ROOT", "N64_DOCKER_IMAGE", "N64_WSL_DISTRO",
            "RA_ORACLE", "RCHEEVOS", "PEPA_GIT", "PYODIDE_DIR", "NODE", "CHROME", "PEPA_SOURCES", "PEPA_PROVENANCE",
            "PEPA_HOST", "HEAVY_DIR", "HEAVY_SLOTS", "HEAVY_COORDINATOR", "HEAVY_COORDINATOR_DEPUTY", "HEAVY_HOSTS"]
    out = {k: (tool(k) if k in _PATH_NAMES else get(k)) for k in keys}
    def _mask(v):
        if isinstance(v, dict) and "token" in v:
            return {**v, "token": "***"}
        if isinstance(v, list):
            return [_mask(x) for x in v]
        return v
    for k in ("HEAVY_COORDINATOR", "HEAVY_COORDINATOR_DEPUTY"):
        if out.get(k):
            out[k] = _mask(out[k])
    out["RETRO_CORES"] = retro_cores()
    out["BIOS_DIR"] = bios_dir()
    out["MIPS_PREFIX"] = mips_prefix()
    out["ARM_PREFIX"] = arm_prefix()
    return out
