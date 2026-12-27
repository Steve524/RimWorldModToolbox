# How the team works

`/rimworld-team <task>` starts the **Producer** (the main thread). It runs a fixed, repeatable sequence of gates and delegates every role with a self-contained brief. The full procedure is `team\WORKFLOW.md`; this is the overview.

## The flow

| # | Step | Who | Gate |
|---|---|---|---|
| 1 | Intake: read `AGENTS.md` files, `rw_doctor`, rebuild the Def index, baseline the mod | Producer | Goal, version, baseline recorded |
| 2 | Triage: task type, category hint, specialists by trigger | Producer | Each pick has a reason |
| 3 | Resolve the roster (`team\roster.yaml`) against the harness's models | Producer | Every role has a model, or stop |
| 4 | Recon: facts with tool evidence, specialist drafts. Bug fix: QA builds a failing repro first | Librarian, specialists, QA | `refs.md` all proven / repro is red |
| 5 | Spec, approved by you | Producer + you | **Your yes** |
| 6 | Build in disjoint lanes, then validate and hash the candidate | Builders | Compiles, validates, `hashes.txt` |
| 7 | Review rounds: fresh independent reviewers, findings ledger, fix loop | Reviewer(s) | Every reviewer approves this exact candidate |
| 8 | QA in the live game, against the same hashes, then restore your player data | QA (the only game driver) | Test steps pass with evidence |
| 9 | Style, loudness and feel sign-off when Art, Sound or UI/UX ran; report | You | **Your yes** |

## Roles

**Core (every task):** Producer (main thread), Librarian, Builder, Reviewer, QA.

**Specialists (pulled in by trigger, never by hand):**

| Specialist | Trigger |
|---|---|
| Systems & Balance | A new or changed system or mechanic; any numbers (balance-checked against vanilla) |
| Content & Quest | New items, animals, factions, research; incidents, quests, events |
| Writer & Strings | Player-visible text |
| UI/UX | Gizmos, windows, settings, hotkeys |
| Art | Textures, `graphicData`, icons |
| Sound | `SoundDef`, `SongDef`, sound files |
| Compat & Save | PatchOperations, dependencies, renames, `ExposeData`, ports |
| Framework/API | Other mods consume this one |
| MP sync | C# that changes game state, when Multiplayer matters |

Each role file lists its owned files, the exact MCP tools it may call, the skills it uses, its steps, and its reply format.

## Rules that make it repeatable

- **One writer per file.** Builders get disjoint globs. At most one C# lane.
- **One driver per game.** Only QA touches a live game. A second QA needs its own test copy of the game, and two games at once is the limit.
- **Evidence, not claims.** Every fact cites a tool call. Every gate links its evidence.
- **Independent review.** Fresh reviewer each round, never the builder.
- **Frozen candidate.** Review and QA test the same file hashes. Any change after review goes back to review.
- **Your data is safe.** Player-data writes need your consent, and QA restores your mod list and saves afterwards. Nothing is deleted: old files move to `backups\`.

## Two live tests at once

A test copy is a second full game folder with its own mods, profile and saves. Yours stays free for playing and for the final look.

```
python team\game_copy.py second --mod MyMod --ref my-branch --mods Harmony RimBridgeServer 1234567890
python team\game_copy.py second            refresh it after a game update or a mod change
python team\game_copy.py second --check    what is wrong with it, if anything
```

- `--mods` takes folder names from `Mods` and Workshop numbers, in load order. Dependencies are not added for you.
- The mod under test must be a git repo. If its DLL isn't committed, build it inside the copy.
- Mods are real copies, never links. Don't edit them there: a refresh overwrites them. It stops if the mod under test has uncommitted changes.
- Speed tests and real mouse clicks still need the PC alone.
- Nothing is ever deleted. To drop a copy, close its game, remove its folder in `game-copies\` and its entry in GABS's `config.json`, then run `git worktree prune` in the mod.

## Files

| Path | What |
|---|---|
| `team\SKILL.md` | Skill source (rendered into each mod by `kit.py`) |
| `team\WORKFLOW.md` | The Producer's procedure |
| `team\BRIEF.md` | The brief every delegate gets |
| `team\roster.yaml` | Who runs each role |
| `team\roles\` | One file per role |
| `team\snapshot.py` | Baseline copy, hashes, change check, flat Forge workspace (`snapshot.ps1` wraps it) |
| `team\game_copy.py` | Makes, refreshes and checks a test copy of the game, so two live tests can run at once |
| `game-copies\` | Those copies (not in git, over 1 GB each) |
| `knowledge\` | Shared, version-scoped vanilla RimWorld notes checked before decompiling |
| `team\runs\` | One folder per task (spec, ledger, baselines, delegate scratch) |
