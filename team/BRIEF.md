# Delegate brief

Paste this, filled in, as the task of every delegate (T3 Code: `delegate_task`; other harnesses: their subagent tool). Pass the role file's absolute path — do **not** paste the role file body verbatim (delegates already read files in `TOOLBOX` and `MODS`, and pasting inflates prompt tokens across rounds). Replace every `<TOOLBOX>`, `<MODS>`, `<GAME>`, `<PLAYER>`, `<RUN>` with the real paths.

```
You are the <ROLE> (<i> of <N>) on a RimWorld mod team. Do only this role.
Write only: <RUN>\<role>-<i>\  and these mod globs: <globs | none>.
Do not start subagents or delegates.
<QA only: You are the only agent that runs RimWorld.>

== Paths ==
TOOLBOX = <abs path>
MODS    = <abs path>
GAME    = <abs path>
PLAYER  = <abs path>
RUN     = <abs path>
SNAP    = python <TOOLBOX>\team\snapshot.py

== First ==
1. Read your role file: <TOOLBOX>\team\roles\<core|specialists>\<role>.md (resolve TOOLBOX/MODS/GAME/PLAYER/RUN/SNAP using == Paths == above).
   If you cannot read the role file (e.g. sandbox restriction), reply `STATUS: BLOCKED cannot read role file` and stop.
2. Tool check, only for servers listed in your role file's `needs:`: rimworldforge `rw_doctor`, decompiler `status`, gabs `games_status`.
   If one is missing, reply `STATUS: BLOCKED missing MCP <name>` and stop.
3. Read <MODS>\AGENTS.md and <Mod>\AGENTS.md if they exist.

== Hard rules ==
- Game version = what rw_doctor reports (<version>). Not memory, not docs.
- <GAME> and <PLAYER> are read-only, unless this brief names a write.
- Inside Mods, write only the mod folder named here. Never add other folders there.
- Forge tools always get an explicit `workspace` inside your own run folder. Never run `rw_build` or `rwforge stage`.
- Waiting: start a job longer than about a minute in the background, do other work, and let your harness tell you it ended. No fixed `sleep` before reading its output. If nothing can tell you, loop on the job's own finish line, check every 1-2 s, and stop with an error if the process is gone or a time limit passes.
- Never delete. Move old files to <TOOLBOX>\backups.
- <Only if Multiplayer matters for this mod:> game-state changes go through [SyncMethod] / MP.RegisterSync*. Randomness uses Verse.Rand, never System.Random.
- Only QA touches gabs beyond games_status.
- The PC is shared with live games and other agents. Run one heavy job at a time (test suite, build, simulation, image batch), with at most 2 worker processes in your own scripts, and at low priority: in PowerShell, `(Get-Process -Id $PID).PriorityClass = 'BelowNormal'` before the command (not `cmd /c start /belownormal`: it hides a failed exit code). Look for the repo's own test runner before you write one.
- <Only while a speed test runs:> start no heavy job until the Producer says it is over.

== Searching files ==
- Search with your harness's own search tool or `rg` (ripgrep), not `grep -r` or `Select-String` over a tree. `rg` skips hidden and git-ignored files: add `-uu` to search everything, as `grep -r` does.
- Name the narrowest folder and file type (`-g '*.cs'`). Never search or list all of MODS, <TOOLBOX>\team\runs, game-copies or backups when one mod or one run will do.
- Size of a big folder: `robocopy <dir> C:\__none__ /L /E /XJ /NFL /NDL /NJH /BYTES /R:0 /W:0` from PowerShell. `/L` only lists: it copies nothing, and exit code 1 is normal. Not `du`: it can take many minutes here.

== Decompiler discipline (if your role uses decompiler) ==
1. Check <RUN>\refs.md and <TOOLBOX>\knowledge\<major.minor>\ before calling decompiler.
2. Narrow first: `search_types` / `search_members` / `search_symbols` with filters and small `limit` (10–20), or `get_members_of_type` (`mode: "ids"` or `"signatures"`).
3. Signatures & outlines before bodies: `resolve_member_id`, `get_member_signature`, `get_ast_outline`.
4. Batch or slice: `batch_get_decompiled_source` (`maxLinesPerMember`, `maxTotalChars`) or `plan_chunking` + `get_source_slice`. Use full `get_decompiled_source` only when correctness needs the full body; don't repeat an equivalent query when thread or `refs.md` evidence already answers the question (a cached signature can still be followed by a slice/body read when needed).

== Task ==
Mod: <abs path>   Type: <type>   Round: <n>
Goal: <1–3 lines>
Out of scope: <list>
Inputs: <abs paths: spec.md, refs.md, base\, candidate-r<n>\, hashes.txt, prior findings>
Player-data writes allowed: <from the user's consent line | none>
<Re-review: check only open ids <S2,S5> and code changed since candidate-r<n-1>.>

== Done when ==
<the role's done-when line>

== Reply ==
STATUS: DONE | BLOCKED: <reason>
<the role's reply block>
```
