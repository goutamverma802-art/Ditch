```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 6a: Branding, Real Custom Icons,
3-Way UI Engine (Material You | Mixed UI | Total Glass Effect),
Pinned Appearance Toggle, One-Time Onboarding & 120Hz Cached Blur.
"""
from __future__ import annotations

import argparse
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

DENSITIES: Dict[str, int] = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
FG_DENSITIES: Dict[str, int] = {"mdpi": 108, "hdpi": 162, "xhdpi": 216, "xxhdpi": 324, "xxxhdpi": 432}


def write_idempotent(path: Path, text: str, dry_run: bool, stats: Dict[str, int]) -> None:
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


def write_bytes_idempotent(path: Path, data: bytes, dry_run: bool, stats: Dict[str, int]) -> None:
    existed = path.exists()
    if existed and path.read_bytes() == data:
        stats["unchanged"] += 1
        return
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    stats["updated" if existed else "created"] += 1
    print(f"{'[DRY] ' if dry_run else ''}[{'UPD' if existed else 'NEW'}] {path}")


def esc_xml(raw: str) -> str:
    s = raw.replace("\\", "")
    s = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", s)
    return s.replace("<", "&lt;").replace(">", "&gt;").replace("'", "\\'").replace('"', '\\"')


def patch_gradle_and_app_name(repo_root: Path, res_dir: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    gradle_kts = repo_root / "app" / "build.gradle.kts"
    gradle_groovy = repo_root / "app" / "build.gradle"
    gradle = gradle_kts if gradle_kts.exists() else gradle_groovy
    if gradle.exists():
        src = gradle.read_text(encoding="utf-8")
        # Remove any Gradle resValue app_name overrides so strings.xml is the single source of truth
        src = re.sub(r'(?m)^[ \t]*resValue\(\s*"string"\s*,\s*"app_name"\s*,\s*"[^"]*"\s*\)\s*\n?', "", src)
        src = re.sub(r'(\bapplicationId\s*=\s*")[^"]+(")', r'\g<1>com.ditch.music\2', src)
        src = re.sub(r'(\bversionName\s*=\s*")[^"]+(")', r'\g<1>1.0.0\2', src)

        b_tag = "// >>> DITCH_GRADLE_BRANDING_OVERRIDE"
        e_tag = "// <<< DITCH_GRADLE_BRANDING_OVERRIDE"
        if gradle.suffix == ".kts":
            override_block = "\n".join([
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
        else:
            override_block = "\n".join([
                b_tag,
                "android {",
                '    namespace "com.metrolist.music"',
                "    defaultConfig {",
                '        applicationId "com.ditch.music"',
                '        versionName "1.0.0"',
                "    }",
                "}",
                e_tag,
            ])

        if b_tag in src and e_tag in src:
            src = re.sub(rf"{re.escape(b_tag)}.*?{re.escape(e_tag)}", override_block, src, flags=re.DOTALL)
        else:
            src = src.rstrip() + "\n\n" + override_block + "\n"
        write_idempotent(gradle, src, dry_run, stats)

    # 2. Update values/app_name.xml (and all values-*/app_name.xml) to "Ditch",
    #    and strip any duplicate name="app_name" entries from strings.xml files
    app_src = repo_root / "app" / "src"
    app_name_re = re.compile(r'(<string\s+name="app_name"[^>]*>)(.*?)(</string>)', flags=re.DOTALL)
    app_name_line_re = re.compile(r'(?m)^[ \t]*<string\s+name="app_name"[^>]*>.*?</string>\s*\n?', flags=re.DOTALL)

    app_name_files = sorted(app_src.rglob("values*/app_name.xml")) if app_src.exists() else []
    main_app_name = res_dir / "values" / "app_name.xml"
    if main_app_name.exists() and main_app_name not in app_name_files:
        app_name_files.insert(0, main_app_name)

    if app_name_files:
        for ap_file in app_name_files:
            txt = ap_file.read_text(encoding="utf-8")
            if app_name_re.search(txt):
                updated_txt = app_name_re.sub(r"\g<1>Ditch\3", txt)
            else:
                updated_txt = re.sub(
                    r"(<resources[^>]*>)",
                    r'\1\n    <string name="app_name">Ditch</string>',
                    txt,
                    count=1,
                )
            ET.fromstring(updated_txt.encode("utf-8"))
            write_idempotent(ap_file, updated_txt, dry_run, stats)
    else:
        default_app_name_xml = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<resources>\n"
            '    <string name="app_name">Ditch</string>\n'
            "</resources>\n"
        )
        ET.fromstring(default_app_name_xml.encode("utf-8"))
        write_idempotent(main_app_name, default_app_name_xml, dry_run, stats)

    string_files = sorted(app_src.rglob("values*/strings.xml")) if app_src.exists() else []
    main_strings = res_dir / "values" / "strings.xml"
    if main_strings.exists() and main_strings not in string_files:
        string_files.insert(0, main_strings)

    for sp in string_files:
        txt = sp.read_text(encoding="utf-8")
        if app_name_line_re.search(txt):
            cleaned_txt = app_name_line_re.sub("", txt)
            ET.fromstring(cleaned_txt.encode("utf-8"))
            write_idempotent(sp, cleaned_txt, dry_run, stats)

    # 3. Keep android:label="@string/app_name" (which resolves to "Ditch" from app_name.xml)
    #    and add tools:replace="android:label" on <application> to satisfy the manifest merger.
    manifest_path = repo_root / "app" / "src" / "main" / "AndroidManifest.xml"
    if manifest_path.exists():
        raw_manifest = manifest_path.read_text(encoding="utf-8")
        android_ns = "http://schemas.android.com/apk/res/android"
        tools_ns = "http://schemas.android.com/tools"
        ET.register_namespace("android", android_ns)
        ET.register_namespace("tools", tools_ns)
        for prefix, uri in re.findall(r'xmlns:([A-Za-z0-9_]+)="([^"]+)"', raw_manifest):
            if prefix not in ("android", "tools"):
                ET.register_namespace(prefix, uri)

        root = ET.fromstring(raw_manifest.encode("utf-8"))
        app_node = root.find("application")
        if app_node is not None:
            label_attr = f"{{{android_ns}}}label"
            replace_attr = f"{{{tools_ns}}}replace"
            app_node.set(label_attr, "@string/app_name")

            existing_replace = [
                tok.strip()
                for tok in app_node.get(replace_attr, "").split(",")
                if tok.strip()
            ]
            if "android:label" not in existing_replace:
                existing_replace.append("android:label")
            app_node.set(replace_attr, ",".join(existing_replace))

            for tag in ("activity", "activity-alias"):
                for elem in app_node.findall(tag):
                    elem.set(label_attr, "@string/app_name")

        if hasattr(ET, "indent"):
            ET.indent(root, space="    ", level=0)
        serialized = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8") + "\n"
        ET.fromstring(serialized.encode("utf-8"))
        write_idempotent(manifest_path, serialized, dry_run, stats)


def sync_custom_icons(repo_root: Path, res_dir: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    icons_dir = repo_root / "assets" / "ditch_icons"
    if not icons_dir.exists():
        print(f"[WARN] {icons_dir} not found; keeping existing icon resources.")
        return
    pngs = sorted(icons_dir.glob("*.png"))
    for idx in (1, 2, 3):
        src_png = icons_dir / f"ditch_icon_{idx}.png"
        if not src_png.exists() and len(pngs) >= idx:
            src_png = pngs[idx - 1]
        if not src_png.exists():
            continue
        raw_bytes = src_png.read_bytes()
        write_bytes_idempotent(res_dir / "drawable-nodpi" / f"ditch_icon_{idx}_preview.png", raw_bytes, dry_run, stats)
        try:
            from io import BytesIO
            from PIL import Image, ImageDraw  # type: ignore

            with Image.open(BytesIO(raw_bytes)) as im:
                rgba = im.convert("RGBA")
                resample = getattr(Image, "Resampling", Image).LANCZOS
                for dens, px in DENSITIES.items():
                    sq = rgba.resize((px, px), resample)
                    b_sq = BytesIO(); sq.save(b_sq, format="PNG")
                    write_bytes_idempotent(res_dir / f"mipmap-{dens}" / f"ic_launcher_ditch_{idx}.png", b_sq.getvalue(), dry_run, stats)
                    mask = Image.new("L", (px, px), 0)
                    ImageDraw.Draw(mask).ellipse((1, 1, px - 2, px - 2), fill=255)
                    rd = Image.new("RGBA", (px, px), (0, 0, 0, 0)); rd.paste(sq, (0, 0), mask)
                    b_rd = BytesIO(); rd.save(b_rd, format="PNG")
                    write_bytes_idempotent(res_dir / f"mipmap-{dens}" / f"ic_launcher_ditch_{idx}_round.png", b_rd.getvalue(), dry_run, stats)
                    fg_px = FG_DENSITIES[dens]; inner = int(fg_px * 0.66); off = (fg_px - inner) // 2
                    fg = Image.new("RGBA", (fg_px, fg_px), (0, 0, 0, 0))
                    fg.paste(rgba.resize((inner, inner), resample), (off, off))
                    b_fg = BytesIO(); fg.save(b_fg, format="PNG")
                    write_bytes_idempotent(res_dir / f"mipmap-{dens}" / f"ic_launcher_ditch_{idx}_foreground.png", b_fg.getvalue(), dry_run, stats)
        except Exception:
            # Pure-Python verbatim copy fallback when Pillow is not installed
            for dens in DENSITIES:
                write_bytes_idempotent(res_dir / f"mipmap-{dens}" / f"ic_launcher_ditch_{idx}.png", raw_bytes, dry_run, stats)
                write_bytes_idempotent(res_dir / f"mipmap-{dens}" / f"ic_launcher_ditch_{idx}_round.png", raw_bytes, dry_run, stats)
                write_bytes_idempotent(res_dir / f"mipmap-{dens}" / f"ic_launcher_ditch_{idx}_foreground.png", raw_bytes, dry_run, stats)


STRINGS_6A: Sequence[Tuple[str, str]] = (
    ("ditch_ui_engine_mixed", "Mixed UI"),
    ("ditch_ui_engine_mixed_desc", "Meld layouts with Mornye floating Liquid Glass nav & top pills"),
    ("ditch_ui_engine_total_glass", "Total Glass Effect"),
    ("ditch_ui_engine_total_glass_desc", "Full-screen frosted Mornye glass across Home, Library, Search & Now Playing"),
)

UI_PREFS_KT = r"""package com.metrolist.music.constants

import android.content.Context
import androidx.annotation.StringRes
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import com.metrolist.music.R

enum class DitchUiEngine(@StringRes val labelRes: Int) {
    MATERIAL_YOU(R.string.ditch_ui_engine_material_you),
    MIXED_UI(R.string.ditch_ui_engine_mixed),
    TOTAL_GLASS_EFFECT(R.string.ditch_ui_engine_total_glass);

    val isGlassEnabled: Boolean get() = this != MATERIAL_YOU
    val isTotalGlass: Boolean get() = this == TOTAL_GLASS_EFFECT

    companion object {
        fun fromStored(raw: String?): DitchUiEngine = when (raw) {
            "MATERIAL_YOU" -> MATERIAL_YOU
            "TOTAL_GLASS_EFFECT" -> TOTAL_GLASS_EFFECT
            "MIXED_UI", "MORNYE_LIQUID_GLASS" -> MIXED_UI
            else -> MIXED_UI
        }
    }
}

enum class MornyeCoverAnimMode(@StringRes val labelRes: Int) {
    NONE(R.string.mornye_cover_anim_none),
    SPRING_BREATHE(R.string.mornye_cover_anim_spring),
    PARALLAX_TILT(R.string.mornye_cover_anim_parallax),
    VINYL_MOTION(R.string.mornye_cover_anim_vinyl),
    LIQUID_FLOAT(R.string.mornye_cover_anim_liquid),
}

object DitchOnboardingStore {
    private const val PREF_FILE = "ditch_prefs"
    private const val KEY_DONE = "ditch_onboarding_done"
    fun isDone(context: Context): Boolean =
        context.getSharedPreferences(PREF_FILE, Context.MODE_PRIVATE).getBoolean(KEY_DONE, false)
    fun markDone(context: Context) {
        context.getSharedPreferences(PREF_FILE, Context.MODE_PRIVATE)
            .edit().putBoolean(KEY_DONE, true).commit()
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
import androidx.compose.ui.graphics.*
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import coil3.imageLoader
import coil3.request.CachePolicy
import coil3.request.ImageRequest
import coil3.request.allowHardware
import coil3.toBitmap
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * 120Hz-optimized cached software blur backdrop for Total Glass Effect.
 * Downsamples artwork to 72x72, runs a fast 2-pass separable box blur on
 * Dispatchers.Default, and caches the ImageBitmap in an LRU cache (zero per-frame
 * RenderEffect allocations or GPU thrashing while scrolling).
 */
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
        // Subtle frosted refractive veil keeping text legible at 120Hz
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

APPEARANCE_PATCH_HEADER = r"""/**
 * Strict 3-Way Appearance Router:
 * Pins the 3-Way UI Engine selector (`Material You` | `Mixed UI` | `Total Glass Effect`)
 * at the TOP of Appearance Settings in ALL 3 modes so switching back from Material You
 * is always reachable and instantaneous.
 */
@Composable
fun DitchAppearanceScreen(
    navController: NavController,
    snackbarHostState: SnackbarHostState,
) {
    val activeEngine = LocalDitchUiEngine.current
    if (activeEngine.isGlassEnabled) {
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
                AppearanceSettings(
                    navController = navController,
                    snackbarHostState = snackbarHostState,
                )
            }
        }
    }
}"""


def patch_all_kt_ui_engine_refs(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    """Update legacy MORNYE_LIQUID_GLASS references across Ditch/Meld files & optimize 120Hz glass blur."""
    for kt in sorted(base_kt.rglob("*.kt")):
        rel = kt.relative_to(base_kt).as_posix()
        if rel.startswith("ui/screens/wrapped/") or rel == "constants/DitchUiPreferences.kt":
            continue
        orig = kt.read_text(encoding="utf-8")
        src = orig

        src = src.replace("LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS", "LocalDitchUiEngine.current.isGlassEnabled")
        src = src.replace("LocalDitchUiEngine.current != DitchUiEngine.MORNYE_LIQUID_GLASS", "!LocalDitchUiEngine.current.isGlassEnabled")
        src = src.replace("uiEngine != DitchUiEngine.MORNYE_LIQUID_GLASS", "!uiEngine.isGlassEnabled")
        src = src.replace("ditchUiEngine == DitchUiEngine.MORNYE_LIQUID_GLASS", "ditchUiEngine.isGlassEnabled")
        src = src.replace("activeEngine == DitchUiEngine.MORNYE_LIQUID_GLASS", "activeEngine.isGlassEnabled")
        src = src.replace("selectedEngine == DitchUiEngine.MORNYE_LIQUID_GLASS", "selectedEngine.isGlassEnabled")
        src = src.replace("engine == DitchUiEngine.MORNYE_LIQUID_GLASS", "engine.isGlassEnabled")
        src = src.replace("DitchUiEngine.MORNYE_LIQUID_GLASS", "DitchUiEngine.MIXED_UI")

        # Optimize 120Hz scrolling: remove per-frame RenderEffect Modifier.blur() inside MornyeLiquidGlassSurface
        if kt.name == "MornyeLiquidGlass.kt":
            src = re.sub(
                r"\.then\(\s*if\s*\(Build\.VERSION\.SDK_INT\s*>=\s*Build\.VERSION_CODES\.S\)\s*\{\s*Modifier\.blur\([^)]*\)\s*\}\s*else\s*\{\s*Modifier\s*\},?\s*\)",
                "/* 120Hz cached frost layer (no per-frame RenderEffect thrash) */",
                src,
                flags=re.DOTALL,
            )

        # Pin 3-way selector at top of AppearanceSettings in Material You mode
        if kt.name == "DitchAppearanceScreen.kt":
            pat = re.compile(r"@Composable\s+fun\s+DitchAppearanceScreen\s*\([^)]*\)\s*\{.*?\n\}", flags=re.DOTALL)
            src = pat.sub(lambda _m: APPEARANCE_PATCH_HEADER, src, count=1)

        if src != orig:
            write_idempotent(kt, src, dry_run, stats)


def patch_main_activity_6a(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    main_kt = base_kt / "MainActivity.kt"
    if not main_kt.exists():
        return
    src = main_kt.read_text(encoding="utf-8")

    # Add imports for DitchOnboardingStore, DitchOnboardingDoneKey, MornyeTotalGlassBackdrop
    for imp in (
        "com.metrolist.music.constants.DitchOnboardingDoneKey",
        "com.metrolist.music.constants.DitchOnboardingStore",
        "com.metrolist.music.ui.ditch.glass.MornyeTotalGlassBackdrop",
    ):
        if f"import {imp}" not in src:
            m = list(re.finditer(r"^import\s+[^\n]+$", src, flags=re.MULTILINE))
            idx = m[-1].end()
            src = src[:idx] + f"\nimport {imp}" + src[idx:]

    # 1. Replace DITCH_LIQUID_GLASS_STATE with 3-way engine + synchronous one-time onboarding state
    state_b, state_e = "// >>> DITCH_LIQUID_GLASS_STATE", "// <<< DITCH_LIQUID_GLASS_STATE"
    new_state = "\n".join([
        f"                {state_b}",
        '                val ditchUiEngineRaw by rememberPreference(key = DitchUiEngineKey, defaultValue = DitchUiEngine.MIXED_UI.name)',
        '                val ditchUiEngine = remember(ditchUiEngineRaw) { DitchUiEngine.fromStored(ditchUiEngineRaw) }',
        '                val isLiquidGlassMode = ditchUiEngine.isGlassEnabled',
        '                val isTotalGlassMode = ditchUiEngine.isTotalGlass',
        '                var ditchOnboardingDone by remember { mutableStateOf(DitchOnboardingStore.isDone(this@MainActivity)) }',
        '                val setDitchOnboardingDone: (Boolean) -> Unit = {',
        '                    if (it) DitchOnboardingStore.markDone(this@MainActivity)',
        '                    ditchOnboardingDone = it',
        '                    lifecycleScope.launch(Dispatchers.IO) { safeDataStoreEdit { s -> s[DitchOnboardingDoneKey] = it } }',
        '                }',
        '                val mornyeGlassConfig = rememberMornyeGlassConfig()',
        '                val mornyeScrollState = rememberMornyeScrollCollapseState(',
        '                    enabled = isLiquidGlassMode && mornyeGlassConfig.collapseNavOnScroll && !playerBottomSheetState.isExpanded,',
        '                )',
        f"                {state_e}",
    ])
    if state_b in src and state_e in src:
        src = re.sub(rf"[ \t]*{re.escape(state_b)}.*?{re.escape(state_e)}", new_state, src, flags=re.DOTALL)

    # 2. Render MornyeTotalGlassBackdrop when Total Glass Effect is active
    bg_b, bg_e = "// >>> DITCH_LIQUID_GLASS_BACKDROP", "// <<< DITCH_LIQUID_GLASS_BACKDROP"
    new_bg = "\n".join([
        f"                    {bg_b}",
        '                    val currentArtUrl = playerConnection?.service?.currentMediaMetadata?.collectAsStateWithLifecycle()?.value?.thumbnailUrl',
        '                    if (isTotalGlassMode) {',
        '                        MornyeTotalGlassBackdrop(artworkUrl = currentArtUrl, themeColor = themeColor, modifier = Modifier.fillMaxSize())',
        '                    } else if (isLiquidGlassMode) {',
        '                        MornyeAlbumGradientBackdrop(themeColor = themeColor, enabled = mornyeGlassConfig.albumGradientBg, modifier = Modifier.fillMaxSize())',
        '                    }',
        f"                    {bg_e}",
    ])
    if bg_b in src and bg_e in src:
        src = re.sub(rf"[ \t]*{re.escape(bg_b)}.*?{re.escape(bg_e)}", new_bg, src, flags=re.DOTALL)

    # 3. Let BottomSheetPlayer inherit translucent frosted backdrop in Total Glass Effect
    src = src.replace("pureBlack = true,", "pureBlack = !isTotalGlassMode,")

    write_idempotent(main_kt, src, dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 6a: Branding, Real Custom Icons, 3-Way UI Engine & 120Hz Glass Blur.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    res_dir = root / "app/src/main/res"
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    patch_gradle_and_app_name(root, res_dir, args.dry_run, stats)
    sync_custom_icons(root, res_dir, args.dry_run, stats)

    sx = '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n' + "\n".join(
        f'    <string name="{k}">{esc_xml(v)}</string>' for k, v in STRINGS_6A
    ) + "\n</resources>\n"
    ET.fromstring(sx.encode("utf-8"))
    write_idempotent(res_dir / "values/ditch_ui_polish_strings.xml", sx, args.dry_run, stats)

    write_idempotent(base_kt / "constants/DitchUiPreferences.kt", UI_PREFS_KT, args.dry_run, stats)
    write_idempotent(base_kt / "ui/ditch/glass/MornyeTotalGlassBackdrop.kt", TOTAL_GLASS_BACKDROP_KT, args.dry_run, stats)
    patch_all_kt_ui_engine_refs(base_kt, args.dry_run, stats)
    patch_main_activity_6a(base_kt, args.dry_run, stats)

    print(f"\nPart 6a Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
