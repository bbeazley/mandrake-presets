from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import tempfile
import unittest

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import build_index  # noqa: E402


REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def write_preset(root: pathlib.Path, game: str, filename: str, content: str) -> pathlib.Path:
    dest = root / "presets" / game / filename
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf-8")
    return dest


VALID_MYTH2_PRESET = """\
schema_version = 1
plugin = "Test Night Mod"
checksums = ["AABB1122"]
game = "myth2"

[meta]
author = "Tester"
notes = "Dark night lighting"

[lighting.map.ab01]
darkness = 0.85
ambient_color = [0.35, 0.40, 0.55]
light_intensity = 0.75

[fog.default]
opacity = 0.25
falloff = 0.30

[fog.map.ab01]
color = [0.20, 0.25, 0.35]
opacity = 0.45

[water]
turbidity = 1.1
gusts = true

[water.map.ab01]
color_mode = "color"
water_color = [0.12, 0.18, 0.24]
light_fallback = "off"

[projectile_lighting.proj.fb01]
color = [1.0, 0.50, 0.15]
radius = 12.0
intensity = -1.5
daytime_intensity = 0.25
flicker = 0.2
glow = "fire"
spark_style = "fire"
blast_color = [1.0, 0.55, 0.15]
blast_radius = 14.0
blast_intensity = 4.0
blast_lifetime = 0.55
blast_sparks = true
blast_spark_style = "fire"
blast_shockwave = true
shockwave_radius = 10.0
shockwave_strength = 3.5
blast_ambient_darkness = 0.4
blast_ambient_color = [0.35, 0.45, 0.75]
blast_ambient_lifetime = 1.5

[projectile_lighting.ligh.li01]
color = [0.55, 0.85, 1.0]
radius = 13.5
intensity = 1.8
flicker = 0.35
glow = "lightning"
spark_style = "electric"
"""

VALID_TFL_PRESET = """\
schema_version = 1
plugins = ["TFL Winter Pack", "TFL Winter Patch"]
checksums = ["0x00FFaa11"]
game = "tfl"

[meta]
author = "TFL Author"
notes = "Snow mist and moonlight"

[lighting.tfl.map.03di]
darkness = 0.80
ambient_color = [0.55, 0.65, 0.85]

[fog.tfl.map.03di]
opacity = 0.18
falloff = 0.30
color = [0.80, 0.85, 0.92]

[water.tfl.map.03di]
color_mode = "map"
light_fallback = [25.0, -130.0]

[projectile_lighting.tfl.proj.dwbo]
color = [1.0, 0.55, 0.15]
radius = 12.5
intensity = 1.85
"""


class TestBuildIndex(unittest.TestCase):
    def test_bundled_presets_pass_strict_check(self) -> None:
        records, diags = build_index.scan_repository(REPO_ROOT)
        self.assertEqual(diags, [], [d.format() for d in diags])
        ids = [r.id for r in records]
        self.assertIn("myth2/tarn", ids)
        self.assertIn("myth2/the-seventh-god", ids)
        self.assertNotIn("myth2/example-night-plugin", ids)
        self.assertNotIn("tfl/example-tfl-plugin", ids)
        self.assertEqual(ids, sorted(ids))

        by_id = {r.id: r for r in records}
        tarn = by_id["myth2/tarn"]
        self.assertEqual(tarn.plugins, ("Tarn",))
        self.assertEqual(tarn.checksums, ("0x7d63a955",))
        self.assertEqual(tarn.author, "Mandrake")

        tsg = by_id["myth2/the-seventh-god"]
        self.assertEqual(tsg.plugins, ("TSG Level-Pack v1.4", "TSG Level-Pack v1"))
        self.assertEqual(tsg.checksums, ("0xbd3866b0",))
        self.assertEqual(tsg.author, "Mandrake")

    def test_example_templates_pass_check_file(self) -> None:
        examples_dir = REPO_ROOT / "examples"
        example_files = sorted(examples_dir.glob("*.toml"))
        self.assertEqual(
            [p.name for p in example_files],
            ["myth2-example.toml", "tfl-example.toml"],
        )
        rc = build_index.main(
            ["--strict-warnings", "--check-file", *(str(p) for p in example_files)]
        )
        self.assertEqual(rc, 0)

    def test_ignores_gitkeep_in_empty_tfl_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            write_preset(root, "myth2", "test-night.toml", VALID_MYTH2_PRESET)
            tfl_dir = root / "presets" / "tfl"
            tfl_dir.mkdir(parents=True, exist_ok=True)
            (tfl_dir / ".gitkeep").write_text("", encoding="utf-8")

            records, diags = build_index.scan_repository(root)
            self.assertEqual(diags, [], [d.format() for d in diags])
            self.assertEqual([r.id for r in records], ["myth2/test-night"])

    def test_deterministic_index_output_and_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            m2_path = write_preset(root, "myth2", "test-night.toml", VALID_MYTH2_PRESET)
            tfl_path = write_preset(root, "tfl", "winter-tfl.toml", VALID_TFL_PRESET)

            out_path = root / "index.json"
            rc = build_index.main(
                [
                    "--root",
                    str(root),
                    "--out",
                    str(out_path),
                    "--generated-at",
                    "2026-12-10T00:00:00Z",
                ]
            )
            self.assertEqual(rc, 0)

            payload = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["format_version"], 1)
            self.assertEqual(payload["generated_at"], "2026-12-10T00:00:00Z")
            self.assertEqual([p["id"] for p in payload["presets"]], ["myth2/test-night", "tfl/winter-tfl"])

            m2_entry, tfl_entry = payload["presets"]
            m2_bytes = m2_path.read_bytes()
            tfl_bytes = tfl_path.read_bytes()

            self.assertEqual(m2_entry["path"], "presets/myth2/test-night.toml")
            self.assertEqual(m2_entry["sha256"], hashlib.sha256(m2_bytes).hexdigest())
            self.assertEqual(m2_entry["bytes"], len(m2_bytes))
            self.assertEqual(m2_entry["schema_version"], 1)
            self.assertEqual(m2_entry["plugins"], ["Test Night Mod"])
            self.assertEqual(m2_entry["checksums"], ["0xaabb1122"])
            self.assertEqual(m2_entry["author"], "Tester")
            self.assertEqual(m2_entry["notes"], "Dark night lighting")

            self.assertEqual(tfl_entry["path"], "presets/tfl/winter-tfl.toml")
            self.assertEqual(tfl_entry["sha256"], hashlib.sha256(tfl_bytes).hexdigest())
            self.assertEqual(tfl_entry["bytes"], len(tfl_bytes))
            self.assertEqual(tfl_entry["plugins"], ["TFL Winter Pack", "TFL Winter Patch"])
            self.assertEqual(tfl_entry["checksums"], ["0x00ffaa11"])

            rc_check = build_index.main(
                [
                    "--root",
                    str(root),
                    "--out",
                    str(out_path),
                    "--check",
                    "--compare",
                ]
            )
            self.assertEqual(rc_check, 0)

            write_preset(root, "myth2", "test-night.toml", VALID_MYTH2_PRESET + "\n# modified\n")
            rc_stale = build_index.main(
                [
                    "--root",
                    str(root),
                    "--out",
                    str(out_path),
                    "--check",
                    "--compare",
                ]
            )
            self.assertEqual(rc_stale, 1)

    def test_rejects_bad_filenames_and_nested_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            write_preset(root, "myth2", "BadUpper.toml", VALID_MYTH2_PRESET)
            write_preset(root, "myth2", "has space.toml", VALID_MYTH2_PRESET)
            nested = root / "presets" / "myth2" / "sub" / "nested.toml"
            nested.parent.mkdir(parents=True, exist_ok=True)
            nested.write_text(VALID_MYTH2_PRESET, encoding="utf-8")

            _, diags = build_index.scan_repository(root)
            messages = "\n".join(d.format() for d in diags)
            self.assertIn("BadUpper.toml", messages)
            self.assertIn("has space.toml", messages)
            self.assertIn("nested subdirectories", messages)

    def test_rejects_oversized_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            padding = "# " + ("a" * (build_index.MAX_PRESET_BYTES + 64)) + "\n"
            path = write_preset(root, "myth2", "too-big.toml", VALID_MYTH2_PRESET + padding)

            rec, diags = build_index.validate_preset_file(path, expected_game="myth2")
            self.assertIsNone(rec)
            self.assertTrue(any("exceeds 262144 byte" in d.message for d in diags))

    def test_rejects_missing_required_header_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = write_preset(
                root,
                "myth2",
                "missing.toml",
                """\
[meta]
author = "   "

[lighting.map.ab01]
darkness = 0.5
""",
            )
            rec, diags = build_index.validate_preset_file(path, expected_game="myth2")
            self.assertIsNone(rec)
            joined = "\n".join(d.message for d in diags)
            self.assertIn("`schema_version` must be integer 1", joined)
            self.assertIn("`[meta].author` must be a non-empty string", joined)
            self.assertIn("at least one `plugin`, `plugins`, or `checksums`", joined)

    def test_rejects_unknown_top_level_and_legacy_shorthand(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = write_preset(
                root,
                "myth2",
                "legacy.toml",
                """\
schema_version = 1
plugin = "Legacy Mod"
extra_field = true

[meta]
author = "Author"

[map.ab01]
darkness = 0.8

[proj.fb01]
radius = 10.0
""",
            )
            rec, diags = build_index.validate_preset_file(path, expected_game="myth2")
            self.assertIsNone(rec)
            joined = "\n".join(d.message for d in diags)
            self.assertIn("unknown top-level key `extra_field`", joined)
            self.assertIn("legacy shorthand table `[map]`", joined)
            self.assertIn("legacy shorthand table `[proj]`", joined)

    def test_rejects_game_directory_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = write_preset(root, "myth2", "wrong-game.toml", VALID_TFL_PRESET)
            rec, diags = build_index.validate_preset_file(path, expected_game="myth2")
            self.assertIsNone(rec)
            self.assertTrue(any('does not match directory `presets/myth2/`' in d.message for d in diags))

    def test_validates_subsystem_bounds_and_fourcc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = write_preset(
                root,
                "myth2",
                "bad-values.toml",
                """\
schema_version = 1
plugin = "Bad Values"

[meta]
author = "Tester"

[lighting.map.too_long]
darkness = 0.5

[lighting.map.ab01]
darkness = 1.5
ambient_color = [0.5, 1.2, 0.0]

[fog.default]
color = [0.5, 0.5, 0.5]
opacity = 1.0

[water.map.ab01]
color_mode = "invalid"
physical = "yes"

[projectile_lighting.proj.fb01]
glow = "plasma"
blast_lifetime = 0.0
""",
            )
            rec, diags = build_index.validate_preset_file(path, expected_game="myth2")
            self.assertIsNone(rec)
            joined = "\n".join(d.message for d in diags)
            self.assertIn("tag ID must be exactly 4 ASCII characters", joined)
            self.assertIn("`darkness` must be a number in 0.0..=1.0", joined)
            self.assertIn("`ambient_color` must be an [r, g, b]", joined)
            self.assertIn("`color` is only allowed in per-map fog tables", joined)
            self.assertIn("`opacity` must be a number in 0.0..<1.0", joined)
            self.assertIn('`color_mode` must be "map" or "color"', joined)
            self.assertIn("`physical` must be a boolean", joined)
            self.assertIn('`glow` must be "none", "fire", "magic", or "lightning"', joined)
            self.assertIn("`blast_lifetime` must be a number > 0.0", joined)

    def test_checksum_normalization_and_validation(self) -> None:
        self.assertEqual(build_index.normalize_checksum("1A2b3C4d"), "0x1a2b3c4d")
        self.assertEqual(build_index.normalize_checksum("0XDEADBEEF"), "0xdeadbeef")
        self.assertIsNone(build_index.normalize_checksum("0x1234"))
        self.assertIsNone(build_index.normalize_checksum("zzzzzzzz"))

    def test_duplicate_checksum_collision_rejected_same_game_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            p1 = """\
schema_version = 1
plugin = "Mod Alpha"
checksums = ["0x12345678"]

[meta]
author = "A"

[lighting.map.aa01]
darkness = 0.5
"""
            p2 = """\
schema_version = 1
plugin = "Mod Beta"
checksums = ["12345678"]

[meta]
author = "B"

[lighting.map.bb01]
darkness = 0.5
"""
            write_preset(root, "myth2", "alpha.toml", p1)
            write_preset(root, "myth2", "beta.toml", p2)

            _, diags = build_index.scan_repository(root)
            errors = [d for d in diags if d.severity == "error"]
            self.assertTrue(
                any("duplicate checksum `0x12345678` in `myth2`" in d.message for d in errors),
                [d.format() for d in diags],
            )

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            p_m2 = """\
schema_version = 1
plugin = "Cross Game Mod"
checksums = ["0x12345678"]

[meta]
author = "A"

[lighting.map.aa01]
darkness = 0.5
"""
            p_tfl = """\
schema_version = 1
plugin = "Cross Game Mod"
checksums = ["0x12345678"]
game = "tfl"

[meta]
author = "B"

[lighting.tfl.map.aa01]
darkness = 0.5
"""
            write_preset(root, "myth2", "cross.toml", p_m2)
            write_preset(root, "tfl", "cross.toml", p_tfl)

            _, diags = build_index.scan_repository(root)
            self.assertEqual(diags, [], [d.format() for d in diags])

    def test_plugin_name_collision_requires_distinct_checksums(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            write_preset(
                root,
                "myth2",
                "first.toml",
                """\
schema_version = 1
plugin = "Shared Mod.m2"

[meta]
author = "A"

[lighting.map.aa01]
darkness = 0.5
""",
            )
            write_preset(
                root,
                "myth2",
                "second.toml",
                """\
schema_version = 1
plugin = "shared mod"

[meta]
author = "B"

[lighting.map.bb01]
darkness = 0.6
""",
            )

            _, diags = build_index.scan_repository(root)
            errors = [d for d in diags if d.severity == "error"]
            self.assertTrue(
                any("collides with" in d.message for d in errors),
                [d.format() for d in diags],
            )

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            write_preset(
                root,
                "myth2",
                "first.toml",
                """\
schema_version = 1
plugin = "Shared Mod"
checksums = ["0x11111111"]

[meta]
author = "A"

[lighting.map.aa01]
darkness = 0.5
""",
            )
            write_preset(
                root,
                "myth2",
                "second.toml",
                """\
schema_version = 1
plugin = "Shared Mod"
checksums = ["0x22222222"]

[meta]
author = "B"

[lighting.map.bb01]
darkness = 0.6
""",
            )

            _, diags = build_index.scan_repository(root)
            errors = [d for d in diags if d.severity == "error"]
            warnings = [d for d in diags if d.severity == "warning"]
            self.assertEqual(errors, [])
            self.assertEqual(len(warnings), 1)
            self.assertIn("distinct checksums", warnings[0].message)

    def test_check_file_cli_mode(self) -> None:
        tarn = REPO_ROOT / "presets" / "myth2" / "tarn.toml"
        example = REPO_ROOT / "examples" / "myth2-example.toml"
        rc = build_index.main(["--check-file", str(tarn), str(example)])
        self.assertEqual(rc, 0)

    def test_validates_directional_sun_keys_across_lighting_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = write_preset(
                root,
                "myth2",
                "sunset.toml",
                """\
schema_version = 1
plugin = "Sunset Mod"

[meta]
author = "Tester"

[lighting]
sun_elevation = 3.0
sun_azimuth = -360.0
sun_color = [0.0, 0.5, 1.0]
sun_intensity = 0.0
sun_shadow_strength = 0.0

[lighting.default]
sun_elevation = 89.0
sun_azimuth = 360.0
sun_color = [1.0, 0.85, 0.65]
sun_intensity = 3.0
sun_shadow_strength = 1.0

[lighting.map.lots]
darkness = 0.58
ambient_color = [0.72, 0.46, 0.42]
light_intensity = 0.85
sun_elevation = 14.0
sun_azimuth = -134.3
sun_color = [1.0, 0.56, 0.24]
sun_intensity = 0.65
sun_shadow_strength = 0.60

[lighting.tfl.map.03di]
sun_elevation = 25
sun_azimuth = 0
sun_color = [1, 0.8, 0.6]
sun_intensity = 1
sun_shadow_strength = 0.5
""",
            )
            rec, diags = build_index.validate_preset_file(path, expected_game="myth2")
            self.assertIsNotNone(rec)
            self.assertEqual(diags, [], [d.format() for d in diags])
            rc = build_index.main(["--strict-warnings", "--check-file", str(path)])
            self.assertEqual(rc, 0)

    def test_rejects_invalid_directional_sun_bounds_and_types(self) -> None:
        cases = [
            ("sun_elevation = 2.9", "`sun_elevation` must be a number in 3.0..=89.0"),
            ("sun_elevation = 89.1", "`sun_elevation` must be a number in 3.0..=89.0"),
            ("sun_elevation = true", "`sun_elevation` must be a number in 3.0..=89.0"),
            ("sun_elevation = nan", "`sun_elevation` must be a number in 3.0..=89.0"),
            ("sun_azimuth = -360.1", "`sun_azimuth` must be a number in -360.0..=360.0"),
            ("sun_azimuth = 360.1", "`sun_azimuth` must be a number in -360.0..=360.0"),
            ('sun_azimuth = "west"', "`sun_azimuth` must be a number in -360.0..=360.0"),
            ("sun_azimuth = inf", "`sun_azimuth` must be a number in -360.0..=360.0"),
            ("sun_color = [1.0, 1.1, 0.0]", "`sun_color` must be an [r, g, b] list of 3 numbers in 0.0..=1.0"),
            ("sun_color = [-0.1, 0.5, 0.5]", "`sun_color` must be an [r, g, b] list of 3 numbers in 0.0..=1.0"),
            ("sun_color = [1.0, 0.5]", "`sun_color` must be an [r, g, b] list of 3 numbers in 0.0..=1.0"),
            ("sun_color = [1.0, true, 0.5]", "`sun_color` must be an [r, g, b] list of 3 numbers in 0.0..=1.0"),
            ("sun_intensity = -0.01", "`sun_intensity` must be a number in 0.0..=3.0"),
            ("sun_intensity = 3.01", "`sun_intensity` must be a number in 0.0..=3.0"),
            ('sun_intensity = "bright"', "`sun_intensity` must be a number in 0.0..=3.0"),
            ("sun_shadow_strength = -0.1", "`sun_shadow_strength` must be a number in 0.0..=1.0"),
            ("sun_shadow_strength = 1.01", "`sun_shadow_strength` must be a number in 0.0..=1.0"),
            ("sun_shadow_strength = false", "`sun_shadow_strength` must be a number in 0.0..=1.0"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for idx, (line, expected) in enumerate(cases):
                path = write_preset(
                    root,
                    "myth2",
                    f"bad-sun-{idx}.toml",
                    f"""\
schema_version = 1
plugin = "Bad Sun {idx}"

[meta]
author = "Tester"

[lighting.map.ab01]
{line}
""",
                )
                rec, diags = build_index.validate_preset_file(path, expected_game="myth2")
                self.assertIsNone(rec, f"expected rejection for `{line}`")
                messages = "\n".join(d.message for d in diags)
                self.assertIn(expected, messages, f"unexpected diagnostics for `{line}`: {messages}")


if __name__ == "__main__":
    unittest.main()
