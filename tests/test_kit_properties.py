"""Property tests and invariant checks for kit.py and team/ structure.

Covers every historical bug fix in git history plus implicit invariants:
- Bug 9f80997: Mods/.mcp.json backup wording only when file existed
- Bug e50c87a: toml_key apostrophe/quote/backslash safety; trust() missing-config warnings + idempotency
- Bug 57da239: doctor() GABS DirectPath launch target existence check
- Bug 61df51a: doctor() survives malformed/non-object ~/.gabs/config.json
- Invariants: fill/fill_json completeness, install idempotency + user-edit backup preservation,
  resolve_target boundary/framework safety, git_exclude idempotency, roster <-> roles bijection.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
import tempfile
import tomllib
from pathlib import Path
from unittest import mock

import pytest
from hypothesis import given, settings, strategies as st

import kit

TOOLBOX = Path(__file__).resolve().parent.parent


# ---------- Bug e50c87a: toml_key round-trip ----------

@given(
    st.text(
        st.characters(min_codepoint=32, max_codepoint=126),
        min_size=1,
        max_size=120,
    )
)
@settings(max_examples=100)
def test_prop_toml_key_roundtrip(path_str: str) -> None:
    """Bug e50c87a: any printable path (incl. apostrophes, quotes, backslashes) parses back identically."""
    toml_doc = f'[projects.{kit.toml_key(path_str)}]\ntrust_level = "trusted"\n'
    parsed = tomllib.loads(toml_doc)
    assert parsed["projects"] == {path_str: {"trust_level": "trusted"}}


# ---------- Bug e50c87a: trust() missing-config warning & idempotency ----------

@given(
    has_codex=st.booleans(),
    has_muse=st.booleans(),
    has_agy=st.booleans(),
    mod_name=st.sampled_from(["MyMod", "O'Brien's Mod", 'Quoted "Mod"', "Space Mod"]),
)
@settings(max_examples=40, deadline=None)
def test_prop_trust_warnings_and_idempotency(
    has_codex: bool, has_muse: bool, has_agy: bool, mod_name: str
) -> None:
    """Bug e50c87a: missing configs are reported; present configs trust idempotently and stay valid."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        fake_backups = tmp_path / "backups"
        target = tmp_path / "Mods" / mod_name

        if has_codex:
            p = fake_home / ".codex" / "config.toml"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('model = "gpt-5"\n', encoding="utf-8")
        if has_muse:
            p = fake_home / ".config" / "muse" / "trust.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('{"projects": {}}\n', encoding="utf-8")
        if has_agy:
            p = fake_home / ".gemini" / "antigravity-cli" / "settings.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('{"trustedWorkspaces": []}\n', encoding="utf-8")

        with mock.patch.object(Path, "home", return_value=fake_home), \
             mock.patch.object(kit, "BACKUPS", fake_backups):
            done1, missing1 = kit.trust(target)
            expected_done = (
                (["Codex"] if has_codex else [])
                + (["Muse"] if has_muse else [])
                + (["Antigravity"] if has_agy else [])
            )
            expected_missing = (
                ([] if has_codex else ["Codex"])
                + ([] if has_muse else ["Muse"])
                + ([] if has_agy else ["Antigravity CLI"])
            )
            assert done1 == expected_done
            assert missing1 == expected_missing

            # Files remain valid TOML / JSON and contain the target
            if has_codex:
                parsed = tomllib.loads((fake_home / ".codex" / "config.toml").read_text(encoding="utf-8"))
                assert str(target).lower() in {k.lower() for k in parsed["projects"]}
            if has_muse:
                parsed = json.loads((fake_home / ".config" / "muse" / "trust.json").read_text(encoding="utf-8"))
                prefix = "\\\\?\\" if kit.WINDOWS else ""
                assert (prefix + str(target)).lower() in {k.lower() for k in parsed["projects"]}
            if has_agy:
                parsed = json.loads((fake_home / ".gemini" / "antigravity-cli" / "settings.json").read_text(encoding="utf-8"))
                assert str(target).lower() in {w.lower() for w in parsed["trustedWorkspaces"]}

            # Second call is strictly idempotent
            done2, missing2 = kit.trust(target)
            assert done2 == []
            assert missing2 == expected_missing


# ---------- Bug 57da239 & Bug 61df51a: doctor() GABS config resilience & DirectPath ----------

@given(
    raw_gabs=st.one_of(
        st.text(min_size=0, max_size=120),
        st.sampled_from([
            "",
            "{bad json",
            r'{"games": {"rimworld": {"target": "C:\bad\escape"}}}',
            "null",
            "[]",
            '"just a string"',
            "42",
            '{"games": null}',
            '{"games": []}',
            '{"games": {"rimworld": "not-a-dict"}}',
            '{"games": {"rimworld": {"launchMode": "DirectPath", "target": ""}}}',
        ]),
    )
)
@settings(max_examples=60, deadline=None)
def test_prop_doctor_survives_any_gabs_config(raw_gabs: str) -> None:
    """Bug 61df51a + implicit invariant: doctor() never crashes on any ~/.gabs/config.json content."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        fake_home = tmp_path / "home"
        gabs_cfg = fake_home / ".gabs" / "config.json"
        gabs_cfg.parent.mkdir(parents=True, exist_ok=True)
        gabs_cfg.write_text(raw_gabs, encoding="utf-8")

        fake_mods = tmp_path / "RimWorld" / "Mods"
        fake_mods.mkdir(parents=True)
        fake_paths = {
            "TOOLBOX": str(tmp_path / "toolbox"),
            "MODS": str(fake_mods),
            "GAME": str(fake_mods.parent),
            "PLAYER": str(tmp_path / "player"),
            "HOME": str(fake_home),
            "APPDATA": str(fake_home / "AppData" / "Roaming"),
            "LOCALAPPDATA": str(fake_home / "AppData" / "Local"),
        }
        with mock.patch.object(Path, "home", return_value=fake_home), \
             mock.patch.object(kit, "MODS", fake_mods), \
             mock.patch.object(kit, "PATHS", fake_paths), \
             mock.patch.object(kit, "TOOLBOX", tmp_path / "toolbox"), \
             mock.patch.object(kit, "FORGE_ROOT", tmp_path / "toolbox" / "mcp" / "RimWorldForge"), \
             mock.patch.object(kit.shutil, "which", return_value=None):
            rc = kit.doctor()
            assert rc in (0, 1)


@pytest.mark.parametrize("target_exists", [True, False])
def test_prop_doctor_directpath_target_check(target_exists: bool) -> None:
    """Bug 57da239: DirectPath target existence is checked and reported accurately."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        fake_home = tmp_path / "home"
        target_exe = tmp_path / "RimWorldWin64.exe"
        if target_exists:
            target_exe.write_text("exe", encoding="utf-8")

        gabs_cfg = fake_home / ".gabs" / "config.json"
        gabs_cfg.parent.mkdir(parents=True, exist_ok=True)
        gabs_cfg.write_text(
            json.dumps({"games": {"rimworld": {"launchMode": "DirectPath", "target": str(target_exe)}}}),
            encoding="utf-8",
        )

        fake_mods = tmp_path / "RimWorld" / "Mods"
        fake_mods.mkdir(parents=True)
        fake_paths = {
            "TOOLBOX": str(tmp_path / "toolbox"),
            "MODS": str(fake_mods),
            "GAME": str(fake_mods.parent),
            "PLAYER": str(tmp_path / "player"),
        }
        buf = io.StringIO()
        with mock.patch.object(Path, "home", return_value=fake_home), \
             mock.patch.object(kit, "MODS", fake_mods), \
             mock.patch.object(kit, "PATHS", fake_paths), \
             mock.patch.object(kit, "TOOLBOX", tmp_path / "toolbox"), \
             mock.patch.object(kit, "FORGE_ROOT", tmp_path / "toolbox" / "mcp" / "RimWorldForge"), \
             mock.patch.object(kit.shutil, "which", return_value=None), \
             mock.patch.object(kit, "WINDOWS", True), \
             contextlib.redirect_stdout(buf):
            kit.doctor()
            out = buf.getvalue()
            expected = "[ok  ] GABS launch target exists:" if target_exists else "[MISS] GABS launch target exists:"
            assert expected in out


# ---------- Bug 9f80997: Mods/.mcp.json backup wording ----------

@pytest.mark.parametrize("preexisting", [None, "same", '{"old": true}\n'])
def test_prop_mods_mcp_json_sync_wording(preexisting: str | None) -> None:
    """Bug 9f80997: only say refreshed/backed up when Mods/.mcp.json already existed with different content."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        fake_mods = tmp_path / "RimWorld" / "Mods"
        mod_dir = fake_mods / "TestMod"
        mod_dir.mkdir(parents=True)
        fake_backups = tmp_path / "backups"
        fake_local = tmp_path / "local.json"

        with mock.patch.object(kit, "LOCAL", fake_local), \
             mock.patch.object(kit, "BACKUPS", fake_backups), \
             mock.patch.object(kit, "FORGE_ROOT", tmp_path / "no-forge"):
            kit.load_paths(str(fake_mods))
            files = kit.kit_files()
            mods_mcp = fake_mods / ".mcp.json"
            if preexisting == "same":
                mods_mcp.write_text(files[".mcp.json"], encoding="utf-8", newline="\n")
            elif preexisting is not None:
                mods_mcp.write_text(preexisting, encoding="utf-8", newline="\n")

            buf = io.StringIO()
            with mock.patch("sys.argv", ["kit.py", "--mods", str(fake_mods), "--no-trust", "TestMod"]), \
                 contextlib.redirect_stdout(buf):
                kit.main()

            out = buf.getvalue()
            backup_file = fake_backups / f"Mods-{kit.STAMP}" / ".mcp.json"
            if preexisting is None:
                assert "Mods\\.mcp.json written" in out
                assert "backups" not in out.splitlines()[-1]
                assert not backup_file.exists()
            elif preexisting == "same":
                assert "Mods\\.mcp.json" not in out
                assert not backup_file.exists()
            else:
                assert "Mods\\.mcp.json refreshed (old copy in backups\\kit)" in out
                assert backup_file.is_file()
                assert backup_file.read_text(encoding="utf-8") == preexisting


# ---------- Implicit invariants: fill, install idempotency & backups, resolve_target ----------

def test_invariant_kit_files_valid_and_no_unfilled_placeholders() -> None:
    """Every rendered kit file is valid JSON/TOML with zero leftover {{PLACEHOLDER}} tokens."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        fake_mods = tmp_path / "RimWorld" / "Mods"
        fake_mods.mkdir(parents=True)
        with mock.patch.object(kit, "LOCAL", tmp_path / "local.json"):
            kit.load_paths(str(fake_mods))
            files = kit.kit_files()

    for rel, content in files.items():
        assert "{{" not in content and "}}" not in content, f"Unfilled placeholder in {rel}"
        if rel.endswith(".json"):
            json.loads(content)
        elif rel.endswith(".toml"):
            tomllib.loads(content)


@pytest.mark.parametrize("windows", [True, False])
def test_invariant_kit_files_per_platform(windows: bool) -> None:
    """Windows keeps its paths and GABS. Elsewhere: native paths, no GABS, no Windows variables."""
    with tempfile.TemporaryDirectory() as tmp:
        fake_mods = Path(tmp) / "RimWorld" / "Mods"
        fake_mods.mkdir(parents=True)
        with mock.patch.object(kit, "LOCAL", Path(tmp) / "local.json"), \
             mock.patch.object(kit, "WINDOWS", windows), \
             mock.patch.object(Path, "home", return_value=Path(tmp)):
            kit.load_paths(str(fake_mods))
            files = kit.kit_files()
    configs = [".mcp.json", ".cursor/mcp.json", ".agents/mcp_config.json", ".codex/config.toml",
               "opencode.json", ".claude/settings.json"]
    for rel in configs:
        assert ("gabs" in files[rel]) is windows, rel
        assert ("LocalLow" in files[rel]) is (windows and rel in (".codex/config.toml", ".claude/settings.json")), rel
        assert windows or not re.search(r"\.exe|Scripts|APPDATA|USERPROFILE", files[rel]), rel
    servers = set(json.loads(files[".mcp.json"])["mcpServers"])
    assert servers == {"rimworldforge", "decompiler"} | ({"gabs"} if windows else set())
    assert set(tomllib.loads(files[".codex/config.toml"])["mcp_servers"]) == servers


@given(user_content=st.text(min_size=1, max_size=200))
@settings(max_examples=30, deadline=None)
def test_invariant_install_idempotent_and_preserves_user_edits(user_content: str) -> None:
    """install() is idempotent and backs up any non-kit file before overwriting."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        target = tmp_path / "MyMod"
        target.mkdir()
        fake_backups = tmp_path / "backups"
        files = {
            ".mcp.json": '{"mcpServers": {}}\n',
            ".agents/skills/rimworld-team/SKILL.md": "# skill\n",
        }

        # Pre-populate a user-authored .mcp.json
        raw_bytes = user_content.encode("utf-8")
        (target / ".mcp.json").write_bytes(raw_bytes)

        with mock.patch.object(kit, "BACKUPS", fake_backups):
            kit.install(target, files, do_trust=False)

            backup = fake_backups / f"{target.name}-{kit.STAMP}" / ".mcp.json"
            if user_content.replace("\r\n", "\n").replace("\r", "\n") != files[".mcp.json"]:
                assert backup.is_file()
                assert backup.read_bytes() == raw_bytes
            else:
                assert not backup.exists()

            # Snapshot bytes after first install
            snap1 = {
                p.relative_to(target): p.read_bytes()
                for p in target.rglob("*")
                if p.is_file()
            }

            # Second install must be a complete no-op
            kit.install(target, files, do_trust=False)
            snap2 = {
                p.relative_to(target): p.read_bytes()
                for p in target.rglob("*")
                if p.is_file()
            }
            assert snap1 == snap2


@given(fw=st.sampled_from(sorted(kit.FRAMEWORKS)))
def test_invariant_resolve_target_refuses_frameworks_and_outside_paths(fw: str) -> None:
    """resolve_target refuses frameworks (any case), Mods itself, nested paths, and escapes."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        fake_mods = (tmp_path / "RimWorld" / "Mods").resolve()
        fake_mods.mkdir(parents=True)
        with mock.patch.object(kit, "MODS", fake_mods):
            for bad in (fw, fw.upper(), fw.capitalize(), str(fake_mods), str(fake_mods / "A" / "B"), "../escape"):
                with pytest.raises(SystemExit):
                    kit.resolve_target(bad)
            # Direct non-framework child is allowed
            ok = kit.resolve_target("MyCoolMod")
            assert ok == (fake_mods / "MyCoolMod").resolve()
            # TOOLBOX itself is allowed
            assert kit.resolve_target(str(kit.TOOLBOX)) == kit.TOOLBOX


def test_invariant_git_exclude_idempotent_and_preserves_existing() -> None:
    """git_exclude preserves existing exclude lines and is idempotent."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "ModRepo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        ex = repo / ".git" / "info" / "exclude"
        ex.write_text("# user comment\n*.bak\n", encoding="utf-8")

        assert kit.git_exclude(repo) is True
        lines1 = ex.read_text(encoding="utf-8").splitlines()
        assert "# user comment" in lines1
        assert "*.bak" in lines1
        for d in kit.KIT_DIRS:
            assert lines1.count(d) == 1

        assert kit.git_exclude(repo) is False
        assert ex.read_text(encoding="utf-8").splitlines() == lines1


def test_invariant_roster_matches_role_files() -> None:
    """WORKFLOW step 3 invariant: roster.yaml roles == role files (minus producer), qa instances == 1."""
    roles_dir = TOOLBOX / "team" / "roles"
    role_files = {
        p.stem for p in roles_dir.rglob("*.md") if p.stem != "producer"
    }
    roster_text = (TOOLBOX / "team" / "roster.yaml").read_text(encoding="utf-8")
    roster_roles = set(re.findall(r"^\s{2}([a-z][a-z0-9-]+):\s*\{", roster_text, re.M))
    assert role_files == roster_roles
    qa_match = re.search(r"^\s{2}qa:\s*\{[^}]*instances:\s*(\d+)", roster_text, re.M)
    assert qa_match and int(qa_match.group(1)) == 1
