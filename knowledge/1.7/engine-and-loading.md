# RimWorld 1.7 Engine, Build & Mod Loading

- **Verified against:** RimWorld `1.7.5028 rev893` (`GAME\Version.txt`)

## Engine & C# build layout

- RimWorld 1.7 runs on Ludeon's **Waylith** engine (migrated off Unity; confirmed via game install layout in `GAME\`).
- Managed DLLs live directly in `GAME\` (`GAME\Assembly-CSharp.dll`, etc.); there is **no** `RimWorldWin64_Data\Managed\` folder (verified on disk in `1.7.5028 rev893`).
- C# mods target `net10.0` (verified against working 1.7 mod builds; 1.6 targeted `net472`).
- **Decompiler loading:** pass `gameDir` = `GAME` to `load_assembly`; if auto-detection fails, pass `assemblyPath` = `GAME\Assembly-CSharp.dll`.

## Mod discovery & loading

- Every top-level folder inside `MODS` is scanned as a mod, including dot-folders — proved via `decompiler` on `Verse.ModLister.RebuildModList` (`new DirectoryInfo(ModsFolderPath).GetDirectories()` -> `TryAddMod`, no filter; only top-level folders scanned).
- Workshop uploads ship the entire mod folder — proved via `decompiler` on `Verse.Steam.WorkshopItemHook.GetWorkshopUploadDirectory` (returns mod root with no exclusion filter).
- Defs load only from `Defs/` inside the active load folders — proved via `decompiler` on `Verse.ModContentPack.LoadDefs` (follows `LoadFolders.xml` `<v1.7>` when present).
- `defName` uniqueness is scoped per Def type (e.g. a `BiomeDef` and `FeatureDef` may share a `defName`; verified in live RimWorld loading).
- A running RimWorld process locks loaded mod DLLs on Windows; ask the user to close RimWorld before compiling C# (see `WORKFLOW.md` step 6).
