
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 1: Branding, Manifest & 3-Icon Switcher Patcher
====================================================================================

Self-contained, idempotent Python 3 script that transforms a Meld/Metrolist Android
repository's branding, launcher resources, AndroidManifest.xml, and icon switcher UI
into "Ditch" (`com.ditch.music`) while strictly preserving:
  - Meld's Room database (`InternalDatabase` v41) and `com.metrolist.music` Kotlin namespace
  - Exact card layouts, aspect ratios, sorting options, core UI icons, and lyrics engine

Capabilities:
  1. Removes all legacy placeholder vinyl launcher icons and stale aliases.
  2. Uses user-provided PNGs in `assets/ditch_icons/ditch_icon_{1,2,3}.png` if present,
     or synthesizes crisp anti-aliased RGBA PNG icons via pure-Python `zlib`/`struct`
     with zero external dependencies.
  3. Generates complete Android mipmap densities (`mdpi`..`xxxhdpi`), round icons,
     adaptive icon foregrounds/backgrounds (`mipmap-anydpi-v26`), drawable previews,
     and vector icons for the `+` Custom home-screen shortcut tile.
  4. Patches `AndroidManifest.xml` cleanly so `MainActivity` no longer exposes a base
     LAUNCHER entry and instead exposes 3 exclusive `<activity-alias>` entries:
     `DitchAlias1` (enabled), `DitchAlias2` (disabled), and `DitchAlias3` (disabled).
  5. Patches `app/build.gradle.kts` (or `app/build.gradle`) to set
     `applicationId = "com.ditch.music"` while preserving `namespace = "com.metrolist.music"`.
  6. Generates XML-safe strings (`&amp;` escaped, validated via `ElementTree`) and
     modular Kotlin files (`DitchIconPreferences.kt`, `DitchLauncherIconManager.kt`,
     `DitchIconSwitcherSection.kt`) ready for both Material You and Mornye Liquid Glass.

Usage:
    python3 scripts/1_build_ditch_branding_icons.py
    python3 scripts/1_build_ditch_branding_icons.py --repo-root /path/to/meld
    python3 scripts/1_build_ditch_branding_icons.py --dry-run
"""

from __future__ import annotations

import argparse
import math
import re
import shutil
import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Configuration Constants
# ---------------------------------------------------------------------------

DITCH_APP_NAME = "Ditch"
DITCH_APPLICATION_ID = "com.ditch.music"
KOTLIN_BASE_NAMESPACE = "com.metrolist.music"

ANDROID_NS = "http://schemas.android.com/apk/res/android"
TOOLS_NS = "http://schemas.android.com/tools"

DENSITY_SIZES: Dict[str, int] = {
    "mdpi": 48,
    "hdpi": 72,
    "xhdpi": 96,
    "xxhdpi": 144,
    "xxxhdpi": 192,
}

ADAPTIVE_FOREGROUND_SIZES: Dict[str, int] = {
    "mdpi": 108,
    "hdpi": 162,
    "xhdpi": 216,
    "xxhdpi": 324,
    "xxxhdpi": 432,
}


@dataclass(frozen=True)
class DitchIconSpec:
    """Metadata for one of the 3 official Ditch launcher icons."""

    index: int
    key: str
    alias_simple_name: str
    mipmap_name: str
    round_mipmap_name: str
    foreground_name: str
    preview_drawable_name: str
    asset_filename: str
    bg_hex: str
    enabled_by_default: bool


DITCH_ICON_SPECS: Tuple[DitchIconSpec, ...] = (
    DitchIconSpec(
        index=1,
        key="ditch_icon_1",
        alias_simple_name="DitchAlias1",
        mipmap_name="ic_launcher_ditch_1",
        round_mipmap_name="ic_launcher_ditch_1_round",
        foreground_name="ic_launcher_ditch_1_foreground",
        preview_drawable_name="ditch_icon_1_preview",
        asset_filename="ditch_icon_1.png",
        bg_hex="#0B0E14",
        enabled_by_default=True,
    ),
    DitchIconSpec(
        index=2,
        key="ditch_icon_2",
        alias_simple_name="DitchAlias2",
        mipmap_name="ic_launcher_ditch_2",
        round_mipmap_name="ic_launcher_ditch_2_round",
        foreground_name="ic_launcher_ditch_2_foreground",
        preview_drawable_name="ditch_icon_2_preview",
        asset_filename="ditch_icon_2.png",
        bg_hex="#14090D",
        enabled_by_default=False,
    ),
    DitchIconSpec(
        index=3,
        key="ditch_icon_3",
        alias_simple_name="DitchAlias3",
        mipmap_name="ic_launcher_ditch_3",
        round_mipmap_name="ic_launcher_ditch_3_round",
        foreground_name="ic_launcher_ditch_3_foreground",
        preview_drawable_name="ditch_icon_3_preview",
        asset_filename="ditch_icon_3.png",
        bg_hex="#ECEFF4",
        enabled_by_default=False,
    ),
)

# Regex patterns identifying legacy placeholder vinyl / alt launcher icons to purge
LEGACY_VINYL_ICON_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:ic_launcher_)?vinyl(?:_.*|\d+)?$", re.IGNORECASE),
    re.compile(r"^ic_vinyl(?:_.*|\d+)?$", re.IGNORECASE),
    re.compile(r"^launcher_vinyl(?:_.*|\d+)?$", re.IGNORECASE),
    re.compile(r"^ditch_vinyl(?:_.*|\d+)?$", re.IGNORECASE),
    re.compile(r"^ic_launcher_alt(?:_.*|\d+)?$", re.IGNORECASE),
    re.compile(r"^ic_launcher_icon_\d+(?:_.*)?$", re.IGNORECASE),
    re.compile(r"^ic_app_icon_\d+(?:_.*)?$", re.IGNORECASE),
    re.compile(r"^ic_launcher_custom_\d+(?:_.*)?$", re.IGNORECASE),
)

LEGACY_ALIAS_NAME_RE = re.compile(
    r"(vinyl|ditchalias|iconalias|launcheralias|alticon|customicon)",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Logging & File I/O Helpers
# ---------------------------------------------------------------------------


class PatchLogger:
    """Structured console logger tracking created/updated/removed artifacts."""

    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self.created = 0
        self.updated = 0
        self.removed = 0
        self.unchanged = 0
        self.warnings: List[str] = []

    def info(self, message: str) -> None:
        prefix = "[DRY-RUN] " if self.dry_run else ""
        print(f"{prefix}[INFO] {message}")

    def warn(self, message: str) -> None:
        self.warnings.append(message)
        print(f"[WARN] {message}", file=sys.stderr)

    def record_write(self, path: Path, existed: bool, changed: bool) -> None:
        if not changed:
            self.unchanged += 1
            return
        prefix = "[DRY-RUN] " if self.dry_run else ""
        if existed:
            self.updated += 1
            print(f"{prefix}[UPDATED] {path}")
        else:
            self.created += 1
            print(f"{prefix}[CREATED] {path}")

    def record_remove(self, path: Path) -> None:
        prefix = "[DRY-RUN] " if self.dry_run else ""
        self.removed += 1
        print(f"{prefix}[REMOVED] {path}")


def write_text_idempotent(path: Path, content: str, logger: PatchLogger) -> bool:
    """Write UTF-8 text only when content differs; supports dry-run mode."""
    normalized = content.replace("\r\n", "\n")
    existed = path.exists()
    if existed:
        try:
            existing = path.read_text(encoding="utf-8")
            if existing == normalized:
                logger.record_write(path, existed=True, changed=False)
                return False
        except OSError:
            pass
    if not logger.dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(normalized, encoding="utf-8", newline="\n")
    logger.record_write(path, existed=existed, changed=True)
    return True


def write_bytes_idempotent(path: Path, data: bytes, logger: PatchLogger) -> bool:
    """Write binary content only when bytes differ; supports dry-run mode."""
    existed = path.exists()
    if existed:
        try:
            if path.read_bytes() == data:
                logger.record_write(path, existed=True, changed=False)
                return False
        except OSError:
            pass
    if not logger.dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    logger.record_write(path, existed=existed, changed=True)
    return True


def remove_file_safe(path: Path, logger: PatchLogger) -> None:
    """Remove a file safely if it exists."""
    if path.exists() and path.is_file():
        if not logger.dry_run:
            path.unlink()
        logger.record_remove(path)


# ---------------------------------------------------------------------------
# XML Escaping & Validation Utilities
# ---------------------------------------------------------------------------


def escape_xml_text(raw: str) -> str:
    """
    Escape XML reserved characters cleanly without double-escaping existing entities.
    Ensures every literal `&` becomes `&amp;` and avoids invalid backslash escapes.
    """
    # Escape ampersands not already part of a valid XML entity
    text = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", raw)
    text = text.replace("<", "&lt;").replace(">", "&gt;")
    return text


def escape_android_string_resource(raw: str) -> str:
    """
    Escape a string for safe inclusion inside Android `<string name="...">...</string>`.
    - Escapes `&` -> `&amp;`, `<` -> `&lt;`, `>` -> `&gt;`
    - Escapes apostrophes as `\\'` and double quotes as `\\"`
    - Rejects any accidental stray backslashes other than valid Android escapes.
    """
    sanitized = raw.replace("\\", "")
    sanitized = escape_xml_text(sanitized)
    sanitized = sanitized.replace("'", "\\'").replace('"', '\\"')
    return sanitized


def validate_xml_or_raise(xml_text: str, label: str) -> None:
    """Parse XML text with ElementTree to guarantee well-formedness before writing."""
    try:
        ET.fromstring(xml_text.encode("utf-8"))
    except ET.ParseError as exc:
        raise ValueError(f"Generated XML failed validation for {label}: {exc}") from exc


def indent_xml_tree(tree: ET.ElementTree) -> None:
    """Pretty-print an ElementTree across Python 3.8+ versions."""
    if hasattr(ET, "indent"):
        ET.indent(tree, space="    ", level=0)
        return

    def _indent(elem: ET.Element, level: int = 0) -> None:
        pad = "\n" + level * "    "
        if len(elem):
            if not elem.text or not elem.text.strip():
                elem.text = pad + "    "
            for idx, child in enumerate(elem):
                _indent(child, level + 1)
                if not child.tail or not child.tail.strip():
                    child.tail = pad + ("    " if idx < len(elem) - 1 else "")
        elif level and (not elem.tail or not elem.tail.strip()):
            elem.tail = pad

    _indent(tree.getroot())


# ---------------------------------------------------------------------------
# Pure-Python PNG Codec, Resizer & Anti-Aliased Icon Synthesizer
# ---------------------------------------------------------------------------


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    """Construct a single PNG chunk with CRC32."""
    crc = zlib.crc32(chunk_type)
    crc = zlib.crc32(data, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def encode_rgba_png(width: int, height: int, rgba: bytes) -> bytes:
    """Encode raw 8-bit RGBA pixels into a valid PNG byte stream using zlib/struct."""
    if len(rgba) != width * height * 4:
        raise ValueError("RGBA buffer size mismatch")
    signature = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    stride = width * 4
    raw_rows = bytearray()
    for y in range(height):
        raw_rows.append(0)  # Filter type 0 (None)
        start = y * stride
        raw_rows.extend(rgba[start : start + stride])
    idat = zlib.compress(bytes(raw_rows), level=6)
    return (
        signature
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def _paeth_predictor(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_png_to_rgba(png_bytes: bytes) -> Optional[Tuple[int, int, bytearray]]:
    """
    Decode standard non-interlaced 8-bit PNGs (RGB, RGBA, Gray, Gray+Alpha, or
    Indexed PLTE) into an RGBA bytearray. Uses Pillow if available for full format
    coverage, with a pure-Python fallback so no third-party packages are required.
    """
    try:
        from io import BytesIO
        from PIL import Image  # type: ignore

        with Image.open(BytesIO(png_bytes)) as img:
            converted = img.convert("RGBA")
            w, h = converted.size
            return w, h, bytearray(converted.tobytes())
    except Exception:
        pass

    # Pure-Python PNG decoder fallback
    if len(png_bytes) < 8 or png_bytes[:8] != b"\x89PNG\r\n\x1a\n":
        return None

    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    idat_parts: List[bytes] = []
    palette: List[Tuple[int, int, int]] = []
    trns: bytes = b""

    while pos + 8 <= len(png_bytes):
        length, ctype = struct.unpack(">I4s", png_bytes[pos : pos + 8])
        pos += 8
        chunk_data = png_bytes[pos : pos + length]
        pos += length + 4  # skip CRC
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(
                ">IIBBBBB", chunk_data
            )
        elif ctype == b"PLTE":
            palette = [
                (chunk_data[i], chunk_data[i + 1], chunk_data[i + 2])
                for i in range(0, len(chunk_data) - 2, 3)
            ]
        elif ctype == b"tRNS":
            trns = chunk_data
        elif ctype == b"IDAT":
            idat_parts.append(chunk_data)
        elif ctype == b"IEND":
            break

    if width <= 0 or height <= 0 or bit_depth != 8 or interlace != 0:
        return None

    bpp_map = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    bpp = bpp_map.get(color_type)
    if bpp is None:
        return None

    try:
        decompressed = zlib.decompress(b"".join(idat_parts))
    except zlib.error:
        return None

    stride = width * bpp
    expected_len = (stride + 1) * height
    if len(decompressed) < expected_len:
        return None

    prev_row = bytearray(stride)
    rgba = bytearray(width * height * 4)
    offset = 0
    out_idx = 0

    for _ in range(height):
        filt = decompressed[offset]
        offset += 1
        row = bytearray(decompressed[offset : offset + stride])
        offset += stride

        if filt == 1:  # Sub
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif filt == 2:  # Up
            for i in range(stride):
                row[i] = (row[i] + prev_row[i]) & 0xFF
        elif filt == 3:  # Average
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev_row[i]) >> 1)) & 0xFF
        elif filt == 4:  # Paeth
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                up = prev_row[i]
                ul = prev_row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + _paeth_predictor(left, up, ul)) & 0xFF
        elif filt != 0:
            return None

        prev_row = row

        if color_type == 6:
            rgba[out_idx : out_idx + width * 4] = row
            out_idx += width * 4
        elif color_type == 2:
            for x in range(0, stride, 3):
                rgba[out_idx] = row[x]
                rgba[out_idx + 1] = row[x + 1]
                rgba[out_idx + 2] = row[x + 2]
                rgba[out_idx + 3] = 255
                out_idx += 4
        elif color_type == 0:
            for x in range(stride):
                g = row[x]
                rgba[out_idx] = g
                rgba[out_idx + 1] = g
                rgba[out_idx + 2] = g
                rgba[out_idx + 3] = 255
                out_idx += 4
        elif color_type == 4:
            for x in range(0, stride, 2):
                g = row[x]
                rgba[out_idx] = g
                rgba[out_idx + 1] = g
                rgba[out_idx + 2] = g
                rgba[out_idx + 3] = row[x + 1]
                out_idx += 4
        elif color_type == 3:
            for x in range(stride):
                idx = row[x]
                r, g, b = palette[idx] if idx < len(palette) else (0, 0, 0)
                a = trns[idx] if idx < len(trns) else 255
                rgba[out_idx] = r
                rgba[out_idx + 1] = g
                rgba[out_idx + 2] = b
                rgba[out_idx + 3] = a
                out_idx += 4

    return width, height, rgba


def resize_rgba(
    src_w: int, src_h: int, src_rgba: bytearray, dst_w: int, dst_h: int
) -> bytearray:
    """High-quality RGBA resize (Lanczos via Pillow if available, bilinear fallback)."""
    if src_w == dst_w and src_h == dst_h:
        return bytearray(src_rgba)

    try:
        from PIL import Image  # type: ignore

        img = Image.frombytes("RGBA", (src_w, src_h), bytes(src_rgba))
        resampling = getattr(Image, "Resampling", Image)
        resized = img.resize((dst_w, dst_h), resampling.LANCZOS)
        return bytearray(resized.tobytes())
    except Exception:
        pass

    out = bytearray(dst_w * dst_h * 4)
    scale_x = src_w / dst_w
    scale_y = src_h / dst_h
    src_stride = src_w * 4

    for y in range(dst_h):
        fy = (y + 0.5) * scale_y - 0.5
        y0 = max(0, min(src_h - 1, int(math.floor(fy))))
        y1 = min(src_h - 1, y0 + 1)
        wy = fy - y0
        if wy < 0.0:
            wy = 0.0
        wy0 = 1.0 - wy
        row0 = y0 * src_stride
        row1 = y1 * src_stride
        dst_row = y * dst_w * 4

        for x in range(dst_w):
            fx = (x + 0.5) * scale_x - 0.5
            x0 = max(0, min(src_w - 1, int(math.floor(fx))))
            x1 = min(src_w - 1, x0 + 1)
            wx = fx - x0
            if wx < 0.0:
                wx = 0.0
            wx0 = 1.0 - wx

            i00 = row0 + x0 * 4
            i10 = row0 + x1 * 4
            i01 = row1 + x0 * 4
            i11 = row1 + x1 * 4

            w00 = wx0 * wy0
            w10 = wx * wy0
            w01 = wx0 * wy
            w11 = wx * wy

            di = dst_row + x * 4
            for c in range(4):
                val = (
                    src_rgba[i00 + c] * w00
                    + src_rgba[i10 + c] * w10
                    + src_rgba[i01 + c] * w01
                    + src_rgba[i11 + c] * w11
                )
                out[di + c] = max(0, min(255, int(val + 0.5)))

    return out


def apply_circular_mask(size: int, rgba: bytearray) -> bytearray:
    """Apply an anti-aliased circular mask for `ic_launcher_*_round.png`."""
    out = bytearray(rgba)
    center = (size - 1) / 2.0
    radius = size * 0.485
    for y in range(size):
        dy = y - center
        row_off = y * size * 4
        for x in range(size):
            dx = x - center
            dist = math.hypot(dx, dy)
            if dist > radius + 0.75:
                out[row_off + x * 4 + 3] = 0
            elif dist > radius - 0.75:
                factor = max(0.0, min(1.0, (radius + 0.75 - dist) / 1.5))
                idx = row_off + x * 4 + 3
                out[idx] = int(out[idx] * factor)
    return out


def compose_adaptive_foreground(
    src_w: int, src_h: int, src_rgba: bytearray, canvas_size: int
) -> bytearray:
    """
    Place the icon centered inside Android's 108dp adaptive icon safe zone (~64%
    width/height) on a transparent canvas so launcher squircle/circle masks never
    clip the Ditch emblem.
    """
    inner_size = max(1, int(round(canvas_size * 0.64)))
    inner = resize_rgba(src_w, src_h, src_rgba, inner_size, inner_size)
    inner_masked = apply_rounded_rect_mask(inner_size, inner, corner_ratio=0.22)
    canvas = bytearray(canvas_size * canvas_size * 4)
    offset = (canvas_size - inner_size) // 2
    for y in range(inner_size):
        src_start = y * inner_size * 4
        dst_start = ((y + offset) * canvas_size + offset) * 4
        canvas[dst_start : dst_start + inner_size * 4] = inner_masked[
            src_start : src_start + inner_size * 4
        ]
    return canvas


def apply_rounded_rect_mask(
    size: int, rgba: bytearray, corner_ratio: float = 0.22
) -> bytearray:
    """Apply an anti-aliased rounded-square mask."""
    out = bytearray(rgba)
    half = size / 2.0
    r = size * corner_ratio
    inner_half = half - r - 0.5
    for y in range(size):
        ay = abs((y + 0.5) - half)
        row_off = y * size * 4
        for x in range(size):
            ax = abs((x + 0.5) - half)
            qx = max(ax - inner_half, 0.0)
            qy = max(ay - inner_half, 0.0)
            dist = math.hypot(qx, qy) - r
            if dist > 0.75:
                out[row_off + x * 4 + 3] = 0
            elif dist > -0.75:
                factor = max(0.0, min(1.0, (0.75 - dist) / 1.5))
                idx = row_off + x * 4 + 3
                out[idx] = int(out[idx] * factor)
    return out


def _clamp_byte(val: float) -> int:
    if val <= 0.0:
        return 0
    if val >= 255.0:
        return 255
    return int(val + 0.5)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def synthesize_ditch_icon_png(variant: int, size: int = 256) -> bytes:
    """
    Synthesize a crisp, anti-aliased 256x256 RGBA Ditch icon using pure Python
    SDF geometry (used automatically when `assets/ditch_icons/ditch_icon_{n}.png`
    is not yet supplied by the user):
      - Variant 1 (Obsidian Liquid Glass): Deep midnight slate + refractive cyan-silver
        rim + bold geometric "D" soundwave emblem.
      - Variant 2 (Crimson Pulse): Rich obsidian-burgundy gradient + warm rose-amber
        glow + precision "D" emblem.
      - Variant 3 (Frost Minimal): Crisp pearl-platinum surface + obsidian monochrome
        "D" emblem with subtle glass sheen.
    """
    palettes = {
        1: {
            "bg_top": (14.0, 20.0, 32.0),
            "bg_bot": (6.0, 8.0, 14.0),
            "glow": (68.0, 178.0, 255.0),
            "rim": (195.0, 232.0, 255.0),
            "glyph": (244.0, 248.0, 255.0),
            "accent": (88.0, 198.0, 255.0),
            "light": False,
        },
        2: {
            "bg_top": (42.0, 13.0, 26.0),
            "bg_bot": (14.0, 6.0, 11.0),
            "glow": (255.0, 84.0, 124.0),
            "rim": (255.0, 196.0, 170.0),
            "glyph": (255.0, 245.0, 246.0),
            "accent": (255.0, 118.0, 110.0),
            "light": False,
        },
        3: {
            "bg_top": (244.0, 247.0, 252.0),
            "bg_bot": (214.0, 222.0, 234.0),
            "glow": (120.0, 148.0, 196.0),
            "rim": (255.0, 255.0, 255.0),
            "glyph": (18.0, 22.0, 30.0),
            "accent": (46.0, 116.0, 245.0),
            "light": True,
        },
    }
    p = palettes[variant]
    bg_t = p["bg_top"]
    bg_b = p["bg_bot"]
    glow = p["glow"]
    rim = p["rim"]
    glyph = p["glyph"]
    accent = p["accent"]
    is_light = p["light"]

    buf = bytearray(size * size * 4)
    inv_size = 2.0 / size
    aa = 2.2 / size

    for y in range(size):
        ny = (y + 0.5) * inv_size - 1.0  # -1..+1
        t_y = (ny + 1.0) * 0.5
        row_off = y * size * 4

        base_r = bg_t[0] * (1.0 - t_y) + bg_b[0] * t_y
        base_g = bg_t[1] * (1.0 - t_y) + bg_b[1] * t_y
        base_b = bg_t[2] * (1.0 - t_y) + bg_b[2] * t_y

        for x in range(size):
            nx = (x + 0.5) * inv_size - 1.0  # -1..+1

            # Soft ambient radial glow offset toward top-left
            gd = math.hypot(nx + 0.28, ny + 0.34)
            glow_strength = max(0.0, 1.0 - gd * 0.85)
            glow_strength = glow_strength * glow_strength * (0.28 if not is_light else 0.16)

            r = base_r + (glow[0] - base_r) * glow_strength
            g = base_g + (glow[1] - base_g) * glow_strength
            b = base_b + (glow[2] - base_b) * glow_strength

            # Subtle frosted-glass inner capsule border (rounded square SDF)
            qbx = max(abs(nx) - 0.56, 0.0)
            qby = max(abs(ny) - 0.56, 0.0)
            box_sdf = math.hypot(qbx, qby) - 0.24
            rim_band = 1.0 - _smoothstep(0.0, 0.032, abs(box_sdf))
            rim_alpha = rim_band * (0.30 if not is_light else 0.55)
            if rim_alpha > 0.001:
                r = r * (1.0 - rim_alpha) + rim[0] * rim_alpha
                g = g * (1.0 - rim_alpha) + rim[1] * rim_alpha
                b = b * (1.0 - rim_alpha) + rim[2] * rim_alpha

            # Diagonal liquid-glass specular sheen in upper half
            sheen = _smoothstep(0.35, -0.85, nx * 0.65 + ny) * 0.09
            r += (255.0 - r) * sheen
            g += (255.0 - g) * sheen
            b += (255.0 - b) * sheen

            # Geometric "D" monogram SDF:
            # Outer half-capsule centered slightly left + inner cutout + acoustic bar
            # Stem rectangle: x in [-0.36, -0.14], y in [-0.40, 0.40]
            # Arc centered at (-0.12, 0.0), outer radius 0.40, inner radius 0.19
            dx_arc = max(nx - (-0.12), 0.0)
            outer_d = math.hypot(dx_arc, ny) - 0.40
            # Clip left edge of outer D at x = -0.34
            outer_d = max(outer_d, -0.34 - nx)
            # Clip top & bottom cleanly at +/-0.40
            outer_d = max(outer_d, abs(ny) - 0.40)

            inner_d = math.hypot(max(nx - (-0.12), 0.0), ny) - 0.19
            inner_d = max(inner_d, -0.14 - nx)
            inner_d = max(inner_d, abs(ny) - 0.19)

            # Final hollow "D" SDF = intersection(outer_d, -inner_d)
            d_sdf = max(outer_d, -inner_d)
            glyph_alpha = 1.0 - _smoothstep(-aa, aa, d_sdf)

            # Accent resonance dot nestled inside the "D" curve
            dot_sdf = math.hypot(nx - (-0.01), ny) - 0.078
            dot_alpha = 1.0 - _smoothstep(-aa, aa, dot_sdf)

            if glyph_alpha > 0.001:
                r = r * (1.0 - glyph_alpha) + glyph[0] * glyph_alpha
                g = g * (1.0 - glyph_alpha) + glyph[1] * glyph_alpha
                b = b * (1.0 - glyph_alpha) + glyph[2] * glyph_alpha

            if dot_alpha > 0.001:
                r = r * (1.0 - dot_alpha) + accent[0] * dot_alpha
                g = g * (1.0 - dot_alpha) + accent[1] * dot_alpha
                b = b * (1.0 - dot_alpha) + accent[2] * dot_alpha

            di = row_off + x * 4
            buf[di] = _clamp_byte(r)
            buf[di + 1] = _clamp_byte(g)
            buf[di + 2] = _clamp_byte(b)
            buf[di + 3] = 255

    return encode_rgba_png(size, size, bytes(buf))


# ---------------------------------------------------------------------------
# Step 1: Purge Legacy Placeholder Vinyl Icons
# ---------------------------------------------------------------------------


def purge_legacy_vinyl_icons(res_dir: Path, logger: PatchLogger) -> int:
    """Remove all 31+ placeholder vinyl launcher icons from res/mipmap-* and res/drawable*."""
    removed_count = 0
    if not res_dir.exists():
        logger.warn(f"Resource directory not found: {res_dir}")
        return 0

    for sub in sorted(res_dir.iterdir()):
        if not sub.is_dir():
            continue
        if not (sub.name.startswith("mipmap") or sub.name.startswith("drawable")):
            continue
        for candidate in sorted(sub.iterdir()):
            if not candidate.is_file():
                continue
            stem = candidate.stem
            if any(pat.match(stem) for pat in LEGACY_VINYL_ICON_PATTERNS):
                remove_file_safe(candidate, logger)
                removed_count += 1

    logger.info(f"Legacy placeholder vinyl icon cleanup complete ({removed_count} files removed).")
    return removed_count


# ---------------------------------------------------------------------------
# Step 2: Generate Clean 3-Icon Mipmaps, Adaptive XMLs & Shortcut Drawables
# ---------------------------------------------------------------------------


def build_ditch_icon_resources(
    repo_root: Path, res_dir: Path, logger: PatchLogger
) -> None:
    """
    Ensure `assets/ditch_icons/ditch_icon_{1,2,3}.png` exist (synthesizing any
    missing PNGs via pure-Python zlib/struct) and generate ONLY the mipmaps,
    adaptive icon XMLs, preview drawables, and `+` custom shortcut vectors needed
    for the 3-icon switcher.
    """
    assets_icons_dir = repo_root / "assets" / "ditch_icons"
    if not logger.dry_run:
        assets_icons_dir.mkdir(parents=True, exist_ok=True)

    # Adaptive icon background colors XML
    colors_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        f'    <color name="ditch_icon_1_bg">{DITCH_ICON_SPECS[0].bg_hex}</color>\n'
        f'    <color name="ditch_icon_2_bg">{DITCH_ICON_SPECS[1].bg_hex}</color>\n'
        f'    <color name="ditch_icon_3_bg">{DITCH_ICON_SPECS[2].bg_hex}</color>\n'
        "</resources>\n"
    )
    validate_xml_or_raise(colors_xml, "ditch_icon_colors.xml")
    write_text_idempotent(res_dir / "values" / "ditch_icon_colors.xml", colors_xml, logger)

    for spec in DITCH_ICON_SPECS:
        source_png_path = assets_icons_dir / spec.asset_filename
        if source_png_path.exists():
            logger.info(f"Using existing icon asset: {source_png_path}")
            png_bytes = source_png_path.read_bytes()
        else:
            logger.info(
                f"Synthesizing pure-Python PNG asset: {source_png_path} (variant {spec.index})"
            )
            png_bytes = synthesize_ditch_icon_png(spec.index, size=256)
            write_bytes_idempotent(source_png_path, png_bytes, logger)

        decoded = decode_png_to_rgba(png_bytes)

        if decoded is not None:
            src_w, src_h, src_rgba = decoded

            # Generate mipmap densities (square + circular round + adaptive foreground)
            for density, px in DENSITY_SIZES.items():
                density_dir = res_dir / f"mipmap-{density}"

                scaled = resize_rgba(src_w, src_h, src_rgba, px, px)
                square_png = encode_rgba_png(px, px, bytes(scaled))
                write_bytes_idempotent(
                    density_dir / f"{spec.mipmap_name}.png", square_png, logger
                )

                round_rgba = apply_circular_mask(px, scaled)
                round_png = encode_rgba_png(px, px, bytes(round_rgba))
                write_bytes_idempotent(
                    density_dir / f"{spec.round_mipmap_name}.png", round_png, logger
                )

                fg_px = ADAPTIVE_FOREGROUND_SIZES[density]
                fg_rgba = compose_adaptive_foreground(src_w, src_h, src_rgba, fg_px)
                fg_png = encode_rgba_png(fg_px, fg_px, bytes(fg_rgba))
                write_bytes_idempotent(
                    density_dir / f"{spec.foreground_name}.png", fg_png, logger
                )

            # High-res preview drawable for the in-app Icon Switcher UI
            preview_px = min(256, max(src_w, src_h))
            preview_rgba = resize_rgba(src_w, src_h, src_rgba, preview_px, preview_px)
            preview_png = encode_rgba_png(preview_px, preview_px, bytes(preview_rgba))
            write_bytes_idempotent(
                res_dir / "drawable-nodpi" / f"{spec.preview_drawable_name}.png",
                preview_png,
                logger,
            )
        else:
            # Safe fallback if user supplied an exotic interlaced/16-bit PNG without Pillow
            logger.warn(
                f"Could not decode {source_png_path} with built-in decoder; copying verbatim "
                "to mipmap-xxxhdpi and drawable-nodpi."
            )
            write_bytes_idempotent(
                res_dir / "mipmap-xxxhdpi" / f"{spec.mipmap_name}.png", png_bytes, logger
            )
            write_bytes_idempotent(
                res_dir / "mipmap-xxxhdpi" / f"{spec.round_mipmap_name}.png",
                png_bytes,
                logger,
            )
            write_bytes_idempotent(
                res_dir / "mipmap-xxxhdpi" / f"{spec.foreground_name}.png",
                png_bytes,
                logger,
            )
            write_bytes_idempotent(
                res_dir / "drawable-nodpi" / f"{spec.preview_drawable_name}.png",
                png_bytes,
                logger,
            )

        # Adaptive icon XML descriptors (API 26+)
        bg_color_ref = f"@color/ditch_icon_{spec.index}_bg"
        adaptive_xml = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
            f'    <background android:drawable="{bg_color_ref}" />\n'
            f'    <foreground android:drawable="@mipmap/{spec.foreground_name}" />\n'
            "</adaptive-icon>\n"
        )
        validate_xml_or_raise(adaptive_xml, f"{spec.mipmap_name}.xml")
        write_text_idempotent(
            res_dir / "mipmap-anydpi-v26" / f"{spec.mipmap_name}.xml",
            adaptive_xml,
            logger,
        )
        write_text_idempotent(
            res_dir / "mipmap-anydpi-v26" / f"{spec.round_mipmap_name}.xml",
            adaptive_xml,
            logger,
        )

    # Vector drawables used by the Icon Switcher & "+" Custom home-screen shortcut tile
    plus_vector_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
        '    android:width="24dp"\n'
        '    android:height="24dp"\n'
        '    android:viewportWidth="24"\n'
        '    android:viewportHeight="24">\n'
        '    <path\n'
        '        android:fillColor="#FFFFFFFF"\n'
        '        android:pathData="M19,13h-6v6h-2v-6H5v-2h6V5h2v6h6v2z" />\n'
        "</vector>\n"
    )
    validate_xml_or_raise(plus_vector_xml, "ic_ditch_plus.xml")
    write_text_idempotent(
        res_dir / "drawable" / "ic_ditch_plus.xml", plus_vector_xml, logger
    )

    check_vector_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
        '    android:width="24dp"\n'
        '    android:height="24dp"\n'
        '    android:viewportWidth="24"\n'
        '    android:viewportHeight="24">\n'
        '    <path\n'
        '        android:fillColor="#FFFFFFFF"\n'
        '        android:pathData="M9,16.17L4.83,12l-1.42,1.41L9,19 21,7l-1.41,-1.41z" />\n'
        "</vector>\n"
    )
    validate_xml_or_raise(check_vector_xml, "ic_ditch_check.xml")
    write_text_idempotent(
        res_dir / "drawable" / "ic_ditch_check.xml", check_vector_xml, logger
    )

    image_vector_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
        '    android:width="24dp"\n'
        '    android:height="24dp"\n'
        '    android:viewportWidth="24"\n'
        '    android:viewportHeight="24">\n'
        '    <path\n'
        '        android:fillColor="#FFFFFFFF"\n'
        '        android:pathData="M21,19V5c0,-1.1 -0.9,-2 -2,-2H5c-1.1,0 -2,0.9 -2,2v14c0,1.1 0.9,2 2,2h14c1.1,0 2,-0.9 2,-2zM8.5,13.5l2.5,3.01L14.5,12l4.5,6H5l3.5,-4.5z" />\n'
        "</vector>\n"
    )
    validate_xml_or_raise(image_vector_xml, "ic_ditch_image.xml")
    write_text_idempotent(
        res_dir / "drawable" / "ic_ditch_image.xml", image_vector_xml, logger
    )


# ---------------------------------------------------------------------------
# Step 3: Branding Strings & Gradle applicationId
# ---------------------------------------------------------------------------


def patch_strings_resources(res_dir: Path, logger: PatchLogger) -> None:
    """
    Update `app_name` to "Ditch" in `values/strings.xml` and generate a clean,
    strictly XML-escaped `values/ditch_icons_strings.xml` for the 3-Icon Switcher
    and Custom Home-Screen Shortcut UI.
    """
    strings_path = res_dir / "values" / "strings.xml"
    if strings_path.exists():
        original_xml = strings_path.read_text(encoding="utf-8")
        patched_xml = re.sub(
            r'(<string\s+name="app_name"[^>]*>)(.*?)(</string>)',
            rf"\1{escape_android_string_resource(DITCH_APP_NAME)}\3",
            original_xml,
            count=1,
            flags=re.DOTALL,
        )
        validate_xml_or_raise(patched_xml, str(strings_path))
        write_text_idempotent(strings_path, patched_xml, logger)
    else:
        logger.warn(f"Base strings.xml not found at {strings_path}; skipping app_name patch.")

    ditch_strings: Sequence[Tuple[str, str]] = (
        ("ditch_app_icon_section_title", "App Icon & Launcher"),
        ("ditch_app_icon_section_subtitle", "Switch native launcher icons or pin a custom home-screen shortcut"),
        ("ditch_icon_1_label", "Obsidian"),
        ("ditch_icon_2_label", "Crimson"),
        ("ditch_icon_3_label", "Frost"),
        ("ditch_icon_custom_label", "Custom"),
        ("ditch_icon_switched_toast", "Launcher icon updated. Your launcher may refresh shortly."),
        ("ditch_icon_switch_failed", "Could not switch launcher icon"),
        ("ditch_custom_shortcut_title", "Custom Home-Screen Shortcut"),
        ("ditch_custom_shortcut_desc", "Choose any image & label to pin a custom Ditch shortcut to your home screen."),
        ("ditch_custom_shortcut_name_label", "Shortcut Name"),
        ("ditch_custom_shortcut_pick_image", "Choose Custom Image"),
        ("ditch_custom_shortcut_change_image", "Change Image"),
        ("ditch_custom_shortcut_pin", "Add to Home Screen"),
        ("ditch_custom_shortcut_pinned_toast", "Custom shortcut request sent to your launcher"),
        ("ditch_custom_shortcut_unsupported", "Your current launcher does not support pinned shortcuts"),
        ("ditch_custom_shortcut_cancel", "Cancel"),
    )

    lines = ['<?xml version="1.0" encoding="utf-8"?>', "<resources>"]
    for key, value in ditch_strings:
        escaped = escape_android_string_resource(value)
        lines.append(f'    <string name="{key}">{escaped}</string>')
    lines.append("</resources>")
    ditch_strings_xml = "\n".join(lines) + "\n"

    validate_xml_or_raise(ditch_strings_xml, "ditch_icons_strings.xml")
    write_text_idempotent(
        res_dir / "values" / "ditch_icons_strings.xml", ditch_strings_xml, logger
    )


def patch_app_gradle_application_id(repo_root: Path, logger: PatchLogger) -> None:
    """
    Patch `applicationId` to `com.ditch.music` in `app/build.gradle.kts` or
    `app/build.gradle` while strictly preserving `namespace = "com.metrolist.music"`
    so Meld's Room database v41, Hilt graphs, and `R` references stay intact.
    """
    candidates = [
        repo_root / "app" / "build.gradle.kts",
        repo_root / "app" / "build.gradle",
    ]
    gradle_path = next((p for p in candidates if p.exists()), None)
    if gradle_path is None:
        logger.warn("No app/build.gradle(.kts) found; skipping applicationId patch.")
        return

    content = gradle_path.read_text(encoding="utf-8")
    original = content

    if gradle_path.suffix == ".kts":
        content, count = re.subn(
            r'(\bapplicationId\s*=\s*")([^"]+)(")',
            rf'\1{DITCH_APPLICATION_ID}\3',
            content,
            count=1,
        )
    else:
        content, count = re.subn(
            r'(\bapplicationId\s+["\'])([^"\']+)(["\'])',
            rf'\1{DITCH_APPLICATION_ID}\3',
            content,
            count=1,
        )

    if count == 0:
        logger.warn(
            f"Could not find `applicationId` declaration inside {gradle_path}; left untouched."
        )
        return

    # Verify namespace was never accidentally altered
    if f'namespace = "{KOTLIN_BASE_NAMESPACE}"' not in content and f"namespace '{KOTLIN_BASE_NAMESPACE}'" not in content:
        if "namespace" in original and KOTLIN_BASE_NAMESPACE in original:
            logger.warn("Namespace safeguard triggered; preserving original gradle file.")
            return

    write_text_idempotent(gradle_path, content, logger)


# ---------------------------------------------------------------------------
# Step 4: Patch AndroidManifest.xml (Disable Base Launcher Entry + 3 Aliases)
# ---------------------------------------------------------------------------


def _qname(local: str, ns: str = ANDROID_NS) -> str:
    return f"{{{ns}}}{local}"


def _register_manifest_namespaces(raw_xml: str) -> None:
    """Register every xmlns:* declaration present in AndroidManifest.xml before parsing."""
    ET.register_namespace("android", ANDROID_NS)
    ET.register_namespace("tools", TOOLS_NS)
    for prefix, uri in re.findall(r'xmlns:([A-Za-z0-9_]+)="([^"]+)"', raw_xml):
        ET.register_namespace(prefix, uri)


def _is_launcher_intent_filter(intent_filter: ET.Element) -> bool:
    for cat in intent_filter.findall("category"):
        if cat.get(_qname("name")) == "android.intent.category.LAUNCHER":
            return True
    return False


def _create_alias_element(spec: DitchIconSpec, target_activity: str) -> ET.Element:
    alias = ET.Element(
        "activity-alias",
        {
            _qname("name"): f"{KOTLIN_BASE_NAMESPACE}.{spec.alias_simple_name}",
            _qname("enabled"): "true" if spec.enabled_by_default else "false",
            _qname("exported"): "true",
            _qname("icon"): f"@mipmap/{spec.mipmap_name}",
            _qname("roundIcon"): f"@mipmap/{spec.round_mipmap_name}",
            _qname("label"): "@string/app_name",
            _qname("targetActivity"): target_activity,
        },
    )
    intent_filter = ET.SubElement(alias, "intent-filter")
    ET.SubElement(
        intent_filter,
        "action",
        {_qname("name"): "android.intent.action.MAIN"},
    )
    ET.SubElement(
        intent_filter,
        "category",
        {_qname("name"): "android.intent.category.LAUNCHER"},
    )
    ET.SubElement(
        intent_filter,
        "category",
        {_qname("name"): "android.intent.category.DEFAULT"},
    )
    return alias


def patch_android_manifest(manifest_path: Path, logger: PatchLogger) -> None:
    """
    Configure `app/src/main/AndroidManifest.xml` idempotently:
      - Updates `<application>` icon, roundIcon, and label to Ditch defaults.
      - Ensures `INSTALL_SHORTCUT` permission exists for legacy launchers.
      - Removes the base LAUNCHER category/filter from `MainActivity` (keeping
        `MainActivity` enabled & exported so deep links, widgets, notifications,
        and activity-aliases resolve cleanly).
      - Purges any old/vinyl/duplicate `<activity-alias>` entries.
      - Inserts 3 clean `<activity-alias>` entries: `DitchAlias1` (enabled),
        `DitchAlias2` (disabled), and `DitchAlias3` (disabled).
    """
    if not manifest_path.exists():
        logger.warn(f"AndroidManifest.xml not found at {manifest_path}; skipping manifest patch.")
        return

    raw_xml = manifest_path.read_text(encoding="utf-8")
    _register_manifest_namespaces(raw_xml)
    root = ET.fromstring(raw_xml.encode("utf-8"))
    tree = ET.ElementTree(root)

    # Ensure shortcut install permission for older launchers
    existing_perms = {
        elem.get(_qname("name"))
        for elem in root.findall("uses-permission")
    }
    shortcut_perm = "com.android.launcher.permission.INSTALL_SHORTCUT"
    if shortcut_perm not in existing_perms:
        perm_elem = ET.Element("uses-permission", {_qname("name"): shortcut_perm})
        root.insert(0, perm_elem)

    application = root.find("application")
    if application is None:
        raise RuntimeError(f"Invalid AndroidManifest.xml: missing <application> in {manifest_path}")

    # Update application default icon & label
    application.set(_qname("icon"), f"@mipmap/{DITCH_ICON_SPECS[0].mipmap_name}")
    application.set(_qname("roundIcon"), f"@mipmap/{DITCH_ICON_SPECS[0].round_mipmap_name}")
    application.set(_qname("label"), "@string/app_name")

    # Locate MainActivity
    main_activity: Optional[ET.Element] = None
    for act in application.findall("activity"):
        act_name = act.get(_qname("name"), "")
        if (
            act_name == ".MainActivity"
            or act_name.endswith(".MainActivity")
            or act_name == "MainActivity"
        ):
            main_activity = act
            break

    if main_activity is None:
        raise RuntimeError(
            f"Could not find MainActivity declaration in {manifest_path}"
        )

    target_activity_name = main_activity.get(_qname("name"), f"{KOTLIN_BASE_NAMESPACE}.MainActivity")
    if target_activity_name.startswith("."):
        target_activity_name = f"{KOTLIN_BASE_NAMESPACE}{target_activity_name}"
        main_activity.set(_qname("name"), target_activity_name)

    # Keep MainActivity enabled & exported so aliases, deep links, and widgets work,
    # while removing the base LAUNCHER entry so ONLY DitchAlias1..3 appear in the launcher.
    main_activity.set(_qname("enabled"), "true")
    main_activity.set(_qname("exported"), "true")

    for intent_filter in list(main_activity.findall("intent-filter")):
        if _is_launcher_intent_filter(intent_filter):
            # Remove LAUNCHER category; also remove MAIN action if this filter was purely launcher
            for cat in list(intent_filter.findall("category")):
                if cat.get(_qname("name")) == "android.intent.category.LAUNCHER":
                    intent_filter.remove(cat)
            non_main_actions = [
                a for a in intent_filter.findall("action")
                if a.get(_qname("name")) != "android.intent.action.MAIN"
            ]
            if not non_main_actions:
                main_activity.remove(intent_filter)
            else:
                for act_elem in list(intent_filter.findall("action")):
                    if act_elem.get(_qname("name")) == "android.intent.action.MAIN":
                        intent_filter.remove(act_elem)

    # Remove all legacy vinyl/launcher/ditch activity-alias elements for strict idempotency
    for alias in list(application.findall("activity-alias")):
        alias_name = alias.get(_qname("name"), "")
        alias_target = alias.get(_qname("targetActivity"), "")
        has_launcher = any(
            _is_launcher_intent_filter(flt) for flt in alias.findall("intent-filter")
        )
        if (
            LEGACY_ALIAS_NAME_RE.search(alias_name)
            or (has_launcher and ("MainActivity" in alias_target))
        ):
            application.remove(alias)

    # Insert the 3 clean DitchAlias entries immediately after MainActivity
    app_children = list(application)
    insert_index = app_children.index(main_activity) + 1
    for offset, spec in enumerate(DITCH_ICON_SPECS):
        application.insert(
            insert_index + offset,
            _create_alias_element(spec, target_activity_name),
        )

    indent_xml_tree(tree)
    serialized = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8") + "\n"
    validate_xml_or_raise(serialized, str(manifest_path))
    write_text_idempotent(manifest_path, serialized, logger)


# ---------------------------------------------------------------------------
# Step 5: Generate Modular Kotlin Icon Preferences, Manager & Compose Switcher
# ---------------------------------------------------------------------------

DITCH_ICON_PREFERENCES_KT = """\
package com.metrolist.music.constants

import androidx.annotation.DrawableRes
import androidx.annotation.MipmapRes
import androidx.annotation.StringRes
import androidx.datastore.preferences.core.stringPreferencesKey
import com.metrolist.music.R

/**
 * DataStore preference keys for the Ditch 3-Icon Switcher & Custom Home-Screen Shortcut.
 *
 * Kept under `com.metrolist.music.constants` so existing Meld Settings, Appearance,
 * and Mornye Liquid Glass modules can read and update them via `rememberPreference`.
 */
val DitchActiveIconKey = stringPreferencesKey("ditch_active_launcher_icon")
val DitchCustomShortcutLabelKey = stringPreferencesKey("ditch_custom_shortcut_label")
val DitchCustomShortcutUriKey = stringPreferencesKey("ditch_custom_shortcut_uri")

/**
 * Strictly 3 clean, first-class Ditch launcher icons backed by AndroidManifest
 * `<activity-alias>` entries (`DitchAlias1`, `DitchAlias2`, `DitchAlias3`).
 */
enum class DitchIconOption(
    val key: String,
    val aliasClassName: String,
    @StringRes val labelRes: Int,
    @DrawableRes val previewDrawableRes: Int,
    @MipmapRes val mipmapRes: Int,
) {
    ICON_1(
        key = "ditch_icon_1",
        aliasClassName = "com.metrolist.music.DitchAlias1",
        labelRes = R.string.ditch_icon_1_label,
        previewDrawableRes = R.drawable.ditch_icon_1_preview,
        mipmapRes = R.mipmap.ic_launcher_ditch_1,
    ),
    ICON_2(
        key = "ditch_icon_2",
        aliasClassName = "com.metrolist.music.DitchAlias2",
        labelRes = R.string.ditch_icon_2_label,
        previewDrawableRes = R.drawable.ditch_icon_2_preview,
        mipmapRes = R.mipmap.ic_launcher_ditch_2,
    ),
    ICON_3(
        key = "ditch_icon_3",
        aliasClassName = "com.metrolist.music.DitchAlias3",
        labelRes = R.string.ditch_icon_3_label,
        previewDrawableRes = R.drawable.ditch_icon_3_preview,
        mipmapRes = R.mipmap.ic_launcher_ditch_3,
    );

    companion object {
        fun fromKey(key: String?): DitchIconOption =
            entries.firstOrNull { it.key == key } ?: ICON_1
    }
}
"""

DITCH_LAUNCHER_ICON_MANAGER_KT = """\
package com.metrolist.music.ditch.icons

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat
import com.metrolist.music.MainActivity
import com.metrolist.music.R
import com.metrolist.music.constants.DitchIconOption
import timber.log.Timber
import java.util.UUID
import kotlin.math.min

/**
 * Native launcher icon switcher & custom home-screen shortcut pinning manager for Ditch.
 *
 * Exclusively toggles `DitchAlias1`, `DitchAlias2`, and `DitchAlias3` via
 * `PackageManager.setComponentEnabledSetting(..., COMPONENT_ENABLED_STATE_ENABLED /
 * COMPONENT_ENABLED_STATE_DISABLED, PackageManager.DONT_KILL_APP)`.
 */
object DitchLauncherIconManager {

    /**
     * Enables [selected] FIRST, then disables the remaining two aliases so Android's
     * launcher never observes zero active launcher icons during the switch.
     */
    fun applyLauncherIcon(context: Context, selected: DitchIconOption): Result<Unit> =
        runCatching {
            val pm = context.packageManager
            val packageName = context.packageName

            val targetComponent = ComponentName(packageName, selected.aliasClassName)
            pm.setComponentEnabledSetting(
                targetComponent,
                PackageManager.COMPONENT_ENABLED_STATE_ENABLED,
                PackageManager.DONT_KILL_APP,
            )

            DitchIconOption.entries
                .filter { it != selected }
                .forEach { other ->
                    val otherComponent = ComponentName(packageName, other.aliasClassName)
                    pm.setComponentEnabledSetting(
                        otherComponent,
                        PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
                        PackageManager.DONT_KILL_APP,
                    )
                }
        }.onFailure { err ->
            Timber.tag("DitchIconManager").e(err, "Failed to switch launcher icon to %s", selected.key)
        }

    /**
     * Reads the currently enabled `<activity-alias>` directly from [PackageManager].
     */
    fun getCurrentActiveIcon(context: Context): DitchIconOption {
        val pm = context.packageManager
        val packageName = context.packageName
        for (option in DitchIconOption.entries) {
            val state = pm.getComponentEnabledSetting(
                ComponentName(packageName, option.aliasClassName),
            )
            if (state == PackageManager.COMPONENT_ENABLED_STATE_ENABLED) {
                return option
            }
        }
        return DitchIconOption.ICON_1
    }

    /**
     * Pins a custom home-screen shortcut launching Ditch (`MainActivity`) with a
     * user-selected image and label via `ShortcutManagerCompat.requestPinShortcut`.
     */
    fun pinCustomHomeScreenShortcut(
        context: Context,
        label: String,
        imageUri: Uri?,
    ): Result<Boolean> =
        runCatching {
            if (!ShortcutManagerCompat.isRequestPinShortcutSupported(context)) {
                return@runCatching false
            }

            val cleanLabel = label.trim().ifBlank { context.getString(R.string.app_name) }
            val iconCompat = imageUri
                ?.let { decodeCenterCroppedBitmap(context, it, targetSizePx = 256) }
                ?.let { IconCompat.createWithBitmap(it) }
                ?: IconCompat.createWithResource(context, DitchIconOption.ICON_1.mipmapRes)

            val launchIntent = Intent(context, MainActivity::class.java).apply {
                action = Intent.ACTION_MAIN
                addCategory(Intent.CATEGORY_LAUNCHER)
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            }

            val shortcutId = "ditch_custom_${UUID.randomUUID()}"
            val shortcutInfo = ShortcutInfoCompat.Builder(context, shortcutId)
                .setShortLabel(cleanLabel)
                .setLongLabel(cleanLabel)
                .setIcon(iconCompat)
                .setIntent(launchIntent)
                .build()

            ShortcutManagerCompat.requestPinShortcut(context, shortcutInfo, null)
        }.onFailure { err ->
            Timber.tag("DitchIconManager").e(err, "Failed to pin custom home-screen shortcut")
        }

    /**
     * Safely decodes and center-crops a user-picked image URI into a square bitmap
     * suitable for Android home-screen shortcuts without excessive memory usage.
     */
    private fun decodeCenterCroppedBitmap(
        context: Context,
        uri: Uri,
        targetSizePx: Int,
    ): Bitmap? {
        val resolver = context.contentResolver

        // Pass 1: Read bounds only
        val boundsOpts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        resolver.openInputStream(uri)?.use { stream ->
            BitmapFactory.decodeStream(stream, null, boundsOpts)
        } ?: return null

        val srcWidth = boundsOpts.outWidth
        val srcHeight = boundsOpts.outHeight
        if (srcWidth <= 0 || srcHeight <= 0) return null

        var sampleSize = 1
        while (srcWidth / (sampleSize * 2) >= targetSizePx && srcHeight / (sampleSize * 2) >= targetSizePx) {
            sampleSize *= 2
        }

        // Pass 2: Decode downsampled bitmap
        val decodeOpts = BitmapFactory.Options().apply { inSampleSize = sampleSize }
        val decoded = resolver.openInputStream(uri)?.use { stream ->
            BitmapFactory.decodeStream(stream, null, decodeOpts)
        } ?: return null

        val edge = min(decoded.width, decoded.height)
        val xOffset = (decoded.width - edge) / 2
        val yOffset = (decoded.height - edge) / 2
        val square = Bitmap.createBitmap(decoded, xOffset, yOffset, edge, edge)
        if (square != decoded) {
            decoded.recycle()
        }

        if (square.width == targetSizePx && square.height == targetSizePx) {
            return square
        }
        val scaled = Bitmap.createScaledBitmap(square, targetSizePx, targetSizePx, true)
        if (scaled != square) {
            square.recycle()
        }
        return scaled
    }
}
"""

DITCH_ICON_SWITCHER_SECTION_KT = """\
package com.metrolist.music.ui.component

import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import com.metrolist.music.R
import com.metrolist.music.constants.DitchActiveIconKey
import com.metrolist.music.constants.DitchCustomShortcutLabelKey
import com.metrolist.music.constants.DitchCustomShortcutUriKey
import com.metrolist.music.constants.DitchIconOption
import com.metrolist.music.ditch.icons.DitchLauncherIconManager
import com.metrolist.music.utils.rememberPreference

/**
 * Clean, zero-clutter 3-Icon Switcher + `+` Custom Home-Screen Shortcut tile.
 *
 * Adapts smoothly to both Material You and Mornye Liquid Glass containers via
 * [useLiquidGlass], so Appearance/Settings screens in later parts can embed it
 * directly without duplicating icon-switching logic.
 */
@Composable
fun DitchIconSwitcherSection(
    modifier: Modifier = Modifier,
    useLiquidGlass: Boolean = false,
) {
    val context = LocalContext.current
    val (storedIconKey, setStoredIconKey) = rememberPreference(
        key = DitchActiveIconKey,
        defaultValue = DitchIconOption.ICON_1.key,
    )
    val (savedShortcutLabel, setSavedShortcutLabel) = rememberPreference(
        key = DitchCustomShortcutLabelKey,
        defaultValue = stringResource(R.string.app_name),
    )
    val (savedShortcutUri, setSavedShortcutUri) = rememberPreference(
        key = DitchCustomShortcutUriKey,
        defaultValue = "",
    )

    var activeOption by remember(storedIconKey) {
        mutableStateOf(DitchIconOption.fromKey(storedIconKey))
    }

    // Sync DataStore with the real PackageManager alias state on first display
    LaunchedEffect(Unit) {
        val realActive = DitchLauncherIconManager.getCurrentActiveIcon(context)
        activeOption = realActive
        if (storedIconKey != realActive.key) {
            setStoredIconKey(realActive.key)
        }
    }

    var showCustomShortcutDialog by rememberSaveable { mutableStateOf(false) }

    val containerColor = if (useLiquidGlass) {
        Color.White.copy(alpha = 0.08f)
    } else {
        MaterialTheme.colorScheme.surfaceContainerHigh
    }
    val containerBorder = if (useLiquidGlass) {
        BorderStroke(
            width = 1.dp,
            brush = Brush.linearGradient(
                colors = listOf(
                    Color.White.copy(alpha = 0.32f),
                    Color.White.copy(alpha = 0.08f),
                ),
            ),
        )
    } else {
        null
    }

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(24.dp),
        color = containerColor,
        border = containerBorder,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
        ) {
            Text(
                text = stringResource(R.string.ditch_app_icon_section_title),
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
                color = if (useLiquidGlass) Color.White else MaterialTheme.colorScheme.onSurface,
            )
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = stringResource(R.string.ditch_app_icon_section_subtitle),
                style = MaterialTheme.typography.bodySmall,
                color = if (useLiquidGlass) {
                    Color.White.copy(alpha = 0.72f)
                } else {
                    MaterialTheme.colorScheme.onSurfaceVariant
                },
            )

            Spacer(modifier = Modifier.height(16.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalAlignment = Alignment.Top,
            ) {
                DitchIconOption.entries.forEach { option ->
                    DitchIconTile(
                        option = option,
                        isSelected = activeOption == option,
                        useLiquidGlass = useLiquidGlass,
                        onClick = {
                            if (activeOption != option) {
                                DitchLauncherIconManager.applyLauncherIcon(context, option)
                                    .onSuccess {
                                        activeOption = option
                                        setStoredIconKey(option.key)
                                        Toast.makeText(
                                            context,
                                            R.string.ditch_icon_switched_toast,
                                            Toast.LENGTH_SHORT,
                                        ).show()
                                    }
                                    .onFailure {
                                        Toast.makeText(
                                            context,
                                            R.string.ditch_icon_switch_failed,
                                            Toast.LENGTH_SHORT,
                                        ).show()
                                    }
                            }
                        },
                        modifier = Modifier.weight(1f),
                    )
                }

                DitchCustomShortcutTile(
                    useLiquidGlass = useLiquidGlass,
                    onClick = { showCustomShortcutDialog = true },
                    modifier = Modifier.weight(1f),
                )
            }
        }
    }

    if (showCustomShortcutDialog) {
        DitchCustomShortcutDialog(
            initialLabel = savedShortcutLabel,
            initialImageUri = savedShortcutUri.takeIf { it.isNotBlank() },
            onDismiss = { showCustomShortcutDialog = false },
            onConfirmPin = { label, pickedUri ->
                setSavedShortcutLabel(label)
                setSavedShortcutUri(pickedUri?.toString().orEmpty())
                DitchLauncherIconManager.pinCustomHomeScreenShortcut(
                    context = context,
                    label = label,
                    imageUri = pickedUri,
                ).onSuccess { supported ->
                    val messageRes = if (supported) {
                        R.string.ditch_custom_shortcut_pinned_toast
                    } else {
                        R.string.ditch_custom_shortcut_unsupported
                    }
                    Toast.makeText(context, messageRes, Toast.LENGTH_SHORT).show()
                }.onFailure {
                    Toast.makeText(
                        context,
                        R.string.ditch_custom_shortcut_unsupported,
                        Toast.LENGTH_SHORT,
                    ).show()
                }
                showCustomShortcutDialog = false
            },
        )
    }
}

@Composable
private fun DitchIconTile(
    option: DitchIconOption,
    isSelected: Boolean,
    useLiquidGlass: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val scale by animateFloatAsState(
        targetValue = if (isSelected) 1.04f else 0.96f,
        animationSpec = spring(
            dampingRatio = Spring.DampingRatioMediumBouncy,
            stiffness = Spring.StiffnessMediumLow,
        ),
        label = "ditchIconTileScale",
    )
    val borderColor by animateColorAsState(
        targetValue = when {
            isSelected && useLiquidGlass -> Color.White.copy(alpha = 0.92f)
            isSelected -> MaterialTheme.colorScheme.primary
            useLiquidGlass -> Color.White.copy(alpha = 0.18f)
            else -> MaterialTheme.colorScheme.outlineVariant
        },
        label = "ditchIconTileBorder",
    )

    Column(
        modifier = modifier,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .aspectRatio(1f)
                .graphicsLayer {
                    scaleX = scale
                    scaleY = scale
                }
                .clip(RoundedCornerShape(20.dp))
                .border(
                    width = if (isSelected) 2.5.dp else 1.dp,
                    color = borderColor,
                    shape = RoundedCornerShape(20.dp),
                )
                .clickable(onClick = onClick),
            contentAlignment = Alignment.Center,
        ) {
            Image(
                painter = painterResource(id = option.previewDrawableRes),
                contentDescription = stringResource(id = option.labelRes),
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )

            if (isSelected) {
                Box(
                    modifier = Modifier
                        .align(Alignment.BottomEnd)
                        .padding(6.dp)
                        .size(20.dp)
                        .clip(CircleShape)
                        .background(MaterialTheme.colorScheme.primary),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(
                        painter = painterResource(id = R.drawable.ic_ditch_check),
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.onPrimary,
                        modifier = Modifier.size(13.dp),
                    )
                }
            }
        }

        Spacer(modifier = Modifier.height(6.dp))

        Text(
            text = stringResource(id = option.labelRes),
            style = MaterialTheme.typography.labelMedium,
            fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Normal,
            color = when {
                useLiquidGlass && isSelected -> Color.White
                useLiquidGlass -> Color.White.copy(alpha = 0.72f)
                isSelected -> MaterialTheme.colorScheme.primary
                else -> MaterialTheme.colorScheme.onSurfaceVariant
            },
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
private fun DitchCustomShortcutTile(
    useLiquidGlass: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tileBg = if (useLiquidGlass) {
        Color.White.copy(alpha = 0.12f)
    } else {
        MaterialTheme.colorScheme.secondaryContainer.copy(alpha = 0.65f)
    }
    val tileBorder = if (useLiquidGlass) {
        Color.White.copy(alpha = 0.28f)
    } else {
        MaterialTheme.colorScheme.outlineVariant
    }
    val iconTint = if (useLiquidGlass) {
        Color.White
    } else {
        MaterialTheme.colorScheme.onSecondaryContainer
    }

    Column(
        modifier = modifier,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .aspectRatio(1f)
                .clip(RoundedCornerShape(20.dp))
                .background(tileBg)
                .border(
                    width = 1.dp,
                    color = tileBorder,
                    shape = RoundedCornerShape(20.dp),
                )
                .clickable(onClick = onClick),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painter = painterResource(id = R.drawable.ic_ditch_plus),
                contentDescription = stringResource(R.string.ditch_icon_custom_label),
                tint = iconTint,
                modifier = Modifier.size(30.dp),
            )
        }

        Spacer(modifier = Modifier.height(6.dp))

        Text(
            text = stringResource(R.string.ditch_icon_custom_label),
            style = MaterialTheme.typography.labelMedium,
            color = if (useLiquidGlass) {
                Color.White.copy(alpha = 0.80f)
            } else {
                MaterialTheme.colorScheme.onSurfaceVariant
            },
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
private fun DitchCustomShortcutDialog(
    initialLabel: String,
    initialImageUri: String?,
    onDismiss: () -> Unit,
    onConfirmPin: (label: String, imageUri: Uri?) -> Unit,
) {
    var shortcutName by rememberSaveable { mutableStateOf(initialLabel) }
    var pickedUriString by rememberSaveable { mutableStateOf(initialImageUri) }

    val photoPickerLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.PickVisualMedia(),
    ) { uri ->
        if (uri != null) {
            pickedUriString = uri.toString()
        }
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(text = stringResource(R.string.ditch_custom_shortcut_title)) },
        text = {
            Column(
                modifier = Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    text = stringResource(R.string.ditch_custom_shortcut_desc),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )

                Spacer(modifier = Modifier.height(16.dp))

                Box(
                    modifier = Modifier
                        .size(84.dp)
                        .clip(RoundedCornerShape(22.dp))
                        .background(MaterialTheme.colorScheme.surfaceVariant)
                        .border(
                            width = 1.dp,
                            color = MaterialTheme.colorScheme.outlineVariant,
                            shape = RoundedCornerShape(22.dp),
                        )
                        .clickable {
                            photoPickerLauncher.launch(
                                PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly),
                            )
                        },
                    contentAlignment = Alignment.Center,
                ) {
                    if (!pickedUriString.isNullOrBlank()) {
                        AsyncImage(
                            model = Uri.parse(pickedUriString),
                            contentDescription = null,
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxSize(),
                        )
                    } else {
                        Icon(
                            painter = painterResource(id = R.drawable.ic_ditch_image),
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.size(34.dp),
                        )
                    }
                }

                Spacer(modifier = Modifier.height(12.dp))

                OutlinedButton(
                    onClick = {
                        photoPickerLauncher.launch(
                            PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly),
                        )
                    },
                ) {
                    Text(
                        text = stringResource(
                            if (pickedUriString.isNullOrBlank()) {
                                R.string.ditch_custom_shortcut_pick_image
                            } else {
                                R.string.ditch_custom_shortcut_change_image
                            },
                        ),
                    )
                }

                Spacer(modifier = Modifier.height(12.dp))

                OutlinedTextField(
                    value = shortcutName,
                    onValueChange = { shortcutName = it },
                    singleLine = true,
                    label = { Text(stringResource(R.string.ditch_custom_shortcut_name_label)) },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        },
        confirmButton = {
            Button(
                onClick = {
                    val uri = pickedUriString?.takeIf { it.isNotBlank() }?.let(Uri::parse)
                    onConfirmPin(shortcutName, uri)
                },
            ) {
                Text(stringResource(R.string.ditch_custom_shortcut_pin))
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text(stringResource(R.string.ditch_custom_shortcut_cancel))
            }
        },
    )
}
"""


def resolve_kotlin_base_dir(repo_root: Path) -> Path:
    """Resolve `app/src/main/kotlin/com/metrolist/music` (falling back to java if needed)."""
    kotlin_dir = repo_root / "app" / "src" / "main" / "kotlin" / "com" / "metrolist" / "music"
    if kotlin_dir.exists():
        return kotlin_dir
    java_dir = repo_root / "app" / "src" / "main" / "java" / "com" / "metrolist" / "music"
    if java_dir.exists():
        return java_dir
    # Default to the canonical Meld kotlin source root
    return kotlin_dir


def generate_kotlin_icon_modules(repo_root: Path, logger: PatchLogger) -> None:
    """Write the Ditch icon preference keys, native manager, and Compose switcher UI."""
    base_kt = resolve_kotlin_base_dir(repo_root)

    write_text_idempotent(
        base_kt / "constants" / "DitchIconPreferences.kt",
        DITCH_ICON_PREFERENCES_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ditch" / "icons" / "DitchLauncherIconManager.kt",
        DITCH_LAUNCHER_ICON_MANAGER_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "component" / "DitchIconSwitcherSection.kt",
        DITCH_ICON_SWITCHER_SECTION_KT,
        logger,
    )


# ---------------------------------------------------------------------------
# Step 6: Post-Patch Integrity Verification
# ---------------------------------------------------------------------------


def verify_repository_state(repo_root: Path, logger: PatchLogger) -> List[str]:
    """Run automated sanity checks ensuring manifest, resources, and Room DB are clean."""
    errors: List[str] = []
    if logger.dry_run:
        logger.info("Dry-run active: skipping post-write disk verification.")
        return errors

    res_dir = repo_root / "app" / "src" / "main" / "res"
    manifest_path = repo_root / "app" / "src" / "main" / "AndroidManifest.xml"

    # 1. Verify AndroidManifest.xml aliases & base launcher entry removal
    if manifest_path.exists():
        try:
            root = ET.parse(manifest_path).getroot()
            app_node = root.find("application")
            if app_node is None:
                errors.append("AndroidManifest.xml missing <application> node.")
            else:
                # Confirm MainActivity has NO LAUNCHER category
                for act in app_node.findall("activity"):
                    if "MainActivity" in act.get(_qname("name"), ""):
                        for flt in act.findall("intent-filter"):
                            if _is_launcher_intent_filter(flt):
                                errors.append("MainActivity still contains LAUNCHER intent-filter.")

                # Confirm exactly DitchAlias1 (true), DitchAlias2 (false), DitchAlias3 (false)
                aliases = {
                    a.get(_qname("name"), ""): a.get(_qname("enabled"), "")
                    for a in app_node.findall("activity-alias")
                }
                expected_aliases = {
                    f"{KOTLIN_BASE_NAMESPACE}.{s.alias_simple_name}": (
                        "true" if s.enabled_by_default else "false"
                    )
                    for s in DITCH_ICON_SPECS
                }
                for name, enabled in expected_aliases.items():
                    if aliases.get(name) != enabled:
                        errors.append(
                            f"Alias {name} expected enabled={enabled}, found {aliases.get(name)!r}"
                        )
        except ET.ParseError as exc:
            errors.append(f"AndroidManifest.xml failed XML parse verification: {exc}")

    # 2. Verify all 3 icons exist in drawable-nodpi and mipmap-anydpi-v26
    for spec in DITCH_ICON_SPECS:
        preview = res_dir / "drawable-nodpi" / f"{spec.preview_drawable_name}.png"
        adaptive = res_dir / "mipmap-anydpi-v26" / f"{spec.mipmap_name}.xml"
        if not preview.exists():
            errors.append(f"Missing icon preview drawable: {preview}")
        if not adaptive.exists():
            errors.append(f"Missing adaptive icon XML: {adaptive}")

    # 3. Verify zero legacy vinyl icons remain
    if res_dir.exists():
        for sub in res_dir.iterdir():
            if sub.is_dir() and (sub.name.startswith("mipmap") or sub.name.startswith("drawable")):
                for f in sub.iterdir():
                    if f.is_file() and any(p.match(f.stem) for p in LEGACY_VINYL_ICON_PATTERNS):
                        errors.append(f"Stale vinyl placeholder icon still present: {f}")

    # 4. Verify Room database file (if present in repo) was untouched and retains version 41
    base_kt = resolve_kotlin_base_dir(repo_root)
    db_file = base_kt / "db" / "MusicDatabase.kt"
    if db_file.exists():
        db_text = db_file.read_text(encoding="utf-8", errors="ignore")
        if "InternalDatabase" in db_text and "version = 41" not in db_text:
            logger.warn("Note: InternalDatabase does not literally contain 'version = 41' (left untouched).")

    return errors


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


def detect_repo_root(explicit_root: Optional[str]) -> Path:
    """Resolve the Meld repository root using pathlib.Path."""
    if explicit_root:
        return Path(explicit_root).expanduser().resolve()

    cwd = Path.cwd().resolve()
    if (cwd / "app" / "src" / "main").exists():
        return cwd

    script_parent_root = Path(__file__).resolve().parent.parent
    if (script_parent_root / "app" / "src" / "main").exists():
        return script_parent_root

    return cwd


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Part 1: Patch Meld repository with Ditch branding, manifest aliases, and 3-Icon Switcher."
    )
    parser.add_argument(
        "--repo-root",
        type=str,
        default=None,
        help="Path to the Meld repository root (defaults to CWD or parent of scripts/).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview all file changes without writing to disk.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    repo_root = detect_repo_root(args.repo_root)
    logger = PatchLogger(dry_run=args.dry_run)

    app_main = repo_root / "app" / "src" / "main"
    res_dir = app_main / "res"
    manifest_path = app_main / "AndroidManifest.xml"

    logger.info(f"Repository root: {repo_root}")
    logger.info(f"Target brand: {DITCH_APP_NAME} ({DITCH_APPLICATION_ID})")

    # 1. Purge all 31+ placeholder vinyl icons
    purge_legacy_vinyl_icons(res_dir, logger)

    # 2. Generate clean mipmaps, adaptive icons & shortcut vectors for ditch_icon_1..3
    build_ditch_icon_resources(repo_root, res_dir, logger)

    # 3. Patch branding strings & applicationId (preserving Kotlin namespace & Room v41)
    patch_strings_resources(res_dir, logger)
    patch_app_gradle_application_id(repo_root, logger)

    # 4. Patch AndroidManifest.xml (disable base LAUNCHER entry + add DitchAlias1..3)
    patch_android_manifest(manifest_path, logger)

    # 5. Generate Kotlin preferences, PackageManager icon switcher & Compose UI component
    generate_kotlin_icon_modules(repo_root, logger)

    # 6. Verify output integrity
    errors = verify_repository_state(repo_root, logger)

    print("\n" + "=" * 68)
    print("Ditch Part 1 Summary (Branding, Manifest & 3-Icon Switcher)")
    print("=" * 68)
    print(f"  Created  : {logger.created}")
    print(f"  Updated  : {logger.updated}")
    print(f"  Removed  : {logger.removed}")
    print(f"  Unchanged: {logger.unchanged}")
    print(f"  Warnings : {len(logger.warnings)}")
    print(f"  Errors   : {len(errors)}")

    if errors:
        print("\nVerification Errors:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("\nPart 1 completed cleanly. Ready for Part 2 (UI Engine / Mornye Liquid Glass).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
