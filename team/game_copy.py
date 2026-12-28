"""Make or refresh a test copy of RimWorld, so a live test can run beside another game.

    python team\\game_copy.py <name> --mod MyMod --ref my-branch --mods Harmony RimBridgeServer 1234567890
    python team\\game_copy.py <name>             refresh it: same mod, ref and mods as last time
    python team\\game_copy.py <name> --check     say what is wrong with it. Changes nothing

--mod   the mod under test: a git repo in Mods. The copy gets it as a git worktree at --ref (it does not fetch)
--mods  the other mods, in load order: folder names in Mods, or Workshop numbers
--home  where copies live (default: game-copies\\ in the toolbox)

<home>\\<name>\\RimWorld\\                 the game, real copies of the mods, and game-copy.json for the mod's own test script
<home>\\<name>\\qa\\                       this copy's own profile, saves and results
<home>\\<name>\\replaced\\                 files a refresh took out

It only reads the real game, mods, Workshop and player data. The one thing it adds there is git's own note of the
worktree, inside the mod's .git. It never deletes, and never closes a game.
Windows. Python 3.11+, standard library only.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import kit  # noqa: E402

GB = 1 << 30
MAX_GAMES = 2           # more is untested, and the CPU is the limit
MEMORY_FREE = 5 * GB    # one game takes 2 to 4
DISK_FREE = 3 * GB      # left over for saves and results
JUNCTION = 0xA0000003
KIT = {d.rstrip("/").lower() for d in kit.KIT_DIRS}
PREFS = {"volumeMaster": "0", "devMode": "True", "runInBackground": "True", "fullscreen": "False"}


@dataclass
class Real:
    """The user's own folders. Read only."""
    mods: Path
    player: Path
    gabs: Path          # GABS's config.json

    @property
    def game(self) -> Path:
        return self.mods.parent

    @property
    def workshop(self) -> Path:
        return self.game.parent.parent / "workshop" / "content" / "294100"


class Copy:
    def __init__(self, home: Path, name: str):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", name):
            raise SystemExit(f"Bad name '{name}': use small letters, digits and dashes")
        self.name, self.id = name, f"rimworld-copy-{name}"
        self.root = (home / name).resolve()
        self.game = self.root / "RimWorld"
        self.mods = self.game / "Mods"
        self.qa = self.root / "qa"
        self.profile = self.qa / "profile"
        self.note = self.game / "game-copy.json"

    def read(self) -> dict:
        return json.loads(self.note.read_text("utf-8")) if self.note.is_file() else {}


# ---------- safety ----------

def same_or_inside(a: Path, b: Path) -> bool:
    a, b = (Path(os.path.normcase(p.resolve())) for p in (a, b))
    return a == b or b in a.parents


def guard(copy: Copy, real: Real) -> None:
    """Stops unless this folder is ours to write in."""
    for what, folder in (("the real game", real.game), ("the real Mods folder", real.mods), ("the Workshop folder", real.workshop),
                         ("the player-data folder", real.player)):
        if same_or_inside(copy.root, folder) or same_or_inside(folder, copy.root):
            raise SystemExit(f"Refused: {copy.root} overlaps {what} ({folder})")
    if copy.root.exists() and any(copy.root.iterdir()) and copy.read().get("gabsId") != copy.id:
        raise SystemExit(f"Refused: {copy.root} is not empty and this script didn't make it")
    mods = copy.mods.iterdir() if copy.mods.is_dir() else ()
    for folder in (copy.game, copy.mods, copy.qa, copy.profile, *(copy.profile / d for d in ("Config", "Saves")), copy.root / "replaced", *mods):
        if folder.exists() and Path(os.path.normcase(folder.resolve())) != Path(os.path.normcase(folder)):
            raise SystemExit(f"Refused: {folder} is a link to {folder.resolve()}")


def running() -> list[tuple[int, str, str]]:
    """Every running RimWorld: (pid, exe, command line)."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command", "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                        "Get-CimInstance Win32_Process -Filter \"Name='RimWorld.exe'\" | "
                        "ForEach-Object { \"$($_.ProcessId)|$($_.ExecutablePath)|$($_.CommandLine)\" }"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if r.returncode:
        raise SystemExit(f"Can't see which games run, so nothing was touched: {r.stderr.strip()}")
    rows = [line.split("|", 2) for line in r.stdout.splitlines() if line.count("|") >= 2]
    return [(int(pid), exe, line) for pid, exe, line in rows]


def ours(copy: Copy, games: list[tuple[int, str, str]]) -> list[int]:
    out = []
    for pid, exe, line in games:
        if not exe and not line:
            raise SystemExit(f"Can't see which folder RimWorld PID {pid} runs from, so nothing was touched")
        if (exe and same_or_inside(Path(exe), copy.root)) or str(copy.profile).lower() in line.lower():
            out.append(pid)
    return out


# ---------- files ----------

def deep(p: Path) -> str:
    """Lets Windows open paths over 260 letters: a copy sits deeper than the real game, and some mods are close to it."""
    return f"\\\\?\\{p}" if kit.WINDOWS else str(p)


def files(root: Path, skip=frozenset(), follow: bool = True) -> dict[str, tuple[int, int]]:
    """{relative path: (size, time)}. Links in the user's folders are followed, so the copy gets real files.
    In a copy (follow=False) a link stops the run: writing through it would change the real mod."""
    out: dict[str, tuple[int, int]] = {}

    def go(folder: str, rel: str, above: tuple[str, ...]) -> None:
        with os.scandir(folder) as entries:
            for e in entries:
                if e.name.lower() == ".git" or (not rel and e.name.lower() in skip):
                    continue
                link = e.is_symlink() or getattr(e.stat(follow_symlinks=False), "st_reparse_tag", 0) == JUNCTION
                if link and not follow:
                    raise SystemExit(f"Refused: {e.path} is a link. A copy holds real files only")
                if e.is_dir():
                    # The real path. Asking Windows is slow, and only a link can lead somewhere else.
                    here = os.path.realpath(e.path) if link else os.path.join(above[-1], e.name)
                    if here in above:
                        raise SystemExit(f"Can't copy {e.path}: the link points back to its own parent")
                    go(e.path, f"{rel}{e.name}/", (*above, here))
                else:
                    s = e.stat()
                    out[rel + e.name] = (s.st_size, s.st_mtime_ns // 1000)

    if root.is_dir():
        go(deep(root), "", (os.path.realpath(deep(root)),))
    return out


@dataclass
class Job:
    """One folder to bring up to date."""
    src: Path
    dst: Path
    new: list[str]
    gone: list[str]
    size: int


def compare(src: Path, dst: Path, skip) -> Job:
    want, have = files(src, skip), files(dst, skip, follow=False)
    new = [f for f, s in want.items() if have.get(f) != s]
    return Job(src, dst, new, [f for f in have if f not in want], sum(want[f][0] for f in new))


def jobs(copy: Copy, real: Real, mods: list[str]) -> list[Job]:
    return [compare(real.game, copy.game, {"mods", copy.note.name}),
            *(compare(source(real, m), copy.mods / m, KIT) for m in mods)]


def move_out(copy: Copy, path: Path, stamp: str) -> None:
    to = copy.root / "replaced" / stamp / path.relative_to(copy.game)
    os.makedirs(deep(to.parent), exist_ok=True)
    os.rename(deep(path), deep(to))


def sync(copy: Copy, job: Job, stamp: str) -> None:
    for f in job.gone:
        move_out(copy, job.dst / f, stamp)
        try:
            os.removedirs(deep((job.dst / f).parent))     # only empty ones
        except OSError:
            pass
    for d in {(job.dst / f).parent for f in job.new} | {job.dst}:
        os.makedirs(deep(d), exist_ok=True)

    def one(f: str) -> None:
        # Beside it, then swap: never writes into an existing file, which could be a hard link to a real one.
        to = deep(job.dst / f)
        tmp = to + ".copying"
        shutil.copy2(deep(job.src / f), tmp)
        os.chmod(tmp, stat.S_IREAD | stat.S_IWRITE)      # a read-only file could not be swapped next time
        os.replace(tmp, to)

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, job.new))


def source(real: Real, mod: str) -> Path:
    if mod != Path(mod).name or mod in ("", ".", ".."):
        raise SystemExit(f"Bad mod '{mod}': give a folder name in Mods, or a Workshop number")
    for folder in (real.mods / mod, real.workshop / mod):
        if (folder / "About" / "About.xml").is_file():
            return folder
    raise SystemExit(f"No mod '{mod}' in {real.mods} or {real.workshop}")


def version(game: Path) -> str:
    f = game / "Version.txt"
    return f.read_text("utf-8-sig").strip() if f.is_file() else "none"


# ---------- the mod under test ----------

def git(folder: Path, *args: str, must: bool = True) -> str:
    r = subprocess.run(["git", "-c", "core.longpaths=true", "-C", str(folder), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if must and r.returncode:
        raise SystemExit(f"git {args[0]} failed in {folder}: {r.stderr.strip()}")
    return r.stdout.strip() if not r.returncode else ""


def commit_of(repo: Path, ref: str) -> str:
    if not (repo / ".git").exists():
        raise SystemExit(f"{repo} is not a git repo, and the mod under test must be one")
    c = git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}", must=False)
    if not c:
        raise SystemExit(f"No '{ref}' in {repo}. Fetch or commit it first")
    return c


def guard_worktree(repo: Path, tree: Path, placed: str | None) -> None:
    """Stops if moving this worktree to another commit could lose work."""
    if not tree.exists():
        return
    common = ("rev-parse", "--path-format=absolute", "--git-common-dir")
    # Without its own .git, git would act on whatever repo is above it: this toolbox.
    if git(tree, *common, must=False) != git(repo, *common):
        raise SystemExit(f"Refused: {tree} is not a git worktree of {repo}")
    changed = git(tree, "status", "--porcelain")
    if changed:
        raise SystemExit(f"Stopped: {tree} has uncommitted changes. Commit them or move them away first:\n{changed}")
    head = git(tree, "rev-parse", "HEAD")
    if head != placed and not git(tree, "for-each-ref", "--count=1", "--contains", head):
        raise SystemExit(f"Stopped: {tree} has commits that no branch holds ({head[:9]}). Put a branch on them first")


# ---------- profile and launcher ----------

def seed_profile(copy: Copy, real: Real, mods: list[str]) -> None:
    """A first mod list and quiet, windowed settings. Later runs leave both alone."""
    config = copy.profile / "Config"
    for d in (config, copy.profile / "Saves", copy.qa / "saves", copy.qa / "results"):
        d.mkdir(parents=True, exist_ok=True)
    def ids(folders):
        return [ET.parse(f / "About" / "About.xml").getroot().findtext("packageId", "").strip().lower() for f in folders]
    if not (config / "ModsConfig.xml").exists():
        data = [d for d in sorted((copy.game / "Data").glob("*")) if (d / "About" / "About.xml").is_file()]
        official = sorted(ids(data), key=lambda i: i != "ludeon.rimworld")
        rest = ids(copy.mods / m for m in mods)
        first = [i for i in rest if i == "brrainz.harmony"]
        items = lambda l: "".join(f"\n    <li>{i}</li>" for i in l)  # noqa: E731
        (config / "ModsConfig.xml").write_text(
            f'<?xml version="1.0" encoding="utf-8"?>\n<ModsConfigData>\n  <version>{version(copy.game)}</version>\n'
            f"  <activeMods>{items(first + official + [i for i in rest if i not in first])}\n  </activeMods>\n"
            f"  <knownExpansions>{items(official[1:])}\n  </knownExpansions>\n</ModsConfigData>\n", "utf-8")
    prefs, theirs = config / "Prefs.xml", real.player / "Config" / "Prefs.xml"
    if not prefs.exists() and theirs.is_file():
        text = theirs.read_text("utf-8-sig")
        for key, value in PREFS.items():
            text, n = re.subn(rf"<{key}>.*?</{key}>", f"<{key}>{value}</{key}>", text)
            if not n:
                text = text.replace("</PrefsData>", f"  <{key}>{value}</{key}>\n</PrefsData>")
        prefs.write_text(text, "utf-8")


def launcher(copy: Copy, real: Real, write: bool) -> bool:
    """Adds this copy to GABS's config, after a backup. False if it isn't there yet."""
    if not real.gabs.is_file():
        raise SystemExit(f"GABS has no config at {real.gabs}: see docs\\install.md")
    data = json.loads(real.gabs.read_text("utf-8-sig"))
    games = data.setdefault("games", {})
    arg = "-savedatafolder="
    # No stopProcessName: with it, stopping this copy could close every other RimWorld.
    entry = {"id": copy.id, "name": f"RimWorld test copy: {copy.name}", "launchMode": "DirectPath",
             "target": str(copy.game / "RimWorld.exe"), "args": [f"{arg}{copy.profile}"], "workingDir": str(copy.game)}
    for key, g in games.items():
        if key == copy.id:
            if g != entry:
                raise SystemExit(f"Refused: GABS already has a different '{key}' (it starts {g.get('target')}). Pick another name")
            return True
        for a in g.get("args") or []:
            # Test scripts find their game by looking for its profile path in the command line.
            mine, other = str(copy.profile).lower(), a[len(arg):].lower()
            if a.startswith(arg) and other and (mine in other or other in mine):
                raise SystemExit(f"Refused: the profile path {copy.profile} overlaps the one of '{key}' ({a[len(arg):]}). Pick another name")
    if write:
        shutil.copy2(real.gabs, copy.qa / f"gabs-config-before-{time.strftime('%Y%m%d-%H%M%S')}.json")
        games[copy.id] = entry
        tmp = real.gabs.with_name(f"config.json.{copy.name}")
        tmp.write_text(json.dumps(data, indent=2), "utf-8")
        os.replace(tmp, real.gabs)
    return False


# ---------- commands ----------

def make(copy: Copy, real: Real, mod: str | None, ref: str | None, mods: list[str] | None) -> None:
    start = time.time()
    guard(copy, real)
    old = copy.read()
    mod, ref = mod or old.get("mod"), ref or old.get("ref")
    mods = old.get("mods") if mods is None else mods
    if not mod or not ref or mods is None:
        raise SystemExit("A new copy needs --mod, --ref and --mods")
    if old and old["mod"] != mod:
        raise SystemExit(f"This copy is for {old['mod']}. Pick another name for {mod}")
    mods = [m for m in dict.fromkeys(mods) if m != mod]

    # Everything that can stop the run comes before the first write.
    if pids := ours(copy, running()):
        raise SystemExit(f"Stopped: a game runs from this copy (PID {pids[0]}). Nothing was touched")
    repo, tree = source(real, mod), copy.mods / mod
    commit = commit_of(repo, ref)
    guard_worktree(repo, tree, old.get("commit"))
    launcher(copy, real, write=False)
    todo = jobs(copy, real, mods)
    size = sum(j.size for j in todo)
    drive = next(p for p in (copy.root, *copy.root.parents) if p.exists())
    if (free := shutil.disk_usage(drive).free) < size + DISK_FREE:
        raise SystemExit(f"Too little disk: this needs {size / GB:.1f} GB plus {DISK_FREE // GB} GB spare, and {free / GB:.1f} GB is free")

    note = {"gabsId": copy.id, "home": str(copy.qa), "mod": mod, "ref": ref, "commit": old.get("commit"), "mods": mods, "finished": False}
    copy.mods.mkdir(parents=True, exist_ok=True)
    save = lambda: copy.note.write_text(json.dumps(note, indent=2) + "\n", "utf-8")  # noqa: E731
    save()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for folder in [d for d in copy.mods.iterdir() if d.is_dir() and d.name not in (mod, *mods)]:
        move_out(copy, folder, stamp)
    for job in todo:
        sync(copy, job, stamp)
    if tree.exists():
        git(tree, "checkout", "--quiet", "--detach", commit)
    else:
        git(repo, "worktree", "add", "--quiet", "--detach", str(tree), commit)
    seed_profile(copy, real, [*mods, mod])
    launcher(copy, real, write=True)
    note.update(commit=commit, finished=True)
    save()

    print(f"game     {copy.game}  ({version(copy.game)})")
    print(f"mod      {tree}  ({ref} = {git(tree, 'log', '-1', '--format=%h %s')})")
    print(f"qa       {copy.qa}  (profile, saves, results)")
    print(f"gabs id  {copy.id}")
    print(f"copied   {sum(len(j.new) for j in todo)} files, {size / GB:.2f} GB, in {time.time() - start:.0f} s")
    if (copy.root / "replaced" / stamp).exists():
        print(f"moved    old files to {copy.root / 'replaced' / stamp}  (safe to remove)")


def free_memory() -> int:
    class M(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ("total", "free", *"cdefg")]
    m = M(length=ctypes.sizeof(M))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.free


def check(copy: Copy, real: Real) -> list[str]:
    """What is wrong, in plain words."""
    guard(copy, real)
    note = copy.read()
    if not note:
        raise SystemExit(f"No copy at {copy.root}")
    bad = []
    if not note["finished"]:
        bad.append("the last refresh didn't finish: run it again")
    if version(copy.game) != version(real.game):
        bad.append(f"game version differs: the copy has {version(copy.game)}, the real game {version(real.game)}. Refresh it")
    for name, job in zip(["the game", *note["mods"]], jobs(copy, real, note["mods"])):
        if job.new or job.gone:
            bad.append(f"{name} is out of date: {len(job.new)} files new or changed, {len(job.gone)} gone. Refresh it")
    repo, tree = source(real, note["mod"]), copy.mods / note["mod"]
    if not tree.exists():
        bad.append(f"{note['mod']} is missing: refresh it")
    else:
        try:
            guard_worktree(repo, tree, note["commit"])
        except SystemExit as e:
            bad.append(str(e))
        else:
            want, have = commit_of(repo, note["ref"]), git(tree, "rev-parse", "HEAD")
            if want != have:
                bad.append(f"{note['mod']} is at {have[:9]}, but {note['ref']} is now {want[:9]}. Refresh it")
        if (tree / "Source").is_dir() and not any(tree.glob("**/Assemblies/*.dll")):
            bad.append(f"{note['mod']} has source code but no built DLL: build it in {tree}")
    if not launcher(copy, real, write=False):
        bad.append("GABS has no entry for it: refresh it")
    games = running()
    if pids := ours(copy, games):
        bad.append(f"a game runs from this copy (PID {pids[0]}): leave it to whoever started it")
    if len(games) >= MAX_GAMES:
        bad.append(f"{len(games)} games already run, and {MAX_GAMES} is the limit: wait until one is closed")
    if (free := free_memory()) < MEMORY_FREE:
        bad.append(f"too little memory: {free / GB:.1f} GB free, a game needs {MEMORY_FREE // GB}")
    if (free := shutil.disk_usage(copy.root).free) < DISK_FREE:
        bad.append(f"too little disk: {free / GB:.1f} GB free, a run needs {DISK_FREE // GB}")
    return bad


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("name")
    p.add_argument("--mod")
    p.add_argument("--ref")
    p.add_argument("--mods", nargs="+")
    p.add_argument("--home", type=Path, default=kit.TOOLBOX / "game-copies")
    p.add_argument("--check", action="store_true")
    a = p.parse_args(argv)
    if not kit.WINDOWS:
        raise SystemExit("Windows only: the live game doesn't run here")
    kit.load_paths(None)
    real = Real(kit.MODS, Path(kit.PATHS["PLAYER"]), Path.home() / ".gabs" / "config.json")
    copy = Copy(a.home, a.name)
    if not a.check:
        make(copy, real, a.mod, a.ref, a.mods)
        return 0
    bad = check(copy, real)
    print("\n".join(f"PROBLEM  {b}" for b in bad) or f"OK  {copy.id} is up to date and free to start")
    return bool(bad)


if __name__ == "__main__":
    raise SystemExit(main())
