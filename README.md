# cp77-modding-tools

Small, dependency-free tools for Cyberpunk 2077 modders.

| Tool | What it does | Needs |
|------|--------------|-------|
| [`crashdump/cp77_crashdump.py`](crashdump/cp77_crashdump.py) | Reads the game's crash dump and tells you which DLL/ASI crashed and which mods were on the crashing stack | Python 3.8+ |
| [`refit/refit_to_body.py`](refit/refit_to_body.py) | Refits a garment mesh to any reshaped body (custom body mods), keeping weights, UVs and normals | Blender 3.6 / 4.x |

## Crash dump reader

When the game crashes, the crash reporter saves a dump in
`%LOCALAPPDATA%\REDEngine\ReportQueue\<date folder>\Cyberpunk2077.dmp`.

```
python crashdump/cp77_crashdump.py "%LOCALAPPDATA%\REDEngine\ReportQueue\<folder>\Cyberpunk2077.dmp"
```

Example output:

```
== Cyberpunk2077.dmp
  name:       ACCESS_VIOLATION
  code:       0xC0000005
  crashed_in: ArchiveXL.dll+0x1176c9
  access:     read at 0x3f800000
  modules on the crashing stack (top first):
    Cyberpunk2077.exe
    Codeware.dll
    cyber_engine_tweaks.asi
```

`crashed_in` is where the crash happened; a framework DLL there often means a
mod *using* that framework fed it bad data, so check the stack list and your
most recently installed mods too. `--json` prints machine-readable output.
It works on any 64-bit Windows minidump, not only Cyberpunk's.

## Garment refit

You have: the base body the garment was made for, your new body shape, and the
garment, all as GLB (exported with WolvenKit or the Cyberpunk Blender IO Suite).

```
blender --background --factory-startup --python refit/refit_to_body.py -- ^
    garment.glb base_body.glb target_body.glb out.glb --sigma 0.06 --offset 0.004 --smooth 4
```

- `--sigma`: how far from the body the change still reaches (metres).
- `--offset`: minimum gap kept over the new body, against clipping (metres).
- `--smooth`: smoothing passes on the movement (0 = off).

The garment follows how the body moved near it, then any vertex still inside
the new body is pushed out along the body normal. Weights are limited to 4 bones
per vertex (the game's limit) and renormalised; shape keys are removed. Custom
normals are not recalculated (recalculating them makes flat shading and
inflates the vertex count on import). Import the result back over the original
mesh in WolvenKit.

Limits: it moves vertices only, so very large changes can stretch UVs, and
layered garments (jacket over shirt) should be refit inner layer first and then
used as part of the "body" for the outer one.

## Tests

```
python crashdump/test_cp77_crashdump.py
blender --background --factory-startup --python-exit-code 1 --python refit/test_refit_to_body.py
```

Both print `ok`. They build their own synthetic data; no game files needed.

## License

MIT, see [LICENSE](LICENSE).
