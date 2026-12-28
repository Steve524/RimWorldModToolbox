# RimWorld Mod Toolbox

A repeatable **AI agent team for RimWorld modding**. Open any mod folder in your AI coding harness, type `/rimworld-team <what you want>`, and a team of roles takes it from spec to tested build:

- a **Producer** that plans and runs the gates
- a **Librarian** that proves every Def field and C# member against your installed game
- **Builders** working in separate lanes
- independent **Reviewers**
- one **QA** that drives the live game
- **specialists** (systems & balance, content & quests, writing, UI, art, sound, compatibility & saves, framework API, Multiplayer sync), pulled in automatically when the task needs them

It works for new mods and existing ones. It is built on three open-source MCP servers: [RimWorldForge](https://github.com/Steve524/RimWorldForge) (Defs and validation), [DecompilerServer](https://github.com/Steve524/DecompilerServer) (the game's C#), and [GABS](https://github.com/Steve524/GABS) + [RimBridgeServer](https://github.com/Steve524/RimBridgeServer) (the live game). All four are Steven's forks of the upstream originals; see [Tool sources](docs/install.md#tool-sources).

```
/rimworld-team add a hotkey that opens and closes all doors
```

## Quick start

1. Clone it somewhere outside RimWorld's `Mods` folder: `git clone https://github.com/Steve524/RimWorldModToolbox` and `cd RimWorldModToolbox`.
2. Install the prerequisites and the three MCP servers: [docs/install.md](docs/install.md).
3. Check everything: `python kit.py --doctor`
4. Add the kit to your mods: `python kit.py MyMod`, or `python kit.py --new MyNewMod` for a new one.
5. Open `<RimWorld>\Mods\MyMod` as the project in your harness, and run `/rimworld-team <task>`.

## What `kit.py` does

It puts the skills (`rimworld-team`, `rimworld-forge`) and the MCP server config into each mod folder, in the format every harness reads:

| Harness | Kit tested (skills + MCP servers load) |
|---|---|
| [T3 Code](https://github.com/pingdotgg/t3code) (recommended: it can run each role on a different provider) | yes, plus full team runs |
| Claude Code | yes |
| Codex | yes |
| OpenCode | yes |
| Antigravity | yes |
| Muse Code | yes |
| Cursor | config written, untested |

Skills and MCP config stay in the mod folder. The only global change is a trust entry for each mod folder in Codex, Muse and the Antigravity CLI (they ignore project config otherwise; skip with `--no-trust`). The kit files are added to the mod's local git exclude, so they're never committed. See [docs/harness-setup.md](docs/harness-setup.md).

## How the team works

Nine gated steps: intake → triage → roster → recon → **your approval** → build → review rounds → live-game QA → **your sign-off**. Every fact cites a tool call. Review and QA run against the same file hashes, so nothing untested ships. Your mod list and saves are backed up and restored around every test. See [docs/how-it-works.md](docs/how-it-works.md).

Pick models per role in [`team/roster.yaml`](team/roster.yaml). It defaults to your main model.

## Layout

| Path | What |
|---|---|
| `kit.py` | Installs and refreshes the kit; `--doctor` checks your setup |
| `kit/` | Per-harness config templates |
| `team/` | The workflow: `SKILL.md`, `WORKFLOW.md`, `BRIEF.md`, `roster.yaml`, `roles/`, `snapshot.py` (`snapshot.ps1` wraps it) |
| `knowledge/` | Shared, version-scoped vanilla RimWorld notes checked before decompiling |
| `templates/` | A new-mod template, and an example `Mods\AGENTS.md` for your core mods |
| `docs/` | Install, how it works, harness setup, RimWorld findings, research, design history |
| `mcp/` | Where you install the MCP servers (not in git) |

## Requirements and limits

- Windows (or [Linux, code only](docs/install.md#linux-code-only)), Steam RimWorld 1.7 (stable, Waylith engine). `rw_doctor` reports the installed build. RimBridgeServer 2.8.1+ supports 1.7, so in-game QA works.
- Recommended: ripgrep, for much faster file search. `winget install BurntSushi.ripgrep.MSVC`
- Python 3.11+, Git, .NET 10 runtime, and .NET SDK for C# mods.
- Multiplayer is checked statically. Runtime MP tests need extra setup ([docs/rimworld-findings.md](docs/rimworld-findings.md)).
- Publishing: a Workshop upload ships the whole folder, so publish from a clean copy (`python team\snapshot.py -Mod <mod> -Copy <folder>`).

## License

MIT, see [LICENSE](LICENSE). The MCP servers and RimBridgeServer are separate projects under their own (MIT) licenses, and are not included here.
