```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — V3 Part 7a:
  1. Force App Name "Ditch" everywhere in res/**/*.xml & AndroidManifest.xml
  2. 6-Option Icon Picker (5 PNGs from root ditch_icons/ + 1 Custom Shortcut)
  3. 3-Way UI Engine (Material You | Mixed UI | Glass UI with Full Glass Player & Library)
"""
from __future__ import annotations

import argparse
import re
import struct
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

DENSITIES: Dict[str, int] = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
FG_DENSITIES: Dict[str, int] = {"mdpi": 108, "hdpi": 162, "xhdpi": 216, "xxhdpi": 324, "xxxhdpi": 432}
ANDROID_NS = "http://schemas.android.com/apk/res/android"
TOOLS_NS = "http://schemas.android.com/tools"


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


def fallback_png(variant: int, size: int = 192) -> bytes:
    palettes = [(14, 22, 36), (48, 14, 28), (235, 240, 248), (16, 42, 38), (34, 20, 52)]
    r0, g0, b0 = palettes[(variant - 1) % len(palettes)]
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            rows.extend((r0, g0, b0, 255))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b"")


def patch_branding_and_manifest(repo_root: Path, res_dir: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # 1. Scan EVERY .xml under app/src/main/res/ and force app_name = "Ditch"
    has_app_name_file = (res_dir / "values" / "app_name.xml").exists()
    app_name_pat = re.compile(r'(<string\s+name="app_name"[^>]*>)(.*?)(</string>)', flags=re.DOTALL)
    dup_line_pat = re.compile(r'(?m)^[ \t]*<string\s+name="app_name"[^>]*>.*?</string>\s*\n?', flags=re.DOTALL)

    if res_dir.exists():
        for xml_file in sorted(res_dir.rglob("*.xml")):
            txt = xml_file.read_text(encoding="utf-8", errors="ignore")
            if 'name="app_name"' not in txt:
                continue
            if xml_file.parent.name == "values" and xml_file.name != "app_name.xml" and has_app_name_file:
                new_txt = dup_line_pat.sub("", txt)
            else:
                new_txt = app_name_pat.sub(r"\g<1>Ditch\3", txt)
            ET.fromstring(new_txt.encode("utf-8"))
            write_text(xml_file, new_txt, dry_run, stats)

    # 2. AndroidManifest.xml: android:label="Ditch" + tools:replace="android:label" + 5 DitchAlias1..5
    manifest = repo_root / "app/src/main/AndroidManifest.xml"
    if not manifest.exists():
        return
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

        app.set(lbl, "Ditch")
        app.set(ico_a, "@mipmap/ic_launcher_ditch_1")
        app.set(rico_a, "@mipmap/ic_launcher_ditch_1_round")
        reps = [x.strip() for x in app.get(rep, "").split(",") if x.strip()]
        if "android:label" not in reps:
            reps.append("android:label")
        app.set(rep, ",".join(reps))

        main_act = None
        for act in app.findall("activity"):
            act.set(lbl, "Ditch")
            if "MainActivity" in act.get(name_a, ""):
                main_act = act

        # Remove old aliases and emit clean DitchAlias1..5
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
                lbl: "Ditch",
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


def sync_five_root_icons(repo_root: Path, res_dir: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    root_icons = repo_root / "ditch_icons"
    legacy_icons = repo_root / "assets" / "ditch_icons"
    src_dir = root_icons if root_icons.exists() else legacy_icons
    png_pool = sorted(src_dir.glob("*.png")) if src_dir.exists() else []

    colors_xml = '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n' + "\n".join(
        f'    <color name="ditch_icon_{i}_bg">#0B0E14</color>' for i in range(1, 6)
    ) + "\n</resources>\n"
    ET.fromstring(colors_xml.encode("utf-8"))
    write_text(res_dir / "values/ditch_icon_colors.xml", colors_xml, dry_run, stats)

    for idx in range(1, 6):
        cand = src_dir / f"ditch_icon_{idx}.png"
        if not cand.exists() and len(png_pool) >= idx:
            cand = png_pool[idx - 1]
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
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import coil3.compose.AsyncImage
import com.metrolist.music.R
import com.metrolist.music.constants.*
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
        active = real; if (storedKey != real.key) setStoredKey(real.key)
    }

    val fg = if (useLiquidGlass) Color.White else MaterialTheme.colorScheme.onSurface
    val sub = if (useLiquidGlass) Color.White.copy(0.72f) else MaterialTheme.colorScheme.onSurfaceVariant

    Surface(
        modifier = modifier.fillMaxWidth(), shape = RoundedCornerShape(24.dp),
        color = if (useLiquidGlass) Color.White.copy(0.08f) else MaterialTheme.colorScheme.surfaceContainerHigh,
        border = if (useLiquidGlass) BorderStroke(1.dp, Brush.linearGradient(listOf(Color.White.copy(0.30f), Color.White.copy(0.08f)))) else null,
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(stringResource(R.string.ditch_app_icon_section_title), color = fg, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text("Choose 1 of 5 Ditch icons or pin a + Custom shortcut (6 options)", color = sub, style = MaterialTheme.typography.bodySmall)

            // 6 options total: 5 Ditch icons + 1 Custom Shortcut in a clean 3x2 grid
            val rows = listOf(DitchIconOption.entries.take(3), DitchIconOption.entries.drop(3))
            rows.forEachIndexed { rIdx, rowItems ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    rowItems.forEach { opt ->
                        val sel = active == opt
                        Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                            Box(
                                Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(20.dp))
                                    .border(if (sel) 2.5.dp else 1.dp, if (sel) MaterialTheme.colorScheme.primary else Color.White.copy(0.22f), RoundedCornerShape(20.dp))
                                    .clickable {
                                        if (!sel) DitchLauncherIconManager.applyLauncherIcon(ctx, opt).onSuccess {
                                            active = opt; setStoredKey(opt.key)
                                            Toast.makeText(ctx, R.string.ditch_icon_switched_toast, Toast.LENGTH_SHORT).show()
                                        }
                                    },
                            ) {
                                Image(painterResource(opt.previewDrawableRes), opt.label, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                                if (sel) Box(Modifier.align(Alignment.BottomEnd).padding(6.dp).size(20.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primary), Alignment.Center) {
                                    Icon(painterResource(R.drawable.ic_ditch_check), null, tint = MaterialTheme.colorScheme.onPrimary, modifier = Modifier.size(13.dp))
                                }
                            }
                            Spacer(Modifier.height(4.dp))
                            Text(opt.label, color = if (sel) fg else sub, fontSize = 12.sp, fontWeight = if (sel) FontWeight.SemiBold else FontWeight.Normal)
                        }
                    }
                    if (rIdx == 1) {
                        Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                            Box(
                                Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(20.dp))
                                    .background(if (useLiquidGlass) Color.White.copy(0.12f) else MaterialTheme.colorScheme.secondaryContainer)
                                    .border(1.dp, Color.White.copy(0.26f), RoundedCornerShape(20.dp))
                                    .clickable { showCustom = true },
                                contentAlignment = Alignment.Center,
                            ) { Icon(painterResource(R.drawable.ic_ditch_plus), "Custom", tint = fg, modifier = Modifier.size(30.dp)) }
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
                    Box(Modifier.size(80.dp).clip(RoundedCornerShape(20.dp)).background(MaterialTheme.colorScheme.surfaceVariant).clickable { pick.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }, Alignment.Center) {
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
                    setSavedLabel(name); setSavedUri(uriStr.orEmpty())
                    DitchLauncherIconManager.pinCustomHomeScreenShortcut(ctx, name, u)
                    showCustom = false
                }) { Text("Pin Shortcut") }
            },
            dismissButton = { TextButton({ showCustom = false }) { Text("Cancel") } },
        )
    }
}
"""

UI_PREFS_V3_KT = r"""package com.metrolist.music.constants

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
        context.getSharedPreferences("ditch_prefs", Context.MODE_PRIVATE).edit().putBoolean("ditch_onboarding_done", true).commit()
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

GLASS_UI_EXPERIENCE_KT = r"""package com.metrolist.music.ui.ditch.glass

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.Player
import androidx.navigation.NavController
import coil3.compose.AsyncImage
import com.metrolist.music.LocalDatabase
import com.metrolist.music.LocalPlayerAwareWindowInsets
import com.metrolist.music.LocalPlayerConnection
import com.metrolist.music.R
import com.metrolist.music.ditch.mornye.MornyeLosslessDownloader
import com.metrolist.music.ditch.pixelplayer.PixelPlayerImporter
import com.metrolist.music.extensions.togglePlayPause
import com.metrolist.music.extensions.toggleRepeatMode
import com.metrolist.music.playback.PlayerConnection
import com.metrolist.music.ui.component.DitchAudioQualityBadge
import com.metrolist.music.ui.component.LocalDitchOfflineMode
import kotlinx.coroutines.delay

/**
 * Full-screen Mornye Liquid Glass Library screen for `Glass UI` mode:
 * Displays all user playlists right at the top first, followed by quick library shelves.
 */
@Composable
fun MornyeGlassLibraryScreen(navController: NavController) {
    val ctx = LocalContext.current
    val db = LocalDatabase.current
    val isOffline = LocalDitchOfflineMode.current
    val roomPlaylists by remember(db) { db.playlistsByNameAsc() }.collectAsStateWithLifecycle(emptyList())
    val importedPlaylists by remember(ctx) { PixelPlayerImporter.observeImportedPlaylists(ctx) }.collectAsStateWithLifecycle(emptyList())
    val downloadedSongs by remember(db) { db.downloadedSongsByNameAsc() }.collectAsStateWithLifecycle(emptyList())
    val likedSongs by remember(db) { db.likedSongsByNameAsc() }.collectAsStateWithLifecycle(emptyList())

    val scopePrefs = remember(ctx) { ctx.getSharedPreferences("ditch_playlist_scopes", android.content.Context.MODE_PRIVATE) }
    val visibleRoomPlaylists = remember(roomPlaylists, isOffline) {
        roomPlaylists.filter { pl ->
            when (scopePrefs.getString(pl.playlist.id, "BOTH")) {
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

    val insets = LocalPlayerAwareWindowInsets.current.only(WindowInsetsSides.Top + WindowInsetsSides.Bottom).asPaddingValues()

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(top = insets.calculateTopPadding() + 8.dp, bottom = insets.calculateBottomPadding() + 36.dp, start = 16.dp, end = 16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        // 1. User Playlists pinned right at the TOP first
        item(key = "glass_lib_playlists_header") {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                MornyeEditorialHeader("Your Playlists", fontSize = 22.sp)
                Text("${visibleRoomPlaylists.size + visibleImported.size}", color = MornyeAccentBlue, fontWeight = FontWeight.Bold)
            }
        }

        item(key = "glass_lib_playlists_row") {
            if (visibleRoomPlaylists.isEmpty() && visibleImported.isEmpty()) {
                MornyeLiquidGlassSurface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp)) {
                    Text("No playlists in this mode yet. Create or import a PixelPlayer playlist.", color = Color.White.copy(0.75f), modifier = Modifier.padding(16.dp))
                }
            } else {
                LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    items(visibleRoomPlaylists, key = { "rm_${it.playlist.id}" }) { pl ->
                        MornyeLiquidGlassSurface(
                            modifier = Modifier.width(156.dp),
                            shape = RoundedCornerShape(22.dp),
                            onClick = { navController.navigate("local_playlist/${pl.playlist.id}") },
                        ) {
                            Column(Modifier.padding(12.dp)) {
                                Box(Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(14.dp)).background(Color.White.copy(0.10f)), Alignment.Center) {
                                    val thumb = pl.thumbnails.firstOrNull()
                                    if (!thumb.isNullOrBlank()) AsyncImage(thumb, null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                                    else Icon(painterResource(R.drawable.ic_ditch_glass_library), null, tint = MornyeAccentBlue, modifier = Modifier.size(34.dp))
                                }
                                Spacer(Modifier.height(8.dp))
                                Text(pl.playlist.name, color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text("${pl.songCount} tracks", color = Color.White.copy(0.68f), fontSize = 12.sp)
                            }
                        }
                    }
                    items(visibleImported, key = { "imp_${it.id}" }) { pl ->
                        MornyeLiquidGlassSurface(
                            modifier = Modifier.width(156.dp),
                            shape = RoundedCornerShape(22.dp),
                            onClick = { navController.navigate("settings/ditch/pixelplayer_import") },
                        ) {
                            Column(Modifier.padding(12.dp)) {
                                Box(Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(14.dp)).background(MornyeAccentBlue.copy(0.18f)), Alignment.Center) {
                                    Icon(painterResource(R.drawable.ic_ditch_glass_library), null, tint = Color.White, modifier = Modifier.size(34.dp))
                                }
                                Spacer(Modifier.height(8.dp))
                                Text(pl.name, color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text("${pl.matchedCount}/${pl.tracks.size} offline", color = MornyeAccentBlue, fontSize = 12.sp)
                            }
                        }
                    }
                }
            }
        }

        // 2. Smart Library Capsules (Downloaded & Liked)
        item(key = "glass_lib_smart_pills") {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                MornyeLiquidGlassSurface(Modifier.weight(1f), shape = RoundedCornerShape(22.dp), onClick = { navController.navigate("auto_playlist/downloaded") }) {
                    Column(Modifier.padding(16.dp)) {
                        Text("Downloaded", color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                        Text("${downloadedSongs.size} songs", color = Color.White.copy(0.70f), fontSize = 12.5.sp)
                    }
                }
                if (!isOffline) {
                    MornyeLiquidGlassSurface(Modifier.weight(1f), shape = RoundedCornerShape(22.dp), onClick = { navController.navigate("auto_playlist/liked") }) {
                        Column(Modifier.padding(16.dp)) {
                            Text("Liked Songs", color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                            Text("${likedSongs.size} songs", color = Color.White.copy(0.70f), fontSize = 12.5.sp)
                        }
                    }
                }
            }
        }
    }
}

/**
 * Full-Screen Mornye Liquid Glass Now Playing Player rendered when `Glass UI`
 * mode is active and the player sheet is expanded.
 */
@Composable
fun MornyeGlassFullPlayerOverlay(
    playerConnection: PlayerConnection,
    onCollapse: () -> Unit,
    onOpenLyrics: () -> Unit,
) {
    val ctx = LocalContext.current
    val meta by playerConnection.mediaMetadata.collectAsStateWithLifecycle()
    val isPlaying by playerConnection.isEffectivelyPlaying.collectAsStateWithLifecycle()
    val repeatMode by playerConnection.repeatMode.collectAsStateWithLifecycle()
    val shuffleEnabled by playerConnection.shuffleModeEnabled.collectAsStateWithLifecycle()
    val song = meta ?: return

    var posMs by remember(song.id) { mutableLongStateOf(0L) }
    var durMs by remember(song.id) { mutableLongStateOf(song.duration * 1000L) }
    LaunchedEffect(song.id, isPlaying) {
        while (true) {
            runCatching {
                posMs = playerConnection.player.currentPosition.coerceAtLeast(0L)
                val d = playerConnection.player.duration
                if (d > 0L) durMs = d
            }
            delay(350L)
        }
    }

    val artistStr = remember(song.artists) { song.artists.joinToString(", ") { it.name } }

    Box(Modifier.fillMaxSize().background(Color(0xE605070B)).statusBarsPadding().navigationBarsPadding()) {
        Column(
            modifier = Modifier.fillMaxSize().padding(horizontal = 22.dp, vertical = 12.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.SpaceBetween,
        ) {
            // Top Circular Frosted Glass Pills
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                MornyeGlassCirclePill(onClick = onCollapse) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_back), "Collapse", tint = Color.White, modifier = Modifier.size(22.dp))
                }
                DitchAudioQualityBadge(bitDepth = 24)
                MornyeGlassCirclePill(onClick = {
                    MornyeLosslessDownloader.enqueueDownload(ctx, song.id, song.title, artistStr, song.album?.title)
                }) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_share), "Download FLAC", tint = MornyeAccentBlue, modifier = Modifier.size(20.dp))
                }
            }

            // Cover Art with Mornye Cover Motion (1:1 aspect ratio preserved)
            MornyeLiquidGlassSurface(
                modifier = Modifier.fillMaxWidth(0.86f).aspectRatio(1f).mornyeAlbumCoverMotion(isPlaying = isPlaying),
                shape = RoundedCornerShape(30.dp),
            ) {
                AsyncImage(
                    model = song.thumbnailUrl,
                    contentDescription = song.title,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxSize(),
                )
            }

            // Title, Artist & Seek Capsule
            Column(Modifier.fillMaxWidth()) {
                MornyeEditorialHeader(text = song.title, fontSize = 26.sp, maxLines = 1)
                Spacer(Modifier.height(4.dp))
                Text(artistStr.ifBlank { "Ditch Lossless" }, color = Color.White.copy(0.74f), fontFamily = FontFamily.Serif, fontSize = 16.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Spacer(Modifier.height(14.dp))
                val progress = if (durMs > 0L) (posMs.toFloat() / durMs.toFloat()).coerceIn(0f, 1f) else 0f
                Slider(
                    value = progress,
                    onValueChange = { frac -> if (durMs > 0L) playerConnection.player.seekTo((frac * durMs).toLong()) },
                    colors = SliderDefaults.colors(thumbColor = Color.White, activeTrackColor = MornyeAccentBlue, inactiveTrackColor = Color.White.copy(0.20f)),
                )
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                    Text(formatMs(posMs), color = Color.White.copy(0.65f), fontSize = 12.sp)
                    Text(formatMs(durMs), color = Color.White.copy(0.65f), fontSize = 12.sp)
                }
            }

            // Frosted Glass Transport Controls
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceEvenly, Alignment.CenterVertically) {
                MornyeGlassCirclePill(onClick = { playerConnection.player.shuffleModeEnabled = !shuffleEnabled }, size = 44.dp) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_shuffle), null, tint = if (shuffleEnabled) MornyeAccentBlue else Color.White.copy(0.8f), modifier = Modifier.size(20.dp))
                }
                MornyeGlassCirclePill(onClick = { playerConnection.seekToPrevious() }, size = 54.dp) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_back), null, tint = Color.White, modifier = Modifier.size(26.dp))
                }
                Surface(
                    shape = CircleShape,
                    color = Color.White,
                    modifier = Modifier.size(72.dp).clickable { playerConnection.player.togglePlayPause() },
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Icon(
                            painterResource(if (isPlaying) R.drawable.ic_ditch_glass_pause else R.drawable.ic_ditch_glass_play),
                            null, tint = Color.Black, modifier = Modifier.size(34.dp),
                        )
                    }
                }
                MornyeGlassCirclePill(onClick = { playerConnection.seekToNext() }, size = 54.dp) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_next), null, tint = Color.White, modifier = Modifier.size(26.dp))
                }
                MornyeGlassCirclePill(onClick = { playerConnection.player.toggleRepeatMode() }, size = 44.dp) {
                    val repActive = repeatMode != Player.REPEAT_MODE_OFF
                    Icon(painterResource(R.drawable.ic_ditch_glass_sparkles), null, tint = if (repActive) MornyeAccentBlue else Color.White.copy(0.8f), modifier = Modifier.size(20.dp))
                }
            }

            // Bottom Glass Pill Bar (Lyrics + Download FLAC)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                MornyeLiquidGlassSurface(Modifier.weight(1f).height(44.dp), shape = RoundedCornerShape(22.dp), onClick = onOpenLyrics) {
                    Text("Lyrics", color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.SemiBold)
                }
                MornyeLiquidGlassSurface(
                    Modifier.weight(1f).height(44.dp),
                    shape = RoundedCornerShape(22.dp),
                    onClick = { MornyeLosslessDownloader.enqueueDownload(ctx, song.id, song.title, artistStr, song.album?.title) },
                ) {
                    Text("Download FLAC", color = MornyeAccentBlue, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}

private fun formatMs(ms: Long): String {
    val totalSec = (ms / 1000L).coerceAtLeast(0L)
    return "%d:%02d".format(totalSec / 60L, totalSec % 60L)
}
"""


def patch_ui_wiring(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # 1. DitchUiEngineSelectorCard: render all 3 modes (`Material You` | `Mixed UI` | `Glass UI`) cleanly
    app_scr = base_kt / "ui/screens/ditch/DitchAppearanceScreen.kt"
    if app_scr.exists():
        s = app_scr.read_text(encoding="utf-8")
        s = s.replace("stringResource(id = engine.labelRes)", "engine.label")
        s = s.replace("engine == DitchUiEngine.MORNYE_LIQUID_GLASS", "engine.isGlassEnabled")
        s = s.replace("DitchUiEngine.MORNYE_LIQUID_GLASS", "DitchUiEngine.MIXED_UI")
        write_text(app_scr, s, dry_run, stats)

    # 2. NavigationBuilder.kt: route Library to MornyeGlassLibraryScreen when `Glass UI` is active
    nav = base_kt / "ui/screens/NavigationBuilder.kt"
    if nav.exists():
        s = nav.read_text(encoding="utf-8")
        for imp in (
            "com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine",
            "com.metrolist.music.ui.ditch.glass.MornyeGlassLibraryScreen",
        ):
            if f"import {imp}" not in s:
                m = list(re.finditer(r"^import\s+[^\n]+$", s, flags=re.MULTILINE))
                s = s[: m[-1].end()] + f"\nimport {imp}" + s[m[-1].end() :]
        s = s.replace(
            "composable(Screens.Library.route) {\n        LibraryScreen()\n    }",
            "composable(Screens.Library.route) {\n        if (LocalDitchUiEngine.current.isFullGlassUi) MornyeGlassLibraryScreen(navController) else LibraryScreen()\n    }",
        )
        write_text(nav, s, dry_run, stats)

    # 3. MainActivity.kt: update `isTotalGlassMode` -> `isFullGlassMode` & render MornyeGlassFullPlayerOverlay when expanded in Glass UI
    main_kt = base_kt / "MainActivity.kt"
    if main_kt.exists():
        s = main_kt.read_text(encoding="utf-8")
        if "import com.metrolist.music.ui.ditch.glass.MornyeGlassFullPlayerOverlay" not in s:
            m = list(re.finditer(r"^import\s+[^\n]+$", s, flags=re.MULTILINE))
            s = s[: m[-1].end()] + "\nimport com.metrolist.music.ui.ditch.glass.MornyeGlassFullPlayerOverlay" + s[m[-1].end() :]
        s = s.replace("ditchUiEngine.isTotalGlass", "ditchUiEngine.isGlassEnabled")
        s = s.replace("isTotalGlassMode", "isLiquidGlassMode")

        overlay_b, overlay_e = "// >>> DITCH_FULL_GLASS_PLAYER_OVERLAY", "// <<< DITCH_FULL_GLASS_PLAYER_OVERLAY"
        overlay_blk = "\n".join([
            f"                    {overlay_b}",
            "                    if (ditchUiEngine.isFullGlassUi && activePlayerConnection != null && playerBottomSheetState.isExpanded) {",
            "                        MornyeGlassFullPlayerOverlay(",
            "                            playerConnection = activePlayerConnection,",
            "                            onCollapse = { playerBottomSheetState.collapseSoft() },",
            "                            onOpenLyrics = { ditchUiEngineRaw.let { playerBottomSheetState.expandSoft() } },",
            "                        )",
            "                    }",
            f"                    {overlay_e}",
        ])
        if overlay_b in s and overlay_e in s:
            s = re.sub(rf"[ \t]*{re.escape(overlay_b)}.*?{re.escape(overlay_e)}", overlay_blk, s, flags=re.DOTALL)
        elif "// >>> DITCH_FIRST_LAUNCH_ONBOARDING" in s:
            s = s.replace("// >>> DITCH_FIRST_LAUNCH_ONBOARDING", overlay_blk + "\n                    // >>> DITCH_FIRST_LAUNCH_ONBOARDING", 1)
        write_text(main_kt, s, dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="V3 Part 7a: Force Ditch Branding, 6-Icon Picker & 3-Way Glass UI.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    res_dir = root / "app/src/main/res"
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    patch_branding_and_manifest(root, res_dir, args.dry_run, stats)
    sync_five_root_icons(root, res_dir, args.dry_run, stats)
    write_text(base_kt / "constants/DitchIconPreferences.kt", ICON_PREFS_KT, args.dry_run, stats)
    write_text(base_kt / "ui/component/DitchIconSwitcherSection.kt", ICON_SWITCHER_KT, args.dry_run, stats)
    write_text(base_kt / "constants/DitchUiPreferences.kt", UI_PREFS_V3_KT, args.dry_run, stats)
    write_text(base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt", GLASS_UI_EXPERIENCE_KT, args.dry_run, stats)
    patch_ui_wiring(base_kt, args.dry_run, stats)

    print(f"\nV3 Part 7a Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
