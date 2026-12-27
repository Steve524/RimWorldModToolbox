"""Snapshot, hash, check, or Forge-flatten a RimWorld mod folder for rimworld-team runs.

Skips build output (.git, obj, bin, .vs), docs/ (dev-only) and the harness kit
(.claude, .agents, .codex, .cursor, .muse, root .mcp.json and opencode.json),
so --copy also gives a clean copy for Workshop upload. Never writes inside Mods.

Accepts both Python-style (--mod, --copy, ...) and PowerShell-style (-Mod, -Copy, ...) flags.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

if sys.version_info < (3, 11):
    raise SystemExit("snapshot.py requires Python 3.11 or newer.")

SKIP_DIRS = frozenset({
    ".git", "obj", "bin", ".vs",
    ".claude", ".agents", ".codex", ".cursor", ".muse",
    "docs",
})
SKIP_ROOT_FILES = frozenset({".mcp.json", "opencode.json", ".git"})  # .git is a file in a git worktree
MODS_FALLBACK_RE = re.compile(r"[\\/]rimworld[\\/]mods([\\/]|$)", re.IGNORECASE)


def _load_mods_root() -> str | None:
    local_json = Path(__file__).resolve().parent.parent / "local.json"
    if not local_json.is_file():
        return None
    try:
        data = json.loads(local_json.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise SystemExit(f"Invalid local.json ({local_json}): {exc}. Refusing to write.") from None
    mods = data.get("mods") if isinstance(data, dict) else None
    if not isinstance(mods, str) or not mods.strip() or not Path(mods).is_absolute():
        raise SystemExit(f"Invalid 'mods' path in {local_json} (must be absolute). Refusing to write.")
    return str(Path(mods).resolve(strict=False)).rstrip("\\/")


def in_mods(full: Path, mods_root: str | None) -> bool:
    s = os.path.normpath(str(full.resolve(strict=False)))
    if mods_root:
        mr = os.path.normpath(mods_root)
        if s.lower() == mr.lower() or s.lower().startswith(mr.lower() + os.sep):
            return True
    return bool(MODS_FALLBACK_RE.search(s))


def rel_files(root: Path) -> list[str]:
    """Relative paths, always with \\ so hash files match across machines. native() turns one into a real path."""
    root_str = str(root)
    prefix_len = len(root_str) + 1
    out: list[str] = []
    stack = [root_str]
    while stack:
        cur = stack.pop()
        is_root = len(cur) == len(root_str)
        with os.scandir(cur) as it:
            for entry in it:
                name_low = entry.name.lower()
                if entry.is_dir(follow_symlinks=False):
                    if name_low not in SKIP_DIRS:
                        stack.append(entry.path)
                elif entry.is_file(follow_symlinks=False):
                    if is_root and name_low in SKIP_ROOT_FILES:
                        continue
                    out.append(entry.path[prefix_len:].replace("/", "\\"))
    return out


def native(rel: str) -> str:
    return rel.replace("\\", os.sep)


def assert_new_dest(path: str, mods_root: str | None) -> Path:
    full = Path(os.path.abspath(path))
    if in_mods(full, mods_root):
        raise SystemExit(f"Refusing to write inside Mods: {full}")
    if full.exists() and (not full.is_dir() or any(full.iterdir())):
        raise SystemExit(f"Destination exists and is not empty: {full}")
    full.mkdir(parents=True, exist_ok=True)
    return full


def copy_rel(src_root: Path, dst_root: Path, rels: list[str]) -> None:
    made: set[str] = set()
    src_s, dst_s = str(src_root), str(dst_root)
    for rel in rels:
        dst = os.path.join(dst_s, native(rel))
        parent = os.path.dirname(dst)
        key = os.path.normcase(parent)
        if key not in made:
            os.makedirs(parent, exist_ok=True)
            made.add(key)
        shutil.copyfile(os.path.join(src_s, native(rel)), dst)


def hash_lines(root: Path) -> list[str]:
    root_s = str(root)
    lines: list[str] = []
    for rel in rel_files(root):
        with open(os.path.join(root_s, native(rel)), "rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest().upper()
        lines.append(f"{digest}  {rel}")
    lines.sort()
    return lines


def _parse_args(argv: list[str]) -> dict[str, str | None]:
    opts: dict[str, str | None] = {
        "mod": None, "copy": None, "hashes": None, "check": None, "forge": None, "version": None,
    }
    i = 0
    while i < len(argv):
        tok = argv[i]
        key = tok.lstrip("-").lower()
        if tok.startswith("-") and key in opts:
            if i + 1 >= len(argv):
                raise SystemExit(f"Missing value for {tok}")
            opts[key] = argv[i + 1]
            i += 2
        else:
            raise SystemExit(f"Unknown argument: {tok}")
    if not opts["mod"]:
        raise SystemExit("Missing required argument: --mod / -Mod <path>")
    return opts


def main(argv: list[str] | None = None) -> int:
    opts = _parse_args(sys.argv[1:] if argv is None else argv)
    mods_root = _load_mods_root()
    mod = Path(opts["mod"]).resolve()
    if not mod.is_dir():
        raise SystemExit(f"Mod folder not found: {mod}")

    if opts["copy"]:
        dest = assert_new_dest(opts["copy"], mods_root)
        rels = rel_files(mod)
        copy_rel(mod, dest, rels)
        print(f"copied {len(rels)} files -> {dest}")

    if opts["hashes"]:
        full = Path(os.path.abspath(opts["hashes"]))
        if in_mods(full, mods_root):
            raise SystemExit(f"Refusing to write inside Mods: {full}")
        full.parent.mkdir(parents=True, exist_ok=True)
        lines = hash_lines(mod)
        full.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8", newline="\n")
        print(f"hashed {len(lines)} files -> {full}")

    if opts["check"]:
        want_path = Path(os.path.abspath(opts["check"]))
        want: dict[str, str] = {}
        for line in want_path.read_text(encoding="utf-8").splitlines():
            if not line:
                continue
            h, p = line.split("  ", 1)
            want[p] = h
        have: dict[str, str] = {}
        for line in hash_lines(mod):
            h, p = line.split("  ", 1)
            have[p] = h
        diff: list[str] = []
        for p, h in want.items():
            if p not in have:
                diff.append(f"removed  {p}")
            elif have[p] != h:
                diff.append(f"changed  {p}")
        for p in have:
            if p not in want:
                diff.append(f"added    {p}")
        if diff:
            for d in sorted(diff):
                print(d)
            print(f"CHECK FAILED: {len(diff)} difference(s)")
            return 1
        print(f"CHECK OK: {len(have)} files match")

    if opts["forge"]:
        ver = opts["version"]
        if not ver:
            raise SystemExit("-Forge needs -Version (major.minor from rw_doctor, e.g. 1.7)")
        src = assert_new_dest(opts["forge"], mods_root) / "source"
        about_dir = mod / "About"
        if about_dir.is_dir():
            copy_rel(about_dir, src / "About", rel_files(about_dir))
        folders = ["", "Common", ver]
        lf = mod / "LoadFolders.xml"
        if lf.is_file():
            root_el = ET.parse(lf).getroot()
            node = root_el.find(f"v{ver}")
            if node is not None:
                folders = []
                for li in node.findall("li"):
                    txt = (li.text or "").strip()
                    if li.attrib:
                        k, v = next(iter(li.attrib.items()))
                        print(f"NOTE: conditional folder included: {txt} ({k}={v})")
                    folders.append(txt.strip("/\\").replace("/", "\\"))
            else:
                print(f"NOTE: LoadFolders.xml has no <v{ver}>; used root, Common, {ver}.")
        copied = 0
        for base in folders:
            for sub in ("Defs", "Patches", "Textures"):
                src_sub = (mod / native(base) / sub) if base else (mod / sub)
                if not src_sub.is_dir():
                    continue
                src_sub = src_sub.resolve()
                rels = rel_files(src_sub)
                if sub != "Textures":
                    copied += len(rels)
                tag = base.replace("\\", "_") if base else "root"
                dst_sub = (src / sub) if sub == "Textures" else (src / sub / tag)
                copy_rel(src_sub, dst_sub, rels)
        if copied == 0:
            print(f"NO XML: no Defs or Patches in the load folders for {ver}. rw_validate would check nothing; skip it and say so.")
            return 1
        print(f"forge workspace -> {src}  ({copied} Def/Patch files; run rw_validate with workspace = {src.parent})")

    return 0


if __name__ == "__main__":
    sys.exit(main())
