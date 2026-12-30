# Install

These steps are for Windows with a Steam install. To only write and check code on Linux, see [Linux, code only](#linux-code-only).

## What you need

| Thing | Why | Get it |
|---|---|---|
| RimWorld (Steam) | The game the team builds for | Steam. 1.7 is on the `unstable` beta branch; 1.6 is the main branch. |
| Python 3.11+ | Runs `kit.py` and RimWorldForge | python.org |
| Git | Clones, diffs, git excludes | git-scm.com |
| ripgrep (recommended) | Agents search mods several times faster than with `grep -r` | `winget install BurntSushi.ripgrep.MSVC` (Linux: the `ripgrep` package), then restart your harness |
| .NET 10 runtime | Runs DecompilerServer | dotnet.microsoft.com |
| .NET SDK | Only to build C# mods (`dotnet build`) | dotnet.microsoft.com |
| At least one AI harness | Runs the team | [T3 Code](https://github.com/pingdotgg/t3code) (recommended: it can run each role on a different provider), Claude Code, Codex, OpenCode, Antigravity, Cursor, Muse Code |

## Tool sources

The toolbox uses forks of four tools. They are drop-in replacements: same exe/server entry points, MCP tool names, config files and mod packageId. They differ in speed and token cost.

| Tool | Source used | Upstream |
|---|---|---|
| RimWorldForge | [Steve524/RimWorldForge](https://github.com/Steve524/RimWorldForge) | [SenjuWoo/RimWorldForge](https://github.com/SenjuWoo/RimWorldForge) |
| DecompilerServer | [Steve524/DecompilerServer](https://github.com/Steve524/DecompilerServer) | [pardeike/DecompilerServer](https://github.com/pardeike/DecompilerServer) |
| GABS | [Steve524/GABS](https://github.com/Steve524/GABS) | [pardeike/GABS](https://github.com/pardeike/GABS) |
| RimBridgeServer | [Steve524/RimBridgeServer](https://github.com/Steve524/RimBridgeServer) | [pardeike/RimBridgeServer](https://github.com/pardeike/RimBridgeServer) |

To switch back, install the upstream release into the same folder instead. Nothing else changes.

## Steps

### 1. Clone this repo

Put it anywhere outside the RimWorld `Mods` folder. RimWorld loads every folder in `Mods` as a mod.

```
git clone https://github.com/Steve524/RimWorldModToolbox
cd RimWorldModToolbox
```

### 2. RimWorldForge (Def index, XML validation, Player.log analysis)

```
git clone https://github.com/Steve524/RimWorldForge mcp\RimWorldForge
python -m venv mcp\RimWorldForge\.venv
mcp\RimWorldForge\.venv\Scripts\python -m pip install -e mcp\RimWorldForge
```

It also ships the `rimworld-forge` skill that `kit.py` installs.

Optional, for faster search and indexing: with the Blood compiler installed, run `mcp\RimWorldForge\.venv\Scripts\python mcp\RimWorldForge\scripts\build_native.py`. Without it, everything runs in Python.

### 3. DecompilerServer (read the game's C#)

Download the latest `win-x64` zip from https://github.com/Steve524/DecompilerServer/releases and extract it to `mcp\DecompilerServer\`, so that `mcp\DecompilerServer\DecompilerServer.exe` exists.

### 4. GABS (drive the live game)

Download the latest `windows-amd64` zip from https://github.com/Steve524/GABS/releases and extract it to `mcp\GABS\`, so that `mcp\GABS\gabs.exe` exists. Optional, for speed: put `gabs_blood.dll` from the same release next to it.

Then tell GABS about RimWorld (use your own RimWorld path; `--doctor` checks it exists). Either run `mcp\GABS\gabs.exe games add rimworld` and follow the prompts, or put this in `%USERPROFILE%\.gabs\config.json` (fix the path to your install):

```json
{
  "version": "1.0",
  "games": {
    "rimworld": {
      "id": "rimworld",
      "name": "RimWorld",
      "launchMode": "DirectPath",
      "target": "C:\\Program Files (x86)\\Steam\\steamapps\\common\\RimWorld\\RimWorldWin64.exe",
      "stopProcessName": "RimWorldWin64.exe",
      "defaultProfile": "dev",
      "profiles": { "dev": { "description": "Default local RimWorld session" } }
    }
  }
}
```

### 5. RimBridgeServer (the in-game half of GABS)

Download the latest release from https://github.com/Steve524/RimBridgeServer/releases and extract it to `<RimWorld>\Mods\`, so that `Mods\RimBridgeServer\About\About.xml` exists. Don't also subscribe to RimBridgeServer on the Workshop: it has the same packageId and would clash. Enable it in the game's mod list, together with **Harmony**: subscribe on the Steam Workshop, or extract the latest release from https://github.com/pardeike/HarmonyRimWorld/releases into `Mods\Harmony`. GABS can't talk to the game without both.

### 6. Check

```
python kit.py --doctor
```

It finds your `Mods` folder through Steam. If it picks the wrong one, set it: `python kit.py --mods "D:\SteamLibrary\steamapps\common\RimWorld\Mods" --doctor`. The path is saved in `local.json`.

### 7. Install the kit into your mods

```
python kit.py MyMod OtherMod     existing mods (folder names in Mods)
python kit.py --new MyNewMod     a brand-new, empty mod folder
```

That writes the skills and MCP config for every harness into each mod folder (see [harness-setup.md](harness-setup.md)), trusts the folder in Codex, Muse and the Antigravity CLI if they're installed (`--no-trust` to skip; it tells you when a harness has no config yet), adds the kit files to the mod's git exclude, and writes `<Mods>\.mcp.json` (a plain file, safe there) for harnesses opened on the `Mods` folder itself.

### 8. Optional

- Copy `templates\mods-folder-AGENTS.md` to `<RimWorld>\Mods\AGENTS.md` and list your core mods. The team keeps every mod compatible with them.
- Edit `team\roster.yaml` to pick a provider, model, effort and instance count per role. Everything defaults to `inherit` (the main thread's model).
- The role files use two optional skills when you have them installed in your harness's skills folder:
  - `diagnosing-bugs` from [mattpocock/skills](https://github.com/mattpocock/skills/tree/main/skills/engineering/diagnosing-bugs) (MIT)
  - `blast-radius` from [cursor/plugins](https://github.com/cursor/plugins/tree/main/pstack/skills/blast-radius) (pstack)
  
  They aren't bundled here. The role files carry the core of both, so nothing breaks without them.

## Linux, code only

For a machine without the game: the skills, `rimworldforge` and `decompiler` work, but nothing can be tested live. `kit.py` leaves `gabs` out. Use any folder as `Mods`, for example `~/RimWorld/Mods`, and clone your mod into it.

```
git clone https://github.com/Steve524/RimWorldForge mcp/RimWorldForge
python3.12 -m venv mcp/RimWorldForge/.venv        # any Python 3.11+
mcp/RimWorldForge/.venv/bin/python -m pip install -e mcp/RimWorldForge

git clone https://github.com/Steve524/DecompilerServer sources/DecompilerServer
dotnet publish sources/DecompilerServer/DecompilerServer.csproj -c Release -r linux-x64 --self-contained true -o mcp/DecompilerServer

python3 kit.py --mods ~/RimWorld/Mods --doctor
python3 kit.py MyMod
```

- Building DecompilerServer needs the .NET 10 SDK. Running it doesn't: `--self-contained` packs the runtime in.
- If `python3` is older than 3.11, `kit.py` reruns itself with RimWorldForge's `.venv`.
- `Krafs.Rimworld.Ref` on NuGet has public reference assemblies (the game's class and method signatures, no code). Mods compile against them, but tests that call game code can't run.
- `rw_def_search` and friends need the game's own `Data` folder, and `decompiler` needs the real DLLs to show method bodies.

## Use

Open a mod folder (for example `<RimWorld>\Mods\MyMod`) as the project in your harness and type:

```
/rimworld-team add a hotkey that toggles all doors
```

## Update

- Pull this repo, then `python kit.py --refresh` (updates every mod that has the kit).
- RimWorldForge: `git -C mcp\RimWorldForge pull`, reinstall with pip, rebuild the Blood library if you use it, then `kit.py --refresh` (its skill may have changed). Rebuild the Def index with `mcp\RimWorldForge\.venv\Scripts\rwforge index`.
- DecompilerServer, GABS, RimBridgeServer: replace the folders with the new release from the sources in [Tool sources](#tool-sources).
