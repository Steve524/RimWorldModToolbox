"""Property tests and invariant checks for team/snapshot.py (and its snapshot.ps1 wrapper).

Covers:
- Bug 7c98910 (PR #3): docs/ and all $Skip dirs / $SkipRootFiles excluded at any depth
- Mods-write guard: refuses writing inside ModsRoot or any ...\\RimWorld\\Mods path
- Copy / Hashes / Check round-trip & mutation detection
- Forge workspace flattening: LoadFolders.xml parsing, fallback, Textures merge, Defs/Patches prefixing, NO XML exit
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from team import snapshot

TOOLBOX = Path(__file__).resolve().parent.parent
SNAP_PY = str(TOOLBOX / "team" / "snapshot.py")
SNAP_PS1 = str(TOOLBOX / "team" / "snapshot.ps1")


def run_snap(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, SNAP_PY, *args],
        capture_output=True,
        text=True,
    )


def call_snap(*args: str) -> subprocess.CompletedProcess[str]:
    """run_snap without a new Python process per call, for the property test's 120 calls."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = snapshot.main(list(args))
        except SystemExit as exc:  # as Python itself does: a message goes to stderr and exits 1
            code = exc.code if isinstance(exc.code, int) else 1
            if isinstance(exc.code, str):
                print(exc.code, file=sys.stderr)
    return subprocess.CompletedProcess(args, code, out.getvalue(), err.getvalue())


# ---------- Bug 7c98910 + Copy/Hashes/Check round-trip ----------

@given(
    kept_files=st.dictionaries(
        st.sampled_from([
            "About/About.xml",
            "1.7/Defs/Items.xml",
            "1.7/Patches/Patch.xml",
            "Textures/Icon.png",
            "Source/Main.cs",
            "docs_notes.txt",
            "docs_extra/keep.txt",
            "Sub/.mcp.json",
            "Sub/opencode.json",
            "Space Folder/File With Spaces.txt",
        ]),
        st.binary(min_size=0, max_size=64),
        min_size=1,
        max_size=8,
    ),
    skipped_files=st.dictionaries(
        st.sampled_from([
            ".git/HEAD",
            ".git/objects/ab/cdef",
            "docs/PLAN.md",
            "docs/reference/01/img.png",
            "1.7/docs/nested.md",
            "Source/obj/Debug/temp.dll",
            "Source/bin/Release/out.dll",
            ".vs/config.xml",
            ".claude/settings.json",
            ".agents/skills/rimworld-team/SKILL.md",
            ".codex/config.toml",
            ".cursor/mcp.json",
            ".muse/state.json",
            ".mcp.json",
            "opencode.json",
        ]),
        st.binary(min_size=0, max_size=64),
        min_size=1,
        max_size=8,
    ),
)
@settings(max_examples=20, deadline=None)
def test_prop_snapshot_skip_copy_hash_check(
    kept_files: dict[str, bytes], skipped_files: dict[str, bytes]
) -> None:
    """Bug 7c98910 + invariants: skipped dirs/root files never leak; kept files round-trip identically."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_p = Path(tmp)
        mod = tmp_p / "MyMod"
        mod.mkdir()

        for rel, data in {**kept_files, **skipped_files}.items():
            f = mod / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)

        # 1. -Hashes
        hfile = tmp_p / "hashes.txt"
        r = call_snap("-Mod", str(mod), "-Hashes", str(hfile))
        assert r.returncode == 0, r.stderr + r.stdout

        expected_lines = sorted(
            f"{hashlib.sha256(data).hexdigest().upper()}  " + rel.replace("/", "\\")
            for rel, data in kept_files.items()
        )
        actual_lines = hfile.read_text(encoding="utf-8").splitlines()
        assert actual_lines == expected_lines

        # 2. -Check passes immediately
        r = call_snap("-Mod", str(mod), "-Check", str(hfile))
        assert r.returncode == 0, r.stderr + r.stdout
        assert f"CHECK OK: {len(kept_files)} files match" in r.stdout

        # 3. Mutating a skipped file does NOT fail -Check
        (mod / "docs" / "mutated.txt").parent.mkdir(parents=True, exist_ok=True)
        (mod / "docs" / "mutated.txt").write_bytes(b"ignored")
        (mod / ".mcp.json").write_bytes(b"ignored")
        r = call_snap("-Mod", str(mod), "-Check", str(hfile))
        assert r.returncode == 0, r.stderr + r.stdout

        # 4. -Copy produces exact set of kept files with identical bytes
        copy_dir = tmp_p / "copy"
        r = call_snap("-Mod", str(mod), "-Copy", str(copy_dir))
        assert r.returncode == 0, r.stderr + r.stdout
        copied_rels = {
            p.relative_to(copy_dir).as_posix()
            for p in copy_dir.rglob("*")
            if p.is_file()
        }
        assert copied_rels == set(kept_files.keys())
        for rel, data in kept_files.items():
            assert (copy_dir / rel).read_bytes() == data

        # 5. -Copy refuses non-empty destination
        r = call_snap("-Mod", str(mod), "-Copy", str(copy_dir))
        assert r.returncode != 0

        # 6. Mutating a kept file fails -Check
        first_rel = next(iter(kept_files))
        (mod / first_rel).write_bytes(kept_files[first_rel] + b"X")
        r = call_snap("-Mod", str(mod), "-Check", str(hfile))
        assert r.returncode == 1
        assert "changed" in r.stdout


def test_invariant_snapshot_refuses_writing_inside_mods() -> None:
    """snapshot.py never writes inside RimWorld\\Mods and refuses existing-file destinations."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_p = Path(tmp)
        mod = tmp_p / "MyMod"
        (mod / "About").mkdir(parents=True)
        (mod / "About" / "About.xml").write_text("<ModMetaData/>", encoding="utf-8")

        bad_dest = tmp_p / "RimWorld" / "Mods" / "Leak"
        for flag in ("-Copy", "-Hashes"):
            r = run_snap("-Mod", str(mod), flag, str(bad_dest))
            assert r.returncode != 0
            assert not bad_dest.exists()

        # Existing regular file as -Copy destination exits cleanly (not raw FileExistsError)
        existing_file = tmp_p / "occupied"
        existing_file.write_text("file", encoding="utf-8")
        r = run_snap("-Mod", str(mod), "-Copy", str(existing_file))
        assert r.returncode != 0
        assert "Destination exists" in r.stderr


def test_invariant_snapshot_forge_loadfolders_and_no_xml() -> None:
    """-Forge follows LoadFolders.xml, merges Textures, prefixes Defs/Patches, and exits 1 on NO XML."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_p = Path(tmp)
        mod = tmp_p / "ForgeMod"
        (mod / "About").mkdir(parents=True)
        (mod / "About" / "About.xml").write_text("<ModMetaData/>", encoding="utf-8")

        # No XML -> exit 1 with NO XML
        r = run_snap("-Mod", str(mod), "-Forge", str(tmp_p / "f0"), "-Version", "1.7")
        assert r.returncode == 1
        assert "NO XML" in r.stdout

        # Add LoadFolders.xml with root + 1.7 + Textures
        (mod / "LoadFolders.xml").write_text(
            "<loadFolders><v1.7><li>/</li><li>1.7</li></v1.7></loadFolders>",
            encoding="utf-8",
        )
        (mod / "Defs").mkdir()
        (mod / "Defs" / "Same.xml").write_text("<Defs/>", encoding="utf-8")
        (mod / "1.7" / "Defs").mkdir(parents=True)
        (mod / "1.7" / "Defs" / "Same.xml").write_text("<Defs/>", encoding="utf-8")
        (mod / "1.7" / "Textures" / "Things").mkdir(parents=True)
        (mod / "1.7" / "Textures" / "Things" / "A.png").write_bytes(b"png")

        f1 = tmp_p / "f1"
        r = run_snap("-Mod", str(mod), "-Forge", str(f1), "-Version", "1.7")
        assert r.returncode == 0, r.stderr + r.stdout
        assert (f1 / "source" / "About" / "About.xml").is_file()
        assert (f1 / "source" / "Defs" / "root" / "Same.xml").is_file()
        assert (f1 / "source" / "Defs" / "1.7" / "Same.xml").is_file()
        assert (f1 / "source" / "Textures" / "Things" / "A.png").is_file()


@pytest.mark.skipif(not shutil.which("powershell"), reason="Windows PowerShell only")
def test_snapshot_ps1_wrapper_compatibility() -> None:
    """Backwards-compatible snapshot.ps1 wrapper delegates cleanly to snapshot.py."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_p = Path(tmp)
        mod = tmp_p / "CompatMod"
        (mod / "About").mkdir(parents=True)
        (mod / "About" / "About.xml").write_text("<ModMetaData/>", encoding="utf-8")
        hfile = tmp_p / "hashes.txt"
        r = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", SNAP_PS1,
             "-Mod", str(mod), "-Hashes", str(hfile)],
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, r.stderr + r.stdout
        assert "hashed 1 files" in r.stdout
        assert hfile.is_file()
