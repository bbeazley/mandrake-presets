#!/usr/bin/env python3
from __future__ import annotations

import argparse
import dataclasses
import datetime
import hashlib
import json
import math
import pathlib
import re
import sys
import tomllib
from typing import Any

FORMAT_VERSION = 1
SCHEMA_VERSION = 1
MAX_PRESET_BYTES = 262_144

VALID_GAMES = ("myth2", "tfl")
FILENAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*\.toml$")
CHECKSUM_RE = re.compile(r"^(?:0[xX])?([0-9a-fA-F]{8})$")

ALLOWED_TOP_LEVEL_KEYS = frozenset(
    {
        "schema_version",
        "plugin",
        "plugins",
        "checksums",
        "game",
        "meta",
        "lighting",
        "fog",
        "water",
        "projectile_lighting",
    }
)
LEGACY_SHORTHAND_KEYS = frozenset({"map", "proj", "ligh", "tfl"})
VISUAL_SECTION_KEYS = ("lighting", "fog", "water", "projectile_lighting")
ALLOWED_META_KEYS = frozenset({"author", "notes", "homepage", "version"})

GLOW_MODES = frozenset({"none", "fire", "magic", "lightning"})
SPARK_STYLES = frozenset({"none", "fire", "electric", "arcane"})

LIGHTING_FIELD_KEYS = frozenset(
    {
        "darkness",
        "light_intensity",
        "ambient_color",
        "sun_elevation",
        "sun_azimuth",
        "sun_color",
        "sun_intensity",
        "sun_shadow_strength",
    }
)

WATER_BOOL_KEYS = frozenset(
    {
        "physical",
        "scatter_tint",
        "refraction",
        "ripples",
        "wet_sand",
        "wind_ripples",
        "gusts",
        "shelter",
        "river_bed",
    }
)
WATER_NON_NEGATIVE_TRIPLE_KEYS = frozenset(
    {
        "pure_absorption",
        "dissolved_absorption",
        "absorption",
    }
)
WATER_NUMBER_KEYS = frozenset(
    {
        "color_scale",
        "color_radius",
        "surface_opacity",
        "shore_fade",
        "surface_fade",
        "shallow_tint",
        "deep_max",
        "wave_depth",
        "normal_strength",
        "swell",
        "reflection_min",
        "fresnel_power",
        "specular",
        "shininess",
        "sheen_tint",
        "light_fit_min_r2",
        "meters_per_cell",
        "turbidity",
        "turbidity_absorption",
        "backscatter_ratio",
        "refraction_strength",
        "ripple_strength",
        "ripple_damping",
        "wet_height",
        "ripple_wind_scale",
        "ripple_calm",
        "ripple_min_wavelength",
        "ripple_max_wavelength",
        "gust_scale",
        "gust_strength",
        "gust_speed",
        "glint_sparkle",
        "reflection_strength",
        "reflection_distortion",
        "reflection_blur",
        "glint_facet",
        "glint_lifetime",
        "glint_size",
        "bed_blur",
        "shore_swash",
        "min_depth",
        "wet_darken",
        "wet_specular",
        "wet_distance",
    }
)


@dataclasses.dataclass(frozen=True)
class Diagnostic:
    path: str
    message: str
    severity: str = "error"

    def format(self) -> str:
        prefix = "error" if self.severity == "error" else "warning"
        return f"{self.path}: {prefix}: {self.message}"


@dataclasses.dataclass(frozen=True)
class PresetRecord:
    id: str
    game: str
    path: str
    sha256: str
    bytes: int
    schema_version: int
    plugins: tuple[str, ...]
    checksums: tuple[str, ...]
    author: str
    notes: str

    def to_index_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "game": self.game,
            "path": self.path,
            "sha256": self.sha256,
            "bytes": self.bytes,
            "schema_version": self.schema_version,
            "plugins": list(self.plugins),
            "checksums": list(self.checksums),
            "author": self.author,
            "notes": self.notes,
        }


def is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def is_fourcc(tag: str) -> bool:
    return isinstance(tag, str) and len(tag) == 4 and tag.isascii()


def non_numeric_stem(name: str) -> str | None:
    trimmed = name.strip()
    if "." not in trimmed:
        return None
    stem, ext = trimmed.rsplit(".", 1)
    if not stem or not ext:
        return None
    if any(ch.isascii() and ch.isalpha() for ch in ext):
        return stem
    return None


def normalized_plugin_keys(name: str) -> set[str]:
    trimmed = name.strip()
    if not trimmed:
        return set()
    keys = {trimmed.lower()}
    stem = non_numeric_stem(trimmed)
    if stem:
        keys.add(stem.lower())
    return keys


def normalize_checksum(raw: str) -> str | None:
    match = CHECKSUM_RE.match(raw.strip())
    if not match:
        return None
    return f"0x{match.group(1).lower()}"


def check_rgb(value: Any, label: str, section: str, path: str, diags: list[Diagnostic]) -> None:
    if (
        not isinstance(value, list)
        or len(value) != 3
        or not all(is_finite_number(c) and 0.0 <= float(c) <= 1.0 for c in value)
    ):
        diags.append(
            Diagnostic(path, f"{section}: `{label}` must be an [r, g, b] list of 3 numbers in 0.0..=1.0")
        )


def check_triple(
    value: Any,
    label: str,
    section: str,
    path: str,
    diags: list[Diagnostic],
    *,
    non_negative: bool = False,
) -> None:
    if not isinstance(value, list) or len(value) != 3 or not all(is_finite_number(c) for c in value):
        diags.append(
            Diagnostic(path, f"{section}: `{label}` must be a list of 3 finite numbers")
        )
        return
    if non_negative and any(float(c) < 0.0 for c in value):
        diags.append(
            Diagnostic(path, f"{section}: `{label}` entries must be >= 0.0")
        )


def validate_lighting_layer(
    table: Any, section: str, path: str, diags: list[Diagnostic]
) -> None:
    if not isinstance(table, dict):
        diags.append(Diagnostic(path, f"{section} must be a table"))
        return
    for key, value in table.items():
        if key == "darkness":
            if not is_finite_number(value) or not (0.0 <= float(value) <= 1.0):
                diags.append(Diagnostic(path, f"{section}: `darkness` must be a number in 0.0..=1.0"))
        elif key == "light_intensity":
            if not is_finite_number(value) or float(value) < 0.0:
                diags.append(Diagnostic(path, f"{section}: `light_intensity` must be a number >= 0.0"))
        elif key == "ambient_color":
            check_rgb(value, "ambient_color", section, path, diags)
        elif key == "sun_elevation":
            if not is_finite_number(value) or not (3.0 <= float(value) <= 89.0):
                diags.append(
                    Diagnostic(path, f"{section}: `sun_elevation` must be a number in 3.0..=89.0")
                )
        elif key == "sun_azimuth":
            if not is_finite_number(value) or not (-360.0 <= float(value) <= 360.0):
                diags.append(
                    Diagnostic(path, f"{section}: `sun_azimuth` must be a number in -360.0..=360.0")
                )
        elif key == "sun_color":
            check_rgb(value, "sun_color", section, path, diags)
        elif key == "sun_intensity":
            if not is_finite_number(value) or not (0.0 <= float(value) <= 3.0):
                diags.append(
                    Diagnostic(path, f"{section}: `sun_intensity` must be a number in 0.0..=3.0")
                )
        elif key == "sun_shadow_strength":
            if not is_finite_number(value) or not (0.0 <= float(value) <= 1.0):
                diags.append(
                    Diagnostic(
                        path, f"{section}: `sun_shadow_strength` must be a number in 0.0..=1.0"
                    )
                )
        else:
            diags.append(
                Diagnostic(
                    path,
                    f"{section}: unknown key `{key}` (expected darkness, light_intensity, "
                    "ambient_color, sun_elevation, sun_azimuth, sun_color, sun_intensity, or "
                    "sun_shadow_strength)",
                )
            )


def validate_lighting_section(table: Any, path: str, diags: list[Diagnostic]) -> None:
    if not isinstance(table, dict):
        diags.append(Diagnostic(path, "`[lighting]` must be a table"))
        return
    direct_fields: dict[str, Any] = {}
    for key, value in table.items():
        if key in LIGHTING_FIELD_KEYS:
            direct_fields[key] = value
        elif key == "default":
            validate_lighting_layer(value, "[lighting.default]", path, diags)
        elif key == "map":
            validate_map_collection(value, "lighting.map", validate_lighting_layer, path, diags)
        elif key == "tfl":
            if not isinstance(value, dict):
                diags.append(Diagnostic(path, "`[lighting.tfl]` must be a table"))
                continue
            for subkey, subval in value.items():
                if subkey == "map":
                    validate_map_collection(
                        subval, "lighting.tfl.map", validate_lighting_layer, path, diags
                    )
                else:
                    diags.append(
                        Diagnostic(
                            path,
                            f"[lighting.tfl]: unknown key `{subkey}` (expected `map`)",
                        )
                    )
        else:
            diags.append(
                Diagnostic(
                    path,
                    f"[lighting]: unknown key `{key}` (expected default, map, tfl, or lighting fields)",
                )
            )
    if direct_fields:
        validate_lighting_layer(direct_fields, "[lighting]", path, diags)


def validate_fog_layer(
    table: Any, section: str, path: str, diags: list[Diagnostic], *, allow_color: bool
) -> None:
    if not isinstance(table, dict):
        diags.append(Diagnostic(path, f"{section} must be a table"))
        return
    for key, value in table.items():
        if key == "opacity":
            if not is_finite_number(value) or not (0.0 <= float(value) < 1.0):
                diags.append(Diagnostic(path, f"{section}: `opacity` must be a number in 0.0..<1.0"))
        elif key == "falloff":
            if not is_finite_number(value) or float(value) <= 0.0:
                diags.append(Diagnostic(path, f"{section}: `falloff` must be a number > 0.0"))
        elif key == "base":
            if not is_finite_number(value):
                diags.append(Diagnostic(path, f"{section}: `base` must be a finite number"))
        elif key == "patchiness":
            if not is_finite_number(value) or not (0.0 <= float(value) <= 1.0):
                diags.append(Diagnostic(path, f"{section}: `patchiness` must be a number in 0.0..=1.0"))
        elif key == "patch_size":
            if not is_finite_number(value) or float(value) <= 0.0:
                diags.append(Diagnostic(path, f"{section}: `patch_size` must be a number > 0.0"))
        elif key == "speed":
            if not is_finite_number(value):
                diags.append(Diagnostic(path, f"{section}: `speed` must be a finite number"))
        elif key == "coverage":
            if not is_finite_number(value) or not (0.0 <= float(value) <= 1.0):
                diags.append(Diagnostic(path, f"{section}: `coverage` must be a number in 0.0..=1.0"))
        elif key == "softness":
            if not is_finite_number(value) or not (0.0 < float(value) <= 1.0):
                diags.append(Diagnostic(path, f"{section}: `softness` must be a number in (0.0, 1.0]"))
        elif key == "color":
            if not allow_color:
                diags.append(
                    Diagnostic(path, f"{section}: `color` is only allowed in per-map fog tables")
                )
            else:
                check_rgb(value, "color", section, path, diags)
        else:
            diags.append(Diagnostic(path, f"{section}: unknown key `{key}`"))


def validate_fog_section(table: Any, path: str, diags: list[Diagnostic]) -> None:
    if not isinstance(table, dict):
        diags.append(Diagnostic(path, "`[fog]` must be a table"))
        return
    for key, value in table.items():
        if key == "default":
            validate_fog_layer(value, "[fog.default]", path, diags, allow_color=False)
        elif key == "map":
            validate_map_collection(
                value,
                "fog.map",
                lambda tbl, sec, p, d: validate_fog_layer(tbl, sec, p, d, allow_color=True),
                path,
                diags,
            )
        elif key == "tfl":
            if not isinstance(value, dict):
                diags.append(Diagnostic(path, "`[fog.tfl]` must be a table"))
                continue
            for subkey, subval in value.items():
                if subkey == "map":
                    validate_map_collection(
                        subval,
                        "fog.tfl.map",
                        lambda tbl, sec, p, d: validate_fog_layer(tbl, sec, p, d, allow_color=True),
                        path,
                        diags,
                    )
                else:
                    diags.append(
                        Diagnostic(path, f"[fog.tfl]: unknown key `{subkey}` (expected `map`)")
                    )
        else:
            diags.append(
                Diagnostic(path, f"[fog]: unknown key `{key}` (expected default, map, or tfl)")
            )


def validate_water_settings(table: Any, section: str, path: str, diags: list[Diagnostic]) -> None:
    if not isinstance(table, dict):
        diags.append(Diagnostic(path, f"{section} must be a table"))
        return
    for key, value in table.items():
        if key == "color_mode":
            if value not in ("map", "color"):
                diags.append(
                    Diagnostic(path, f'{section}: `color_mode` must be "map" or "color"')
                )
        elif key == "light_fallback":
            if value == "off":
                continue
            if (
                not isinstance(value, list)
                or len(value) != 2
                or not all(is_finite_number(v) for v in value)
            ):
                diags.append(
                    Diagnostic(
                        path,
                        f'{section}: `light_fallback` must be "off" or [elevation, azimuth]',
                    )
                )
        elif key in WATER_BOOL_KEYS:
            if not isinstance(value, bool):
                diags.append(Diagnostic(path, f"{section}: `{key}` must be a boolean"))
        elif key == "water_color":
            check_rgb(value, "water_color", section, path, diags)
        elif key in WATER_NON_NEGATIVE_TRIPLE_KEYS:
            check_triple(value, key, section, path, diags, non_negative=True)
        elif key == "light_direction":
            check_triple(value, "light_direction", section, path, diags, non_negative=False)
        elif key in WATER_NUMBER_KEYS:
            if not is_finite_number(value):
                diags.append(Diagnostic(path, f"{section}: `{key}` must be a finite number"))
        else:
            diags.append(Diagnostic(path, f"{section}: unknown water setting `{key}`"))


def validate_water_section(table: Any, path: str, diags: list[Diagnostic]) -> None:
    if not isinstance(table, dict):
        diags.append(Diagnostic(path, "`[water]` must be a table"))
        return
    base_settings: dict[str, Any] = {}
    for key, value in table.items():
        if key == "map":
            validate_map_collection(value, "water.map", validate_water_settings, path, diags)
        elif key == "tfl":
            if not isinstance(value, dict):
                diags.append(Diagnostic(path, "`[water.tfl]` must be a table"))
                continue
            for subkey, subval in value.items():
                if subkey == "map":
                    validate_map_collection(
                        subval, "water.tfl.map", validate_water_settings, path, diags
                    )
                else:
                    diags.append(
                        Diagnostic(path, f"[water.tfl]: unknown key `{subkey}` (expected `map`)")
                    )
        else:
            base_settings[key] = value
    if base_settings:
        validate_water_settings(base_settings, "[water]", path, diags)


def validate_projectile_patch(
    table: Any, section: str, path: str, diags: list[Diagnostic]
) -> None:
    if not isinstance(table, dict):
        diags.append(Diagnostic(path, f"{section} must be a table"))
        return
    for key, value in table.items():
        if key in ("enabled", "blast_sparks", "blast_shockwave"):
            if not isinstance(value, bool):
                diags.append(Diagnostic(path, f"{section}: `{key}` must be a boolean"))
        elif key in ("color", "blast_color", "blast_ambient_color"):
            check_rgb(value, key, section, path, diags)
        elif key in ("radius", "blast_radius", "shockwave_radius", "shockwave_strength"):
            if not is_finite_number(value) or float(value) < 0.0:
                diags.append(Diagnostic(path, f"{section}: `{key}` must be a number >= 0.0"))
        elif key in ("intensity", "daytime_intensity", "blast_intensity"):
            if not is_finite_number(value):
                diags.append(Diagnostic(path, f"{section}: `{key}` must be a finite number"))
        elif key in ("flicker", "blast_ambient_darkness"):
            if not is_finite_number(value) or not (0.0 <= float(value) <= 1.0):
                diags.append(Diagnostic(path, f"{section}: `{key}` must be a number in 0.0..=1.0"))
        elif key in ("blast_lifetime", "blast_ambient_lifetime"):
            if not is_finite_number(value) or float(value) <= 0.0:
                diags.append(Diagnostic(path, f"{section}: `{key}` must be a number > 0.0"))
        elif key == "glow":
            if not isinstance(value, str) or value.strip().lower() not in GLOW_MODES:
                diags.append(
                    Diagnostic(
                        path,
                        f'{section}: `glow` must be "none", "fire", "magic", or "lightning"',
                    )
                )
        elif key in ("spark_style", "blast_spark_style"):
            if not isinstance(value, str) or value.strip().lower() not in SPARK_STYLES:
                diags.append(
                    Diagnostic(
                        path,
                        f'{section}: `{key}` must be "none", "fire", "electric", or "arcane"',
                    )
                )
        else:
            diags.append(Diagnostic(path, f"{section}: unknown key `{key}`"))


def validate_projectile_section(table: Any, path: str, diags: list[Diagnostic]) -> None:
    if not isinstance(table, dict):
        diags.append(Diagnostic(path, "`[projectile_lighting]` must be a table"))
        return
    for key, value in table.items():
        if key in ("proj", "ligh"):
            validate_map_collection(
                value, f"projectile_lighting.{key}", validate_projectile_patch, path, diags
            )
        elif key == "tfl":
            if not isinstance(value, dict):
                diags.append(Diagnostic(path, "`[projectile_lighting.tfl]` must be a table"))
                continue
            for subkey, subval in value.items():
                if subkey in ("proj", "ligh"):
                    validate_map_collection(
                        subval,
                        f"projectile_lighting.tfl.{subkey}",
                        validate_projectile_patch,
                        path,
                        diags,
                    )
                else:
                    diags.append(
                        Diagnostic(
                            path,
                            f"[projectile_lighting.tfl]: unknown key `{subkey}` (expected proj or ligh)",
                        )
                    )
        else:
            diags.append(
                Diagnostic(
                    path,
                    f"[projectile_lighting]: unknown key `{key}` (expected proj, ligh, or tfl)",
                )
            )


def validate_map_collection(
    table: Any,
    prefix: str,
    entry_validator: Any,
    path: str,
    diags: list[Diagnostic],
) -> None:
    if not isinstance(table, dict):
        diags.append(Diagnostic(path, f"`[{prefix}]` must be a table"))
        return
    for tag, entry in table.items():
        if not is_fourcc(tag):
            diags.append(
                Diagnostic(
                    path,
                    f"[{prefix}.{tag}]: tag ID must be exactly 4 ASCII characters",
                )
            )
            continue
        entry_validator(entry, f"[{prefix}.{tag}]", path, diags)


def validate_preset_file(
    file_path: pathlib.Path,
    *,
    expected_game: str | None = None,
    rel_path: str | None = None,
) -> tuple[PresetRecord | None, list[Diagnostic]]:
    display_path = rel_path or str(file_path)
    diags: list[Diagnostic] = []

    if not FILENAME_RE.match(file_path.name):
        diags.append(
            Diagnostic(
                display_path,
                f"invalid filename `{file_path.name}` (must match ^[a-z0-9][a-z0-9_-]*\\.toml$)",
            )
        )

    try:
        raw_bytes = file_path.read_bytes()
    except OSError as exc:
        diags.append(Diagnostic(display_path, f"cannot read file: {exc}"))
        return None, diags

    byte_len = len(raw_bytes)
    if byte_len > MAX_PRESET_BYTES:
        diags.append(
            Diagnostic(
                display_path,
                f"file size {byte_len} bytes exceeds {MAX_PRESET_BYTES} byte (256 KiB) limit",
            )
        )

    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        diags.append(Diagnostic(display_path, f"file is not valid UTF-8: {exc}"))
        return None, diags

    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        diags.append(Diagnostic(display_path, f"invalid TOML: {exc}"))
        return None, diags

    for key in doc:
        if key in LEGACY_SHORTHAND_KEYS:
            diags.append(
                Diagnostic(
                    display_path,
                    f"legacy shorthand table `[{key}]` is not allowed in strict registry presets; "
                    f"use `[lighting.*]` or `[projectile_lighting.*]` instead",
                )
            )
        elif key not in ALLOWED_TOP_LEVEL_KEYS:
            diags.append(Diagnostic(display_path, f"unknown top-level key `{key}`"))

    schema_version = doc.get("schema_version")
    if not is_strict_int(schema_version) or schema_version != SCHEMA_VERSION:
        diags.append(
            Diagnostic(display_path, f"`schema_version` must be integer {SCHEMA_VERSION}")
        )

    game = expected_game
    if "game" in doc:
        raw_game = doc["game"]
        if not isinstance(raw_game, str) or raw_game not in VALID_GAMES:
            diags.append(Diagnostic(display_path, '`game` must be "myth2" or "tfl"'))
        elif expected_game is not None and raw_game != expected_game:
            diags.append(
                Diagnostic(
                    display_path,
                    f'`game = "{raw_game}"` does not match directory `presets/{expected_game}/`',
                )
            )
        else:
            game = raw_game
    elif game is None:
        game = "myth2"

    meta = doc.get("meta")
    author = ""
    notes = ""
    if not isinstance(meta, dict):
        diags.append(Diagnostic(display_path, "`[meta]` table is required"))
    else:
        for meta_key, meta_val in meta.items():
            if meta_key not in ALLOWED_META_KEYS:
                diags.append(Diagnostic(display_path, f"[meta]: unknown key `{meta_key}`"))
            elif not isinstance(meta_val, str):
                diags.append(Diagnostic(display_path, f"[meta]: `{meta_key}` must be a string"))
        raw_author = meta.get("author")
        if not isinstance(raw_author, str) or not raw_author.strip():
            diags.append(Diagnostic(display_path, "`[meta].author` must be a non-empty string"))
        else:
            author = raw_author.strip()
        raw_notes = meta.get("notes")
        if isinstance(raw_notes, str):
            notes = raw_notes.strip()

    plugins: list[str] = []
    seen_plugins_lower: set[str] = set()

    if "plugin" in doc:
        raw_plugin = doc["plugin"]
        if not isinstance(raw_plugin, str) or not raw_plugin.strip():
            diags.append(Diagnostic(display_path, "`plugin` must be a non-empty string"))
        else:
            cleaned = raw_plugin.strip()
            if cleaned.lower() not in seen_plugins_lower:
                plugins.append(cleaned)
                seen_plugins_lower.add(cleaned.lower())

    if "plugins" in doc:
        raw_plugins = doc["plugins"]
        if not isinstance(raw_plugins, list) or not raw_plugins:
            diags.append(
                Diagnostic(display_path, "`plugins` must be a non-empty list of non-empty strings")
            )
        else:
            for item in raw_plugins:
                if not isinstance(item, str) or not item.strip():
                    diags.append(
                        Diagnostic(display_path, "`plugins` entries must be non-empty strings")
                    )
                    continue
                cleaned = item.strip()
                if cleaned.lower() not in seen_plugins_lower:
                    plugins.append(cleaned)
                    seen_plugins_lower.add(cleaned.lower())

    checksums: list[str] = []
    seen_checksums: set[str] = set()
    if "checksums" in doc:
        raw_checksums = doc["checksums"]
        if not isinstance(raw_checksums, list) or not raw_checksums:
            diags.append(
                Diagnostic(display_path, "`checksums` must be a non-empty list of 8-hex-digit strings")
            )
        else:
            for item in raw_checksums:
                if not isinstance(item, str):
                    diags.append(
                        Diagnostic(display_path, "`checksums` entries must be 8-hex-digit strings")
                    )
                    continue
                normalized = normalize_checksum(item)
                if normalized is None:
                    diags.append(
                        Diagnostic(
                            display_path,
                            f"invalid checksum `{item}` (expected 8 hex digits with optional 0x prefix)",
                        )
                    )
                    continue
                if normalized not in seen_checksums:
                    checksums.append(normalized)
                    seen_checksums.add(normalized)

    if not plugins and not checksums:
        diags.append(
            Diagnostic(
                display_path,
                "preset must declare at least one `plugin`, `plugins`, or `checksums` target",
            )
        )

    if "lighting" in doc:
        validate_lighting_section(doc["lighting"], display_path, diags)
    if "fog" in doc:
        validate_fog_section(doc["fog"], display_path, diags)
    if "water" in doc:
        validate_water_section(doc["water"], display_path, diags)
    if "projectile_lighting" in doc:
        validate_projectile_section(doc["projectile_lighting"], display_path, diags)

    if not any(section in doc for section in VISUAL_SECTION_KEYS):
        diags.append(
            Diagnostic(
                display_path,
                "preset does not define any lighting, fog, water, or projectile_lighting tables",
                severity="warning",
            )
        )

    if any(d.severity == "error" for d in diags):
        return None, diags

    digest = hashlib.sha256(raw_bytes).hexdigest()
    slug = file_path.stem
    record = PresetRecord(
        id=f"{game}/{slug}",
        game=game,
        path=rel_path or f"presets/{game}/{file_path.name}",
        sha256=digest,
        bytes=byte_len,
        schema_version=SCHEMA_VERSION,
        plugins=tuple(plugins),
        checksums=tuple(checksums),
        author=author,
        notes=notes,
    )
    return record, diags


def check_collisions(records: list[PresetRecord]) -> list[Diagnostic]:
    diags: list[Diagnostic] = []

    seen_ids: dict[str, PresetRecord] = {}
    seen_checksums: dict[tuple[str, str], PresetRecord] = {}
    plugin_claims: dict[tuple[str, str], list[PresetRecord]] = {}

    for rec in records:
        if rec.id in seen_ids:
            diags.append(
                Diagnostic(
                    rec.path,
                    f"duplicate preset id `{rec.id}` (already defined by {seen_ids[rec.id].path})",
                )
            )
        else:
            seen_ids[rec.id] = rec

        for checksum in rec.checksums:
            key = (rec.game, checksum)
            if key in seen_checksums:
                other = seen_checksums[key]
                diags.append(
                    Diagnostic(
                        rec.path,
                        f"duplicate checksum `{checksum}` in `{rec.game}` "
                        f"(already claimed by {other.path})",
                    )
                )
            else:
                seen_checksums[key] = rec

        claimed_keys: set[str] = set()
        for name in rec.plugins:
            claimed_keys.update(normalized_plugin_keys(name))
        for norm_key in sorted(claimed_keys):
            plugin_claims.setdefault((rec.game, norm_key), []).append(rec)

    reported_pairs: set[tuple[str, str]] = set()
    for (game, norm_key), claimants in sorted(plugin_claims.items()):
        if len(claimants) < 2:
            continue
        for i in range(len(claimants)):
            for j in range(i + 1, len(claimants)):
                first, second = claimants[i], claimants[j]
                pair = (first.id, second.id)
                if pair in reported_pairs:
                    continue
                reported_pairs.add(pair)
                if first.checksums and second.checksums:
                    diags.append(
                        Diagnostic(
                            second.path,
                            f"plugin name/stem `{norm_key}` in `{game}` is also claimed by "
                            f"{first.path} (allowed because both specify distinct checksums)",
                            severity="warning",
                        )
                    )
                else:
                    diags.append(
                        Diagnostic(
                            second.path,
                            f"plugin name/stem `{norm_key}` in `{game}` collides with {first.path}; "
                            f"specify distinct `checksums` on both presets to disambiguate",
                            severity="error",
                        )
                    )

    return diags


def scan_repository(root: pathlib.Path) -> tuple[list[PresetRecord], list[Diagnostic]]:
    presets_dir = root / "presets"
    diags: list[Diagnostic] = []
    records: list[PresetRecord] = []

    if not presets_dir.is_dir():
        diags.append(Diagnostic(str(presets_dir), "missing `presets/` directory"))
        return records, diags

    for entry in sorted(presets_dir.iterdir(), key=lambda p: p.name):
        if entry.name not in VALID_GAMES or not entry.is_dir():
            rel = entry.relative_to(root).as_posix()
            diags.append(
                Diagnostic(
                    rel,
                    f"unexpected entry under presets/: only `presets/myth2/` and `presets/tfl/` are allowed",
                )
            )

    for game in VALID_GAMES:
        game_dir = presets_dir / game
        if not game_dir.exists():
            continue
        for entry in sorted(game_dir.iterdir(), key=lambda p: p.name):
            if entry.name.startswith(".") and entry.is_file():
                continue
            rel = entry.relative_to(root).as_posix()
            if entry.is_dir():
                diags.append(
                    Diagnostic(rel, f"nested subdirectories are not allowed under `presets/{game}/`")
                )
                continue
            if not entry.is_file():
                diags.append(Diagnostic(rel, "preset entries must be regular files"))
                continue
            record, file_diags = validate_preset_file(
                entry, expected_game=game, rel_path=rel
            )
            diags.extend(file_diags)
            if record is not None:
                records.append(record)

    records.sort(key=lambda r: r.id)
    diags.extend(check_collisions(records))
    return records, diags


def build_index_payload(
    records: list[PresetRecord], *, generated_at: str | None = None
) -> dict[str, Any]:
    timestamp = generated_at or datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return {
        "format_version": FORMAT_VERSION,
        "generated_at": timestamp,
        "presets": [rec.to_index_dict() for rec in sorted(records, key=lambda r: r.id)],
    }


def render_index_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def infer_game_from_path(file_path: pathlib.Path) -> str | None:
    parts = file_path.resolve().parts
    if len(parts) >= 3 and parts[-3] == "presets" and parts[-2] in VALID_GAMES:
        return parts[-2]
    return None


def compare_existing_index(
    out_path: pathlib.Path,
    payload: dict[str, Any],
    *,
    strict_timestamp: bool,
) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    try:
        existing_text = out_path.read_text(encoding="utf-8")
        existing = json.loads(existing_text)
    except (OSError, json.JSONDecodeError) as exc:
        diags.append(Diagnostic(str(out_path), f"failed to read existing index: {exc}"))
        return diags

    if strict_timestamp:
        if existing != payload:
            diags.append(Diagnostic(str(out_path), "index.json is out of date"))
        return diags

    if (
        not isinstance(existing, dict)
        or existing.get("format_version") != payload["format_version"]
        or existing.get("presets") != payload["presets"]
        or not isinstance(existing.get("generated_at"), str)
    ):
        diags.append(
            Diagnostic(
                str(out_path),
                "index.json does not match presets on disk; regenerate with scripts/build_index.py",
            )
        )
    return diags


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    default_root = pathlib.Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Validate mandrake-presets TOML files and build index.json."
    )
    parser.add_argument(
        "--root",
        type=pathlib.Path,
        default=default_root,
        help="Repository root containing presets/ (default: repo root)",
    )
    parser.add_argument(
        "--out",
        type=pathlib.Path,
        default=None,
        help="Destination path for index.json (default: <root>/index.json)",
    )
    parser.add_argument(
        "--generated-at",
        default=None,
        help="Explicit ISO-8601 UTC timestamp for deterministic index.json output",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate all presets without writing index.json; compares against --out if present",
    )
    parser.add_argument(
        "--compare",
        action="store_true",
        help="With --check, require --out to exist and match the generated index",
    )
    parser.add_argument(
        "--no-compare",
        action="store_true",
        help="With --check, skip comparing against an existing --out file",
    )
    parser.add_argument(
        "--check-file",
        type=pathlib.Path,
        nargs="+",
        default=None,
        help="Validate one or more preset files directly without scanning the whole repo",
    )
    parser.add_argument(
        "--game",
        choices=VALID_GAMES,
        default=None,
        help="Optional game directory context for --check-file",
    )
    parser.add_argument(
        "--strict-warnings",
        action="store_true",
        help="Treat validation warnings as errors",
    )
    return parser.parse_args(argv)


def has_failure(diags: list[Diagnostic], *, strict_warnings: bool) -> bool:
    if strict_warnings:
        return bool(diags)
    return any(d.severity == "error" for d in diags)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.check_file:
        all_diags: list[Diagnostic] = []
        for path in args.check_file:
            expected_game = args.game or infer_game_from_path(path)
            _, file_diags = validate_preset_file(path, expected_game=expected_game)
            all_diags.extend(file_diags)
        for diag in all_diags:
            print(diag.format(), file=sys.stderr)
        if has_failure(all_diags, strict_warnings=args.strict_warnings):
            return 1
        print(f"OK: validated {len(args.check_file)} preset file(s)")
        return 0

    root = args.root.resolve()
    out_path = args.out.resolve() if args.out is not None else (root / "index.json")

    records, diags = scan_repository(root)
    payload = build_index_payload(records, generated_at=args.generated_at)

    if args.check and not args.no_compare:
        if out_path.exists():
            diags.extend(
                compare_existing_index(
                    out_path, payload, strict_timestamp=args.generated_at is not None
                )
            )
        elif args.compare:
            diags.append(
                Diagnostic(str(out_path), "expected existing index.json when --compare is set")
            )

    for diag in diags:
        print(diag.format(), file=sys.stderr)

    if has_failure(diags, strict_warnings=args.strict_warnings):
        return 1

    if args.check:
        print(f"OK: {len(records)} preset(s) validated cleanly")
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_index_json(payload), encoding="utf-8")
    print(f"Wrote {out_path} ({len(records)} preset(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
