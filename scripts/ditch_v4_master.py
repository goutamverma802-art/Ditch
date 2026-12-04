```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — V4 Master Builder
=================================================
Runs cleanly and idempotently right after `1..4` scripts (`1_build_ditch_branding_icons.py`
through `4_build_ditch_offline_storage.py`) to complete the Ditch V4 release:

  1. Branding ("Ditch", `com.ditch.music`, `1.0.0`, `tools:replace="android:label"`)
     & 6-Slot Custom Icon Picker (5 PNGs from root `ditch_icons/` + 1 `+ Custom` shortcut).
  2. 3-Way UI Engine (`Material You` | `Mixed UI` | `Glass UI`) with `isFullGlassUi`,
     finger-draggable refractive glass tab lens on the bottom nav pill (hidden in Material You),
     one-time onboarding, and pinned UI Engine + Additional Features in Settings across all modes.
  3. Opaque `#000000` full-screen Mornye Glass Player (zero ghosting, `MoreVert` menu,
     `SkipPrevious`, `QueueMusic` + swipe-up Queue, live synced Lyrics, animated glass
     progress bar styles, two-column Landscape layout) & combined Online + Offline Glass Library.
  4. Offline local playback (`Code: 3003` fix via `ProgressiveMediaSource` +
     `DefaultExtractorsFactory`), locked manual Offline Mode, Folder-Only Storage Scanner,
     clean `.m3u`/`.m3u8` Importer with Visibility Scope (`Offline Only` | `Online Only` | `Both`),
     10-Band Equalizer + Preset Importer, Hi-Res Analyzer/Badges, and `Download FLAC Version`.
"""
from __future__ import annotations

import argparse
import re
import struct
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Sequence

DENSITIES: Dict[str, int] = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
FG_DENSITIES: Dict[str, int] = {"mdpi": 108, "hdpi": 162, "xhdpi": 216, "xxhdpi": 324, "xxxhdpi": 432}
ANDROID_NS = "http://schemas.android.com/apk/res/android"
TOOLS_NS = "http://schemas.android.com/tools"

GLASS_PLAYER_VECTORS: Dict[str, str] = {
    "ic_ditch_glass_more_vert": "M12,8c1.1,0 2,-0.9 2,-2s-0.9,-2 -2,-2 -2,0.9 -2,2 0.9,2 2,2zM12,10c-1.1,0 -2,0.9 -2,2s0.9,2 2,2 2,-0.9 2,-2 -0.9,-2 -2,-2zM12,16c-1.1,0 -2,0.9 -2,2s0.9,2 2,2 2,-0.9 2,-2 -0.9,-2 -2,-2z",
    "ic_ditch_glass_skip_prev": "M6,6h2v12H6V6zM9.5,12l8.5,6V6l-8.5,6z",
    "ic_ditch_glass_skip_next": "M6,18l8.5,-6L6,6v12zM16,6v12h2V6h-2z",
    "ic_ditch_glass_queue": "M15,6H3v2h12V6zM15,10H3v2h12v-2zM3,16h8v-2H3v2zM17,6v8.18c-0.31,-0.11 -0.65,-0.18 -1,-0.18 -1.66,0 -3,1.34 -3,3s1.34,3 3,3 3,-1.34 3,-3V8h3V6h-5z",
    "ic_ditch_waveform": "M7,18h2V6H7v12zM11,22h2V2h-2v20zM3,14h2v-4H3v4zM15,18h2V6h-2v12zM19,10v4h2v-4h-2z",
}


def write_text(path: Path, text: str, dry_run: bool, stats: Dict[str, int]) -> None:
    norm = text.replace("\r\n", "\n")
    existed = path.exists()
    if existed and path.read_text(encoding="utf-8") == norm:
        stats["unchanged"] += 1
        return
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(norm, encoding="utf-8", newline="\n")
    stats["updated" if existed else "created"] += 1
    print(f"{'[DRY] ' if dry_run else ''}[{'UPD' if existed else 'NEW'}] {path}")


def write_bytes(path: Path, data: bytes, dry_run: bool, stats: Dict[str, int]) -> None:
    existed = path.exists()
    if existed and path.read_bytes() == data:
        stats["unchanged"] += 1
        return
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    stats["updated" if existed else "created"] += 1
    print(f"{'[DRY] ' if dry_run else ''}[{'UPD' if existed else 'NEW'}] {path}")


def find_matching_paren(src: str, open_idx: int) -> int:
    """Return the index immediately AFTER the matching `)` for `src[open_idx] == '('`, or -1."""
    depth = 0
    for i in range(open_idx, len(src)):
        ch = src[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i + 1
    return -1


def normalize_kt_header(src: str, extra_imports: Sequence[str] = ()) -> str:
    """Hoists any `@file:` annotations above `package` and deduplicates all `import` lines."""
    file_annots: List[str] = []
    seen_imports = set()
    imports: List[str] = []
    body: List[str] = []
    pkg_line: Optional[str] = None

    for line in src.splitlines():
        st = line.strip()
        if st.startswith("@file:"):
            if st not in file_annots:
                file_annots.append(st)
            continue
        if pkg_line is None and re.match(r"^package\s+[A-Za-z0-9_.]+$", st):
            pkg_line = st
            continue
        if re.match(r"^import\s+[^\s]+", st):
            if st not in seen_imports:
                seen_imports.add(st)
                imports.append(st)
            continue
        body.append(line)

    for imp in extra_imports:
        full = f"import {imp}"
        if full not in seen_imports:
            seen_imports.add(full)
            imports.append(full)

    head: List[str] = []
    if file_annots:
        head.append("\n".join(file_annots))
    if pkg_line:
        head.append(pkg_line)
    if imports:
        head.append("\n".join(imports))

    cleaned_body = "\n".join(body).lstrip("\n")
    tail = "\n" if src.endswith("\n") else ""
    return ("\n\n".join(head) + ("\n\n" if head else "") + cleaned_body + tail)


def fallback_png(variant: int, size: int = 192) -> bytes:
    palettes = [(14, 22, 36), (48, 14, 28), (235, 240, 248), (16, 42, 38), (34, 20, 52)]
    r0, g0, b0 = palettes[(variant - 1) % len(palettes)]
    rows = bytearray()
    for _ in range(size):
        rows.append(0)
        for _ in range(size):
            rows.extend((r0, g0, b0, 255))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b"")


# ---------------------------------------------------------------------------
# 1. Branding ("Ditch", com.ditch.music, 1.0.0), Vector Icons & 5 Root Icons
# ---------------------------------------------------------------------------

def patch_branding_icons_and_manifest(repo_root: Path, res_dir: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # Write crisp vector drawables used by Glass Player & Audio Quality Badge
    for name, path_data in GLASS_PLAYER_VECTORS.items():
        vx = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
            '    android:width="24dp"\n'
            '    android:height="24dp"\n'
            '    android:viewportWidth="24"\n'
            '    android:viewportHeight="24">\n'
            "    <path\n"
            '        android:fillColor="#FFFFFFFF"\n'
            f'        android:pathData="{path_data}" />\n'
            "</vector>\n"
        )
        ET.fromstring(vx.encode("utf-8"))
        write_text(res_dir / "drawable" / f"{name}.xml", vx, dry_run, stats)

    gradle = repo_root / "app/build.gradle.kts"
    if gradle.exists():
        g = gradle.read_text(encoding="utf-8")
        g = re.sub(r'(?m)^[ \t]*resValue\(\s*"string"\s*,\s*"app_name"\s*,\s*"[^"]*"\s*\)\s*\n?', "", g)
        g = re.sub(r'(\bapplicationId\s*=\s*")[^"]+(")', r'\g<1>com.ditch.music\2', g)
        g = re.sub(r'(\bversionName\s*=\s*")[^"]+(")', r'\g<1>1.0.0\2', g)
        b_tag, e_tag = "// >>> DITCH_V4_GRADLE_OVERRIDE", "// <<< DITCH_V4_GRADLE_OVERRIDE"
        override = "\n".join([
            b_tag,
            "android {",
            '    namespace = "com.metrolist.music"',
            "    defaultConfig {",
            '        applicationId = "com.ditch.music"',
            '        versionName = "1.0.0"',
            "    }",
            "    buildTypes {",
            "        all {",
            "            applicationIdSuffix = null",
            "            versionNameSuffix = null",
            "        }",
            "    }",
            "}",
            e_tag,
        ])
        if b_tag in g and e_tag in g:
            g = re.sub(rf"{re.escape(b_tag)}.*?{re.escape(e_tag)}", lambda _m: override, g, flags=re.DOTALL)
        else:
            g = g.rstrip() + "\n\n" + override + "\n"
        write_text(gradle, g, dry_run, stats)

    # Update all res/values*/app_name.xml & strings.xml cleanly without duplicate resources
    app_name_re = re.compile(r'(<string\s+name="app_name"[^>]*>)(.*?)(</string>)', flags=re.DOTALL)
    dup_line_re = re.compile(r'(?m)^[ \t]*<string\s+name="app_name"[^>]*>.*?</string>\s*\n?', flags=re.DOTALL)
    app_name_files = sorted(res_dir.rglob("values*/app_name.xml")) if res_dir.exists() else []
    has_dedicated = bool(app_name_files)

    for ap_f in app_name_files:
        txt = ap_f.read_text(encoding="utf-8")
        new_txt = app_name_re.sub(r"\g<1>Ditch\3", txt) if app_name_re.search(txt) else re.sub(
            r"(<resources[^>]*>)", r'\1\n    <string name="app_name">Ditch</string>', txt, count=1
        )
        ET.fromstring(new_txt.encode("utf-8"))
        write_text(ap_f, new_txt, dry_run, stats)

    if res_dir.exists():
        for sp in sorted(res_dir.rglob("values*/strings.xml")):
            txt = sp.read_text(encoding="utf-8")
            if 'name="app_name"' not in txt:
                continue
            new_txt = dup_line_re.sub("", txt) if has_dedicated else app_name_re.sub(r"\g<1>Ditch\3", txt)
            ET.fromstring(new_txt.encode("utf-8"))
            write_text(sp, new_txt, dry_run, stats)

    # Sync 5 icons from root `ditch_icons/ditch_icon_1..5.png`
    root_icons = repo_root / "ditch_icons"
    src_dir = root_icons if root_icons.exists() else (repo_root / "assets/ditch_icons")
    pool = sorted(src_dir.glob("*.png")) if src_dir.exists() else []

    colors_xml = '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n' + "\n".join(
        f'    <color name="ditch_icon_{i}_bg">#0B0E14</color>' for i in range(1, 6)
    ) + "\n</resources>\n"
    ET.fromstring(colors_xml.encode("utf-8"))
    write_text(res_dir / "values/ditch_icon_colors.xml", colors_xml, dry_run, stats)

    for idx in range(1, 6):
        cand = src_dir / f"ditch_icon_{idx}.png"
        if not cand.exists() and len(pool) >= idx:
            cand = pool[idx - 1]
        raw = cand.read_bytes() if cand.exists() else fallback_png(idx)
        write_bytes(res_dir / f"drawable-nodpi/ditch_icon_{idx}_preview.png", raw, dry_run, stats)
        try:
            from io import BytesIO
            from PIL import Image, ImageDraw  # type: ignore
            with Image.open(BytesIO(raw)) as im:
                rgba = im.convert("RGBA")
                rs = getattr(Image, "Resampling", Image).LANCZOS
                for dens, px in DENSITIES.items():
                    sq = rgba.resize((px, px), rs)
                    b1 = BytesIO(); sq.save(b1, "PNG")
                    write_bytes(res_dir / f"mipmap-{dens}/ic_launcher_ditch_{idx}.png", b1.getvalue(), dry_run, stats)
                    m = Image.new("L", (px, px), 0); ImageDraw.Draw(m).ellipse((1, 1, px - 2, px - 2), fill=255)
                    rd = Image.new("RGBA", (px, px), (0, 0, 0, 0)); rd.paste(sq, (0, 0), m)
                    b2 = BytesIO(); rd.save(b2, "PNG")
                    write_bytes(res_dir / f"mipmap-{dens}/ic_launcher_ditch_{idx}_round.png", b2.getvalue(), dry_run, stats)
                    fpx = FG_DENSITIES[dens]; inn = int(fpx * 0.66); off = (fpx - inn) // 2
                    fg = Image.new("RGBA", (fpx, fpx), (0, 0, 0, 0)); fg.paste(rgba.resize((inn, inn), rs), (off, off))
                    b3 = BytesIO(); fg.save(b3, "PNG")
                    write_bytes(res_dir / f"mipmap-{dens}/ic_launcher_ditch_{idx}_foreground.png", b3.getvalue(), dry_run, stats)
        except Exception:
            for dens in DENSITIES:
                write_bytes(res_dir / f"mipmap-{dens}/ic_launcher_ditch_{idx}.png", raw, dry_run, stats)
                write_bytes(res_dir / f"mipmap-{dens}/ic_launcher_ditch_{idx}_round.png", raw, dry_run, stats)
                write_bytes(res_dir / f"mipmap-{dens}/ic_launcher_ditch_{idx}_foreground.png", raw, dry_run, stats)

        ad_xml = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
            f'    <background android:drawable="@color/ditch_icon_{idx}_bg" />\n'
            f'    <foreground android:drawable="@mipmap/ic_launcher_ditch_{idx}_foreground" />\n'
            "</adaptive-icon>\n"
        )
        ET.fromstring(ad_xml.encode("utf-8"))
        write_text(res_dir / f"mipmap-anydpi-v26/ic_launcher_ditch_{idx}.xml", ad_xml, dry_run, stats)
        write_text(res_dir / f"mipmap-anydpi-v26/ic_launcher_ditch_{idx}_round.xml", ad_xml, dry_run, stats)

    # AndroidManifest.xml: android:label="@string/app_name", tools:replace="android:label", DitchAlias1..5
    manifest = repo_root / "app/src/main/AndroidManifest.xml"
    if manifest.exists():
        raw = manifest.read_text(encoding="utf-8")
        ET.register_namespace("android", ANDROID_NS)
        ET.register_namespace("tools", TOOLS_NS)
        for pfx, uri in re.findall(r'xmlns:([A-Za-z0-9_]+)="([^"]+)"', raw):
            if pfx not in ("android", "tools"):
                ET.register_namespace(pfx, uri)

        root = ET.fromstring(raw.encode("utf-8"))
        app = root.find("application")
        if app is not None:
            lbl = f"{{{ANDROID_NS}}}label"
            rep = f"{{{TOOLS_NS}}}replace"
            name_a = f"{{{ANDROID_NS}}}name"
            en_a = f"{{{ANDROID_NS}}}enabled"
            exp_a = f"{{{ANDROID_NS}}}exported"
            ico_a = f"{{{ANDROID_NS}}}icon"
            rico_a = f"{{{ANDROID_NS}}}roundIcon"
            tgt_a = f"{{{ANDROID_NS}}}targetActivity"

            app.set(lbl, "@string/app_name")
            app.set(ico_a, "@mipmap/ic_launcher_ditch_1")
            app.set(rico_a, "@mipmap/ic_launcher_ditch_1_round")
            reps = [x.strip() for x in app.get(rep, "").split(",") if x.strip()]
            if "android:label" not in reps:
                reps.append("android:label")
            app.set(rep, ",".join(reps))

            main_act = None
            for act in app.findall("activity"):
                act.set(lbl, "@string/app_name")
                if "MainActivity" in act.get(name_a, ""):
                    main_act = act

            for al in list(app.findall("activity-alias")):
                if "DitchAlias" in al.get(name_a, ""):
                    app.remove(al)

            target_name = main_act.get(name_a, "com.metrolist.music.MainActivity") if main_act is not None else "com.metrolist.music.MainActivity"
            insert_idx = (list(app).index(main_act) + 1) if main_act is not None else len(list(app))
            for idx in range(1, 6):
                al = ET.Element("activity-alias", {
                    name_a: f"com.metrolist.music.DitchAlias{idx}",
                    en_a: "true" if idx == 1 else "false",
                    exp_a: "true",
                    ico_a: f"@mipmap/ic_launcher_ditch_{idx}",
                    rico_a: f"@mipmap/ic_launcher_ditch_{idx}_round",
                    lbl: "@string/app_name",
                    tgt_a: target_name,
                })
                inf = ET.SubElement(al, "intent-filter")
                ET.SubElement(inf, "action", {name_a: "android.intent.action.MAIN"})
                ET.SubElement(inf, "category", {name_a: "android.intent.category.LAUNCHER"})
                ET.SubElement(inf, "category", {name_a: "android.intent.category.DEFAULT"})
                app.insert(insert_idx + idx - 1, al)

        if hasattr(ET, "indent"):
            ET.indent(root, space="    ", level=0)
        out_xml = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8") + "\n"
        ET.fromstring(out_xml.encode("utf-8"))
        write_text(manifest, out_xml, dry_run, stats)


# ---------------------------------------------------------------------------
# 2. Clean Kotlin Modules (HiRes Analyzer, Badge, Icons, UI Engine,
#    Draggable Nav, Glass Player, Blur Backdrop, Local Playback, M3U, EQ)
# ---------------------------------------------------------------------------

FALLBACK_HIRES_ANALYZER_KT = r"""package com.metrolist.music.ditch.audio

import android.content.Context
import android.media.AudioFormat
import android.media.MediaExtractor
import android.media.MediaFormat
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.ConcurrentHashMap

enum class AudioAuthenticityVerdict { VERIFIED_HI_RES_24, VERIFIED_LOSSLESS_16, SUSPECTED_UPSCALE, LOSSY_TRANSCODE, LOSSY_STANDARD }

data class AudioQualityReport(
    val uriString: String,
    val displayName: String,
    val codec: String,
    val container: String,
    val bitDepth: Int,
    val sampleRateHz: Int,
    val bitrateKbps: Int,
    val channels: Int,
    val durationMs: Long,
    val fileSizeBytes: Long,
    val estimatedCutoffHz: Int,
    val verdict: AudioAuthenticityVerdict,
    val summaryReason: String,
    val spectrumBins: List<Float>,
) {
    val isAuthenticLossless: Boolean
        get() = verdict == AudioAuthenticityVerdict.VERIFIED_HI_RES_24 || verdict == AudioAuthenticityVerdict.VERIFIED_LOSSLESS_16
    val formattedSampleRate: String
        get() = if (sampleRateHz > 0) (if (sampleRateHz % 1000 == 0) "${sampleRateHz / 1000} kHz" else String.format("%.1f kHz", sampleRateHz / 1000.0)) else "N/A"
}

object HiResAudioAnalyzer {
    private val cache = ConcurrentHashMap<String, AudioQualityReport>()

    suspend fun analyzeUri(context: Context, uri: Uri, forceRefresh: Boolean = false): AudioQualityReport = withContext(Dispatchers.IO) {
        val key = uri.toString()
        if (!forceRefresh) cache[key]?.let { return@withContext it }
        var name = uri.lastPathSegment?.substringAfterLast('/') ?: "Audio"
        var size = 0L
        runCatching {
            context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
                if (c.moveToFirst()) {
                    name = c.getString(0) ?: name
                    if (!c.isNull(1)) size = c.getLong(1)
                }
            }
        }
        var codec = "FLAC"; var bd = 16; var sr = 44100; var ch = 2; var kbps = 0; var dur = 0L
        val ex = MediaExtractor()
        runCatching {
            ex.setDataSource(context, uri, null)
            for (i in 0 until ex.trackCount) {
                val f = ex.getTrackFormat(i)
                val m = f.getString(MediaFormat.KEY_MIME).orEmpty()
                if (m.startsWith("audio/")) {
                    if (f.containsKey(MediaFormat.KEY_SAMPLE_RATE)) sr = f.getInteger(MediaFormat.KEY_SAMPLE_RATE)
                    if (f.containsKey(MediaFormat.KEY_CHANNEL_COUNT)) ch = f.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
                    if (f.containsKey(MediaFormat.KEY_BIT_RATE)) kbps = f.getInteger(MediaFormat.KEY_BIT_RATE) / 1000
                    if (f.containsKey(MediaFormat.KEY_DURATION)) dur = f.getLong(MediaFormat.KEY_DURATION) / 1000L
                    if (Build.VERSION.SDK_INT >= 31 && f.containsKey(MediaFormat.KEY_PCM_ENCODING)) {
                        val enc = f.getInteger(MediaFormat.KEY_PCM_ENCODING)
                        if (enc == AudioFormat.ENCODING_PCM_24BIT_PACKED || enc == AudioFormat.ENCODING_PCM_32BIT) bd = 24
                    }
                    codec = when {
                        m.contains("flac", true) -> "FLAC"
                        m.contains("alac", true) -> "ALAC"
                        m.contains("raw", true) -> "PCM"
                        m.contains("opus", true) -> "Opus"
                        m.contains("mpeg", true) -> "MP3"
                        else -> m.removePrefix("audio/").uppercase()
                    }
                    break
                }
            }
        }
        runCatching { ex.release() }
        val hdr = ByteArray(64)
        val n = runCatching { context.contentResolver.openInputStream(uri)?.use { it.read(hdr) } ?: 0 }.getOrDefault(0)
        if (n >= 42 && hdr[0] == 'f'.code.toByte() && hdr[1] == 'L'.code.toByte() && hdr[2] == 'a'.code.toByte() && hdr[3] == 'C'.code.toByte()) {
            codec = "FLAC"
            val o = 18
            sr = ((hdr[o].toInt() and 0xFF) shl 12) or ((hdr[o + 1].toInt() and 0xFF) shl 4) or ((hdr[o + 2].toInt() and 0xFF) ushr 4)
            bd = (((hdr[o + 2].toInt() and 1) shl 4) or ((hdr[o + 3].toInt() and 0xFF) ushr 4)) + 1
        }
        val verdict = when {
            codec !in setOf("FLAC", "ALAC", "PCM", "WAV") -> AudioAuthenticityVerdict.LOSSY_STANDARD
            bd >= 24 || sr >= 88200 -> AudioAuthenticityVerdict.VERIFIED_HI_RES_24
            else -> AudioAuthenticityVerdict.VERIFIED_LOSSLESS_16
        }
        AudioQualityReport(
            uriString = key, displayName = name, codec = codec, container = codec,
            bitDepth = bd, sampleRateHz = sr, bitrateKbps = kbps, channels = ch,
            durationMs = dur, fileSizeBytes = size, estimatedCutoffHz = sr / 2,
            verdict = verdict, summaryReason = "Verified $codec (${bd}-bit / ${sr / 1000} kHz).",
            spectrumBins = List(32) { 0.4f },
        ).also { cache[key] = it }
    }
}
"""

FALLBACK_QUALITY_BADGE_KT = r"""package com.metrolist.music.ui.component

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.metrolist.music.R
import com.metrolist.music.ditch.audio.AudioAuthenticityVerdict
import com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine
import com.metrolist.music.ui.ditch.glass.MornyeAccentBlue

@Composable
fun DitchAudioQualityBadge(
    bitDepth: Int,
    verdict: AudioAuthenticityVerdict? = null,
    modifier: Modifier = Modifier,
    compact: Boolean = false,
) {
    val isGlass = LocalDitchUiEngine.current.isGlassEnabled
    val label = when {
        verdict == AudioAuthenticityVerdict.SUSPECTED_UPSCALE -> "Upscaled?"
        verdict == AudioAuthenticityVerdict.LOSSY_TRANSCODE -> "Transcode"
        verdict == AudioAuthenticityVerdict.LOSSY_STANDARD -> "Lossy"
        bitDepth >= 24 -> "24-bit"
        bitDepth >= 16 -> "16-bit"
        else -> "Lossless"
    }
    val accent = when {
        verdict == AudioAuthenticityVerdict.SUSPECTED_UPSCALE || verdict == AudioAuthenticityVerdict.LOSSY_TRANSCODE -> Color(0xFFFFB74D)
        verdict == AudioAuthenticityVerdict.LOSSY_STANDARD -> Color(0xFF90A4AE)
        bitDepth >= 24 -> Color(0xFFFFD54F)
        isGlass -> MornyeAccentBlue
        else -> MaterialTheme.colorScheme.primary
    }
    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(10.dp),
        color = accent.copy(alpha = 0.15f),
        border = BorderStroke(0.8.dp, accent.copy(alpha = 0.45f)),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = if (compact) 6.dp else 8.dp, vertical = if (compact) 2.dp else 4.dp),
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(painterResource(R.drawable.ic_ditch_waveform), null, tint = accent, modifier = Modifier.size(if (compact) 12.dp else 14.dp))
            Text(label, color = if (isGlass) Color.White else accent, fontSize = if (compact) 10.5.sp else 11.5.sp, fontWeight = FontWeight.SemiBold, maxLines = 1)
        }
    }
}
"""

ICON_PREFS_KT = r"""package com.metrolist.music.constants

import androidx.annotation.DrawableRes
import androidx.datastore.preferences.core.stringPreferencesKey
import com.metrolist.music.R

val DitchActiveIconKey = stringPreferencesKey("ditch_active_launcher_icon")
val DitchCustomShortcutLabelKey = stringPreferencesKey("ditch_custom_shortcut_label")
val DitchCustomShortcutUriKey = stringPreferencesKey("ditch_custom_shortcut_uri")

enum class DitchIconOption(
    val key: String,
    val aliasClassName: String,
    val label: String,
    @DrawableRes val previewDrawableRes: Int,
    @DrawableRes val mipmapRes: Int,
) {
    ICON_1("ditch_icon_1", "com.metrolist.music.DitchAlias1", "Icon 1", R.drawable.ditch_icon_1_preview, R.mipmap.ic_launcher_ditch_1),
    ICON_2("ditch_icon_2", "com.metrolist.music.DitchAlias2", "Icon 2", R.drawable.ditch_icon_2_preview, R.mipmap.ic_launcher_ditch_2),
    ICON_3("ditch_icon_3", "com.metrolist.music.DitchAlias3", "Icon 3", R.drawable.ditch_icon_3_preview, R.mipmap.ic_launcher_ditch_3),
    ICON_4("ditch_icon_4", "com.metrolist.music.DitchAlias4", "Icon 4", R.drawable.ditch_icon_4_preview, R.mipmap.ic_launcher_ditch_4),
    ICON_5("ditch_icon_5", "com.metrolist.music.DitchAlias5", "Icon 5", R.drawable.ditch_icon_5_preview, R.mipmap.ic_launcher_ditch_5);

    companion object {
        fun fromKey(key: String?): DitchIconOption = entries.firstOrNull { it.key == key } ?: ICON_1
    }
}
"""

ICON_SWITCHER_KT = r"""package com.metrolist.music.ui.component

import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil3.compose.AsyncImage
import com.metrolist.music.R
import com.metrolist.music.constants.DitchActiveIconKey
import com.metrolist.music.constants.DitchCustomShortcutLabelKey
import com.metrolist.music.constants.DitchCustomShortcutUriKey
import com.metrolist.music.constants.DitchIconOption
import com.metrolist.music.ditch.icons.DitchLauncherIconManager
import com.metrolist.music.utils.rememberPreference

@Composable
fun DitchIconSwitcherSection(modifier: Modifier = Modifier, useLiquidGlass: Boolean = false) {
    val ctx = LocalContext.current
    val (storedKey, setStoredKey) = rememberPreference(DitchActiveIconKey, DitchIconOption.ICON_1.key)
    val (savedLabel, setSavedLabel) = rememberPreference(DitchCustomShortcutLabelKey, "Ditch")
    val (savedUri, setSavedUri) = rememberPreference(DitchCustomShortcutUriKey, "")
    var active by remember(storedKey) { mutableStateOf(DitchIconOption.fromKey(storedKey)) }
    var showCustom by rememberSaveable { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        val real = DitchLauncherIconManager.getCurrentActiveIcon(ctx)
        active = real
        if (storedKey != real.key) setStoredKey(real.key)
    }

    val fg = if (useLiquidGlass) Color.White else MaterialTheme.colorScheme.onSurface
    val sub = if (useLiquidGlass) Color.White.copy(alpha = 0.72f) else MaterialTheme.colorScheme.onSurfaceVariant

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(24.dp),
        color = if (useLiquidGlass) Color.White.copy(alpha = 0.08f) else MaterialTheme.colorScheme.surfaceContainerHigh,
        border = if (useLiquidGlass) {
            BorderStroke(1.dp, Brush.linearGradient(listOf(Color.White.copy(alpha = 0.30f), Color.White.copy(alpha = 0.08f))))
        } else null,
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(stringResource(R.string.ditch_app_icon_section_title), color = fg, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text("Choose 1 of 5 Ditch icons or pin a + Custom shortcut (6 options)", color = sub, style = MaterialTheme.typography.bodySmall)

            val rows = listOf(DitchIconOption.entries.take(3), DitchIconOption.entries.drop(3))
            rows.forEachIndexed { rIdx, rowItems ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    rowItems.forEach { opt ->
                        val sel = active == opt
                        Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                            Box(
                                Modifier
                                    .fillMaxWidth()
                                    .aspectRatio(1f)
                                    .clip(RoundedCornerShape(20.dp))
                                    .border(
                                        if (sel) 2.5.dp else 1.dp,
                                        if (sel) MaterialTheme.colorScheme.primary else Color.White.copy(alpha = 0.22f),
                                        RoundedCornerShape(20.dp),
                                    )
                                    .clickable {
                                        if (!sel) {
                                            DitchLauncherIconManager.applyLauncherIcon(ctx, opt).onSuccess {
                                                active = opt
                                                setStoredKey(opt.key)
                                                Toast.makeText(ctx, R.string.ditch_icon_switched_toast, Toast.LENGTH_SHORT).show()
                                            }
                                        }
                                    },
                            ) {
                                Image(painterResource(opt.previewDrawableRes), opt.label, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                                if (sel) {
                                    Box(
                                        Modifier.align(Alignment.BottomEnd).padding(6.dp).size(20.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primary),
                                        Alignment.Center,
                                    ) {
                                        Icon(painterResource(R.drawable.ic_ditch_check), null, tint = MaterialTheme.colorScheme.onPrimary, modifier = Modifier.size(13.dp))
                                    }
                                }
                            }
                            Spacer(Modifier.height(4.dp))
                            Text(opt.label, color = if (sel) fg else sub, fontSize = 12.sp, fontWeight = if (sel) FontWeight.SemiBold else FontWeight.Normal)
                        }
                    }
                    if (rIdx == 1) {
                        Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                            Box(
                                Modifier
                                    .fillMaxWidth()
                                    .aspectRatio(1f)
                                    .clip(RoundedCornerShape(20.dp))
                                    .background(if (useLiquidGlass) Color.White.copy(alpha = 0.12f) else MaterialTheme.colorScheme.secondaryContainer)
                                    .border(1.dp, Color.White.copy(alpha = 0.26f), RoundedCornerShape(20.dp))
                                    .clickable { showCustom = true },
                                contentAlignment = Alignment.Center,
                            ) {
                                Icon(painterResource(R.drawable.ic_ditch_plus), "Custom", tint = fg, modifier = Modifier.size(30.dp))
                            }
                            Spacer(Modifier.height(4.dp))
                            Text("+ Custom", color = sub, fontSize = 12.sp)
                        }
                    }
                }
            }
        }
    }

    if (showCustom) {
        var name by rememberSaveable { mutableStateOf(savedLabel) }
        var uriStr by rememberSaveable { mutableStateOf(savedUri.ifBlank { null }) }
        val pick = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { u -> if (u != null) uriStr = u.toString() }
        AlertDialog(
            onDismissRequest = { showCustom = false },
            title = { Text("Custom Home-Screen Shortcut") },
            text = {
                Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Box(
                        Modifier.size(80.dp).clip(RoundedCornerShape(20.dp)).background(MaterialTheme.colorScheme.surfaceVariant).clickable {
                            pick.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                        },
                        Alignment.Center,
                    ) {
                        if (!uriStr.isNullOrBlank()) AsyncImage(Uri.parse(uriStr), null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                        else Icon(painterResource(R.drawable.ic_ditch_image), null, modifier = Modifier.size(32.dp))
                    }
                    OutlinedButton({ pick.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }) { Text("Choose Image") }
                    OutlinedTextField(name, { name = it }, label = { Text("Shortcut Label") }, singleLine = true)
                }
            },
            confirmButton = {
                Button({
                    val u = uriStr?.let(Uri::parse)
                    setSavedLabel(name)
                    setSavedUri(uriStr.orEmpty())
                    DitchLauncherIconManager.pinCustomHomeScreenShortcut(ctx, name, u)
                    showCustom = false
                }) { Text("Pin Shortcut") }
            },
            dismissButton = { TextButton({ showCustom = false }) { Text("Cancel") } },
        )
    }
}
"""

UI_PREFS_V4_KT = r"""package com.metrolist.music.constants

import android.content.Context
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey

enum class DitchUiEngine(val label: String) {
    MATERIAL_YOU("Material You"),
    MIXED_UI("Mixed UI"),
    GLASS_UI("Glass UI");

    val isGlassEnabled: Boolean get() = this != MATERIAL_YOU
    val isFullGlassUi: Boolean get() = this == GLASS_UI

    companion object {
        fun fromStored(raw: String?): DitchUiEngine = when (raw) {
            "MATERIAL_YOU" -> MATERIAL_YOU
            "GLASS_UI" -> GLASS_UI
            "MIXED_UI", "TOTAL_GLASS_EFFECT", "MORNYE_LIQUID_GLASS" -> MIXED_UI
            else -> MIXED_UI
        }
    }
}

val MORNYE_LIQUID_GLASS = DitchUiEngine.MIXED_UI

val DitchUiEngine?.isFullGlassUi: Boolean
    get() = this == DitchUiEngine.GLASS_UI

enum class MornyeCoverAnimMode(val labelRes: Int) {
    NONE(com.metrolist.music.R.string.mornye_cover_anim_none),
    SPRING_BREATHE(com.metrolist.music.R.string.mornye_cover_anim_spring),
    PARALLAX_TILT(com.metrolist.music.R.string.mornye_cover_anim_parallax),
    VINYL_MOTION(com.metrolist.music.R.string.mornye_cover_anim_vinyl),
    LIQUID_FLOAT(com.metrolist.music.R.string.mornye_cover_anim_liquid),
}

object DitchOnboardingStore {
    fun isDone(context: Context): Boolean =
        context.getSharedPreferences("ditch_prefs", Context.MODE_PRIVATE).getBoolean("ditch_onboarding_done", false)

    fun markDone(context: Context) {
        context.getSharedPreferences("ditch_prefs", Context.MODE_PRIVATE)
            .edit().putBoolean("ditch_onboarding_done", true).commit()
    }
}

val DitchUiEngineKey = stringPreferencesKey("ditch_ui_engine")
val DitchOnboardingDoneKey = booleanPreferencesKey("ditch_onboarding_done")
val DitchOnboardingCompletedKey = DitchOnboardingDoneKey
val MornyeGlassBlurStrengthKey = floatPreferencesKey("mornye_glass_blur_strength")
val MornyeGlassRefractionAlphaKey = floatPreferencesKey("mornye_glass_refraction_alpha")
val MornyeGlassRimGlowKey = floatPreferencesKey("mornye_glass_rim_glow")
val MornyeSerifHeadersEnabledKey = booleanPreferencesKey("mornye_serif_headers_enabled")
val MornyeCollapseNavOnScrollKey = booleanPreferencesKey("mornye_collapse_nav_on_scroll")
val MornyeAlbumGradientBgKey = booleanPreferencesKey("mornye_album_gradient_bg")
val MornyeCoverAnimModeKey = stringPreferencesKey("mornye_cover_anim_mode")
val MornyeCoverAnimIntensityKey = floatPreferencesKey("mornye_cover_anim_intensity")
val MornyeCoverAnimOnlyWhilePlayingKey = booleanPreferencesKey("mornye_cover_anim_only_playing")
"""

TOTAL_GLASS_BACKDROP_KT = r"""package com.metrolist.music.ui.ditch.glass

import android.graphics.Bitmap
import android.util.LruCache
import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import coil3.imageLoader
import coil3.request.CachePolicy
import coil3.request.ImageRequest
import coil3.request.allowHardware
import coil3.toBitmap
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

object MornyeBlurBitmapCache {
    private val cache = LruCache<String, ImageBitmap>(8)
    fun get(key: String): ImageBitmap? = cache.get(key)
    fun put(key: String, bmp: ImageBitmap) { cache.put(key, bmp) }

    fun fastBlur(src: Bitmap, radius: Int = 6): Bitmap {
        val w = src.width.coerceAtLeast(2)
        val h = src.height.coerceAtLeast(2)
        val pixels = IntArray(w * h)
        src.getPixels(pixels, 0, w, 0, 0, w, h)
        val tmp = IntArray(w * h)
        val r = radius.coerceIn(2, 12)
        repeat(2) {
            for (y in 0 until h) {
                var sr = 0; var sg = 0; var sb = 0; var cnt = 0
                val row = y * w
                for (dx in 0..r) {
                    val p = pixels[row + dx.coerceAtMost(w - 1)]
                    sr += (p shr 16) and 0xFF; sg += (p shr 8) and 0xFF; sb += p and 0xFF; cnt++
                }
                for (x in 0 until w) {
                    tmp[row + x] = (0xFF shl 24) or ((sr / cnt) shl 16) or ((sg / cnt) shl 8) or (sb / cnt)
                    val addX = x + r + 1
                    if (addX < w) { val p = pixels[row + addX]; sr += (p shr 16) and 0xFF; sg += (p shr 8) and 0xFF; sb += p and 0xFF; cnt++ }
                    val remX = x - r
                    if (remX >= 0) { val p = pixels[row + remX]; sr -= (p shr 16) and 0xFF; sg -= (p shr 8) and 0xFF; sb -= p and 0xFF; cnt-- }
                }
            }
            for (x in 0 until w) {
                var sr = 0; var sg = 0; var sb = 0; var cnt = 0
                for (dy in 0..r) {
                    val p = tmp[dy.coerceAtMost(h - 1) * w + x]
                    sr += (p shr 16) and 0xFF; sg += (p shr 8) and 0xFF; sb += p and 0xFF; cnt++
                }
                for (y in 0 until h) {
                    pixels[y * w + x] = (0xFF shl 24) or ((sr / cnt) shl 16) or ((sg / cnt) shl 8) or (sb / cnt)
                    val addY = y + r + 1
                    if (addY < h) { val p = tmp[addY * w + x]; sr += (p shr 16) and 0xFF; sg += (p shr 8) and 0xFF; sb += p and 0xFF; cnt++ }
                    val remY = y - r
                    if (remY >= 0) { val p = tmp[remY * w + x]; sr -= (p shr 16) and 0xFF; sg -= (p shr 8) and 0xFF; sb -= p and 0xFF; cnt-- }
                }
            }
        }
        return Bitmap.createBitmap(pixels, w, h, Bitmap.Config.ARGB_8888)
    }
}

@Composable
fun MornyeTotalGlassBackdrop(
    artworkUrl: String?,
    themeColor: Color,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    var blurredBmp by remember(artworkUrl) { mutableStateOf(artworkUrl?.let { MornyeBlurBitmapCache.get(it) }) }

    LaunchedEffect(artworkUrl) {
        if (artworkUrl.isNullOrBlank()) { blurredBmp = null; return@LaunchedEffect }
        MornyeBlurBitmapCache.get(artworkUrl)?.let { blurredBmp = it; return@LaunchedEffect }
        val computed = withContext(Dispatchers.Default) {
            runCatching {
                val req = ImageRequest.Builder(context).data(artworkUrl).size(72, 72)
                    .allowHardware(false).memoryCachePolicy(CachePolicy.ENABLED).diskCachePolicy(CachePolicy.ENABLED).build()
                val raw = context.imageLoader.execute(req).image?.toBitmap() ?: return@runCatching null
                val scaled = Bitmap.createScaledBitmap(raw, 72, 72, true)
                MornyeBlurBitmapCache.fastBlur(scaled, radius = 6).asImageBitmap()
            }.getOrNull()
        }
        if (computed != null) {
            MornyeBlurBitmapCache.put(artworkUrl, computed)
            blurredBmp = computed
        }
    }

    Box(modifier = modifier.fillMaxSize()) {
        MornyeAlbumGradientBackdrop(themeColor = themeColor, enabled = true, modifier = Modifier.fillMaxSize())
        Crossfade(targetState = blurredBmp, animationSpec = tween(550), label = "totalGlassBlur") { bmp ->
            if (bmp != null) {
                Image(
                    bitmap = bmp,
                    contentDescription = null,
                    contentScale = ContentScale.Crop,
                    alpha = 0.56f,
                    modifier = Modifier.fillMaxSize(),
                )
            }
        }
        Box(
            modifier = Modifier.fillMaxSize().background(
                Brush.verticalGradient(
                    0f to Color(0x660A0F18),
                    0.45f to Color(0x88080C12),
                    1f to Color(0xCC04060A),
                ),
            ),
        )
    }
}
"""

DRAGGABLE_NAV_KT = r"""package com.metrolist.music.ui.ditch.glass

import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import coil3.compose.AsyncImage
import com.metrolist.music.R
import com.metrolist.music.models.MediaMetadata
import com.metrolist.music.playback.PlayerConnection
import com.metrolist.music.ui.screens.Screens
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

@Composable
fun MornyeFloatingNavigationHost(
    currentRoute: String?,
    shouldShowNavigationBar: Boolean,
    isCollapsed: Boolean,
    sheetProgress: Float,
    playerConnection: PlayerConnection?,
    onNavigateTab: (Screens, Boolean) -> Unit,
    onSearchLongClick: () -> Unit,
    onHomeLongHold: () -> Unit,
    onExpandPlayer: () -> Unit,
    onExpandNavPill: () -> Unit,
    modifier: Modifier = Modifier,
) {
    if (!LocalDitchUiEngine.current.isGlassEnabled) return

    val mediaMetadata by (playerConnection?.mediaMetadata?.collectAsStateWithLifecycle()
        ?: remember { mutableStateOf<MediaMetadata?>(null) })
    val isPlaying by (playerConnection?.isEffectivelyPlaying?.collectAsStateWithLifecycle()
        ?: remember { mutableStateOf(false) })

    val hasMiniPlayer = playerConnection != null && mediaMetadata != null
    val clampedProgress = sheetProgress.coerceIn(0f, 1f)
    if (clampedProgress >= 0.96f) return

    val navTabs = remember { listOf(Screens.Home, Screens.Library, Screens.Search) }
    val effectiveCollapsed = isCollapsed && shouldShowNavigationBar

    Box(
        modifier = modifier
            .fillMaxWidth()
            .navigationBarsPadding()
            .padding(horizontal = 16.dp, vertical = 10.dp)
            .graphicsLayer {
                translationY = clampedProgress * 180.dp.toPx()
                alpha = (1f - clampedProgress * 2.4f).coerceIn(0f, 1f)
            },
        contentAlignment = Alignment.BottomCenter,
    ) {
        if (!shouldShowNavigationBar) {
            AnimatedVisibility(visible = hasMiniPlayer, enter = fadeIn(tween(200)), exit = fadeOut(tween(160))) {
                mediaMetadata?.let { meta ->
                    MornyeGlassMiniPlayerCapsule(meta, isPlaying, false, onExpandPlayer, { playerConnection?.togglePlayPause() }, { playerConnection?.seekToNext() }, Modifier.fillMaxWidth())
                }
            }
        } else {
            AnimatedContent(
                targetState = effectiveCollapsed,
                transitionSpec = {
                    (fadeIn(tween(220)) + scaleIn(initialScale = 0.92f, animationSpec = spring(0.72f, 380f))) togetherWith
                        (fadeOut(tween(160)) + scaleOut(targetScale = 0.94f))
                },
                label = "mornyeBottomNavMorph",
            ) { collapsed ->
                if (!collapsed) {
                    Column(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp), Alignment.CenterHorizontally) {
                        if (hasMiniPlayer && mediaMetadata != null) {
                            MornyeGlassMiniPlayerCapsule(mediaMetadata!!, isPlaying, false, onExpandPlayer, { playerConnection?.togglePlayPause() }, { playerConnection?.seekToNext() }, Modifier.fillMaxWidth())
                        }
                        MornyeDraggableNavPill(navTabs, currentRoute, onNavigateTab, onSearchLongClick, onHomeLongHold)
                    }
                } else {
                    MornyeCollapsedNavRow(
                        currentRoute = currentRoute,
                        mediaMetadata = mediaMetadata,
                        isPlaying = isPlaying,
                        hasMiniPlayer = hasMiniPlayer,
                        onExpandNavPill = onExpandNavPill,
                        onNavigateSearch = { onNavigateTab(Screens.Search, isRouteSelected(Screens.Search, currentRoute)) },
                        onSearchLongClick = onSearchLongClick,
                        onHomeLongHold = onHomeLongHold,
                        onExpandPlayer = onExpandPlayer,
                        onTogglePlayPause = { playerConnection?.togglePlayPause() },
                    )
                }
            }
        }
    }
}

private fun isRouteSelected(screen: Screens, currentRoute: String?): Boolean = when (screen) {
    Screens.Search -> currentRoute == Screens.Search.route || currentRoute?.startsWith("search/") == true
    else -> currentRoute == screen.route || (currentRoute == null && screen == Screens.Home)
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun MornyeDraggableNavPill(
    tabs: List<Screens>,
    currentRoute: String?,
    onNavigateTab: (Screens, Boolean) -> Unit,
    onSearchLongClick: () -> Unit,
    onHomeLongHold: () -> Unit,
) {
    val config = LocalMornyeGlassConfig.current
    val labelFont = if (config.serifHeadersEnabled) FontFamily.Serif else FontFamily.SansSerif
    val scope = rememberCoroutineScope()
    val density = LocalDensity.current

    val selectedIndex = remember(tabs, currentRoute) {
        tabs.indexOfFirst { isRouteSelected(it, currentRoute) }.coerceAtLeast(0)
    }
    val bubblePos = remember { Animatable(selectedIndex.toFloat()) }
    var isDragging by remember { mutableStateOf(false) }

    LaunchedEffect(selectedIndex, isDragging) {
        if (!isDragging) {
            bubblePos.animateTo(selectedIndex.toFloat(), spring(dampingRatio = 0.72f, stiffness = 360f))
        }
    }

    val bubbleScale by animateFloatAsState(
        targetValue = if (isDragging) 1.08f else 1.0f,
        animationSpec = spring(dampingRatio = Spring.DampingRatioMediumBouncy, stiffness = 420f),
        label = "glassLensScale",
    )

    MornyeLiquidGlassSurface(
        modifier = Modifier.fillMaxWidth().height(68.dp),
        shape = RoundedCornerShape(34.dp),
        tintColor = Color(0xFF0E1117),
    ) {
        BoxWithConstraints(
            modifier = Modifier
                .fillMaxSize()
                .padding(horizontal = 8.dp, vertical = 6.dp),
        ) {
            val tabWidth = maxWidth / tabs.size.toFloat()
            val tabWidthPx = with(density) { tabWidth.toPx() }.coerceAtLeast(1f)

            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .pointerInput(tabs, tabWidthPx) {
                        detectHorizontalDragGestures(
                            onDragStart = { isDragging = true },
                            onHorizontalDrag = { change, dragAmount ->
                                change.consume()
                                val next = (bubblePos.value + dragAmount / tabWidthPx)
                                    .coerceIn(0f, (tabs.size - 1).toFloat())
                                scope.launch { bubblePos.snapTo(next) }
                            },
                            onDragEnd = {
                                val targetIdx = bubblePos.value.roundToInt().coerceIn(0, tabs.lastIndex)
                                isDragging = false
                                val target = tabs[targetIdx]
                                onNavigateTab(target, isRouteSelected(target, currentRoute))
                                scope.launch {
                                    bubblePos.animateTo(targetIdx.toFloat(), spring(dampingRatio = 0.72f, stiffness = 360f))
                                }
                            },
                            onDragCancel = {
                                isDragging = false
                                scope.launch {
                                    bubblePos.animateTo(selectedIndex.toFloat(), spring(dampingRatio = 0.72f, stiffness = 360f))
                                }
                            },
                        )
                    },
            ) {
                Box(
                    modifier = Modifier
                        .offset { IntOffset((bubblePos.value * tabWidthPx).roundToInt(), 0) }
                        .width(tabWidth)
                        .fillMaxHeight()
                        .graphicsLayer {
                            scaleX = bubbleScale
                            scaleY = bubbleScale
                        }
                        .clip(RoundedCornerShape(28.dp))
                        .background(
                            Brush.verticalGradient(
                                listOf(
                                    Color.White.copy(alpha = if (isDragging) 0.25f else 0.16f),
                                    MornyeAccentBlue.copy(alpha = if (isDragging) 0.22f else 0.12f),
                                    Color.White.copy(alpha = 0.08f),
                                ),
                            ),
                        )
                        .border(
                            width = if (isDragging) 1.4.dp else 1.dp,
                            brush = Brush.linearGradient(
                                listOf(
                                    Color.White.copy(alpha = if (isDragging) 0.78f else 0.45f),
                                    MornyeAccentBlue.copy(alpha = 0.35f),
                                    Color.White.copy(alpha = 0.20f),
                                ),
                            ),
                            shape = RoundedCornerShape(28.dp),
                        ),
                )

                Row(
                    modifier = Modifier.fillMaxSize(),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    tabs.forEachIndexed { idx, screen ->
                        val isSelected = idx == selectedIndex
                        val lensProximity = (1f - kotlin.math.abs(bubblePos.value - idx)).coerceIn(0f, 1f)
                        val contentTint = lerp(Color.White.copy(alpha = 0.85f), MornyeAccentBlue, lensProximity)
                        val (iconRes, labelRes) = when (screen) {
                            Screens.Home -> R.drawable.ic_ditch_glass_home to R.string.mornye_glass_nav_home
                            Screens.Library -> R.drawable.ic_ditch_glass_library to R.string.mornye_glass_nav_library
                            else -> R.drawable.ic_ditch_glass_search to R.string.mornye_glass_nav_search
                        }

                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .fillMaxHeight()
                                .clip(RoundedCornerShape(28.dp))
                                .combinedClickable(
                                    onClick = { onNavigateTab(screen, isSelected) },
                                    onLongClick = {
                                        when (screen) {
                                            Screens.Search -> onSearchLongClick()
                                            Screens.Home -> onHomeLongHold()
                                            else -> Unit
                                        }
                                    },
                                ),
                            contentAlignment = Alignment.Center,
                        ) {
                            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                Icon(painterResource(iconRes), stringResource(labelRes), tint = contentTint, modifier = Modifier.size(22.dp))
                                Spacer(Modifier.height(2.dp))
                                Text(
                                    text = stringResource(labelRes),
                                    color = contentTint,
                                    fontFamily = labelFont,
                                    fontWeight = if (lensProximity > 0.5f) FontWeight.SemiBold else FontWeight.Normal,
                                    fontSize = 11.sp,
                                    maxLines = 1,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun MornyeCollapsedNavRow(
    currentRoute: String?,
    mediaMetadata: MediaMetadata?,
    isPlaying: Boolean,
    hasMiniPlayer: Boolean,
    onExpandNavPill: () -> Unit,
    onNavigateSearch: () -> Unit,
    onSearchLongClick: () -> Unit,
    onHomeLongHold: () -> Unit,
    onExpandPlayer: () -> Unit,
    onTogglePlayPause: () -> Unit,
) {
    val activeIconRes = if (currentRoute == Screens.Library.route) R.drawable.ic_ditch_glass_library else R.drawable.ic_ditch_glass_home
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
        MornyeLiquidGlassSurface(
            modifier = Modifier.size(54.dp).combinedClickable(onClick = onExpandNavPill, onLongClick = onHomeLongHold),
            shape = CircleShape,
            tintColor = Color(0xFF141820),
        ) { Icon(painterResource(activeIconRes), null, tint = MornyeAccentBlue, modifier = Modifier.size(23.dp)) }

        if (hasMiniPlayer && mediaMetadata != null) {
            Spacer(Modifier.width(10.dp))
            MornyeGlassMiniPlayerCapsule(mediaMetadata, isPlaying, true, onExpandPlayer, onTogglePlayPause, {}, Modifier.weight(1f))
            Spacer(Modifier.width(10.dp))
        } else Spacer(Modifier.weight(1f))

        MornyeLiquidGlassSurface(
            modifier = Modifier.size(54.dp).combinedClickable(onClick = onNavigateSearch, onLongClick = onSearchLongClick),
            shape = CircleShape,
            tintColor = Color(0xFF141820),
        ) { Icon(painterResource(R.drawable.ic_ditch_glass_search), null, tint = Color.White, modifier = Modifier.size(23.dp)) }
    }
}

@Composable
fun MornyeGlassMiniPlayerCapsule(
    metadata: MediaMetadata,
    isPlaying: Boolean,
    compact: Boolean,
    onExpandPlayer: () -> Unit,
    onTogglePlayPause: () -> Unit,
    onNext: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val config = LocalMornyeGlassConfig.current
    val titleFont = if (config.serifHeadersEnabled) FontFamily.Serif else FontFamily.SansSerif
    val artistText = remember(metadata.artists) { metadata.artists.joinToString(", ") { it.name } }
    MornyeLiquidGlassSurface(modifier = modifier.height(if (compact) 54.dp else 58.dp), shape = RoundedCornerShape(29.dp), tintColor = Color(0xFF161B22), onClick = onExpandPlayer) {
        Row(Modifier.fillMaxWidth().padding(start = 8.dp, end = if (compact) 4.dp else 8.dp), verticalAlignment = Alignment.CenterVertically) {
            AsyncImage(metadata.thumbnailUrl, metadata.title, contentScale = ContentScale.Crop, modifier = Modifier.size(if (compact) 38.dp else 42.dp).clip(RoundedCornerShape(10.dp)).background(Color.White.copy(alpha = 0.08f)))
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(metadata.title, color = Color.White, fontFamily = titleFont, fontWeight = FontWeight.SemiBold, fontSize = if (compact) 13.5.sp else 14.5.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                if (artistText.isNotBlank()) Text(artistText, color = Color.White.copy(alpha = 0.72f), fontFamily = titleFont, fontSize = if (compact) 11.sp else 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            IconButton(onClick = onTogglePlayPause, modifier = Modifier.size(38.dp)) {
                Icon(painterResource(if (isPlaying) R.drawable.ic_ditch_glass_pause else R.drawable.ic_ditch_glass_play), null, tint = Color.White, modifier = Modifier.size(22.dp))
            }
            if (!compact) IconButton(onClick = onNext, modifier = Modifier.size(38.dp)) {
                Icon(painterResource(R.drawable.ic_ditch_glass_next), null, tint = Color.White, modifier = Modifier.size(20.dp))
            }
        }
    }
}
"""


def build_glass_ui_experience_kt(repo_root: Path) -> str:
    pm_file = repo_root / "app/src/main/kotlin/com/metrolist/music/ui/menu/PlayerMenu.kt"
    pm_src = pm_file.read_text(encoding="utf-8", errors="ignore") if pm_file.exists() else ""

    pm_sig = ""
    pm_match = re.search(r"fun\s+PlayerMenu\s*\(", pm_src)
    if pm_match:
        end_p = find_matching_paren(pm_src, pm_match.end() - 1)
        if end_p != -1:
            pm_sig = pm_src[pm_match.start() : end_p]

    can_call_player_menu = bool(pm_sig and "mediaMetadata" in pm_sig and "onDismiss" in pm_sig)
    menu_import = "import com.metrolist.music.ui.menu.PlayerMenu" if can_call_player_menu else ""

    if can_call_player_menu:
        args_lines = ["mediaMetadata = song,"]
        if "navController" in pm_sig:
            args_lines.append("navController = navController ?: return@show,")
        if "playerBottomSheetState" in pm_sig:
            args_lines.append("playerBottomSheetState = playerBottomSheetState,")
        if "onShowDetailsDialog" in pm_sig:
            args_lines.append("onShowDetailsDialog = {},")
        args_lines.append("onDismiss = menuState::dismiss,")
        joined_args = "\n                                    ".join(args_lines)
        menu_action = f"""menuState.show {{
                                PlayerMenu(
                                    {joined_args}
                                )
                            }}"""
    else:
        menu_action = """MornyeLosslessDownloader.enqueueDownload(
                                ctx, song.id, song.title, artistStr, song.album?.title,
                            )"""

    return r"""@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.metrolist.music.ui.ditch.glass

import android.content.Context
import android.content.res.Configuration
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavController
import coil3.compose.AsyncImage
import com.metrolist.music.LocalDatabase
import com.metrolist.music.LocalPlayerAwareWindowInsets
import com.metrolist.music.R
import com.metrolist.music.ditch.mornye.MornyeLosslessDownloader
import com.metrolist.music.ditch.pixelplayer.PixelPlayerImporter
import com.metrolist.music.extensions.togglePlayPause
import com.metrolist.music.playback.PlayerConnection
import com.metrolist.music.ui.component.BottomSheetState
import com.metrolist.music.ui.component.DitchAudioQualityBadge
import com.metrolist.music.ui.component.LocalDitchOfflineMode
import com.metrolist.music.ui.component.LocalMenuState
__MENU_IMPORT__
import com.metrolist.music.utils.rememberPreference
import kotlinx.coroutines.delay
import kotlin.math.PI
import kotlin.math.sin

val MornyeGlassProgressStyleKey = stringPreferencesKey("mornye_glass_progress_style")

enum class MornyeGlassProgressStyle(val label: String) {
    WAVY("Wavy"),
    SQUIGGLY("Squiggly"),
    CLASSIC("Classic"),
    GLOWING("Glowing");

    companion object {
        fun fromStored(raw: String?): MornyeGlassProgressStyle =
            entries.firstOrNull { it.name == raw } ?: WAVY
    }
}

@Composable
fun MornyeGlassLibraryScreen(navController: NavController) {
    val ctx = LocalContext.current
    val db = LocalDatabase.current
    val isOffline = LocalDitchOfflineMode.current
    val roomPlaylists by remember(db) { db.playlistsByNameAsc() }.collectAsStateWithLifecycle(emptyList())
    val importedPlaylists by remember(ctx) { PixelPlayerImporter.observeImportedPlaylists(ctx) }.collectAsStateWithLifecycle(emptyList())
    val downloadedSongs by remember(db) { db.downloadedSongsByNameAsc() }.collectAsStateWithLifecycle(emptyList())
    val likedSongs by remember(db) { db.likedSongsByNameAsc() }.collectAsStateWithLifecycle(emptyList())

    val scopePrefs = remember(ctx) { ctx.getSharedPreferences("ditch_playlist_scopes", Context.MODE_PRIVATE) }

    val onlinePlaylists = remember(roomPlaylists) {
        roomPlaylists.filter { !it.playlist.browseId.isNullOrBlank() }
    }
    val localRoomPlaylists = remember(roomPlaylists, isOffline) {
        roomPlaylists.filter { pl ->
            pl.playlist.browseId.isNullOrBlank() && when (scopePrefs.getString(pl.playlist.id, "BOTH")) {
                "OFFLINE_ONLY" -> isOffline
                "ONLINE_ONLY" -> !isOffline
                else -> true
            }
        }
    }
    val visibleImported = remember(importedPlaylists, isOffline) {
        importedPlaylists.filter { pl ->
            when (scopePrefs.getString(pl.id, "BOTH")) {
                "OFFLINE_ONLY" -> isOffline
                "ONLINE_ONLY" -> !isOffline
                else -> true
            }
        }
    }

    val insets = LocalPlayerAwareWindowInsets.current
        .only(WindowInsetsSides.Top + WindowInsetsSides.Bottom)
        .asPaddingValues()

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(
            top = insets.calculateTopPadding() + 8.dp,
            bottom = insets.calculateBottomPadding() + 36.dp,
            start = 16.dp,
            end = 16.dp,
        ),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        item(key = "glass_lib_local_header") {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                MornyeEditorialHeader(if (isOffline) "Offline Playlists" else "Your Playlists", fontSize = 22.sp)
                Text("${localRoomPlaylists.size + visibleImported.size}", color = MornyeAccentBlue, fontWeight = FontWeight.Bold)
            }
        }

        item(key = "glass_lib_local_row") {
            if (localRoomPlaylists.isEmpty() && visibleImported.isEmpty()) {
                MornyeLiquidGlassSurface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp)) {
                    Text(
                        text = "No local playlists in this mode yet. Import an M3U playlist or create one.",
                        color = Color.White.copy(alpha = 0.75f),
                        modifier = Modifier.padding(16.dp),
                    )
                }
            } else {
                LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    items(localRoomPlaylists, key = { "rm_${it.playlist.id}" }) { pl ->
                        GlassPlaylistCard(
                            title = pl.playlist.name,
                            subtitle = "${pl.songCount} tracks",
                            thumbUrl = pl.thumbnails.firstOrNull(),
                            badge = "Local",
                            onClick = { navController.navigate("local_playlist/${pl.playlist.id}") },
                        )
                    }
                    items(visibleImported, key = { "imp_${it.id}" }) { pl ->
                        GlassPlaylistCard(
                            title = pl.name,
                            subtitle = "${pl.matchedCount}/${pl.tracks.size} offline",
                            thumbUrl = null,
                            badge = pl.scope.label,
                            onClick = { navController.navigate("settings/ditch/pixelplayer_import") },
                        )
                    }
                }
            }
        }

        if (!isOffline && onlinePlaylists.isNotEmpty()) {
            item(key = "glass_lib_online_header") {
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    MornyeEditorialHeader("Online Playlists", fontSize = 20.sp)
                    Text("${onlinePlaylists.size}", color = MornyeAccentBlue, fontWeight = FontWeight.Bold)
                }
            }
            item(key = "glass_lib_online_row") {
                LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    items(onlinePlaylists, key = { "on_${it.playlist.id}" }) { pl ->
                        GlassPlaylistCard(
                            title = pl.playlist.name,
                            subtitle = "${pl.songCount} tracks",
                            thumbUrl = pl.thumbnails.firstOrNull(),
                            badge = "Online",
                            onClick = { navController.navigate("local_playlist/${pl.playlist.id}") },
                        )
                    }
                }
            }
        }

        item(key = "glass_lib_smart_pills") {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                MornyeLiquidGlassSurface(
                    modifier = Modifier.weight(1f),
                    shape = RoundedCornerShape(22.dp),
                    onClick = { navController.navigate("auto_playlist/downloaded") },
                ) {
                    Column(Modifier.padding(16.dp)) {
                        Text("Downloaded", color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                        Text("${downloadedSongs.size} songs", color = Color.White.copy(alpha = 0.70f), fontSize = 12.5.sp)
                    }
                }
                if (!isOffline) {
                    MornyeLiquidGlassSurface(
                        modifier = Modifier.weight(1f),
                        shape = RoundedCornerShape(22.dp),
                        onClick = { navController.navigate("auto_playlist/liked") },
                    ) {
                        Column(Modifier.padding(16.dp)) {
                            Text("Liked Songs", color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                            Text("${likedSongs.size} songs", color = Color.White.copy(alpha = 0.70f), fontSize = 12.5.sp)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun GlassPlaylistCard(
    title: String,
    subtitle: String,
    thumbUrl: String?,
    badge: String,
    onClick: () -> Unit,
) {
    MornyeLiquidGlassSurface(modifier = Modifier.width(156.dp), shape = RoundedCornerShape(22.dp), onClick = onClick) {
        Column(Modifier.padding(12.dp)) {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .aspectRatio(1f)
                    .clip(RoundedCornerShape(14.dp))
                    .background(Color.White.copy(alpha = 0.10f)),
                contentAlignment = Alignment.Center,
            ) {
                if (!thumbUrl.isNullOrBlank()) {
                    AsyncImage(model = thumbUrl, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                } else {
                    Icon(painterResource(R.drawable.ic_ditch_glass_library), null, tint = MornyeAccentBlue, modifier = Modifier.size(34.dp))
                }
            }
            Spacer(Modifier.height(8.dp))
            Text(title, color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text("$subtitle • $badge", color = Color.White.copy(alpha = 0.68f), fontSize = 11.5.sp, maxLines = 1)
        }
    }
}

@Composable
fun MornyeGlassAnimatedProgressBar(
    progress: Float,
    isPlaying: Boolean,
    style: MornyeGlassProgressStyle,
    onSeek: (Float) -> Unit,
    modifier: Modifier = Modifier,
) {
    val transition = rememberInfiniteTransition(label = "glassWave")
    val phase by transition.animateFloat(
        initialValue = 0f,
        targetValue = (2.0 * PI).toFloat(),
        animationSpec = infiniteRepeatable(tween(1800, easing = LinearEasing), RepeatMode.Restart),
        label = "glassWavePhase",
    )
    val ampFactor by animateFloatAsState(if (isPlaying) 1f else 0f, tween(300), label = "waveAmp")
    val clamped = progress.coerceIn(0f, 1f)

    Canvas(
        modifier = modifier
            .fillMaxWidth()
            .height(28.dp)
            .pointerInput(Unit) {
                detectTapGestures { offset ->
                    onSeek((offset.x / size.width.toFloat()).coerceIn(0f, 1f))
                }
            },
    ) {
        val midY = size.height / 2f
        val thumbX = size.width * clamped
        drawLine(Color.White.copy(alpha = 0.22f), Offset(0f, midY), Offset(size.width, midY), strokeWidth = 4.dp.toPx(), cap = StrokeCap.Round)

        if (thumbX > 2f) {
            when (style) {
                MornyeGlassProgressStyle.CLASSIC -> {
                    drawLine(MornyeAccentBlue, Offset(0f, midY), Offset(thumbX, midY), strokeWidth = 5.dp.toPx(), cap = StrokeCap.Round)
                }
                MornyeGlassProgressStyle.GLOWING -> {
                    drawLine(MornyeAccentBlue.copy(alpha = 0.35f), Offset(0f, midY), Offset(thumbX, midY), strokeWidth = 11.dp.toPx(), cap = StrokeCap.Round)
                    drawLine(Color.White, Offset(0f, midY), Offset(thumbX, midY), strokeWidth = 4.5.dp.toPx(), cap = StrokeCap.Round)
                }
                MornyeGlassProgressStyle.WAVY, MornyeGlassProgressStyle.SQUIGGLY -> {
                    val freq = if (style == MornyeGlassProgressStyle.SQUIGGLY) 0.16f else 0.065f
                    val amp = (if (style == MornyeGlassProgressStyle.SQUIGGLY) 4.2.dp.toPx() else 3.0.dp.toPx()) * ampFactor
                    val path = Path().apply {
                        moveTo(0f, midY)
                        var x = 0f
                        while (x <= thumbX) {
                            lineTo(x, midY + sin(x * freq + phase) * amp)
                            x += 4f
                        }
                    }
                    drawPath(path, MornyeAccentBlue.copy(alpha = 0.32f), style = Stroke(width = 8.dp.toPx(), cap = StrokeCap.Round))
                    drawPath(path, Color.White, style = Stroke(width = 3.5.dp.toPx(), cap = StrokeCap.Round))
                }
            }
        }
        drawCircle(MornyeAccentBlue.copy(alpha = 0.35f), radius = 10.dp.toPx(), center = Offset(thumbX, midY))
        drawCircle(Color.White, radius = 6.5.dp.toPx(), center = Offset(thumbX, midY))
    }
}

@Composable
fun MornyeGlassFullPlayerOverlay(
    playerConnection: PlayerConnection,
    navController: NavController? = null,
    playerBottomSheetState: BottomSheetState,
    onCollapse: () -> Unit = { playerBottomSheetState.collapseSoft() },
) {
    val ctx = LocalContext.current
    val db = LocalDatabase.current
    val menuState = LocalMenuState.current
    val config = LocalConfiguration.current
    val meta by playerConnection.mediaMetadata.collectAsStateWithLifecycle()
    val isPlaying by playerConnection.isEffectivelyPlaying.collectAsStateWithLifecycle()
    val shuffleEnabled by playerConnection.shuffleModeEnabled.collectAsStateWithLifecycle()
    val song = meta ?: return

    val (progressStyleRaw, setProgressStyleRaw) = rememberPreference(MornyeGlassProgressStyleKey, MornyeGlassProgressStyle.WAVY.name)
    val progressStyle = remember(progressStyleRaw) { MornyeGlassProgressStyle.fromStored(progressStyleRaw) }

    var showQueueSheet by remember { mutableStateOf(false) }
    var showLyricsSheet by remember { mutableStateOf(false) }
    var posMs by remember(song.id) { mutableLongStateOf(0L) }
    var durMs by remember(song.id) { mutableLongStateOf(song.duration * 1000L) }

    LaunchedEffect(song.id, isPlaying) {
        while (true) {
            runCatching {
                posMs = playerConnection.player.currentPosition.coerceAtLeast(0L)
                val d = playerConnection.player.duration
                if (d > 0L) durMs = d
            }
            delay(250L)
        }
    }

    val artistStr = remember(song.artists) { song.artists.joinToString(", ") { it.name } }
    val progress = if (durMs > 0L) (posMs.toFloat() / durMs.toFloat()).coerceIn(0f, 1f) else 0f

    BoxWithConstraints(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xFF000000))
            .pointerInput(Unit) {
                var dyAccum = 0f
                detectVerticalDragGestures(
                    onDragStart = { dyAccum = 0f },
                    onVerticalDrag = { _, dy -> dyAccum += dy },
                    onDragEnd = {
                        if (dyAccum < -75f) showQueueSheet = true
                        else if (dyAccum > 95f) onCollapse()
                    },
                )
            },
    ) {
        MornyeTotalGlassBackdrop(artworkUrl = song.thumbnailUrl, themeColor = MornyeAccentBlue, modifier = Modifier.fillMaxSize())

        val isLandscape = config.orientation == Configuration.ORIENTATION_LANDSCAPE || maxWidth > maxHeight

        val topBarContent: @Composable () -> Unit = {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                MornyeGlassCirclePill(onClick = onCollapse, size = 40.dp) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_back), "Collapse", tint = Color.White, modifier = Modifier.size(20.dp))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    DitchAudioQualityBadge(bitDepth = 24, compact = true)
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = Color.White.copy(alpha = 0.12f),
                        modifier = Modifier.clickable {
                            val next = MornyeGlassProgressStyle.entries[(progressStyle.ordinal + 1) % MornyeGlassProgressStyle.entries.size]
                            setProgressStyleRaw(next.name)
                        },
                    ) {
                        Text(progressStyle.label, color = Color.White, fontSize = 11.sp, modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp))
                    }
                }
                MornyeGlassCirclePill(
                    onClick = {
                        __MENU_ACTION__
                    },
                    size = 40.dp,
                ) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_more_vert), "Options", tint = Color.White, modifier = Modifier.size(20.dp))
                }
            }
        }

        val transportControls: @Composable () -> Unit = {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceEvenly, Alignment.CenterVertically) {
                MornyeGlassCirclePill(onClick = { playerConnection.player.shuffleModeEnabled = !shuffleEnabled }, size = 38.dp) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_shuffle), null, tint = if (shuffleEnabled) MornyeAccentBlue else Color.White.copy(alpha = 0.8f), modifier = Modifier.size(18.dp))
                }
                MornyeGlassCirclePill(onClick = { playerConnection.seekToPrevious() }, size = 46.dp) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_skip_prev), "Previous", tint = Color.White, modifier = Modifier.size(26.dp))
                }
                Surface(
                    shape = CircleShape,
                    color = Color.White,
                    modifier = Modifier.size(62.dp).clickable { playerConnection.player.togglePlayPause() },
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Icon(painterResource(if (isPlaying) R.drawable.ic_ditch_glass_pause else R.drawable.ic_ditch_glass_play), null, tint = Color.Black, modifier = Modifier.size(30.dp))
                    }
                }
                MornyeGlassCirclePill(onClick = { playerConnection.seekToNext() }, size = 46.dp) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_skip_next), "Next", tint = Color.White, modifier = Modifier.size(26.dp))
                }
                MornyeGlassCirclePill(onClick = { showQueueSheet = true }, size = 38.dp) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_queue), "Queue", tint = Color.White.copy(alpha = 0.9f), modifier = Modifier.size(19.dp))
                }
            }
        }

        val bottomActionPills: @Composable () -> Unit = {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                MornyeLiquidGlassSurface(Modifier.weight(1f).height(42.dp), shape = RoundedCornerShape(21.dp), onClick = { showLyricsSheet = true }) {
                    Text("Lyrics", color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                }
                MornyeLiquidGlassSurface(
                    Modifier.weight(1f).height(42.dp),
                    shape = RoundedCornerShape(21.dp),
                    onClick = { MornyeLosslessDownloader.enqueueDownload(ctx, song.id, song.title, artistStr, song.album?.title) },
                ) {
                    Text("Download FLAC", color = MornyeAccentBlue, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                }
            }
        }

        if (isLandscape) {
            Row(
                modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(horizontal = 20.dp, vertical = 10.dp),
                horizontalArrangement = Arrangement.spacedBy(20.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(Modifier.weight(0.42f), contentAlignment = Alignment.Center) {
                    MornyeLiquidGlassSurface(
                        modifier = Modifier.heightIn(max = 220.dp).aspectRatio(1f).mornyeAlbumCoverMotion(isPlaying = isPlaying),
                        shape = RoundedCornerShape(24.dp),
                    ) {
                        AsyncImage(model = song.thumbnailUrl, contentDescription = song.title, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                    }
                }
                Column(Modifier.weight(0.58f).fillMaxHeight(), verticalArrangement = Arrangement.SpaceBetween) {
                    topBarContent()
                    Column {
                        MornyeEditorialHeader(text = song.title, fontSize = 21.sp, maxLines = 1)
                        Text(artistStr.ifBlank { "Ditch Lossless" }, color = Color.White.copy(alpha = 0.74f), fontFamily = FontFamily.Serif, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        MornyeGlassAnimatedProgressBar(progress, isPlaying, progressStyle, { f -> if (durMs > 0L) playerConnection.player.seekTo((f * durMs).toLong()) })
                        Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                            Text(formatMs(posMs), color = Color.White.copy(alpha = 0.65f), fontSize = 11.sp)
                            Text(formatMs(durMs), color = Color.White.copy(alpha = 0.65f), fontSize = 11.sp)
                        }
                    }
                    transportControls()
                    bottomActionPills()
                }
            }
        } else {
            Column(
                modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(horizontal = 22.dp, vertical = 12.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.SpaceBetween,
            ) {
                topBarContent()
                MornyeLiquidGlassSurface(
                    modifier = Modifier.fillMaxWidth(0.84f).aspectRatio(1f).mornyeAlbumCoverMotion(isPlaying = isPlaying),
                    shape = RoundedCornerShape(28.dp),
                ) {
                    AsyncImage(model = song.thumbnailUrl, contentDescription = song.title, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                }
                Column(Modifier.fillMaxWidth()) {
                    MornyeEditorialHeader(text = song.title, fontSize = 25.sp, maxLines = 1)
                    Spacer(Modifier.height(3.dp))
                    Text(artistStr.ifBlank { "Ditch Lossless" }, color = Color.White.copy(alpha = 0.74f), fontFamily = FontFamily.Serif, fontSize = 15.5.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Spacer(Modifier.height(10.dp))
                    MornyeGlassAnimatedProgressBar(progress, isPlaying, progressStyle, { f -> if (durMs > 0L) playerConnection.player.seekTo((f * durMs).toLong()) })
                    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                        Text(formatMs(posMs), color = Color.White.copy(alpha = 0.65f), fontSize = 12.sp)
                        Text(formatMs(durMs), color = Color.White.copy(alpha = 0.65f), fontSize = 12.sp)
                    }
                }
                transportControls()
                bottomActionPills()
            }
        }
    }

    if (showQueueSheet) {
        ModalBottomSheet(onDismissRequest = { showQueueSheet = false }, containerColor = Color(0xFF0E121A)) {
            val player = playerConnection.player
            val count = remember(song.id) { player.mediaItemCount }
            val currentIdx = remember(song.id) { player.currentMediaItemIndex }
            Column(Modifier.fillMaxWidth().padding(16.dp)) {
                MornyeEditorialHeader("Up Next Queue ($count)", fontSize = 20.sp)
                Spacer(Modifier.height(10.dp))
                LazyColumn(Modifier.heightIn(max = 380.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(count) { idx ->
                        val item = remember(idx, count) { player.getMediaItemAt(idx) }
                        val active = idx == currentIdx
                        MornyeLiquidGlassSurface(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(16.dp),
                            onClick = { player.seekTo(idx, 0L); player.play(); showQueueSheet = false },
                        ) {
                            Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                                Text("${idx + 1}", color = if (active) MornyeAccentBlue else Color.White.copy(alpha = 0.6f), fontWeight = FontWeight.Bold, modifier = Modifier.width(28.dp))
                                Text(
                                    text = item.mediaMetadata.title?.toString().orEmpty().ifBlank { item.mediaId },
                                    color = if (active) MornyeAccentBlue else Color.White,
                                    fontWeight = if (active) FontWeight.Bold else FontWeight.Normal,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.weight(1f),
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    if (showLyricsSheet) {
        ModalBottomSheet(onDismissRequest = { showLyricsSheet = false }, containerColor = Color(0xFF0B0E14)) {
            val lyricsEntity by remember(song.id) { db.lyrics(song.id) }.collectAsStateWithLifecycle(null)
            val parsedLines = remember(lyricsEntity?.lyrics) { parseLrcLines(lyricsEntity?.lyrics.orEmpty()) }
            val activeLineIdx = remember(parsedLines, posMs) {
                parsedLines.indexOfLast { it.first in 0L..posMs }
            }
            Column(Modifier.fillMaxWidth().padding(20.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                MornyeEditorialHeader(song.title, fontSize = 20.sp)
                Spacer(Modifier.height(12.dp))
                if (parsedLines.isEmpty()) {
                    Text("No synced lyrics cached for this track yet.", color = Color.White.copy(alpha = 0.70f), textAlign = TextAlign.Center, modifier = Modifier.padding(vertical = 32.dp))
                } else {
                    LazyColumn(Modifier.heightIn(max = 420.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        itemsIndexed(parsedLines) { idx, (timeMs, text) ->
                            val isCurrent = idx == activeLineIdx
                            Text(
                                text = text,
                                color = if (isCurrent) Color.White else Color.White.copy(alpha = 0.42f),
                                fontFamily = FontFamily.Serif,
                                fontWeight = if (isCurrent) FontWeight.Bold else FontWeight.Normal,
                                fontSize = if (isCurrent) 20.sp else 16.sp,
                                textAlign = TextAlign.Center,
                                modifier = Modifier.clickable { if (timeMs >= 0L) playerConnection.player.seekTo(timeMs) },
                            )
                        }
                    }
                }
            }
        }
    }
}

private fun parseLrcLines(raw: String): List<Pair<Long, String>> {
    if (raw.isBlank()) return emptyList()
    val tsRegex = Regex("\\[(\\d{1,2}):(\\d{2})(?:\\.(\\d{1,3}))?\\]")
    return raw.lineSequence().mapNotNull { line ->
        val m = tsRegex.find(line)
        val txt = line.replace(tsRegex, "").trim()
        if (txt.isBlank()) return@mapNotNull null
        if (m != null) {
            val min = m.groupValues[1].toLongOrNull() ?: 0L
            val sec = m.groupValues[2].toLongOrNull() ?: 0L
            val msRaw = m.groupValues[3].padEnd(3, '0').take(3).toLongOrNull() ?: 0L
            (min * 60_000L + sec * 1_000L + msRaw) to txt
        } else (-1L to txt)
    }.toList()
}

private fun formatMs(ms: Long): String {
    val totalSec = (ms / 1000L).coerceAtLeast(0L)
    return "%d:%02d".format(totalSec / 60L, totalSec % 60L)
}
""".replace("__MENU_IMPORT__", menu_import).replace("__MENU_ACTION__", menu_action)

LOCAL_MEDIA_V4_KT = r"""@file:OptIn(androidx.media3.common.util.UnstableApi::class)

package com.metrolist.music.ditch.playback

import android.content.ContentUris
import android.content.Context
import android.net.Uri
import android.provider.MediaStore
import androidx.media3.common.MediaItem
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.TransferListener
import androidx.media3.exoplayer.drm.DrmSessionManagerProvider
import androidx.media3.exoplayer.source.MediaSource
import androidx.media3.exoplayer.source.ProgressiveMediaSource
import androidx.media3.exoplayer.upstream.LoadErrorHandlingPolicy
import androidx.media3.extractor.DefaultExtractorsFactory
import java.io.File

object DitchLocalMediaSupport {

    fun isLocalUri(uri: Uri?): Boolean {
        if (uri == null) return false
        val scheme = uri.scheme?.lowercase().orEmpty()
        if (scheme == "content" || scheme == "file" || scheme == "android.resource" || scheme == "local") return true
        val raw = uri.toString()
        if (raw.startsWith("/storage/") || raw.startsWith("/sdcard/") || raw.startsWith("/mnt/") || raw.startsWith("/data/")) return true
        if (raw.startsWith("local:")) return true
        return scheme.isBlank() && raw.isNotBlank() && raw.all { it.isDigit() }
    }

    fun isLocalMediaItem(item: MediaItem?): Boolean {
        if (item == null) return false
        if (isLocalUri(item.localConfiguration?.uri)) return true
        return isLocalUri(runCatching { Uri.parse(item.mediaId) }.getOrNull())
    }

    fun normalizeLocalUri(raw: String): Uri {
        val trimmed = raw.removePrefix("local:").trim()
        return when {
            trimmed.startsWith("content://") || trimmed.startsWith("file://") -> Uri.parse(trimmed)
            trimmed.startsWith("/") -> Uri.fromFile(File(trimmed))
            trimmed.isNotBlank() && trimmed.all { it.isDigit() } ->
                ContentUris.withAppendedId(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, trimmed.toLong())
            else -> Uri.parse(trimmed)
        }
    }

    fun wrapDataSourceFactory(context: Context, upstream: DataSource.Factory): DataSource.Factory {
        val localFactory = DefaultDataSource.Factory(context.applicationContext)
        return DataSource.Factory { LocalRoutingDataSource(localFactory, upstream) }
    }

    fun wrapMediaSourceFactory(context: Context, upstream: MediaSource.Factory): MediaSource.Factory {
        val fullExtractors = DefaultExtractorsFactory().setConstantBitrateSeekingEnabled(true)
        val localProgressive = ProgressiveMediaSource.Factory(
            DefaultDataSource.Factory(context.applicationContext),
            fullExtractors,
        )
        return object : MediaSource.Factory {
            override fun setDrmSessionManagerProvider(provider: DrmSessionManagerProvider): MediaSource.Factory {
                upstream.setDrmSessionManagerProvider(provider); return this
            }
            override fun setLoadErrorHandlingPolicy(policy: LoadErrorHandlingPolicy): MediaSource.Factory {
                upstream.setLoadErrorHandlingPolicy(policy)
                localProgressive.setLoadErrorHandlingPolicy(policy)
                return this
            }
            override fun getSupportedTypes(): IntArray = upstream.supportedTypes
            override fun createMediaSource(mediaItem: MediaItem): MediaSource {
                if (isLocalMediaItem(mediaItem)) {
                    val rawStr = mediaItem.localConfiguration?.uri?.toString() ?: mediaItem.mediaId
                    val fixedUri = normalizeLocalUri(rawStr)
                    val fixedItem = mediaItem.buildUpon().setUri(fixedUri).build()
                    return localProgressive.createMediaSource(fixedItem)
                }
                return upstream.createMediaSource(mediaItem)
            }
        }
    }

    private class LocalRoutingDataSource(
        private val localFactory: DataSource.Factory,
        private val upstreamFactory: DataSource.Factory,
    ) : DataSource {
        private var active: DataSource? = null
        private val listeners = mutableListOf<TransferListener>()
        override fun addTransferListener(transferListener: TransferListener) { listeners.add(transferListener) }
        override fun open(dataSpec: DataSpec): Long {
            val isLocal = isLocalUri(dataSpec.uri)
            val ds = (if (isLocal) localFactory else upstreamFactory).createDataSource()
            listeners.forEach { ds.addTransferListener(it) }
            active = ds
            val spec = if (isLocal) dataSpec.buildUpon().setUri(normalizeLocalUri(dataSpec.uri.toString())).build() else dataSpec
            return ds.open(spec)
        }
        override fun read(buffer: ByteArray, offset: Int, length: Int): Int = active?.read(buffer, offset, length) ?: -1
        override fun getUri(): Uri? = active?.uri
        override fun close() { try { active?.close() } finally { active = null } }
    }
}
"""

FOLDER_SCANNER_V4_KT = r"""package com.metrolist.music.ditch.mornye

import android.content.ContentUris
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.DocumentsContract
import android.provider.MediaStore
import com.metrolist.music.constants.DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import java.io.File
import java.text.Normalizer

data class PublicFolderAudioEntry(val uri: Uri, val displayName: String, val sizeBytes: Long, val artistTag: String = "", val titleTag: String = "")
data class DuplicateCheckResult(val isDuplicate: Boolean, val matchedEntry: PublicFolderAudioEntry? = null, val reason: String = "")

object MornyeDuplicateFilter {
    private val audioExts = setOf("flac", "wav", "alac", "m4a", "mp3", "opus", "ogg", "aac")

    fun normalizeKey(raw: String): String = Normalizer.normalize(raw, Normalizer.Form.NFD)
        .replace(Regex(""" + '"""' + r"""\p{InCombiningDiacriticalMarks}+""" + '"""' + r"""), "")
        .replace(Regex(""" + '"""' + r"""\.(flac|wav|alac|m4a|mp3|opus|ogg|aac)$""" + '"""' + r""", RegexOption.IGNORE_CASE), "")
        .replace(Regex(""" + '"""' + r"""[\(\[\{].*?(official|audio|video|lyric|remaster|explicit|hi-res|24-?bit|16-?bit|flac).*?[\)\]\}]""" + '"""' + r""", RegexOption.IGNORE_CASE), " ")
        .replace(Regex(""" + '"""' + r"""[^a-zA-Z0-9\s]""" + '"""' + r"""), " ")
        .replace(Regex(""" + '"""' + r"""\s+""" + '"""' + r"""), " ")
        .trim().lowercase()

    fun getChosenFolderUris(context: Context): List<String> {
        val raw = context.getSharedPreferences("ditch_prefs", Context.MODE_PRIVATE)
            .getString("ditch_chosen_scan_folders_json", "[]") ?: "[]"
        return runCatching {
            val arr = JSONArray(raw)
            List(arr.length()) { i -> arr.getString(i) }.filter { it.isNotBlank() }
        }.getOrDefault(emptyList())
    }

    fun addChosenFolderUri(context: Context, uriString: String) {
        if (uriString.isBlank()) return
        val next = (getChosenFolderUris(context) + uriString).distinct()
        context.getSharedPreferences("ditch_prefs", Context.MODE_PRIVATE)
            .edit().putString("ditch_chosen_scan_folders_json", JSONArray(next).toString()).apply()
    }

    fun isWholeStorageScanEnabled(context: Context): Boolean =
        context.getSharedPreferences("ditch_prefs", Context.MODE_PRIVATE)
            .getBoolean("ditch_scan_whole_storage", false)

    suspend fun scanTargetFolderAudioEntries(context: Context, treeUriString: String?): List<PublicFolderAudioEntry> = withContext(Dispatchers.IO) {
        val out = LinkedHashMap<String, PublicFolderAudioEntry>()
        val wholeStorage = isWholeStorageScanEnabled(context)
        val chosenTrees = buildSet {
            if (!treeUriString.isNullOrBlank()) add(treeUriString)
            addAll(getChosenFolderUris(context))
        }

        for (treeStr in chosenTrees) {
            runCatching {
                val tree = Uri.parse(treeStr)
                scanDocumentTreeRecursive(context, tree, DocumentsContract.getTreeDocumentId(tree), out, depth = 0)
            }
        }

        if (wholeStorage || chosenTrees.isEmpty()) {
            runCatching {
                val proj = arrayOf(MediaStore.Audio.Media._ID, MediaStore.Audio.Media.DISPLAY_NAME, MediaStore.Audio.Media.SIZE, MediaStore.Audio.Media.ARTIST, MediaStore.Audio.Media.TITLE)
                val sel = if (!wholeStorage && Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) "${MediaStore.Audio.Media.RELATIVE_PATH} LIKE ?" else null
                val args = if (!wholeStorage && Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) arrayOf("%$DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR%") else null
                context.contentResolver.query(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, proj, sel, args, null)?.use { c ->
                    while (c.moveToNext()) {
                        val u = ContentUris.withAppendedId(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, c.getLong(0))
                        out.putIfAbsent(u.toString(), PublicFolderAudioEntry(u, c.getString(1).orEmpty(), c.getLong(2), c.getString(3).orEmpty(), c.getString(4).orEmpty()))
                    }
                }
            }
        }

        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q && (wholeStorage || chosenTrees.isEmpty())) runCatching {
            @Suppress("DEPRECATION")
            val dir = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC), DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR)
            dir.listFiles()?.filter { it.isFile && it.extension.lowercase() in audioExts }?.forEach { f ->
                val u = Uri.fromFile(f); out.putIfAbsent(u.toString(), PublicFolderAudioEntry(u, f.name, f.length()))
            }
        }
        out.values.toList()
    }

    private fun scanDocumentTreeRecursive(
        context: Context,
        treeUri: Uri,
        parentDocId: String,
        out: MutableMap<String, PublicFolderAudioEntry>,
        depth: Int,
    ) {
        if (depth > 4) return
        val kids = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, parentDocId)
        val cols = arrayOf(
            DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME,
            DocumentsContract.Document.COLUMN_MIME_TYPE,
            DocumentsContract.Document.COLUMN_SIZE,
        )
        context.contentResolver.query(kids, cols, null, null, null)?.use { c ->
            while (c.moveToNext()) {
                val id = c.getString(0) ?: continue
                val name = c.getString(1).orEmpty()
                val mime = c.getString(2).orEmpty()
                val sz = if (!c.isNull(3)) c.getLong(3) else 0L
                if (mime == DocumentsContract.Document.MIME_TYPE_DIR) {
                    scanDocumentTreeRecursive(context, treeUri, id, out, depth + 1)
                } else if (mime.startsWith("audio/") || name.substringAfterLast('.', "").lowercase() in audioExts) {
                    val u = DocumentsContract.buildDocumentUriUsingTree(treeUri, id)
                    out[u.toString()] = PublicFolderAudioEntry(u, name, sz)
                }
            }
        }
    }

    suspend fun checkDuplicate(context: Context, title: String, artist: String, treeUriString: String?, matchByTags: Boolean = true): DuplicateCheckResult {
        val entries = scanTargetFolderAudioEntries(context, treeUriString)
        val comb = normalizeKey(if (artist.isNotBlank()) "$artist - $title" else title); val nt = normalizeKey(title); val na = normalizeKey(artist)
        for (e in entries) {
            val fn = normalizeKey(e.displayName)
            if (comb.isNotBlank() && fn == comb) return DuplicateCheckResult(true, e, "Exact filename match")
            if (matchByTags) {
                val et = normalizeKey(e.titleTag); val ea = normalizeKey(e.artistTag)
                if (nt.length >= 3 && et == nt && (na.isBlank() || ea.contains(na) || na.contains(ea))) return DuplicateCheckResult(true, e, "Matched tags")
                if (nt.length >= 4 && fn.contains(nt) && (na.length < 3 || fn.contains(na))) return DuplicateCheckResult(true, e, "Matched artist & title")
            }
        }
        return DuplicateCheckResult(false)
    }
}
"""

M3U_ONLY_IMPORTER_KT = r"""package com.metrolist.music.ditch.pixelplayer

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import androidx.datastore.preferences.core.edit
import com.metrolist.music.constants.DitchImportedPlaylistsJsonKey
import com.metrolist.music.constants.DitchPublicDownloadTreeUriKey
import com.metrolist.music.db.MusicDatabase
import com.metrolist.music.db.entities.PlaylistEntity
import com.metrolist.music.db.entities.PlaylistSongMap
import com.metrolist.music.db.entities.SongEntity
import com.metrolist.music.ditch.mornye.MornyeDuplicateFilter
import com.metrolist.music.ditch.mornye.PublicFolderAudioEntry
import com.metrolist.music.utils.dataStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import timber.log.Timber
import java.nio.charset.StandardCharsets
import java.util.UUID

enum class DitchPlaylistVisibilityScope(val code: String, val label: String) {
    BOTH("BOTH", "Both Modes"),
    OFFLINE_ONLY("OFFLINE_ONLY", "Offline Mode Only"),
    ONLINE_ONLY("ONLINE_ONLY", "Online Mode Only");
}

data class ImportedPixelTrack(
    val id: String, val title: String, val artist: String, val album: String = "",
    val matchedLocalUri: String? = null, val matchedFileName: String? = null,
)
data class ImportedPixelPlaylist(
    val id: String, val name: String, val sourceFormat: String,
    val scope: DitchPlaylistVisibilityScope, val importedAtMs: Long, val tracks: List<ImportedPixelTrack>,
) {
    val matchedCount: Int get() = tracks.count { !it.matchedLocalUri.isNullOrBlank() }
    val missingCount: Int get() = tracks.size - matchedCount
}
data class PixelPlayerImportResult(val importedPlaylists: List<ImportedPixelPlaylist>, val totalTracks: Int, val matchedLocalTracks: Int)

object PixelPlayerImporter {
    fun observeImportedPlaylists(context: Context): Flow<List<ImportedPixelPlaylist>> =
        context.dataStore.data.map { parseStored(it[DitchImportedPlaylistsJsonKey]) }

    suspend fun getImportedPlaylists(context: Context): List<ImportedPixelPlaylist> =
        parseStored(context.dataStore.data.first()[DitchImportedPlaylistsJsonKey])

    suspend fun deleteImportedPlaylist(context: Context, playlistId: String) =
        saveStored(context, getImportedPlaylists(context).filterNot { it.id == playlistId })

    suspend fun importFromUri(
        context: Context,
        uri: Uri,
        database: MusicDatabase? = null,
        scope: DitchPlaylistVisibilityScope = DitchPlaylistVisibilityScope.BOTH,
    ): Result<PixelPlayerImportResult> = withContext(Dispatchers.IO) {
        runCatching {
            val fileName = queryName(context, uri)
            val tree = context.dataStore.data.first()[DitchPublicDownloadTreeUriKey]
            val localEntries = MornyeDuplicateFilter.scanTargetFolderAudioEntries(context, tree)
            val text = context.contentResolver.openInputStream(uri)?.bufferedReader(StandardCharsets.UTF_8)?.use { it.readText() }
                ?: error("Cannot open selected M3U file")

            val tracks = parseM3u(text)
            if (tracks.isEmpty()) error("No tracks found in $fileName")

            val pid = "m3u_${UUID.randomUUID().toString().take(8)}"
            val scopePrefs = context.getSharedPreferences("ditch_playlist_scopes", Context.MODE_PRIVATE).edit()
            scopePrefs.putString(pid, scope.code)

            val resolved = ImportedPixelPlaylist(
                id = pid,
                name = fileName.substringBeforeLast('.').ifBlank { "Imported M3U Playlist" },
                sourceFormat = "M3U Playlist",
                scope = scope,
                importedAtMs = System.currentTimeMillis(),
                tracks = tracks.map { matchLocal(it, localEntries) },
            )

            if (database != null) {
                val matched = resolved.tracks.filter { !it.matchedLocalUri.isNullOrBlank() }
                if (matched.isNotEmpty()) {
                    runCatching {
                        val entity = PlaylistEntity(name = resolved.name)
                        scopePrefs.putString(entity.id, scope.code)
                        database.query {
                            insert(entity)
                            matched.forEachIndexed { pos, tr ->
                                val sid = tr.matchedLocalUri!!
                                insert(SongEntity(id = sid, title = tr.title))
                                insert(PlaylistSongMap(songId = sid, playlistId = entity.id, position = pos))
                            }
                        }
                    }.onFailure { Timber.tag("M3uImport").w(it, "Room insert note") }
                }
            }
            scopePrefs.apply()
            saveStored(context, listOf(resolved) + getImportedPlaylists(context))
            PixelPlayerImportResult(listOf(resolved), resolved.tracks.size, resolved.matchedCount)
        }
    }

    private fun parseM3u(text: String): List<ImportedPixelTrack> {
        val out = mutableListOf<ImportedPixelTrack>(); var meta: Pair<String, String>? = null
        text.lineSequence().forEach { raw ->
            val l = raw.trim()
            if (l.startsWith("#EXTINF:", true)) {
                val lb = l.substringAfter(',', "").trim()
                if (lb.isNotBlank()) meta = splitDash(lb)
            } else if (l.isNotBlank() && !l.startsWith("#")) {
                val base = l.substringAfterLast('/').substringAfterLast('\\').substringBeforeLast('.')
                val (a, t) = meta ?: splitDash(base)
                if (t.isNotBlank()) out.add(ImportedPixelTrack("m3u_${UUID.randomUUID().toString().take(8)}", t, a))
                meta = null
            }
        }
        return out
    }

    private fun splitDash(s: String): Pair<String, String> =
        if (" - " in s) s.substringBefore(" - ").trim() to s.substringAfter(" - ").trim() else "" to s.trim()

    private fun matchLocal(tr: ImportedPixelTrack, entries: List<PublicFolderAudioEntry>): ImportedPixelTrack {
        val nt = MornyeDuplicateFilter.normalizeKey(tr.title); val na = MornyeDuplicateFilter.normalizeKey(tr.artist)
        val nc = MornyeDuplicateFilter.normalizeKey("${tr.artist} ${tr.title}")
        val m = entries.firstOrNull { e ->
            val fn = MornyeDuplicateFilter.normalizeKey(e.displayName); val et = MornyeDuplicateFilter.normalizeKey(e.titleTag); val ea = MornyeDuplicateFilter.normalizeKey(e.artistTag)
            (nc.length >= 5 && fn == nc) || (nt.length >= 3 && et == nt && (na.isBlank() || ea.contains(na))) || (nt.length >= 4 && fn.contains(nt) && (na.length < 3 || fn.contains(na)))
        }
        return if (m != null) tr.copy(matchedLocalUri = m.uri.toString(), matchedFileName = m.displayName) else tr
    }

    private fun queryName(ctx: Context, uri: Uri): String {
        var n = uri.lastPathSegment?.substringAfterLast('/') ?: "playlist.m3u"
        runCatching { ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst() && !it.isNull(0)) n = it.getString(0) } }
        return n
    }

    private suspend fun saveStored(ctx: Context, pls: List<ImportedPixelPlaylist>) {
        val arr = JSONArray()
        pls.forEach { pl ->
            val ta = JSONArray()
            pl.tracks.forEach { t -> ta.put(JSONObject().put("id", t.id).put("title", t.title).put("artist", t.artist).put("album", t.album).put("u", t.matchedLocalUri ?: "").put("f", t.matchedFileName ?: "")) }
            arr.put(JSONObject().put("id", pl.id).put("name", pl.name).put("fmt", pl.sourceFormat).put("scope", pl.scope.code).put("ts", pl.importedAtMs).put("tracks", ta))
        }
        ctx.dataStore.edit { it[DitchImportedPlaylistsJsonKey] = arr.toString() }
    }

    private fun parseStored(raw: String?): List<ImportedPixelPlaylist> = if (raw.isNullOrBlank()) emptyList() else runCatching {
        val arr = JSONArray(raw)
        List(arr.length()) { i ->
            val o = arr.getJSONObject(i); val ta = o.optJSONArray("tracks") ?: JSONArray()
            val sc = DitchPlaylistVisibilityScope.entries.firstOrNull { it.code == o.optString("scope") } ?: DitchPlaylistVisibilityScope.BOTH
            val trs = List(ta.length()) { j -> val t = ta.getJSONObject(j); ImportedPixelTrack(t.optString("id"), t.optString("title"), t.optString("artist"), t.optString("album"), t.optString("u").ifBlank { null }, t.optString("f").ifBlank { null }) }
            ImportedPixelPlaylist(o.optString("id"), o.optString("name"), o.optString("fmt"), sc, o.optLong("ts"), trs)
        }
    }.getOrDefault(emptyList())
}
"""

EQUALIZER_SCREEN_KT = r"""package com.metrolist.music.ui.screens.ditch

import android.content.Context
import android.media.audiofx.BassBoost
import android.media.audiofx.Equalizer
import android.media.audiofx.Virtualizer
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.media3.common.Player
import androidx.navigation.NavController
import com.metrolist.music.LocalPlayerAwareWindowInsets
import com.metrolist.music.LocalPlayerConnection
import com.metrolist.music.R
import com.metrolist.music.ui.component.IconButton
import com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine
import com.metrolist.music.ui.ditch.glass.MornyeAccentBlue
import com.metrolist.music.ui.ditch.glass.MornyeEditorialHeader
import com.metrolist.music.ui.ditch.glass.MornyeGlassBackPill
import com.metrolist.music.ui.utils.backToMain
import com.metrolist.music.utils.rememberPreference
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.roundToInt

val DitchEqEnabledKey = booleanPreferencesKey("ditch_eq_enabled")
val DitchEqBandsCsvKey = stringPreferencesKey("ditch_eq_bands_csv")
val DitchEqBassBoostKey = intPreferencesKey("ditch_eq_bass_boost")
val DitchEqVirtualizerKey = intPreferencesKey("ditch_eq_virtualizer")
val DitchEqCustomPresetsJsonKey = stringPreferencesKey("ditch_eq_custom_presets_json")

data class DitchEqPreset(val name: String, val gainsDb: List<Float>)

object DitchAudioFxController {
    private var eq: Equalizer? = null
    private var bass: BassBoost? = null
    private var virt: Virtualizer? = null
    private var attachedSession: Int = -1

    val bandLabels = listOf("31Hz", "62Hz", "125Hz", "250Hz", "500Hz", "1kHz", "2kHz", "4kHz", "8kHz", "16kHz")
    val bandHz = listOf(31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
    val builtInPresets = listOf(
        DitchEqPreset("Flat", listOf(0f, 0f, 0f, 0f, 0f, 0f, 0f, 0f, 0f, 0f)),
        DitchEqPreset("Bass Boost", listOf(6f, 5.5f, 4f, 2f, 0f, 0f, 0.5f, 1f, 1.5f, 1.5f)),
        DitchEqPreset("Studio Hi-Res", listOf(1.5f, 1f, 0.5f, 0f, 0f, 0.5f, 1f, 2f, 2.5f, 2f)),
        DitchEqPreset("Vocal Clarity", listOf(-1f, -0.5f, 0f, 1.5f, 3.5f, 4f, 3f, 1.5f, 0.5f, 0f)),
        DitchEqPreset("V-Shape", listOf(4.5f, 3.5f, 1.5f, -1.5f, -2f, -1f, 1f, 3f, 4.5f, 4f)),
        DitchEqPreset("Acoustic", listOf(2f, 1.5f, 1f, 0.5f, 1.5f, 1.5f, 2f, 2.5f, 2f, 1f)),
    )

    fun apply(sessionId: Int, enabled: Boolean, gains10: List<Float>, bassStrength: Int, virtStrength: Int) {
        if (sessionId <= 0) return
        runCatching {
            if (attachedSession != sessionId) {
                release()
                eq = Equalizer(0, sessionId)
                bass = runCatching { BassBoost(0, sessionId) }.getOrNull()
                virt = runCatching { Virtualizer(0, sessionId) }.getOrNull()
                attachedSession = sessionId
            }
            eq?.let { e ->
                e.enabled = enabled
                val nBands = e.numberOfBands.toInt()
                val lo = e.bandLevelRange[0].toInt()
                val hi = e.bandLevelRange[1].toInt()
                for (b in 0 until nBands) {
                    val centerHz = e.getCenterFreq(b.toShort()) / 1000
                    val nearestIdx = bandHz.indices.minByOrNull { abs(bandHz[it] - centerHz) } ?: 0
                    val db = gains10.getOrElse(nearestIdx) { 0f }
                    e.setBandLevel(b.toShort(), (db * 100f).roundToInt().coerceIn(lo, hi).toShort())
                }
            }
            bass?.let { b -> b.enabled = enabled && bassStrength > 0; if (b.strengthSupported) b.setStrength(bassStrength.coerceIn(0, 1000).toShort()) }
            virt?.let { v -> v.enabled = enabled && virtStrength > 0; if (v.strengthSupported) v.setStrength(virtStrength.coerceIn(0, 1000).toShort()) }
        }
    }

    fun release() {
        runCatching { eq?.release() }; runCatching { bass?.release() }; runCatching { virt?.release() }
        eq = null; bass = null; virt = null; attachedSession = -1
    }

    fun parseImportedPreset(context: Context, uri: Uri): DitchEqPreset? = runCatching {
        val text = context.contentResolver.openInputStream(uri)?.bufferedReader()?.use { it.readText() } ?: return null
        val t = text.trim()
        if (t.startsWith("{")) {
            val o = JSONObject(t)
            val arr = o.optJSONArray("gains") ?: o.optJSONArray("bands") ?: return null
            val vals = List(10) { i -> arr.optDouble(i, 0.0).toFloat().coerceIn(-12f, 12f) }
            return DitchEqPreset(o.optString("name", "Imported Preset"), vals)
        }
        val pairs = mutableListOf<Pair<Int, Float>>()
        Regex("(\\d+(?:\\.\\d+)?)\\s*:?\\s*(-?\\d+(?:\\.\\d+)?)").findAll(t.substringAfter("GraphicEQ:", t)).forEach { m ->
            val hz = m.groupValues[1].toFloatOrNull()?.roundToInt() ?: return@forEach
            val db = m.groupValues[2].toFloatOrNull() ?: return@forEach
            if (hz in 15..22000 && db in -20f..20f) pairs.add(hz to db)
        }
        if (pairs.isEmpty()) return null
        val mapped = bandHz.map { target -> pairs.minByOrNull { abs(it.first - target) }?.second?.coerceIn(-12f, 12f) ?: 0f }
        DitchEqPreset("Imported AutoEQ", mapped)
    }.getOrNull()
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun DitchEqualizerScreen(navController: NavController) {
    val ctx = LocalContext.current
    val playerConn = LocalPlayerConnection.current
    val isGlass = LocalDitchUiEngine.current.isGlassEnabled
    val (enabled, setEnabled) = rememberPreference(DitchEqEnabledKey, false)
    val (bandsCsv, setBandsCsv) = rememberPreference(DitchEqBandsCsvKey, "0,0,0,0,0,0,0,0,0,0")
    val (bassVal, setBassVal) = rememberPreference(DitchEqBassBoostKey, 0)
    val (virtVal, setVirtVal) = rememberPreference(DitchEqVirtualizerKey, 0)
    val (customJson, setCustomJson) = rememberPreference(DitchEqCustomPresetsJsonKey, "[]")
    var showAddDialog by rememberSaveable { mutableStateOf(false) }

    val gains = remember(bandsCsv) {
        val parsed = bandsCsv.split(",").mapNotNull { it.trim().toFloatOrNull() }
        List(10) { i -> parsed.getOrElse(i) { 0f }.coerceIn(-12f, 12f) }
    }
    val customPresets = remember(customJson) {
        runCatching {
            val a = JSONArray(customJson)
            List(a.length()) { i ->
                val o = a.getJSONObject(i); val g = o.getJSONArray("g")
                DitchEqPreset(o.getString("n"), List(10) { j -> g.optDouble(j, 0.0).toFloat() })
            }
        }.getOrDefault(emptyList())
    }
    val sessionId = remember(playerConn) {
        runCatching {
            val p = playerConn?.player ?: return@runCatching 0
            (p.javaClass.getMethod("getAudioSessionId").invoke(p) as? Int) ?: 0
        }.getOrDefault(0)
    }

    DisposableEffect(playerConn, enabled, gains, bassVal, virtVal) {
        val listener = object : Player.Listener {
            override fun onAudioSessionIdChanged(audioSessionId: Int) {
                DitchAudioFxController.apply(audioSessionId, enabled, gains, bassVal, virtVal)
            }
        }
        playerConn?.player?.addListener(listener)
        onDispose { playerConn?.player?.removeListener(listener) }
    }

    LaunchedEffect(sessionId, enabled, gains, bassVal, virtVal) {
        DitchAudioFxController.apply(sessionId, enabled, gains, bassVal, virtVal)
    }

    fun saveCustom(preset: DitchEqPreset) {
        val next = customPresets.filterNot { it.name == preset.name } + preset
        val arr = JSONArray()
        next.forEach { p -> arr.put(JSONObject().put("n", p.name).put("g", JSONArray(p.gainsDb))) }
        setCustomJson(arr.toString())
        setBandsCsv(preset.gainsDb.joinToString(","))
    }

    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            val p = DitchAudioFxController.parseImportedPreset(ctx, uri)
            if (p != null) { saveCustom(p); Toast.makeText(ctx, "Imported EQ preset: ${p.name}", Toast.LENGTH_SHORT).show() }
            else Toast.makeText(ctx, "Unsupported EQ preset format", Toast.LENGTH_SHORT).show()
        }
    }

    val fg = if (isGlass) Color.White else MaterialTheme.colorScheme.onSurface
    val sub = if (isGlass) Color.White.copy(alpha = 0.72f) else MaterialTheme.colorScheme.onSurfaceVariant

    Box(Modifier.fillMaxSize()) {
        Column(
            Modifier.fillMaxSize().windowInsetsPadding(LocalPlayerAwareWindowInsets.current.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom))
                .verticalScroll(rememberScrollState()).then(if (isGlass) Modifier.statusBarsPadding() else Modifier).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (isGlass) Spacer(Modifier.height(68.dp)) else Spacer(Modifier.windowInsetsPadding(LocalPlayerAwareWindowInsets.current.only(WindowInsetsSides.Top)))
            DitchAdaptiveCard(isGlass) {
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    Column {
                        Text("10-Band Audio Equalizer", color = fg, fontWeight = FontWeight.SemiBold, fontSize = 16.sp)
                        Text(if (sessionId > 0) "Attached to Audio Session #$sessionId" else "Start playback to attach audio session", color = sub, fontSize = 12.sp)
                    }
                    Switch(enabled, setEnabled)
                }
                Spacer(Modifier.height(10.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    (DitchAudioFxController.builtInPresets + customPresets).forEach { pr ->
                        FilterChip(selected = false, onClick = { setBandsCsv(pr.gainsDb.joinToString(",")); if (!enabled) setEnabled(true) }, label = { Text(pr.name) })
                    }
                }
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { showAddDialog = true }, shape = RoundedCornerShape(14.dp)) { Text("Save Preset") }
                    OutlinedButton(onClick = { importer.launch(arrayOf("text/plain", "application/json", "*/*")) }, shape = RoundedCornerShape(14.dp)) { Text("Import EQ (.txt/.json)") }
                }
            }
            DitchAdaptiveCard(isGlass) {
                Text("Frequency Bands (-12 dB to +12 dB)", color = fg, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(6.dp))
                DitchAudioFxController.bandLabels.forEachIndexed { idx, label ->
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text(label, color = sub, fontSize = 12.sp, modifier = Modifier.width(44.dp))
                        Slider(
                            value = gains[idx],
                            onValueChange = { v -> val next = gains.toMutableList(); next[idx] = (v * 2f).roundToInt() / 2f; setBandsCsv(next.joinToString(",")) },
                            valueRange = -12f..12f,
                            enabled = enabled,
                            modifier = Modifier.weight(1f),
                        )
                        Text(String.format("%+.1f", gains[idx]), color = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary, fontSize = 12.sp, modifier = Modifier.width(42.dp))
                    }
                }
            }
            DitchAdaptiveCard(isGlass) {
                Text("Bass Boost (${bassVal / 10}%)", color = fg, fontWeight = FontWeight.Medium)
                Slider(bassVal.toFloat(), { setBassVal(it.roundToInt()) }, valueRange = 0f..1000f, enabled = enabled)
                Text("Virtualizer / Spatializer (${virtVal / 10}%)", color = fg, fontWeight = FontWeight.Medium)
                Slider(virtVal.toFloat(), { setVirtVal(it.roundToInt()) }, valueRange = 0f..1000f, enabled = enabled)
            }
            Spacer(Modifier.height(92.dp))
        }
        if (isGlass) Row(Modifier.fillMaxWidth().statusBarsPadding().padding(16.dp, 10.dp), verticalAlignment = Alignment.CenterVertically) {
            MornyeGlassBackPill(navController::navigateUp, onBackLongClick = navController::backToMain); Spacer(Modifier.width(12.dp)); MornyeEditorialHeader("Equalizer", fontSize = 21.sp)
        } else TopAppBar(title = { Text("Equalizer") }, navigationIcon = { IconButton(onClick = navController::navigateUp, onLongClick = navController::backToMain) { Icon(painterResource(R.drawable.arrow_back), null) } })
    }
    if (showAddDialog) {
        var name by rememberSaveable { mutableStateOf("") }
        AlertDialog(onDismissRequest = { showAddDialog = false }, title = { Text("Save Custom EQ Preset") }, text = {
            OutlinedTextField(name, { name = it }, label = { Text("Preset Name") }, singleLine = true)
        }, confirmButton = { Button(enabled = name.isNotBlank(), onClick = { saveCustom(DitchEqPreset(name.trim(), gains)); showAddDialog = false }) { Text("Save") } }, dismissButton = { TextButton({ showAddDialog = false }) { Text("Cancel") } })
    }
}
"""

NETWORK_OBSERVER_KT = r"""package com.metrolist.music.ditch.storage

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities

object DitchNetworkObserver {
    fun register(context: Context, onConnectivityChanged: (isOnline: Boolean) -> Unit): () -> Unit {
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
            ?: return {}
        onConnectivityChanged(DitchStorageManager.isNetworkConnected(context))
        val cb = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) { onConnectivityChanged(true) }
            override fun onLost(network: Network) { onConnectivityChanged(DitchStorageManager.isNetworkConnected(context)) }
            override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
                val online = caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
                    caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
                onConnectivityChanged(online)
            }
        }
        return runCatching<() -> Unit> {
            cm.registerDefaultNetworkCallback(cb)
            val unregister: () -> Unit = { runCatching { cm.unregisterNetworkCallback(cb) } }
            unregister
        }.getOrDefault({})
    }
}
"""


# ---------------------------------------------------------------------------
# 3. Clean Patchers for Existing Files (From Clean `1..4` State)
# ---------------------------------------------------------------------------

def patch_existing_files(repo_root: Path, base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # 0. Ensure HiResAudioAnalyzer & DitchAudioQualityBadge exist on disk
    hires_file = base_kt / "ditch/audio/HiResAudioAnalyzer.kt"
    if not hires_file.exists():
        write_text(hires_file, FALLBACK_HIRES_ANALYZER_KT, dry_run, stats)

    badge_file = base_kt / "ui/component/DitchAudioQualityBadge.kt"
    if not badge_file.exists():
        write_text(badge_file, FALLBACK_QUALITY_BADGE_KT, dry_run, stats)
    else:
        bs = badge_file.read_text(encoding="utf-8")
        bs = bs.replace("LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS", "LocalDitchUiEngine.current.isGlassEnabled")
        write_text(badge_file, normalize_kt_header(bs), dry_run, stats)

    # A. MornyeLiquidGlass.kt: replace MORNYE_LIQUID_GLASS with isGlassEnabled & remove per-frame RenderEffect blur
    mlg = base_kt / "ui/ditch/glass/MornyeLiquidGlass.kt"
    if mlg.exists():
        s = mlg.read_text(encoding="utf-8")
        s = s.replace("DitchUiEngine.MORNYE_LIQUID_GLASS", "DitchUiEngine.MIXED_UI")
        s = re.sub(
            r"\.then\(\s*if\s*\(Build\.VERSION\.SDK_INT\s*>=\s*Build\.VERSION\.SDK_INT[^)]*\)[^}]*\}",
            "/* 120Hz cached frost layer */",
            s,
            flags=re.DOTALL,
        )
        s = re.sub(
            r"\.then\(\s*if\s*\(Build\.VERSION\.SDK_INT\s*>=\s*Build\.VERSION_CODES\.S\)\s*\{\s*Modifier\.blur\([^)]*\)\s*\}\s*else\s*\{\s*Modifier\s*\},?\s*\)",
            "/* 120Hz cached frost layer */",
            s,
            flags=re.DOTALL,
        )
        write_text(mlg, normalize_kt_header(s), dry_run, stats)

    # B. MornyeCoverAnimator.kt: use `.isGlassEnabled`
    mca = base_kt / "ui/ditch/glass/MornyeCoverAnimator.kt"
    if mca.exists():
        s = mca.read_text(encoding="utf-8")
        s = s.replace("uiEngine != DitchUiEngine.MORNYE_LIQUID_GLASS", "!uiEngine.isGlassEnabled")
        write_text(mca, normalize_kt_header(s), dry_run, stats)

    # C. DitchOnboardingScreen.kt: use `.isGlassEnabled`, `selectedEngine.label`, and `DitchIconOption` `.label`
    onb = base_kt / "ui/screens/ditch/DitchOnboardingScreen.kt"
    if onb.exists():
        s = onb.read_text(encoding="utf-8")
        s = s.replace("selectedEngine == DitchUiEngine.MORNYE_LIQUID_GLASS", "selectedEngine.isGlassEnabled")
        s = s.replace("DitchUiEngine.MORNYE_LIQUID_GLASS", "DitchUiEngine.MIXED_UI")
        s = s.replace("stringResource(id = selectedEngine.labelRes)", "selectedEngine.label")
        s = s.replace("stringResource(id = option.labelRes)", "option.label")
        write_text(onb, normalize_kt_header(s), dry_run, stats)

    # C2. Replace any remaining `DitchUiEngine.MORNYE_LIQUID_GLASS` across all Ditch/Meld files (excluding wrapped/)
    for kt_f in sorted(base_kt.rglob("*.kt")):
        rel_p = kt_f.relative_to(base_kt).as_posix()
        if rel_p.startswith("ui/screens/wrapped/") or rel_p == "constants/DitchUiPreferences.kt":
            continue
        orig_t = kt_f.read_text(encoding="utf-8")
        upd_t = orig_t.replace("DitchUiEngine.MORNYE_LIQUID_GLASS", "DitchUiEngine.MIXED_UI")
        if "MORNYE_LIQUID_GLASS" in upd_t:
            upd_t = normalize_kt_header(upd_t, ("com.metrolist.music.constants.MORNYE_LIQUID_GLASS",))
        if upd_t != orig_t:
            write_text(kt_f, upd_t, dry_run, stats)

    # C3. Fix MornyeExtensionRepository.kt unsupported `\/` escape sequence (using lambda so re.sub never unescapes)
    repo_kt = base_kt / "ditch/mornye/MornyeExtensionRepository.kt"
    if repo_kt.exists():
        rs = repo_kt.read_text(encoding="utf-8")
        rs = re.sub(
            r'\.replace\(\s*Regex\([^)]*\)\s*,\s*"_"\s*\)',
            lambda _m: '.replace(Regex("""' + r'[\\/:*?"<>|]' + '"""), "_")',
            rs,
        )
        rs = re.sub(
            r'\.replace\(\s*Regex\([^)]*\\s\+[^)]*\)\s*,\s*" "\s*\)',
            lambda _m: '.replace(Regex("""' + r'\s+' + '"""), " ")',
            rs,
        )
        # Strip any remaining stray `\/` inside standard double-quoted Kotlin strings
        rs = rs.replace(r'\/', '/')
        write_text(repo_kt, normalize_kt_header(rs), dry_run, stats)

    # C4. Guarantee AudioQualityReport, HiResAudioAnalyzer & DitchAudioQualityBadge imports across all 5 files
    for rel_p, req_imps in (
        (
            "ditch/mornye/MornyeLosslessDownloader.kt",
            (
                "com.metrolist.music.ditch.audio.AudioQualityReport",
                "com.metrolist.music.ditch.audio.HiResAudioAnalyzer",
            ),
        ),
        (
            "ui/ditch/glass/MornyeGlassUiExperience.kt",
            ("com.metrolist.music.ui.component.DitchAudioQualityBadge",),
        ),
        (
            "ui/screens/ditch/DitchOfflineHomeScreen.kt",
            ("com.metrolist.music.ui.component.DitchAudioQualityBadge",),
        ),
        (
            "ui/screens/ditch/DitchPixelPlayerSettingsScreens.kt",
            ("com.metrolist.music.ui.component.DitchAudioQualityBadge",),
        ),
        (
            "ui/screens/ditch/MornyeDownloaderScreens.kt",
            ("com.metrolist.music.ui.component.DitchAudioQualityBadge",),
        ),
    ):
        tf = base_kt / rel_p
        if tf.exists():
            write_text(tf, normalize_kt_header(tf.read_text(encoding="utf-8"), req_imps), dry_run, stats)

    # D. DitchAppearanceScreen.kt: 3-Way UI Engine selector pinned at top in ALL modes + Meld Theme/AMOLED link
    app_scr = base_kt / "ui/screens/ditch/DitchAppearanceScreen.kt"
    if app_scr.exists():
        s = app_scr.read_text(encoding="utf-8")
        s = s.replace("activeEngine == DitchUiEngine.MORNYE_LIQUID_GLASS", "activeEngine.isGlassEnabled")
        s = s.replace("engine == DitchUiEngine.MORNYE_LIQUID_GLASS", "engine.isGlassEnabled")
        s = s.replace("DitchUiEngine.MORNYE_LIQUID_GLASS", "DitchUiEngine.MIXED_UI")
        s = s.replace("stringResource(id = engine.labelRes)", "engine.label")

        s = re.sub(
            r"@Composable\s+fun\s+DitchAppearanceScreen\s*\([^)]*\)\s*\{.*?\n\}",
            lambda _m: r"""@Composable
fun DitchAppearanceScreen(
    navController: NavController,
    snackbarHostState: SnackbarHostState,
) {
    if (LocalDitchUiEngine.current.isGlassEnabled) {
        MornyeLiquidGlassSettingsScreen(navController = navController)
    } else {
        Column(modifier = Modifier.fillMaxSize()) {
            Surface(
                color = MaterialTheme.colorScheme.surfaceContainer,
                tonalElevation = 2.dp,
                modifier = Modifier.fillMaxWidth().statusBarsPadding(),
            ) {
                DitchUiEngineSelectorCard(
                    useLiquidGlass = false,
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                )
            }
            Box(modifier = Modifier.weight(1f)) {
                AppearanceSettings(navController = navController, snackbarHostState = snackbarHostState)
            }
        }
    }
}""",
            s,
            count=1,
            flags=re.DOTALL,
        )

        if "Meld Theme, AMOLED Black & Colors" not in s:
            s = s.replace(
                "// 5. Replay First-Launch Onboarding Comparison",
                'MornyeLiquidGlassSurface(\n'
                '                modifier = Modifier.fillMaxWidth(),\n'
                '                shape = RoundedCornerShape(22.dp),\n'
                '                tintColor = Color(0xFF141820),\n'
                '                onClick = { navController.navigate("settings/appearance/theme") },\n'
                '            ) {\n'
                '                Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically) {\n'
                '                    Icon(painterResource(R.drawable.ic_ditch_glass_palette), null, tint = MornyeAccentBlue, modifier = Modifier.size(22.dp))\n'
                '                    Spacer(Modifier.width(12.dp))\n'
                '                    Column(Modifier.weight(1f)) {\n'
                '                        Text("Meld Theme, AMOLED Black & Colors", color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)\n'
                '                        Text("Configure Pure AMOLED Black, dynamic colors & Meld theme palettes", color = Color.White.copy(alpha = 0.70f), style = MaterialTheme.typography.bodySmall)\n'
                '                    }\n'
                '                }\n'
                '            }\n'
                '            Spacer(modifier = Modifier.height(14.dp))\n'
                '            // 5. Replay First-Launch Onboarding Comparison',
                1,
            )
        write_text(app_scr, normalize_kt_header(s), dry_run, stats)

    # E. SettingsScreen.kt: Strip any broken injection & insert DitchUiEngineSelectorCard strictly AFTER balanced Spacer(...)
    st = base_kt / "ui/screens/settings/SettingsScreen.kt"
    if st.exists():
        s = st.read_text(encoding="utf-8")
        top_b, top_e = "// >>> DITCH_V4_SETTINGS_TOP_PIN", "// <<< DITCH_V4_SETTINGS_TOP_PIN"

        # 1. Remove any prior injected block (even if previously placed inside Spacer(...))
        if top_b in s and top_e in s:
            s = re.sub(rf"\n?[ \t]*{re.escape(top_b)}.*?{re.escape(top_e)}\n?", "\n", s, flags=re.DOTALL)
        # Clean up any leftover standalone DitchUiEngineSelectorCard(...) or dangling arg lines
        s = re.sub(r"(?m)^[ \t]*DitchUiEngineSelectorCard\s*\([^)]*\)\s*\n?", "", s)
        s = "\n".join(
            ln for ln in s.splitlines()
            if not re.match(r"^(useLiquidGlass|modifier)\s*=\s*(?:LocalDitchUiEngine|Modifier\.fillMaxWidth)[^,\n]*,?\s*$", ln.strip())
        ) + ("\n" if s.endswith("\n") else "")

        s = s.replace("stringResource(R.string.ditch_settings_pixelplayer_import_title)", '"Import M3U Playlist"')
        s = s.replace("stringResource(R.string.ditch_settings_pixelplayer_import_desc)", '"Import .m3u / .m3u8 playlists with Offline/Online visibility scope"')
        s = s.replace('onClick = { navController.navigate("equalizer") },', 'onClick = { navController.navigate("settings/ditch/equalizer") },')

        top_blk = "\n".join([
            f"        {top_b}",
            "        DitchUiEngineSelectorCard(",
            "            useLiquidGlass = LocalDitchUiEngine.current.isGlassEnabled,",
            "            modifier = Modifier.fillMaxWidth(),",
            "        )",
            "        Spacer(modifier = Modifier.height(14.dp))",
            f"        {top_e}",
        ])

        # 2. Find the exact closing `)` of `Spacer(Modifier.windowInsetsPadding(...WindowInsetsSides.Top...))`
        inserted = False
        for m in re.finditer(r"\bSpacer\s*\(", s):
            end_idx = find_matching_paren(s, m.end() - 1)
            if end_idx != -1 and "WindowInsetsSides.Top" in s[m.start() : end_idx]:
                s = s[:end_idx] + "\n" + top_blk + s[end_idx:]
                inserted = True
                break
        if not inserted:
            anchor = "Material3SettingsGroup("
            pos = s.find(anchor)
            if pos != -1:
                line_start = s.rfind("\n", 0, pos) + 1
                s = s[:line_start] + top_blk + "\n\n" + s[line_start:]

        write_text(
            st,
            normalize_kt_header(
                s,
                (
                    "androidx.compose.foundation.layout.fillMaxWidth",
                    "com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine",
                    "com.metrolist.music.ui.screens.ditch.DitchUiEngineSelectorCard",
                ),
            ),
            dry_run,
            stats,
        )

    # F. NavigationBuilder.kt: Glass Library + Equalizer route + isFullGlassUi import
    nav = base_kt / "ui/screens/NavigationBuilder.kt"
    if nav.exists():
        s = nav.read_text(encoding="utf-8")
        s = s.replace(
            "composable(Screens.Library.route) {\n        LibraryScreen()\n    }",
            "composable(Screens.Library.route) {\n        if (LocalDitchUiEngine.current.isFullGlassUi) MornyeGlassLibraryScreen(navController) else LibraryScreen()\n    }",
        )
        if 'composable("settings/ditch/equalizer")' not in s and 'composable("settings/ditch/offline_player")' in s:
            s = s.replace(
                'composable("settings/ditch/offline_player")',
                'composable("settings/ditch/equalizer") { DitchEqualizerScreen(navController) }\n\n    composable("settings/ditch/offline_player")',
                1,
            )
        write_text(
            nav,
            normalize_kt_header(
                s,
                (
                    "com.metrolist.music.constants.isFullGlassUi",
                    "com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine",
                    "com.metrolist.music.ui.ditch.glass.MornyeGlassLibraryScreen",
                    "com.metrolist.music.ui.screens.ditch.DitchEqualizerScreen",
                ),
            ),
            dry_run,
            stats,
        )

    # G. MainActivity.kt: 3-Way UI Engine, one-time onboarding, locked Offline Mode, Full Glass Player Overlay
    main_kt = base_kt / "MainActivity.kt"
    if main_kt.exists():
        s = main_kt.read_text(encoding="utf-8")
        s = re.sub(
            r"(remember\(listenTogetherInTopBar\)\s*\{\s*if\s*\(listenTogetherInTopBar)\s*&&\s*!ditchOfflineMode(\)\s*\{)",
            r"\1\2",
            s,
            flags=re.DOTALL,
        )

        lg_b, lg_e = "// >>> DITCH_LIQUID_GLASS_STATE", "// <<< DITCH_LIQUID_GLASS_STATE"
        new_lg = "\n".join([
            f"                {lg_b}",
            '                val ditchUiEngineRaw by rememberPreference(key = DitchUiEngineKey, defaultValue = DitchUiEngine.MIXED_UI.name)',
            '                val ditchUiEngine = remember(ditchUiEngineRaw) { DitchUiEngine.fromStored(ditchUiEngineRaw) }',
            '                val isLiquidGlassMode = ditchUiEngine.isGlassEnabled',
            '                val isFullGlassUi = ditchUiEngine.isFullGlassUi',
            '                var ditchOnboardingDone by remember { mutableStateOf(DitchOnboardingStore.isDone(this@MainActivity)) }',
            '                val setDitchOnboardingDone: (Boolean) -> Unit = {',
            '                    if (it) DitchOnboardingStore.markDone(this@MainActivity)',
            '                    ditchOnboardingDone = it',
            '                    lifecycleScope.launch(Dispatchers.IO) { safeDataStoreEdit { st -> st[DitchOnboardingDoneKey] = it } }',
            '                }',
            '                val mornyeGlassConfig = rememberMornyeGlassConfig()',
            '                val mornyeScrollState = rememberMornyeScrollCollapseState(',
            '                    enabled = isLiquidGlassMode && mornyeGlassConfig.collapseNavOnScroll && !playerBottomSheetState.isExpanded,',
            '                )',
            f"                {lg_e}",
        ])
        if lg_b in s and lg_e in s:
            s = re.sub(rf"[ \t]*{re.escape(lg_b)}.*?{re.escape(lg_e)}", lambda _m: new_lg, s, flags=re.DOTALL)

        off_b, off_e = "// >>> DITCH_OFFLINE_MODE_STATE", "// <<< DITCH_OFFLINE_MODE_STATE"
        new_off = "\n".join([
            f"                {off_b}",
            '                val offlinePrefs = remember { getSharedPreferences("ditch_prefs", android.content.Context.MODE_PRIVATE) }',
            '                var ditchOfflineMode by remember { mutableStateOf(offlinePrefs.getBoolean("ditch_manual_offline_locked", false)) }',
            '                val setDitchOfflineMode: (Boolean) -> Unit = { locked ->',
            '                    ditchOfflineMode = locked',
            '                    offlinePrefs.edit().putBoolean("ditch_manual_offline_locked", locked).apply()',
            '                    lifecycleScope.launch(Dispatchers.IO) { safeDataStoreEdit { st -> st[DitchOfflineModeKey] = locked } }',
            '                }',
            '                val autoOfflineOnNoNetwork by rememberPreference(key = DitchAutoOfflineOnNoNetworkKey, defaultValue = false)',
            '                LaunchedEffect(Unit) { DitchStorageManager.ensurePrivateCacheHidden(this@MainActivity) }',
            '                DisposableEffect(autoOfflineOnNoNetwork) {',
            '                    val unregister = if (autoOfflineOnNoNetwork) {',
            '                        DitchNetworkObserver.register(this@MainActivity) { isOnline ->',
            '                            if (!isOnline) { ditchOfflineMode = true }',
            '                            else if (!offlinePrefs.getBoolean("ditch_manual_offline_locked", false)) { ditchOfflineMode = false }',
            '                        }',
            '                    } else { {} }',
            '                    onDispose { unregister() }',
            '                }',
            f"                {off_e}",
        ])
        if off_b in s and off_e in s:
            s = re.sub(rf"[ \t]*{re.escape(off_b)}.*?{re.escape(off_e)}", lambda _m: new_off, s, flags=re.DOTALL)

        bg_b, bg_e = "// >>> DITCH_LIQUID_GLASS_BACKDROP", "// <<< DITCH_LIQUID_GLASS_BACKDROP"
        new_bg = "\n".join([
            f"                    {bg_b}",
            '                    val currentArtUrl = playerConnection?.service?.currentMediaMetadata?.collectAsStateWithLifecycle()?.value?.thumbnailUrl',
            '                    if (isFullGlassUi) {',
            '                        MornyeTotalGlassBackdrop(artworkUrl = currentArtUrl, themeColor = themeColor, modifier = Modifier.fillMaxSize())',
            '                    } else if (isLiquidGlassMode) {',
            '                        MornyeAlbumGradientBackdrop(themeColor = themeColor, enabled = mornyeGlassConfig.albumGradientBg, modifier = Modifier.fillMaxSize())',
            '                    }',
            f"                    {bg_e}",
        ])
        if bg_b in s and bg_e in s:
            s = re.sub(rf"[ \t]*{re.escape(bg_b)}.*?{re.escape(bg_e)}", lambda _m: new_bg, s, flags=re.DOTALL)

        s = s.replace(
            "alpha = (p * 5f).coerceIn(0f, 1f)",
            "alpha = if (isFullGlassUi) 0f else (p * 5f).coerceIn(0f, 1f)",
        )

        ov_b, ov_e = "// >>> DITCH_FULL_GLASS_PLAYER_OVERLAY", "// <<< DITCH_FULL_GLASS_PLAYER_OVERLAY"
        ov_blk = "\n".join([
            f"                    {ov_b}",
            "                    if (isFullGlassUi && activePlayerConnection != null && playerBottomSheetState.isExpanded) {",
            "                        MornyeGlassFullPlayerOverlay(",
            "                            playerConnection = activePlayerConnection,",
            "                            navController = navController,",
            "                            playerBottomSheetState = playerBottomSheetState,",
            "                            onCollapse = { playerBottomSheetState.collapseSoft() },",
            "                        )",
            "                    }",
            f"                    {ov_e}",
        ])
        if ov_b in s and ov_e in s:
            s = re.sub(rf"[ \t]*{re.escape(ov_b)}.*?{re.escape(ov_e)}", lambda _m: ov_blk, s, flags=re.DOTALL)
        elif "// >>> DITCH_FIRST_LAUNCH_ONBOARDING" in s:
            s = s.replace("// >>> DITCH_FIRST_LAUNCH_ONBOARDING", ov_blk + "\n                    // >>> DITCH_FIRST_LAUNCH_ONBOARDING", 1)

        write_text(
            main_kt,
            normalize_kt_header(
                s,
                (
                    "com.metrolist.music.constants.DitchOnboardingDoneKey",
                    "com.metrolist.music.constants.DitchOnboardingStore",
                    "com.metrolist.music.constants.isFullGlassUi",
                    "com.metrolist.music.ditch.storage.DitchNetworkObserver",
                    "com.metrolist.music.ui.ditch.glass.MornyeGlassFullPlayerOverlay",
                    "com.metrolist.music.ui.ditch.glass.MornyeTotalGlassBackdrop",
                ),
            ),
            dry_run,
            stats,
        )

    # H. MusicService.kt: hoist @file:OptIn above package, bypass YouTube resolver for local URIs, wrap DefaultMediaSourceFactory
    svc = base_kt / "playback/MusicService.kt"
    if svc.exists():
        s = svc.read_text(encoding="utf-8")
        if "DitchLocalMediaSupport.isLocalUri(dataSpec.uri)" not in s:
            s = re.sub(
                r"(ResolvingDataSource\.Factory\([^)]*\)\s*\{\s*dataSpec\s*->)",
                r"\1\n            if (DitchLocalMediaSupport.isLocalUri(dataSpec.uri)) return@Factory dataSpec",
                s,
                count=1,
            )
        idx = 0
        while True:
            found = s.find("DefaultMediaSourceFactory(", idx)
            if found == -1:
                break
            if "wrapMediaSourceFactory(" in s[max(0, found - 48) : found]:
                idx = found + 25
                continue
            paren = s.find("(", found)
            end_p = find_matching_paren(s, paren)
            if end_p == -1:
                break
            wrapped = f"DitchLocalMediaSupport.wrapMediaSourceFactory(this, {s[found:end_p]})"
            s = s[:found] + wrapped + s[end_p:]
            idx = found + len(wrapped)
        write_text(
            svc,
            normalize_kt_header(s, ("com.metrolist.music.ditch.playback.DitchLocalMediaSupport",)),
            dry_run,
            stats,
        )

    # I. PlayerConnection.kt: bypass YouTube queue resolution for local URIs using `preloadItem?.id`
    pc = base_kt / "playback/PlayerConnection.kt"
    if pc.exists():
        s = pc.read_text(encoding="utf-8")
        if "DitchLocalMediaSupport.isLocalUri" not in s and "fun playQueue(" in s:
            s = s.replace(
                "fun playQueue(queue: Queue) {",
                "fun playQueue(queue: Queue) {\n"
                "        val firstUri = runCatching { queue.preloadItem?.id?.let(android.net.Uri::parse) }.getOrNull()\n"
                "        if (DitchLocalMediaSupport.isLocalUri(firstUri)) {\n"
                "            val item = androidx.media3.common.MediaItem.Builder().setMediaId(firstUri.toString()).setUri(DitchLocalMediaSupport.normalizeLocalUri(firstUri.toString())).build()\n"
                "            player.setMediaItem(item); player.prepare(); player.play(); return\n"
                "        }",
                1,
            )
        write_text(
            pc,
            normalize_kt_header(s, ("com.metrolist.music.ditch.playback.DitchLocalMediaSupport",)),
            dry_run,
            stats,
        )

    # J. DitchOfflineModeBar.kt: add Folder-Only vs Whole Storage scanner controls
    bar = base_kt / "ui/component/DitchOfflineModeBar.kt"
    if bar.exists():
        s = bar.read_text(encoding="utf-8")
        if "Scan Whole Storage" not in s:
            scan_block = (
                '\n            Spacer(Modifier.height(12.dp))\n'
                '            val scanPrefs = remember { context.getSharedPreferences("ditch_prefs", android.content.Context.MODE_PRIVATE) }\n'
                '            var wholeStorage by remember { mutableStateOf(scanPrefs.getBoolean("ditch_scan_whole_storage", false)) }\n'
                '            var chosenFolders by remember { mutableStateOf(MornyeDuplicateFilter.getChosenFolderUris(context)) }\n'
                '            val addScanFolderLauncher = rememberLauncherForActivityResult(\n'
                '                contract = ActivityResultContracts.StartActivityForResult(),\n'
                '            ) { res ->\n'
                '                val u = res.data?.data\n'
                '                if (res.resultCode == Activity.RESULT_OK && u != null) {\n'
                '                    runCatching {\n'
                '                        context.contentResolver.takePersistableUriPermission(\n'
                '                            u,\n'
                '                            android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION or android.content.Intent.FLAG_GRANT_WRITE_URI_PERMISSION,\n'
                '                        )\n'
                '                    }\n'
                '                    MornyeDuplicateFilter.addChosenFolderUri(context, u.toString())\n'
                '                    chosenFolders = MornyeDuplicateFilter.getChosenFolderUris(context)\n'
                '                }\n'
                '            }\n'
                '            Text("Storage Scan Mode", color = primaryText, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)\n'
                '            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {\n'
                '                FilterChip(selected = wholeStorage, onClick = { wholeStorage = true; scanPrefs.edit().putBoolean("ditch_scan_whole_storage", true).apply() }, label = { Text("Scan Whole Storage") })\n'
                '                FilterChip(selected = !wholeStorage, onClick = { wholeStorage = false; scanPrefs.edit().putBoolean("ditch_scan_whole_storage", false).apply() }, label = { Text("Chosen Folders Only") })\n'
                '                OutlinedButton(onClick = { addScanFolderLauncher.launch(DitchStorageManager.buildPublicFolderPickerIntent()) }) { Text("+ Add (${chosenFolders.size})") }\n'
                '            }\n'
            )
            s = s.replace(
                "            Spacer(modifier = Modifier.height(12.dp))\n\n            Row(\n                modifier = Modifier.fillMaxWidth(),",
                scan_block + "\n            Row(\n                modifier = Modifier.fillMaxWidth(),",
                1,
            )
        write_text(
            bar,
            normalize_kt_header(
                s,
                (
                    "androidx.compose.material3.FilterChip",
                    "com.metrolist.music.ditch.mornye.MornyeDuplicateFilter",
                ),
            ),
            dry_run,
            stats,
        )

    # K. DitchPixelPlayerSettingsScreens.kt: Clean M3U Importer with Visibility Scope + Room DB integration
    px_scr = base_kt / "ui/screens/ditch/DitchPixelPlayerSettingsScreens.kt"
    if px_scr.exists():
        s = px_scr.read_text(encoding="utf-8")
        s = s.replace("stringResource(R.string.ditch_settings_pixelplayer_import_title)", '"Import M3U Playlist"')
        s = s.replace('"PixelPlayer Backup & Playlist Migration"', '"M3U / M3U8 Playlist Importer"')
        s = s.replace(
            '"Select a PixelPlayer JSON backup, ZIP archive, or M3U/M3U8 playlist. Ditch automatically matches tracks against your public music folder and lets you fetch any missing songs in lossless FLAC via Mornye."',
            '"Select any .m3u or .m3u8 playlist file and choose its visibility scope (Offline Mode Only, Online Mode Only, or Both Modes). Matched tracks are added directly to your Library."',
        )
        s = s.replace("stringResource(R.string.ditch_pixelplayer_pick_file)", '"Select .m3u / .m3u8 Playlist"')
        s = s.replace('"No PixelPlayer backups imported yet."', '"No M3U playlists imported yet."')
        if "selectedScope" not in s:
            s = s.replace(
                "val playerConnection = LocalPlayerConnection.current",
                "val database = LocalDatabase.current\n    val playerConnection = LocalPlayerConnection.current",
                1,
            )
            s = s.replace(
                "var isImporting by remember { mutableStateOf(false) }",
                "var isImporting by remember { mutableStateOf(false) }\n    var selectedScope by remember { mutableStateOf(DitchPlaylistVisibilityScope.BOTH) }",
                1,
            )
            s = s.replace(
                "PixelPlayerImporter.importFromUri(context, uri)",
                "PixelPlayerImporter.importFromUri(context, uri, database, selectedScope)",
            )
            scope_ui = (
                'Spacer(Modifier.height(10.dp))\n'
                '            Text("Playlist Visibility Scope:", color = primaryText, fontWeight = FontWeight.Medium, fontSize = 13.5.sp)\n'
                '            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {\n'
                '                DitchPlaylistVisibilityScope.entries.forEach { sc ->\n'
                '                    FilterChip(selected = selectedScope == sc, onClick = { selectedScope = sc }, label = { Text(sc.label, fontSize = 11.5.sp) })\n'
                '                }\n'
                '            }\n            '
            )
            s = s.replace("Spacer(modifier = Modifier.height(12.dp))\n            Button(", scope_ui + "Spacer(modifier = Modifier.height(12.dp))\n            Button(", 1)
        write_text(
            px_scr,
            normalize_kt_header(
                s,
                (
                    "androidx.compose.material3.FilterChip",
                    "com.metrolist.music.LocalDatabase",
                    "com.metrolist.music.ditch.pixelplayer.DitchPlaylistVisibilityScope",
                    "com.metrolist.music.ui.component.DitchAudioQualityBadge",
                ),
            ),
            dry_run,
            stats,
        )

    # L. Inject "Download FLAC Version" button into all song, album, playlist & player menus
    menu_dir = base_kt / "ui/menu"
    if menu_dir.exists():
        dl_anchor = re.compile(
            r"((?:ListMenuItem|GridMenuItem)\s*\(\s*icon\s*=\s*R\.drawable\.download\b.*?\n[ \t]*\))",
            flags=re.DOTALL,
        )
        for mf in sorted(menu_dir.rglob("*.kt")):
            ms = mf.read_text(encoding="utf-8")
            if "Download FLAC Version" in ms or not dl_anchor.search(ms):
                continue
            if "songs" in ms and ("album" in mf.name.lower() or "playlist" in mf.name.lower()):
                act_code = (
                    'songs.forEach { s -> MornyeLosslessDownloader.enqueueDownload(context, s.id, s.title, s.artists.joinToString(", ") { it.name }, null, false) }; '
                    'android.widget.Toast.makeText(context, "Queued ${songs.size} FLAC track(s) in Mornye", android.widget.Toast.LENGTH_SHORT).show()'
                )
            elif "song.song" in ms:
                act_code = 'MornyeLosslessDownloader.enqueueDownload(context, song.song.id, song.song.title, song.artists.joinToString(", ") { it.name }, song.album?.title)'
            elif "mediaMetadata" in ms:
                act_code = 'mediaMetadata?.let { m -> MornyeLosslessDownloader.enqueueDownload(context, m.id, m.title, m.artists.joinToString(", ") { it.name }, m.album?.title) }'
            else:
                act_code = 'MornyeLosslessDownloader.enqueueDownload(context, song.id, song.title, song.artists.joinToString(", ") { it.name }, song.album?.name)'

            flac_btn = (
                '\n                    ListMenuItem(\n'
                '                        icon = R.drawable.ic_ditch_download_flac,\n'
                '                        title = "Download FLAC Version",\n'
                '                    ) {\n'
                '                        onDismiss()\n'
                f'                        {act_code}\n'
                '                    }'
            )
            ms = dl_anchor.sub(lambda m: m.group(1) + flac_btn, ms, count=1)
            write_text(
                mf,
                normalize_kt_header(ms, ("com.metrolist.music.ditch.mornye.MornyeLosslessDownloader",)),
                dry_run,
                stats,
            )


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Ditch V4 Master Script (runs cleanly right after scripts 1..4).")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    res_dir = root / "app/src/main/res"
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    patch_branding_icons_and_manifest(root, res_dir, args.dry_run, stats)

    write_text(base_kt / "constants/DitchIconPreferences.kt", ICON_PREFS_KT, args.dry_run, stats)
    write_text(base_kt / "ui/component/DitchIconSwitcherSection.kt", ICON_SWITCHER_KT, args.dry_run, stats)
    write_text(base_kt / "constants/DitchUiPreferences.kt", UI_PREFS_V4_KT, args.dry_run, stats)
    write_text(base_kt / "ui/ditch/glass/MornyeTotalGlassBackdrop.kt", TOTAL_GLASS_BACKDROP_KT, args.dry_run, stats)
    write_text(base_kt / "ui/ditch/glass/MornyeFloatingNavigation.kt", DRAGGABLE_NAV_KT, args.dry_run, stats)
    write_text(base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt", build_glass_ui_experience_kt(root), args.dry_run, stats)
    write_text(base_kt / "ditch/playback/DitchLocalMediaSupport.kt", LOCAL_MEDIA_V4_KT, args.dry_run, stats)
    write_text(base_kt / "ditch/mornye/MornyeDuplicateFilter.kt", FOLDER_SCANNER_V4_KT, args.dry_run, stats)
    write_text(base_kt / "ditch/pixelplayer/PixelPlayerImporter.kt", M3U_ONLY_IMPORTER_KT, args.dry_run, stats)
    write_text(base_kt / "ui/screens/ditch/DitchEqualizerScreen.kt", EQUALIZER_SCREEN_KT, args.dry_run, stats)
    write_text(base_kt / "ditch/storage/DitchNetworkObserver.kt", NETWORK_OBSERVER_KT, args.dry_run, stats)

    patch_existing_files(root, base_kt, args.dry_run, stats)

    print("\n" + "=" * 64)
    print(f"Ditch V4 Master Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}")
    print("Run: ./gradlew assembleFossRelease")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
