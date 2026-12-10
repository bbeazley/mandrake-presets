# mandrake-presets

Community visual presets for **Myth II: Soulblighter** and **Myth: The Fallen Lords** plugins running in **Mandrake** (<https://github.com/bbeazley/mandrake-presets>).

A single declarative TOML preset lets a mapmaker tune Mandrake's ambient/night lighting, height fog, enhanced water, and projectile/lightning lighting & FX for their plugin without re-uploading plugin tag archives.

## How Players Use Presets

Mandrake itself stays **100% offline** at map load. Players opt in through the **Mandrake Launcher**:

1. Open the Mandrake Launcher and switch to the **Plugins** tab.
2. Click **Sync plugin presets**.
3. The launcher fetches `index.json` once from GitHub Pages, matches installed Myth II and TFL plugins by 32-bit plugin header checksum or plugin name, verifies each downloaded file's SHA-256 digest, and writes matched presets into `<config_dir>/presets/synced/`.

Local user settings always win over synced presets. Re-syncing never touches user-authored files in `<config_dir>/presets/`, `<config_dir>/lighting/`, `mandrake.toml`, or `<game_dir>/plugins/`.

### Precedence Order (Lowest → Highest)

1. Built-in heuristics (projectile lighting)
2. Shipped defaults (`mandrake.default.toml`)
3. Synced community presets (`<config_dir>/presets/synced/*.toml`)
4. Plugin-bundled sidecars (`<game_dir>/plugins/<plugin>.preset.toml`, `*.lighting.toml`, `plugins/presets/*.toml`, `plugins/lighting/*.toml`)
5. User local sidecars (`<config_dir>/presets/*.toml`, `<config_dir>/lighting/*.toml`)
6. User `mandrake.toml`
7. Command-line flags

Higher layers merge field-by-field, so a player tweaking a single setting in `mandrake.toml` keeps the rest of the preset intact.

---

## Authoring a Plugin Preset

Table paths match `mandrake.toml` 1:1. The fastest workflow is:

1. Run your plugin in Mandrake with `--lighting on`, `--fog on`, `--water enhanced`, and/or `--fire enhanced`.
2. Tune `[lighting]`, `[fog]`, `[water]`, and `[projectile_lighting]` in your local `mandrake.toml` (lighting, fog, and projectile lighting hot-reload when you save; water reloads on map load).
3. Copy those tables into a new preset file and add the top-level header (`schema_version`, `plugin`/`plugins`/`checksums`, `game`, and `[meta]`).

### Local Testing

Drop your preset file into your local user presets folder to test it immediately without syncing:

- **Linux**: `~/.config/mandrake/presets/<my-plugin>.toml` (or beside the portable `mandrake` executable if writable)
- **macOS**: `~/Library/Application Support/mandrake/presets/<my-plugin>.toml`
- **Windows**: `%APPDATA%\mandrake\presets\<my-plugin>.toml`

You can also test a local static mirror with the launcher by setting `MANDRAKE_PRESETS_URL=http://127.0.0.1:8000` after running `python3 scripts/build_index.py --out _site/index.json` and serving `_site/`.

### Local Validation

Before opening a pull request, run both validators:

```bash
# 1. Validate with Mandrake's built-in strict parser (exact runtime parity)
mandrake --check-preset --strict presets/myth2/my-plugin.toml

# 2. Validate a single file with the registry script (Python 3.11+, zero pip deps)
python3 scripts/build_index.py --check-file presets/myth2/my-plugin.toml

# 3. Validate the whole repository (schema, sizes, filenames, and cross-file collisions)
python3 scripts/build_index.py --check --no-compare
```

---

## Submitting a Pull Request

1. Fork <https://github.com/bbeazley/mandrake-presets> and add your preset under:
   - `presets/myth2/<slug>.toml` for Myth II plugins
   - `presets/tfl/<slug>.toml` for Myth: The Fallen Lords plugins
2. Follow the filename rules:
   - Lowercase ASCII letters, digits, hyphens, or underscores only: `^[a-z0-9][a-z0-9_-]*\.toml$`
   - No nested subdirectories inside `presets/myth2/` or `presets/tfl/`.
   - File size must be **256 KiB (262,144 bytes) or less**, encoded as UTF-8.
3. Follow strict registry schema rules:
   - Include `schema_version = 1`.
   - Include `[meta]` with a non-empty `author`.
   - Include at least one targeting key: `plugin`, `plugins`, or `checksums` (32-bit plugin header checksums in hex, e.g. `["0x1a2b3c4d"]`; visible in the launcher's Plugins inspector).
   - If you set `game`, it must match the folder (`"myth2"` or `"tfl"`).
   - Use full table paths (`[lighting.map.<mesh>]`, `[fog.map.<mesh>]`, `[water.map.<mesh>]`, `[projectile_lighting.proj.<tag>]`). Legacy `.lighting.toml` shorthand tables (`[map]`, `[proj]`, `[ligh]`, `[tfl]`) are rejected in this repository so every entry stays uniform.
   - No two presets in the same game may claim the same checksum. If two presets in the same game share a plugin name/stem (for example, a remake and an original), both must specify distinct `checksums` to disambiguate them.
4. Run `python3 scripts/build_index.py --check --no-compare` and open a pull request against `main`.

See the starter presets and copyable example templates:
- Starter presets:
  - [presets/myth2/tarn.toml](presets/myth2/tarn.toml)
  - [presets/myth2/the-seventh-god.toml](presets/myth2/the-seventh-god.toml)
- Example templates (not published in `index.json`):
  - [examples/myth2-example.toml](examples/myth2-example.toml)
  - [examples/tfl-example.toml](examples/tfl-example.toml)

---

## Schema Reference (`schema_version = 1`)

### Top-Level Header

```toml
schema_version = 1

# Target by plugin name (case-insensitive full name or non-numeric stem)
plugin = "The Seventh God"
# Or multiple names:
# plugins = ["The Seventh God", "TSG Patch"]

# Optional 32-bit plugin header checksums (normalized to lowercase 0xXXXXXXXX)
checksums = ["0x1a2b3c4d"]

# Optional game scope ("myth2" or "tfl"; must match presets/<game>/)
game = "myth2"

[meta]
author = "Mapmaker Name"                                # required
notes = "Short summary shown in the launcher inspector" # optional
homepage = "https://..."                                # optional
version = "1.0"                                         # optional
```

### `[lighting]` — Ambient, Night & Directional Sun Lighting

Maps without a `[lighting]` table keep Bungie's baked daytime lighting.

- `[lighting]` or `[lighting.default]`: optional plugin-wide default
- `[lighting.map.<mesh>]`: Myth II 4-character mesh tag (or TFL if `game = "tfl"`)
- `[lighting.tfl.map.<mesh>]`: explicit TFL 4-character mesh tag

| Key | Type & Range | Description |
|---|---|---|
| `darkness` | float `0.0..=1.0` | How strongly real-time lighting dims baked lighting |
| `ambient_color` | `[r, g, b]`, each `0.0..=1.0` | Night/overcast ambient tint |
| `light_intensity` | float `>= 0.0` | Multiplier for dynamic point lights on this map |
| `sun_elevation` | float `3.0..=89.0` | Sun angle in degrees above horizon (lower = longer shadows; default `25.0`) |
| `sun_azimuth` | float `-360.0..=360.0` | Sun compass angle in degrees (default `-134.3`, same convention as water `light_fallback`) |
| `sun_color` | `[r, g, b]`, each `0.0..=1.0` | Directional sunlight tint (default `[1.0, 0.85, 0.65]`) |
| `sun_intensity` | float `0.0..=3.0` | Directional sunlight boost on lit surfaces (default `0.0`) |
| `sun_shadow_strength` | float `0.0..=1.0` | Cast shadow darkening factor (default `0.0`) |

Directional sun and cast shadows are inactive unless `sun_intensity > 0.0` or `sun_shadow_strength > 0.0` (and `--lighting` is not `off`).

### `[fog]` — Height Fog (`--fog on`)

- `[fog.default]`: optional plugin-wide default (`color` is not allowed here)
- `[fog.map.<mesh>]`: Myth II 4-character mesh tag (or TFL if `game = "tfl"`)
- `[fog.tfl.map.<mesh>]`: explicit TFL 4-character mesh tag

| Key | Type & Range | Description |
|---|---|---|
| `opacity` | float `0.0..<1.0` | Vertical fog opacity at base height |
| `falloff` | float `> 0.0` | Height over which fog thins, as a share of map relief |
| `base` | finite float | Fog base height in cells above lowest ground |
| `color` | `[r, g, b]`, each `0.0..=1.0` | Fog tint (per-map tables only) |
| `patchiness` | float `0.0..=1.0` | Patch contrast (`0` = uniform, `1` = clear gaps) |
| `patch_size` | float `> 0.0` | Fog patch diameter in cells |
| `speed` | finite float | Drift speed in cells per second |
| `coverage` | float `0.0..=1.0` | Share of ground covered by fog patches |
| `softness` | float `(0.0, 1.0]` | Patch edge softness (`0.1` = sharp banks, `0.5` = wisps) |

### `[water]` — Enhanced Water (`--water enhanced`)

- `[water]`: optional plugin-wide defaults
- `[water.map.<mesh>]`: Myth II 4-character mesh tag (or TFL if `game = "tfl"`)
- `[water.tfl.map.<mesh>]`: explicit TFL 4-character mesh tag

Common settings (all keys from `mandrake.default.toml` `[water]` are supported):

| Key | Type & Range | Description |
|---|---|---|
| `color_mode` | `"map"` or `"color"` | Sample painted water color or use fixed `water_color` |
| `water_color` | `[r, g, b]`, each `0.0..=1.0` | Fixed water color / scatter tint |
| `color_scale`, `color_radius` | finite float | Map color sampling scale and cell radius |
| `physical`, `scatter_tint`, `refraction`, `ripples`, `wind_ripples`, `gusts`, `shelter`, `river_bed`, `wet_sand` | bool | Feature toggles |
| `pure_absorption`, `dissolved_absorption`, `absorption` | `[r, g, b]`, each `>= 0.0` | Per-channel optical absorption (e.g. peat tannins) |
| `turbidity`, `turbidity_absorption`, `backscatter_ratio` | finite float | Suspended-particle scattering and backscatter |
| `specular`, `shininess`, `sheen_tint`, `glint_sparkle` | finite float | Specular sun glint and sparkle controls |
| `light_fallback` | `"off"` or `[elevation, azimuth]` | Fallback sun direction when map shading fit is weak |
| `light_direction` | `[x, y, z]` finite float | Explicit light direction override in render space |

### `[projectile_lighting]` — Projectile & Lightning Lights + FX

Keyed by 4-character ASCII `proj` or `ligh` tag ID (quote tags containing special characters such as `"en#1"`):

- `[projectile_lighting.proj.<tag>]` / `[projectile_lighting.ligh.<tag>]`
- `[projectile_lighting.tfl.proj.<tag>]` / `[projectile_lighting.tfl.ligh.<tag>]`

| Key | Type & Range | Description |
|---|---|---|
| `enabled` | bool | Set `false` to suppress lighting and HDR glow (including heuristics) |
| `color` | `[r, g, b]`, each `0.0..=1.0` | Flight/beam light color |
| `radius` | float `>= 0.0` | Light radius in cells (`0` disables flight light) |
| `intensity` | finite float | Night light intensity (negative values create subtractive void/darkness lights) |
| `daytime_intensity` | finite float | Daytime bounce intensity override (defaults to `intensity * 0.25`) |
| `flicker` | float `0.0..=1.0` | Flicker amplitude |
| `glow` | `"none"`, `"fire"`, `"magic"`, `"lightning"` | HDR bloom style under `--fire enhanced` |
| `spark_style` | `"none"`, `"fire"`, `"electric"`, `"arcane"` | In-flight / beam spark particle style |
| `blast_color` | `[r, g, b]`, each `0.0..=1.0` | Detonation flash color |
| `blast_radius` | float `>= 0.0` | Detonation light radius in cells |
| `blast_intensity` | finite float | Detonation light intensity |
| `blast_lifetime` | float `> 0.0` | Detonation flash duration in seconds |
| `blast_sparks` | bool | Enable detonation sparks |
| `blast_spark_style` | `"none"`, `"fire"`, `"electric"`, `"arcane"` | Detonation spark particle style |
| `blast_shockwave` | bool | Enable radial refractive shockwave ring |
| `shockwave_radius` | float `>= 0.0` | Shockwave radius in cells |
| `shockwave_strength` | float `>= 0.0` | Shockwave distortion strength in pixels |
| `blast_ambient_darkness` | float `0.0..=1.0` | Transient global ambient darkening pulse (`0` disables) |
| `blast_ambient_color` | `[r, g, b]`, each `0.0..=1.0` | Ambient pulse tint |
| `blast_ambient_lifetime` | float `> 0.0` | Ambient pulse duration in seconds |

---

## Repository Structure & Publishing

```text
mandrake-presets/
├── README.md
├── examples/
│   ├── myth2-example.toml
│   └── tfl-example.toml
├── presets/
│   ├── myth2/
│   │   ├── tarn.toml
│   │   └── the-seventh-god.toml
│   └── tfl/
│       └── .gitkeep
├── scripts/
│   └── build_index.py
├── tests/
│   └── test_build_index.py
└── .github/
    └── workflows/
        ├── validate-pr.yml
        └── publish-index.yml
```

- **`validate-pr.yml`** runs on every pull request and push to `main`: executes unit tests, validates every preset via `scripts/build_index.py --check --no-compare`, validates `examples/*.toml` via `scripts/build_index.py --strict-warnings --check-file`, dry-runs `index.json` generation, and optionally runs `mandrake --check-preset --strict` when repository variable `MANDRAKE_CHECK_PRESET_URL` is configured.
- **`publish-index.yml`** runs on pushes to `main` (and manual `workflow_dispatch`): generates `_site/index.json`, copies `presets/` into `_site/presets/`, and deploys the static site to GitHub Pages.
