"""Safety rules and refresh logic of team/game_copy.py, on small fake folders. No real game, no real GABS config."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "team"))
import game_copy as gc  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the live game is Windows only")


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def about(folder: Path, package: str) -> None:
    write(folder / "About" / "About.xml", f"<ModMetaData><packageId>{package}</packageId></ModMetaData>")


def git(folder: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def junction(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


def picture(*roots: Path) -> dict:
    """Every file under the user's folders with its text, minus git's own notes."""
    return {str(f): f.read_bytes() for r in roots for f in r.rglob("*") if f.is_file() and ".git" not in f.parts}


@pytest.fixture(scope="session")
def repo(tmp_path_factory):
    """One small git repo, made once: git is the slow part."""
    folder = tmp_path_factory.mktemp("repo") / "MyMod"
    about(folder, "me.mymod")
    write(folder / "Defs" / "x.xml", "first")
    git(folder, "init", "-q", "-b", "main")
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "first")
    return folder


class World:
    def __init__(self, tmp: Path, repo: Path):
        steam = tmp / "steamapps"
        game = steam / "common" / "RimWorld"
        self.real = gc.Real(game / "Mods", tmp / "player", tmp / "gabs" / "config.json")
        write(game / "RimWorld.exe", "exe")
        write(game / "Version.txt", "1.7.1 rev1")
        about(game / "Data" / "Core", "Ludeon.RimWorld")
        about(game / "Data" / "Biotech", "Ludeon.RimWorld.Biotech")
        about(self.real.mods / "Harmony", "brrainz.harmony")
        write(self.real.mods / "Harmony" / "a.dll", "one")
        write(self.real.mods / "Harmony" / "old" / "b.dll", "two")
        about(self.real.workshop / "123", "some.workshopmod")
        self.repo = self.real.mods / "MyMod"
        shutil.copytree(repo, self.repo)
        write(self.real.player / "Config" / "Prefs.xml", "<PrefsData>\n  <fullscreen>True</fullscreen>\n</PrefsData>")
        write(self.real.gabs, json.dumps({"version": "1.0", "games": {"rimworld": {"id": "rimworld", "target": "x"}}}))
        self.home = tmp / "copies"
        self.copy = gc.Copy(self.home, "one")
        self.games: list[tuple[int, str, str]] = []

    def make(self, copy=None, mod="MyMod", ref="main", mods=("Harmony", "123")):
        gc.make(copy or self.copy, self.real, mod, ref, None if mods is None else list(mods))

    def refresh(self):
        gc.make(self.copy, self.real, None, None, None)

    def commit(self, text: str) -> str:
        write(self.repo / "Defs" / "x.xml", text)
        git(self.repo, "commit", "-qam", text)
        return git(self.repo, "rev-parse", "HEAD")

    def theirs(self):
        return picture(self.real.game, self.real.workshop, self.real.player)


@pytest.fixture
def w(tmp_path, repo, monkeypatch):
    world = World(tmp_path, repo)
    monkeypatch.setattr(gc, "running", lambda: world.games)
    monkeypatch.setattr(gc, "free_memory", lambda: 99 * gc.GB)
    monkeypatch.setattr(gc, "DISK_FREE", 0)
    return world


# ---------- what it makes ----------

def test_makes_a_full_copy_and_leaves_the_real_folders_alone(w):
    before = w.theirs()
    w.make()
    assert w.theirs() == before
    c = w.copy
    assert (c.game / "RimWorld.exe").read_text() == "exe"
    assert (c.mods / "Harmony" / "old" / "b.dll").read_text() == "two"
    assert (c.mods / "123" / "About" / "About.xml").is_file()
    assert (c.mods / "MyMod" / ".git").is_file()
    note = json.loads((c.game / "game-copy.json").read_text())
    assert (note["gabsId"], note["home"]) == ("rimworld-copy-one", str(c.qa))
    mods = (c.profile / "Config" / "ModsConfig.xml").read_text()
    order = [mods.index(f"<li>{i}</li>") for i in ("brrainz.harmony", "ludeon.rimworld", "ludeon.rimworld.biotech", "some.workshopmod", "me.mymod")]
    assert order == sorted(order)
    assert "<fullscreen>False</fullscreen>" in (c.profile / "Config" / "Prefs.xml").read_text()
    assert gc.check(c, w.real) == []


def test_hashes_of_the_mod_match_in_the_copy(w, tmp_path):
    """QA checks the reviewed files' hashes on the copy, where .git is a file."""
    snap = [sys.executable, str(Path(gc.__file__).with_name("snapshot.py")), "-Mod"]
    w.make()
    subprocess.run([*snap, str(w.repo), "-Hashes", str(tmp_path / "hashes.txt")], check=True, capture_output=True)
    r = subprocess.run([*snap, str(w.copy.mods / "MyMod"), "-Check", str(tmp_path / "hashes.txt")], capture_output=True, text=True)
    assert "CHECK OK: 2 files match" in r.stdout, r.stdout


def test_launcher_entry_is_added_once_after_a_backup(w):
    before = w.real.gabs.read_text()
    w.make()
    w.refresh()
    games = json.loads(w.real.gabs.read_text())["games"]
    assert set(games) == {"rimworld", "rimworld-copy-one"}
    assert "stopProcessName" not in games["rimworld-copy-one"]
    assert [b.read_text() for b in w.copy.qa.glob("gabs-config-before-*.json")] == [before]


def test_works_through_a_link_to_the_toolbox(w, tmp_path):
    w.home.mkdir()
    junction(tmp_path / "desktop", w.home)
    copy = gc.Copy(tmp_path / "desktop", "one")
    w.make(copy)
    assert copy.read()["home"] == str(w.home / "one" / "qa")


def test_copies_and_moves_out_very_long_paths(w):
    rel = Path(*["a-folder-with-quite-a-long-name"] * 7, "x.txt")
    real, got = (gc.deep(m / "Harmony" / rel) for m in (w.real.mods, w.copy.mods))
    os.makedirs(os.path.dirname(real))
    Path(real).write_text("deep")
    w.make()
    assert Path(got).read_text() == "deep" and gc.check(w.copy, w.real) == []
    os.remove(real)
    w.refresh()
    assert not os.path.exists(got) and gc.check(w.copy, w.real) == []


# ---------- refresh ----------

def test_refresh_copies_only_what_changed_and_moves_out_what_is_gone(w, monkeypatch):
    w.make()
    write(w.real.mods / "Harmony" / "a.dll", "one, but newer")
    (w.real.mods / "Harmony" / "old" / "b.dll").unlink()
    write(w.real.game / "Version.txt", "1.7.2 rev2")
    bad = "\n".join(gc.check(w.copy, w.real))
    assert "game version differs" in bad and "Harmony is out of date: 1 files new or changed, 1 gone" in bad
    copied, real_copy = [], gc.shutil.copy2
    monkeypatch.setattr(gc.shutil, "copy2", lambda a, b: (copied.append(Path(a).name), real_copy(a, b)))
    w.refresh()
    assert sorted(copied) == ["Version.txt", "a.dll"]
    assert (w.copy.mods / "Harmony" / "a.dll").read_text() == "one, but newer"
    assert not (w.copy.mods / "Harmony" / "old").exists()
    assert [f.read_text() for f in (w.copy.root / "replaced").rglob("b.dll")] == ["two"]
    assert gc.check(w.copy, w.real) == []


def test_refresh_follows_the_ref_and_the_mod_list(w):
    w.make()
    new = w.commit("second")
    assert any("MyMod is at" in b for b in gc.check(w.copy, w.real))
    w.make(mods=["Harmony"])
    assert git(w.copy.mods / "MyMod", "rev-parse", "HEAD") == new
    assert not (w.copy.mods / "123").exists()
    assert list((w.copy.root / "replaced").glob("*/Mods/123/About/About.xml"))
    assert gc.check(w.copy, w.real) == []


def test_a_broken_refresh_shows_and_can_be_run_again(w, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(gc, "sync", lambda *a: (_ for _ in ()).throw(OSError("disk")))
        with pytest.raises(OSError):
            w.make()
    assert any("didn't finish" in b for b in gc.check(w.copy, w.real))
    w.refresh()
    assert gc.check(w.copy, w.real) == []


# ---------- safety ----------

@pytest.mark.parametrize("where", ["game", "mods", "workshop", "player"])
def test_refuses_a_target_inside_the_users_folders(w, where, tmp_path):
    folder = getattr(w.real, where)
    junction(tmp_path / "innocent", folder)
    for home in (folder, tmp_path / "innocent", Path(str(folder).upper())):
        before = w.theirs()
        with pytest.raises(SystemExit, match="overlaps"):
            w.make(gc.Copy(home, "one"))
        assert w.theirs() == before


def test_refuses_a_target_that_holds_the_users_folders(w, tmp_path):
    with pytest.raises(SystemExit, match="overlaps"):
        w.make(gc.Copy(tmp_path, "steamapps"))


def test_refuses_a_folder_it_did_not_make(w):
    write(w.copy.root / "thesis.txt", "mine")
    with pytest.raises(SystemExit, match="didn't make it"):
        w.make()
    assert os.listdir(w.copy.root) == ["thesis.txt"]


@pytest.mark.parametrize("name", ["", "..", "a/b", "a\\b", "Profile", "-x", "a b", "c:"])
def test_refuses_bad_names(w, name):
    with pytest.raises(SystemExit, match="Bad name"):
        gc.Copy(w.home, name)


@pytest.mark.parametrize("mod", ["..", "a/b", "..\\Mods\\Harmony", ""])
def test_refuses_mods_that_are_paths(w, mod):
    with pytest.raises(SystemExit, match="Bad mod"):
        w.make(mods=[mod])


def test_links_in_real_mods_become_real_files(w, tmp_path):
    about(tmp_path / "elsewhere", "dev.linked")
    write(tmp_path / "shared" / "deep.txt", "deep")
    junction(w.real.mods / "Linked", tmp_path / "elsewhere")
    junction(tmp_path / "elsewhere" / "Shared", tmp_path / "shared")
    w.make(mods=["Linked"])
    got = w.copy.mods / "Linked"
    assert (got / "Shared" / "deep.txt").read_text() == "deep"
    assert all(Path(os.path.realpath(p)) == p for p in (got, got / "Shared"))


def test_a_link_that_loops_stops(w):
    junction(w.real.mods / "Harmony" / "loop", w.real.mods / "Harmony")
    with pytest.raises(SystemExit, match="points back"):
        w.make()


@pytest.mark.parametrize("link, target, stops_at", [
    ("mod/a/b/back", "mod/a", "a/b/back"),              # to a folder above it, when the mod itself is reached through a link
    ("shared/x/back", "shared/x", "out/x/back"),        # inside a linked folder
    ("mod/up", ".", "up/mod"),                          # past the mod's root: an ordinary folder closes the loop
])
def test_a_loop_stops_at_the_first_folder_seen_twice(tmp_path, link, target, stops_at):
    (tmp_path / "mod" / "a" / "b").mkdir(parents=True)
    (tmp_path / "shared" / "x").mkdir(parents=True)
    junction(tmp_path / "mod" / "out", tmp_path / "shared")
    junction(tmp_path / link, tmp_path / target)
    junction(tmp_path / "via", tmp_path / "mod")
    with pytest.raises(SystemExit) as stop:
        gc.files(tmp_path / "via")
    assert str(stop.value).startswith(f"Can't copy {gc.deep(tmp_path / 'via' / stops_at)}: the link points back")


def test_only_links_are_looked_up(tmp_path, monkeypatch):
    """One slow lookup per folder was most of the time of a --check."""
    write(tmp_path / "mod" / "a" / "b" / "c.txt", "c")
    write(tmp_path / "shared" / "d" / "e.txt", "e")
    junction(tmp_path / "mod" / "out", tmp_path / "shared")
    looked, realpath = [], os.path.realpath
    monkeypatch.setattr(gc.os.path, "realpath", lambda p: (looked.append(Path(p).name), realpath(p))[1])
    assert set(gc.files(tmp_path / "mod")) == {"a/b/c.txt", "out/d/e.txt"}
    assert looked == ["mod", "out"]


@pytest.mark.parametrize("inside", ["Harmony", "Harmony/old", "MyMod", ""])
def test_never_writes_through_a_link_in_the_copy(w, inside):
    w.make()
    spot = w.copy.mods / inside
    spot.rename(w.copy.root / "aside")
    junction(spot, w.real.mods / inside)
    write(w.real.mods / "Harmony" / "a.dll", "newer")
    before = w.theirs()
    with pytest.raises(SystemExit, match="is a link"):
        w.refresh()
    assert w.theirs() == before


def test_never_writes_through_a_hard_link(w, tmp_path):
    w.make()
    precious = write(tmp_path / "precious.dll", "keep me")
    spot = w.copy.mods / "Harmony" / "a.dll"
    spot.unlink()
    os.link(precious, spot)
    w.refresh()
    assert (precious.read_text(), spot.read_text()) == ("keep me", "one")


@pytest.mark.parametrize("how", ["exe", "profile"])
def test_never_touches_a_copy_whose_game_runs(w, how):
    w.make()
    exe = str(w.copy.game / "RimWorld.exe") if how == "exe" else r"C:\other\RimWorld.exe"
    w.games = [(7, exe, f"RimWorld.exe -savedatafolder={w.copy.profile}" if how == "profile" else "")]
    write(w.real.mods / "Harmony" / "a.dll", "newer")
    before = picture(w.copy.root)
    with pytest.raises(SystemExit, match="PID 7"):
        w.refresh()
    assert picture(w.copy.root) == before
    assert any("runs from this copy (PID 7)" in b for b in gc.check(w.copy, w.real))


def test_stops_when_it_cannot_see_where_a_game_runs(w):
    w.games = [(7, "", "")]
    with pytest.raises(SystemExit, match="Can't see"):
        w.make()
    assert not w.copy.root.exists()


def test_other_games_do_not_block_a_refresh_but_two_block_a_start(w):
    w.games = [(1, str(w.real.game / "RimWorld.exe"), ""), (2, r"C:\x\RimWorld.exe", "")]
    w.make()
    assert [b for b in gc.check(w.copy, w.real)] == ["2 games already run, and 2 is the limit: wait until one is closed"]


@pytest.mark.parametrize("file", ["Defs/x.xml", "new.txt"])
def test_never_resets_uncommitted_changes(w, file):
    w.make()
    write(w.copy.mods / "MyMod" / file, "my work")
    w.commit("second")
    write(w.real.mods / "Harmony" / "a.dll", "newer")
    before = picture(w.copy.root)
    with pytest.raises(SystemExit, match="uncommitted changes"):
        w.refresh()
    assert picture(w.copy.root) == before


def test_never_drops_commits_that_no_branch_holds(w):
    w.make()
    tree = w.copy.mods / "MyMod"
    write(tree / "Defs" / "x.xml", "work")
    git(tree, "commit", "-qam", "work")
    with pytest.raises(SystemExit, match="no branch holds"):
        w.refresh()
    git(tree, "branch", "saved")
    w.refresh()


def test_never_runs_git_in_a_repo_above_the_copy(w, tmp_path):
    w.make()
    (w.copy.mods / "MyMod" / ".git").unlink()
    git(tmp_path, "init", "-q")
    with pytest.raises(SystemExit, match="not a git worktree"):
        w.refresh()


def test_profile_paths_never_overlap(w):
    w.make()
    w.make(gc.Copy(w.home, "one-2"))
    a, b = (str(gc.Copy(w.home, n).profile) for n in ("one", "one-2"))
    assert a not in b and b not in a
    data = json.loads(w.real.gabs.read_text())
    data["games"]["other"] = {"id": "other", "args": [f"-savedatafolder={w.home / 'three' / 'qa' / 'prof'}"]}
    w.real.gabs.write_text(json.dumps(data))
    with pytest.raises(SystemExit, match="overlaps the one of 'other'"):
        w.make(gc.Copy(w.home, "three"))
    assert not (w.home / "three").exists()


def test_never_takes_over_a_launcher_entry(w):
    text = json.dumps({"games": {"rimworld-copy-one": {"target": "someone else's"}}})
    w.real.gabs.write_text(text)
    with pytest.raises(SystemExit, match="different"):
        w.make()
    assert w.real.gabs.read_text() == text and not w.copy.root.exists()


def test_a_copy_stays_with_its_mod(w):
    w.make()
    with pytest.raises(SystemExit, match="This copy is for MyMod"):
        w.make(mod="Harmony")


def test_too_little_disk_or_memory(w, monkeypatch):
    monkeypatch.setattr(gc, "DISK_FREE", 1 << 60)
    with pytest.raises(SystemExit, match="Too little disk"):
        w.make()
    assert not w.copy.root.exists()
    monkeypatch.setattr(gc, "DISK_FREE", 0)
    w.make()
    monkeypatch.setattr(gc, "DISK_FREE", 1 << 60)
    monkeypatch.setattr(gc, "free_memory", lambda: gc.GB)
    bad = "\n".join(gc.check(w.copy, w.real))
    assert "too little memory: 1.0 GB" in bad and "too little disk" in bad


def test_source_without_a_dll_is_a_problem(w):
    write(w.repo / "Source" / "a.cs", "code")
    git(w.repo, "add", ".")
    git(w.repo, "commit", "-qm", "code")
    w.make()
    assert any("no built DLL" in b for b in gc.check(w.copy, w.real))


def test_no_code_deletes_or_closes_anything():
    text = Path(gc.__file__).read_text("utf-8")
    for word in ("rmtree", "unlink", "os.remove(", "taskkill", "Stop-Process", "terminate", "/MIR", "worktree\", \"remove", "--force"):
        assert word not in text, word
