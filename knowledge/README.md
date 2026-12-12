# Shared RimWorld Knowledge Library

Reusable, tool-verified vanilla RimWorld facts shared across all mod projects and all six harnesses.

## Why this exists

Agents across threads and projects repeatedly decompile the same vanilla classes. Checking here first avoids redundant `get_decompiled_source` calls and cuts token cost without sacrificing accuracy.

## Rules

1. **Version-scoped.** Every note lives under `knowledge/<major.minor>/` (e.g. `knowledge/1.7/`). Never trust a note from another major version without re-verifying against the installed game.
2. **Evidence required.** Every claim must name the RimWorld build (`Version.txt` / `rw_doctor`) and how it was verified: exact Decompiler `memberId`/tool call, Forge `defName`, or concrete on-disk/build observation (e.g. game-root DLL layout or live loading check).
3. **Vanilla and public frameworks only.** Never put mod-specific lore, design plans, personal paths, or machine-specific mod lists here.
4. **Who writes it.** In `/rimworld-team`, Librarians suggest reusable vanilla entries in their reply (`KNOWLEDGE:`), the Producer stages them in `RUN\knowledge.md` (preserving the run's write rule), and they are promoted here at step 9 with user approval. Outside team runs, any agent may add verified vanilla notes.
5. **Re-verify when unsure.** Saving tokens is worthless if a stale note causes a bug. If a method body or edge case matters, verify with `get_member_signature`, `get_source_slice`, or `get_decompiled_source`.
