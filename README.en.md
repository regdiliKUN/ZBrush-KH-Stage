[简体中文](README.md) | **English** | [日本語](README.ja.md)

# KH Stage 0.3 · ZBrush Two-Stage Switching Plugin

Sets up **two spatial positions, Home and Target,** for a source SubTool and its accessories in the same Tool, switches the whole group between them and lets you keep sculpting. Both stages share the same current sculpt.

It first captures two real meshes of the source and fits the translation, rotation and uniform-scale relation between them; this relation is then applied to the current mesh. Suited to fixed-topology work where you need to switch between two poses/placements.

**[Download the full Windows x64 installer package](https://github.com/regdiliKUN/ZBrush-KH-Stage/releases/download/v0.3/KHStage_0.3_Windows_x64.zip)** · [Release page and checksums](https://github.com/regdiliKUN/ZBrush-KH-Stage/releases/tag/v0.3) · [Full user guide (Chinese)](docs/使用说明.md)

The current acceptance environment is **Windows x64 + ZBrush 2025.0.1**, using the `stage_fixture` test Tool. Other ZBrush versions and complex real character assets are not part of this acceptance. L1/L2 masks have a native subdivision-propagation limit; see below.

## Installation

1. Download **`KHStage_0.3_Windows_x64.zip`** from the Release and unzip it. The `Source code (zip)` / `Source code (tar.gz)` that GitHub generates automatically are development sources and cannot be used as the full installer package.
2. Save your Tool and quit ZBrush.
3. From the unzipped `KHStage_0.3/ZStartup/ZPlugs64/`, copy these three items together into `ZStartup/ZPlugs64/` in the ZBrush installation folder:

   ```text
   KHStage.zsc
   KHStage.txt
   KHStageData/       ← the whole folder, keep the empty io/ folder
   ```

4. Start ZBrush and open **`ZPlugin > KH Stage 0.3`**.

The package bundles Python 3.12.16 x64 and NumPy 2.3.5, so no separate Python install is needed; .NET Framework 4.x is required. The current user must be able to write to `KHStageData`, where the program stores group state, transactions and whole-Tool recovery backups. Before upgrading, back up all existing `KHStageData` user data.

## First real use

For example, with a main body called `Body` and an accessory called `Accessory`:

1. Open the Tool, show all points, and give every participating SubTool a unique ASCII name (1–80 characters). Save the original ZTL first.
2. Select `Body` and press **`New Group` → `Capture Home`** to record the current position as Home.
3. Only translate, rotate or uniformly scale `Body` into the other position, then press **`Capture Target`**. Between the two captures, do not sculpt, mirror, scale non-uniformly, shear or change topology.
4. Select `Accessory`. If it is currently at Home press **`Register in Home`**; if at Target press **`Register in Target`**. Register other accessories one by one; each group holds at most 32 members, including the automatically registered source.
5. To move the whole group to Target: **`Prepare Target` → `Import + Verify` → `Status`**. To Home: **`Prepare Home` → `Import + Verify` → `Status`**.
6. Once it succeeds with `pending 0`, keep sculpting. Switch later with the same two steps; new sculpting done at either stage is kept with the current mesh.

Between Prepare and Import, do not change Tool, switch members or edit meshes. Throughout use, keep point count, point order, topology, member names and identities. The source reference mesh needs enough 3D shape; it cannot be coplanar or degenerate.

## Button quick reference

| Button | Purpose |
|---|---|
| `New Group` | Creates an empty group; Capture Home then registers the selected SubTool as the source |
| `Open Group` | Opens a `group_N.zvr` from this installation's data folder |
| `Capture Home` / `Capture Target` | Captures the source's two meshes and freezes the two-stage relation |
| `Register in Home` / `Register in Target` | Registers an accessory by its real current position |
| `Prepare Home` / `Prepare Target` | Saves a backup of the whole Tool and generates the conversion for the whole group |
| `Import + Verify` | Imports and re-exports to verify; commits the stage on success |
| `Status` | Shows the source stage, number of registered members and pending |
| `Recover Backup` | Loads the whole-Tool ZTL from before Prepare and verifies the recovery |

## Saving, failure and recovery

Save the current Tool's ZTL and at the same time back up **the whole `KHStageData`**. After loading the same Tool again, use `Open Group` to pick `group_N.zvr` in the current installation folder, then check `Status` first. Don't copy just a single ZVR; existing groups contain absolute paths, and moving across folders or machines has not been verified.

On failure, interruption or pending, press `Status` first, then `Recover Backup`. Recovery returns **the whole Tool** to before Prepare, including unregistered members, and rolls back changes made after Prepare; pending is cleared only after verification passes. Do not delete pending or backup files by hand.

## Scope and acceptance

- Uses independent mesh capture and matrix transforms; it does not call the native Stager and does not read live Gizmo values. It is a separate project from [ZBrush-StageKeep](https://github.com/regdiliKUN/ZBrush-StageKeep).
- Fixed topology throughout; continuing with the original group relation after Mirror, DynaMesh, ZRemesher, non-uniform scaling or shearing is not supported.
- 50 real-machine kernel round trips on the fixture, new sculpting at both stages and whole-Tool recovery after failure are recorded. Kernel script tests and real button tests are listed separately.
- **L3 fixture mask test passed; L1/L2 are not guaranteed to be kept point for point.** Native subdivision switching itself propagates masks to lower levels, so this version should not be read as keeping masks on all three levels.
- `Register in Target` is implemented, but it did not get a separate physical button test in this round.

See the [acceptance record](docs/验收记录.md) (Chinese) for concrete values, evidence types and uncovered areas. Raw fixtures, group data, transaction OBJ/ZTL and user assets are not in the source repository.

## Source and build

`src/ZStartup/ZPlugs64/` keeps the plugin folder structure and contains the front-end ZScript, the Python back end and the x64 C# Worker source. Runtime and compiled outputs are provided via the Release.

The public Worker source has the development machine's absolute Python fallback path removed and only looks for the bundled relative path `../python/python.exe`; the other three sources are byte-identical to the acceptance package. **The v0.3 full installer ZIP keeps the accepted original bytes; it was not repackaged with the cleaned Worker.** See [build and release notes](docs/构建与发布.md) (Chinese) and [source provenance](docs/source-provenance.json).

## License

Own code is under the [GNU AGPL-3.0 License](LICENSE), which also covers own code in the v0.3 installer ZIP. Python, NumPy and their dependencies keep their original licenses; see the [third-party license index](docs/第三方许可证.md). The ZBrush host program is not included.
