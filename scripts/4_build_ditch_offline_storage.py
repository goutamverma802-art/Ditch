```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 4: One-Tap Online/Offline Mode,
Two-Tier Storage & PixelPlayer Audio/Backup Engine
====================================================================

Self-contained, idempotent Python 3 script building upon Parts 1, 2, and 3
to complete the "Ditch" (`com.ditch.music`) feature set while strictly
preserving:
  - Meld's Room database (`InternalDatabase` v41) and `com.metrolist.music` namespace
  - Exact card layouts, aspect ratios, sorting options, core icons, and lyrics engine

Capabilities:
  1. Generates XML-validated vector drawables (`ic_ditch_*.xml`) and XML-safe
     string resources (`ditch_offline_storage_strings.xml`, `&amp;` escaped).
  2. Patches `AndroidManifest.xml` idempotently to ensure `ACCESS_NETWORK_STATE`,
     `READ_MEDIA_AUDIO` (API 33+), and `READ_EXTERNAL_STORAGE` (maxSdkVersion 32)
     exist without disturbing Part 1's `DitchAlias1..3` configuration.
  3. Generates **One-Tap Online / Offline Mode**:
       - `LocalDitchOfflineMode` & `LocalDitchOfflineToggle` CompositionLocals.
       - Compact tactile `DitchOfflineModeTogglePill` injected into BOTH
         Mornye Liquid Glass's `MornyeGlassHomeTopBar` AND Material You's
         native `TopAppBar`.
       - Clean dual-theme `DitchOfflineHomeScreen` & `DitchOfflineSearchScreen`
         that hide online YouTube feeds/search when Offline is active and surface
         local/public `/Music/Ditch/` tracks, Room downloaded songs, and imported
         PixelPlayer playlists.
  4. Implements **Two-Tier Storage** directly inside `StorageSettings.kt`:
       - **Tier 1 (Hidden Private Streaming Cache):** Ensures `.nomedia` isolation
         inside app-private streaming cache directories and displays private cache
         metrics cleanly.
       - **Tier 2 (Public Lossless Download Folder):** Launches
         `Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)`, persists read/write SAF URI
         permissions via `takePersistableUriPermission`, defaults to `/Music/Ditch/`,
         and updates Part 3's `DitchPublicDownloadTreeUriKey` and
         `DitchPublicDownloadDisplayPathKey` so Mornye lossless downloads &
         duplicate filtering target the chosen folder automatically.
  5. Implements **PixelPlayer Engine & Top-Level Settings**:
       - Top-level Settings group (active across BOTH Material You and Mornye
         Liquid Glass) for **Equalizer** (`"equalizer"`), **Offline Player Settings**,
         **FFmpeg Lossless Codecs**, **Device Capabilities**, and
         **Import PixelPlayer Backup / Playlists** (`.json`, `.zip`, `.m3u`/`.m3u8`
         parser with local file matching and optional one-tap Mornye FLAC download
         for unmatched tracks).

Usage:
    python3 scripts/4_build_ditch_offline_storage.py
    python3 scripts/4_build_ditch_offline_storage.py --repo-root /path/to/meld
    python3 scripts/4_build_ditch_offline_storage.py --dry-run
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


ANDROID_NS = "http://schemas.android.com/apk/res/android"
TOOLS_NS = "http://schemas.android.com/tools"


# ---------------------------------------------------------------------------
# Logging & Idempotent File I/O Helpers
# ---------------------------------------------------------------------------


class PatchLogger:
    """Tracks created, updated, and unchanged files with dry-run support."""

    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self.created = 0
        self.updated = 0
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


def write_text_idempotent(path: Path, content: str, logger: PatchLogger) -> bool:
    """Write UTF-8 text with LF newlines only when content differs."""
    normalized = content.replace("\r\n", "\n")
    existed = path.exists()
    if existed:
        try:
            if path.read_text(encoding="utf-8") == normalized:
                logger.record_write(path, existed=True, changed=False)
                return False
        except OSError:
            pass
    if not logger.dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(normalized, encoding="utf-8", newline="\n")
    logger.record_write(path, existed=existed, changed=True)
    return True


# ---------------------------------------------------------------------------
# XML Escaping & Validation Utilities
# ---------------------------------------------------------------------------


def escape_xml_text(raw: str) -> str:
    """Escape XML special characters without double-escaping existing entities."""
    text = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", raw)
    return text.replace("<", "&lt;").replace(">", "&gt;")


def escape_android_string(raw: str) -> str:
    """
    Escape text safely for Android `<string>` elements:
      - Removes stray backslashes to prevent invalid AAPT/XML escapes
      - Escapes `&` -> `&amp;`, `<` -> `&lt;`, `>` -> `&gt;`
      - Escapes single/double quotes properly for Android resources
    """
    cleaned = raw.replace("\\", "")
    cleaned = escape_xml_text(cleaned)
    return cleaned.replace("'", "\\'").replace('"', '\\"')


def validate_xml_or_raise(xml_text: str, label: str) -> None:
    """Ensure XML parses cleanly with ElementTree before writing."""
    try:
        ET.fromstring(xml_text.encode("utf-8"))
    except ET.ParseError as exc:
        raise ValueError(f"XML validation failed for {label}: {exc}") from exc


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
# Step 1: Vector Icons & String Resources
# ---------------------------------------------------------------------------

OFFLINE_STORAGE_VECTORS: Dict[str, str] = {
    "ic_ditch_online": "M12,2C6.48,2 2,6.48 2,12s4.48,10 10,10 10,-4.48 10,-10S17.52,2 12,2zM11,19.93c-3.95,-0.49 -7,-3.85 -7,-7.93 0,-0.62 0.08,-1.21 0.21,-1.79L9,15v1c0,1.1 0.9,2 2,2v1.93zM17.9,17.39c-0.26,-0.81 -1,-1.39 -1.9,-1.39h-1v-3c0,-0.55 -0.45,-1 -1,-1H8v-2h2c0.55,0 1,-0.45 1,-1V7h2c1.1,0 2,-0.9 2,-2v-0.41c2.93,1.19 5,4.06 5,7.41 0,2.08 -0.8,3.97 -2.1,5.39z",
    "ic_ditch_offline": "M23.64,7c-0.45,-0.34 -4.93,-4 -11.64,-4 -1.5,0 -2.89,0.19 -4.15,0.48L18.18,13.8 23.64,7zM17.04,15.22L3.27,1.44 2,2.72l2.05,2.06C1.91,5.76 0.59,6.82 0.36,7l11.63,14.49 0.01,0.01 0.01,-0.01 3.9,-4.86 3.32,3.32 1.27,-1.27 -3.46,-3.46z",
    "ic_ditch_equalizer": "M10,20h4V4h-4v16zM4,20h4v-8H4v8zM16,9v11h4V9h-4z",
    "ic_ditch_offline_player": "M12,3v9.28c-0.47,-0.17 -0.97,-0.28 -1.5,-0.28C8.01,12 6,14.01 6,16.5S8.01,21 10.5,21c2.31,0 4.2,-1.75 4.45,-4H15V6h4V3h-7z",
    "ic_ditch_ffmpeg": "M20,4H4C2.9,4 2,4.9 2,6v12c0,1.1 0.9,2 2,2h16c1.1,0 2,-0.9 2,-2V6C22,4.9 21.1,4 20,4zM9.5,16.5v-9l7,4.5 -7,4.5z",
    "ic_ditch_device_caps": "M12,1c-4.97,0 -9,4.03 -9,9v7c0,1.66 1.34,3 3,3h3v-8H5v-2c0,-3.87 3.13,-7 7,-7s7,3.13 7,7v2h-4v8h3c1.66,0 3,-1.34 3,-3v-7c0,-4.97 -4.03,-9 -9,-9z",
    "ic_ditch_pixelplayer_import": "M19,9h-4V3H9v6H5l7,7 7,-7zM5,18v2h14v-2H5z",
    "ic_ditch_storage_tier": "M2,20h20v-4H2v4zM4,17h2v2H4v-2zM2,4v4h20V4H2zM6,7H4V5h2v2zM2,14h20v-4H2v4zM4,11h2v2H4v-2z",
    "ic_ditch_playlist_music": "M15,6H3v2h12V6zM15,10H3v2h12v-2zM3,16h8v-2H3v2zM17,6v8.18c-0.31,-0.11 -0.65,-0.18 -1,-0.18 -1.66,0 -3,1.34 -3,3s1.34,3 3,3 3,-1.34 3,-3V8h3V6h-5z",
}

OFFLINE_STORAGE_STRINGS: Sequence[Tuple[str, str]] = (
    ("ditch_mode_online", "Online"),
    ("ditch_mode_offline", "Offline"),
    ("ditch_mode_switched_offline", "Offline mode enabled — showing local & downloaded music only"),
    ("ditch_mode_switched_online", "Online mode enabled — YouTube streaming & search restored"),
    ("ditch_offline_home_title", "Offline Library"),
    ("ditch_offline_home_subtitle", "Online feeds & search are hidden. Playing local & downloaded music cleanly."),
    ("ditch_offline_switch_online_btn", "Go Online"),
    ("ditch_offline_rescan_btn", "Rescan Folder"),
    ("ditch_offline_public_folder_header", "Public Lossless Folder"),
    ("ditch_offline_meld_downloads_header", "Downloaded Tracks"),
    ("ditch_offline_imported_playlists_header", "Imported PixelPlayer Playlists"),
    ("ditch_offline_empty_title", "No Offline Tracks Found Yet"),
    ("ditch_offline_empty_desc", "Download lossless FLAC tracks via Mornye or pick your music folder in Storage Settings."),
    ("ditch_offline_search_title", "Offline Search"),
    ("ditch_offline_search_hint", "Search local files & downloaded songs..."),
    ("ditch_offline_search_online_hidden", "Online YouTube search is hidden while Offline mode is active."),
    ("ditch_two_tier_section_title", "Two-Tier Storage"),
    ("ditch_tier1_title", "Tier 1: Hidden Private Streaming Cache"),
    ("ditch_tier1_desc", "Isolated app-private cache (.nomedia protected) for streaming buffers only — never mixed into your public music folder."),
    ("ditch_tier2_title", "Tier 2: Public Download Folder"),
    ("ditch_tier2_desc", "All Mornye lossless FLAC downloads save directly here so any music player or file manager can access them."),
    ("ditch_tier2_choose_folder", "Choose Public Folder"),
    ("ditch_tier2_reset_default", "Reset to /Music/Ditch/"),
    ("ditch_tier2_folder_updated", "Public download folder updated & SAF permissions persisted"),
    ("ditch_tier2_folder_reset", "Reset public downloads to default /Music/Ditch/"),
    ("ditch_audio_engine_section", "PixelPlayer Audio & Offline Engine"),
    ("ditch_settings_equalizer_title", "Equalizer"),
    ("ditch_settings_equalizer_desc", "Parametric EQ, AutoEQ presets & audio profiles"),
    ("ditch_settings_offline_player_title", "Offline Player Settings"),
    ("ditch_settings_offline_player_desc", "Gapless playback, crossfade, ReplayGain & offline behavior"),
    ("ditch_settings_ffmpeg_title", "FFmpeg Lossless Codecs"),
    ("ditch_settings_ffmpeg_desc", "FLAC, ALAC, WAV, PCM 24/32-bit float DSP & decoder priority"),
    ("ditch_settings_device_caps_title", "Device Capabilities"),
    ("ditch_settings_device_caps_desc", "Inspect DAC sample rates, output devices, offload & codecs"),
    ("ditch_settings_pixelplayer_import_title", "Import PixelPlayer Backup & Playlists"),
    ("ditch_settings_pixelplayer_import_desc", "Import PixelPlayer JSON/ZIP backups or M3U/M3U8 playlists"),
    ("ditch_offline_gapless_title", "Gapless Playback"),
    ("ditch_offline_gapless_desc", "Eliminate silence between consecutive tracks on live albums"),
    ("ditch_offline_crossfade_title", "Crossfade Duration"),
    ("ditch_offline_replaygain_title", "ReplayGain Loudness Normalization"),
    ("ditch_offline_high_precision_title", "32-bit Float / High-Precision PCM Output"),
    ("ditch_offline_high_precision_desc", "Preserve maximum dynamic range for 24-bit Hi-Res FLAC playback"),
    ("ditch_offline_usb_wakelock_title", "USB DAC Hi-Res Wake Lock"),
    ("ditch_offline_usb_wakelock_desc", "Prevent audio dropouts when driving external USB-C DACs"),
    ("ditch_offline_auto_switch_title", "Auto-Enable Offline Mode When Disconnected"),
    ("ditch_offline_auto_switch_desc", "Switch cleanly to local library if internet connectivity is unavailable"),
    ("ditch_offline_auto_scan_title", "Auto-Scan Public Folder on Launch"),
    ("ditch_offline_auto_scan_desc", "Keep /Music/Ditch/ & custom SAF folders indexed automatically"),
    ("ditch_ffmpeg_priority_title", "Decoder Priority"),
    ("ditch_ffmpeg_resampler_title", "Resampling Engine Quality"),
    ("ditch_ffmpeg_float_dsp_title", "Internal 32-bit Floating-Point DSP"),
    ("ditch_ffmpeg_float_dsp_desc", "Avoids quantization noise during EQ & ReplayGain processing"),
    ("ditch_ffmpeg_codecs_list_title", "Lossless & Hi-Res Codec Support"),
    ("ditch_device_caps_refresh", "Re-Probe Hardware"),
    ("ditch_pixelplayer_pick_file", "Select Backup or Playlist (.json / .zip / .m3u)"),
    ("ditch_pixelplayer_import_success", "Imported %1$d playlist(s) with %2$d track(s)"),
    ("ditch_pixelplayer_import_failed", "Could not parse PixelPlayer backup or playlist"),
    ("ditch_pixelplayer_download_missing", "Fetch Missing via Mornye FLAC"),
)


def generate_resources(res_dir: Path, logger: PatchLogger) -> None:
    """Generate XML-validated vector drawables and strings for Part 4."""
    drawable_dir = res_dir / "drawable"
    for name, path_data in OFFLINE_STORAGE_VECTORS.items():
        vector_xml = (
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
        validate_xml_or_raise(vector_xml, f"{name}.xml")
        write_text_idempotent(drawable_dir / f"{name}.xml", vector_xml, logger)

    lines = ['<?xml version="1.0" encoding="utf-8"?>', "<resources>"]
    for key, value in OFFLINE_STORAGE_STRINGS:
        lines.append(f'    <string name="{key}">{escape_android_string(value)}</string>')
    lines.append("</resources>")
    strings_xml = "\n".join(lines) + "\n"
    validate_xml_or_raise(strings_xml, "ditch_offline_storage_strings.xml")
    write_text_idempotent(
        res_dir / "values" / "ditch_offline_storage_strings.xml",
        strings_xml,
        logger,
    )


# ---------------------------------------------------------------------------
# Step 2: Patch AndroidManifest.xml Permissions Safely
# ---------------------------------------------------------------------------


def _qname(local: str, ns: str = ANDROID_NS) -> str:
    return f"{{{ns}}}{local}"


def patch_manifest_permissions(manifest_path: Path, logger: PatchLogger) -> None:
    """
    Ensure `ACCESS_NETWORK_STATE`, `READ_MEDIA_AUDIO` (API 33+), and
    `READ_EXTERNAL_STORAGE` (maxSdkVersion 32) exist in AndroidManifest.xml
    without touching Part 1's `DitchAlias1..3` or `MainActivity` configuration.
    """
    if not manifest_path.exists():
        logger.warn(f"AndroidManifest.xml not found at {manifest_path}; skipping permission check.")
        return

    raw_xml = manifest_path.read_text(encoding="utf-8")
    ET.register_namespace("android", ANDROID_NS)
    ET.register_namespace("tools", TOOLS_NS)
    for prefix, uri in re.findall(r'xmlns:([A-Za-z0-9_]+)="([^"]+)"', raw_xml):
        ET.register_namespace(prefix, uri)

    root = ET.fromstring(raw_xml.encode("utf-8"))
    tree = ET.ElementTree(root)

    existing_perms = {
        elem.get(_qname("name"))
        for elem in root.findall("uses-permission")
    }

    desired_perms: List[Tuple[str, Dict[str, str]]] = [
        ("android.permission.ACCESS_NETWORK_STATE", {}),
        ("android.permission.READ_MEDIA_AUDIO", {}),
        ("android.permission.READ_EXTERNAL_STORAGE", {_qname("maxSdkVersion"): "32"}),
    ]

    modified = False
    for perm_name, extra_attrs in desired_perms:
        if perm_name not in existing_perms:
            attrs = {_qname("name"): perm_name}
            attrs.update(extra_attrs)
            root.insert(0, ET.Element("uses-permission", attrs))
            existing_perms.add(perm_name)
            modified = True

    if not modified:
        logger.record_write(manifest_path, existed=True, changed=False)
        return

    indent_xml_tree(tree)
    serialized = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8") + "\n"
    validate_xml_or_raise(serialized, str(manifest_path))
    write_text_idempotent(manifest_path, serialized, logger)


# ---------------------------------------------------------------------------
# Step 3: Kotlin Modules (Preferences, Storage, Audio Inspector, Importer, UI)
# ---------------------------------------------------------------------------

DITCH_OFFLINE_STORAGE_PREFERENCES_KT = """\
package com.metrolist.music.constants

import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey

/**
 * DataStore preferences for Ditch's One-Tap Online/Offline Mode, Offline Player
 * Engine, FFmpeg Lossless Codecs, and PixelPlayer Imported Playlists.
 *
 * Preserves Meld's Room database (`InternalDatabase` v41) completely untouched.
 */
enum class DitchReplayGainMode(val label: String) {
    OFF("Off"),
    TRACK("Track Gain"),
    ALBUM("Album Gain"),
    SMART("Smart Auto"),
}

enum class DitchCodecPriority(val label: String, val description: String) {
    FFMPEG_FIRST(
        label = "FFmpeg Lossless First",
        description = "Prefer FFmpeg software decoders for FLAC, ALAC, WAV, APE & WavPack",
    ),
    MEDIACODEC_FIRST(
        label = "Android MediaCodec First",
        description = "Use hardware/platform decoders first, falling back to FFmpeg for unsupported codecs",
    ),
    AUTO_HYBRID(
        label = "Auto Hybrid (Recommended)",
        description = "Hardware offload for 16-bit streams; FFmpeg high-precision float for 24-bit/Hi-Res",
    ),
}

enum class DitchResamplerQuality(val label: String) {
    PASSTHROUGH("Bit-Perfect Pass-Through"),
    SINC_HIGH("SoX Sinc High"),
    SINC_ULTRA("SoX Sinc Ultra (99% BW)"),
}

// One-Tap Online / Offline Mode
val DitchOfflineModeKey = booleanPreferencesKey("ditch_offline_mode_enabled")
val DitchAutoOfflineOnNoNetworkKey = booleanPreferencesKey("ditch_auto_offline_no_network")

// Offline Player Settings
val DitchOfflineGaplessKey = booleanPreferencesKey("ditch_offline_gapless")
val DitchOfflineCrossfadeSecKey = intPreferencesKey("ditch_offline_crossfade_sec")
val DitchOfflineReplayGainModeKey = stringPreferencesKey("ditch_offline_replaygain_mode")
val DitchOfflineHighPrecisionPcmKey = booleanPreferencesKey("ditch_offline_high_precision_pcm")
val DitchOfflineUsbDacWakelockKey = booleanPreferencesKey("ditch_offline_usb_dac_wakelock")
val DitchOfflineAutoScanFolderKey = booleanPreferencesKey("ditch_offline_auto_scan_folder")

// FFmpeg Lossless Codec Preferences
val DitchFfmpegPriorityKey = stringPreferencesKey("ditch_ffmpeg_decoder_priority")
val DitchFfmpegResamplerQualityKey = stringPreferencesKey("ditch_ffmpeg_resampler_quality")
val DitchFfmpegFloatDspKey = booleanPreferencesKey("ditch_ffmpeg_float_dsp")
val DitchFfmpegEnabledCodecsKey = stringPreferencesKey("ditch_ffmpeg_enabled_codecs")

// PixelPlayer Imported Playlists JSON Store (Room v41 untouched)
val DitchImportedPlaylistsJsonKey = stringPreferencesKey("ditch_imported_playlists_json")
"""

DITCH_STORAGE_MANAGER_KT = """\
package com.metrolist.music.ditch.storage

import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.Build
import android.provider.DocumentsContract
import androidx.datastore.preferences.core.edit
import com.metrolist.music.constants.DITCH_DEFAULT_PUBLIC_DISPLAY_PATH
import com.metrolist.music.constants.DitchPublicDownloadDisplayPathKey
import com.metrolist.music.constants.DitchPublicDownloadTreeUriKey
import com.metrolist.music.ditch.mornye.MornyeDuplicateFilter
import com.metrolist.music.utils.dataStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withContext
import timber.log.Timber
import java.io.File

data class PublicFolderStats(
    val displayPath: String,
    val treeUriString: String,
    val isCustomSafTree: Boolean,
    val hasPersistedPermission: Boolean,
    val audioFileCount: Int,
    val totalSizeBytes: Long,
)

/**
 * Two-Tier Storage Coordinator for Ditch:
 *   - Tier 1: Hidden Private Streaming Cache (`.nomedia` protected inside app
 *     cache directories so streaming buffers never leak into Android MediaStore).
 *   - Tier 2: Public Download Folder (`ACTION_OPEN_DOCUMENT_TREE` with persisted
 *     read/write SAF URI permissions, defaulting to `/Music/Ditch/`), connected
 *     directly to Part 3's `MornyeLosslessDownloader` and `MornyeDuplicateFilter`.
 */
object DitchStorageManager {

    /**
     * Ensures `.nomedia` markers exist inside app-private streaming cache dirs
     * so Tier 1 streaming buffers remain strictly hidden from system galleries/players.
     */
    suspend fun ensurePrivateCacheHidden(context: Context): Boolean = withContext(Dispatchers.IO) {
        runCatching {
            val dirs = listOfNotNull(
                context.cacheDir,
                context.externalCacheDir,
                File(context.filesDir, "exoplayer"),
            )
            dirs.forEach { dir ->
                if (dir.exists() && dir.isDirectory) {
                    val nomedia = File(dir, ".nomedia")
                    if (!nomedia.exists()) {
                        nomedia.createNewFile()
                    }
                }
            }
            true
        }.getOrDefault(false)
    }

    /**
     * Creates the `ACTION_OPEN_DOCUMENT_TREE` Intent requesting persistable read
     * and write permissions for Tier 2 public lossless downloads.
     */
    fun buildPublicFolderPickerIntent(initialTreeUri: String? = null): Intent =
        Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).apply {
            addFlags(
                Intent.FLAG_GRANT_READ_URI_PERMISSION or
                    Intent.FLAG_GRANT_WRITE_URI_PERMISSION or
                    Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION or
                    Intent.FLAG_GRANT_PREFIX_URI_PERMISSION,
            )
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !initialTreeUri.isNullOrBlank()) {
                runCatching {
                    putExtra(DocumentsContract.EXTRA_INITIAL_URI, Uri.parse(initialTreeUri))
                }
            }
        }

    /**
     * Persists SAF read/write URI permissions and stores the chosen folder in
     * Part 3's `DitchPublicDownloadTreeUriKey` + `DitchPublicDownloadDisplayPathKey`.
     */
    suspend fun persistPublicDownloadTree(
        context: Context,
        treeUri: Uri,
    ): Result<String> = withContext(Dispatchers.IO) {
        runCatching {
            val resolver = context.contentResolver
            val takeFlags = Intent.FLAG_GRANT_READ_URI_PERMISSION or
                Intent.FLAG_GRANT_WRITE_URI_PERMISSION

            val previousUriString = context.dataStore.data.first()[DitchPublicDownloadTreeUriKey]

            resolver.takePersistableUriPermission(treeUri, takeFlags)

            val friendlyPath = formatTreeUriDisplayPath(treeUri)
            context.dataStore.edit { prefs ->
                prefs[DitchPublicDownloadTreeUriKey] = treeUri.toString()
                prefs[DitchPublicDownloadDisplayPathKey] = friendlyPath
            }

            // Release superseded SAF permission cleanly if user switched folders
            if (!previousUriString.isNullOrBlank() && previousUriString != treeUri.toString()) {
                runCatching {
                    resolver.releasePersistableUriPermission(Uri.parse(previousUriString), takeFlags)
                }
            }

            friendlyPath
        }.onFailure { err ->
            Timber.tag("DitchStorage").e(err, "Failed to persist SAF tree URI %s", treeUri)
        }
    }

    /**
     * Clears custom SAF tree selection and reverts Tier 2 downloads to `/Music/Ditch/`.
     */
    suspend fun resetPublicDownloadToDefault(context: Context) = withContext(Dispatchers.IO) {
        val previousUriString = context.dataStore.data.first()[DitchPublicDownloadTreeUriKey]
        if (!previousUriString.isNullOrBlank()) {
            runCatching {
                context.contentResolver.releasePersistableUriPermission(
                    Uri.parse(previousUriString),
                    Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
                )
            }
        }
        context.dataStore.edit { prefs ->
            prefs[DitchPublicDownloadTreeUriKey] = ""
            prefs[DitchPublicDownloadDisplayPathKey] = DITCH_DEFAULT_PUBLIC_DISPLAY_PATH
        }
    }

    fun hasPersistedWritePermission(context: Context, treeUriString: String): Boolean {
        if (treeUriString.isBlank()) return true // Default MediaStore /Music/Ditch/
        return context.contentResolver.persistedUriPermissions.any { perm ->
            perm.uri.toString() == treeUriString && perm.isReadPermission && perm.isWritePermission
        }
    }

    suspend fun inspectPublicFolderStats(
        context: Context,
        treeUriString: String,
        displayPath: String,
    ): PublicFolderStats = withContext(Dispatchers.IO) {
        val entries = MornyeDuplicateFilter.scanTargetFolderAudioEntries(
            context = context,
            treeUriString = treeUriString.takeIf { it.isNotBlank() },
        )
        val totalSize = entries.sumOf { it.sizeBytes.coerceAtLeast(0L) }
        PublicFolderStats(
            displayPath = displayPath.ifBlank { DITCH_DEFAULT_PUBLIC_DISPLAY_PATH },
            treeUriString = treeUriString,
            isCustomSafTree = treeUriString.isNotBlank(),
            hasPersistedPermission = hasPersistedWritePermission(context, treeUriString),
            audioFileCount = entries.size,
            totalSizeBytes = totalSize,
        )
    }

    fun formatTreeUriDisplayPath(treeUri: Uri): String {
        val docId = runCatching { DocumentsContract.getTreeDocumentId(treeUri) }
            .getOrElse { treeUri.lastPathSegment.orEmpty() }
        if (docId.isBlank()) return DITCH_DEFAULT_PUBLIC_DISPLAY_PATH
        return when {
            docId.startsWith("primary:") -> "/" + docId.removePrefix("primary:").trim('/') + "/"
            docId.contains(":") -> {
                val parts = docId.split(":", limit = 2)
                "/${parts[0]}/${parts[1].trim('/')}/"
            }
            else -> "/$docId/"
        }
    }

    fun isNetworkConnected(context: Context): Boolean {
        return runCatching {
            val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
                ?: return true
            val network = cm.activeNetwork ?: return false
            val caps = cm.getNetworkCapabilities(network) ?: return false
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
        }.getOrDefault(true)
    }
}
"""

DITCH_DEVICE_AUDIO_INSPECTOR_KT = """\
package com.metrolist.music.ditch.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioDeviceInfo
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import android.media.MediaCodecList
import android.os.Build
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

data class OutputAudioDeviceReport(
    val id: Int,
    val productName: String,
    val deviceTypeLabel: String,
    val isHiResCapable: Boolean,
    val maxSampleRateHz: Int,
    val supportedSampleRates: List<Int>,
    val supportedEncodings: List<String>,
)

data class CodecDecoderInfo(
    val mimeType: String,
    val displayName: String,
    val decoderNames: List<String>,
    val isHardwareBacked: Boolean,
    val isLossless: Boolean,
)

data class DeviceAudioCapabilitiesReport(
    val deviceModel: String,
    val androidVersionLabel: String,
    val nativeOutputSampleRateHz: Int,
    val nativeFramesPerBuffer: Int,
    val supportsFloatPcm: Boolean,
    val supports24BitPacked: Boolean,
    val supportsFlacOffload: Boolean,
    val ffmpegExtensionDetected: Boolean,
    val ffmpegEngineLabel: String,
    val outputDevices: List<OutputAudioDeviceReport>,
    val audioDecoders: List<CodecDecoderInfo>,
)

/**
 * Probes live Android audio hardware, USB/Bluetooth DAC capabilities, PCM
 * encodings, offload support, MediaCodec decoders, and optional FFmpeg renderer
 * availability via safe reflection.
 */
object DitchDeviceAudioInspector {

    suspend fun inspect(context: Context): DeviceAudioCapabilitiesReport = withContext(Dispatchers.IO) {
        val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager

        val nativeSr = audioManager.getProperty(AudioManager.PROPERTY_OUTPUT_SAMPLE_RATE)
            ?.toIntOrNull()
            ?: runCatching { AudioTrack.getNativeOutputSampleRate(AudioManager.STREAM_MUSIC) }
                .getOrDefault(48_000)
        val nativeFrames = audioManager.getProperty(AudioManager.PROPERTY_OUTPUT_FRAMES_PER_BUFFER)
            ?.toIntOrNull()
            ?: 256

        val devices = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            audioManager.getDevices(AudioManager.GET_DEVICES_OUTPUTS).map { dev ->
                val rates = dev.sampleRates.sorted()
                val maxSr = rates.maxOrNull() ?: nativeSr
                val encodings = dev.encodings.map { encodingToLabel(it) }.distinct()
                val isHiRes = maxSr >= 96_000 ||
                    encodings.any { it.contains("24-bit") || it.contains("32-bit") || it.contains("Float") }
                OutputAudioDeviceReport(
                    id = dev.id,
                    productName = dev.productName?.toString().orEmpty().ifBlank { typeToLabel(dev.type) },
                    deviceTypeLabel = typeToLabel(dev.type),
                    isHiResCapable = isHiRes,
                    maxSampleRateHz = maxSr,
                    supportedSampleRates = rates,
                    supportedEncodings = encodings,
                )
            }
        } else {
            emptyList()
        }

        val supportsFlacOffload = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            runCatching {
                val fmt = AudioFormat.Builder()
                    .setEncoding(AudioFormat.ENCODING_MP3)
                    .setSampleRate(48_000)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
                    .build()
                val attrs = AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                    .build()
                AudioManager.isOffloadedPlaybackSupported(fmt, attrs)
            }.getOrDefault(false)
        } else {
            false
        }

        val (ffmpegFound, ffmpegLabel) = detectFfmpegExtension()
        val decoders = inspectMediaCodecs()

        DeviceAudioCapabilitiesReport(
            deviceModel = "${Build.MANUFACTURER} ${Build.MODEL}".trim(),
            androidVersionLabel = "Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})",
            nativeOutputSampleRateHz = nativeSr,
            nativeFramesPerBuffer = nativeFrames,
            supportsFloatPcm = Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP,
            supports24BitPacked = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S,
            supportsFlacOffload = supportsFlacOffload,
            ffmpegExtensionDetected = ffmpegFound,
            ffmpegEngineLabel = ffmpegLabel,
            outputDevices = devices,
            audioDecoders = decoders,
        )
    }

    private fun detectFfmpegExtension(): Pair<Boolean, String> {
        val candidates = listOf(
            "androidx.media3.decoder.ffmpeg.FfmpegAudioRenderer" to "Media3 FFmpeg Native Renderer",
            "io.github.anilbeesetti.nextlib.media3ext.ffdecoder.NextRenderersFactory" to "NextLib FFmpeg Audio Extension",
            "com.google.android.exoplayer2.ext.ffmpeg.FfmpegAudioRenderer" to "ExoPlayer FFmpeg Renderer",
        )
        for ((className, label) in candidates) {
            val present = runCatching { Class.forName(className); true }.getOrDefault(false)
            if (present) return true to label
        }
        return false to "Android Platform MediaCodec + Ditch Software FLAC Pipeline"
    }

    private fun inspectMediaCodecs(): List<CodecDecoderInfo> {
        val trackedMimes = listOf(
            Triple("audio/flac", "FLAC (Free Lossless Audio Codec)", true),
            Triple("audio/raw", "WAV / Uncompressed PCM", true),
            Triple("audio/alac", "ALAC (Apple Lossless)", true),
            Triple("audio/opus", "Opus", false),
            Triple("audio/vorbis", "Ogg Vorbis", false),
            Triple("audio/mp4a-latm", "AAC / M4A", false),
            Triple("audio/mpeg", "MP3", false),
        )

        val codecInfos = runCatching {
            MediaCodecList(MediaCodecList.ALL_CODECS).codecInfos.toList()
        }.getOrDefault(emptyList())

        return trackedMimes.map { (mime, display, isLossless) ->
            val matching = codecInfos.filter { info ->
                !info.isEncoder && info.supportedTypes.any { it.equals(mime, ignoreCase = true) }
            }
            val names = matching.map { it.name }.distinct()
            val hasHw = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                matching.any { it.isHardwareAccelerated }
            } else {
                matching.any { !it.name.startsWith("OMX.google.", true) && !it.name.startsWith("c2.android.", true) }
            }
            CodecDecoderInfo(
                mimeType = mime,
                displayName = display,
                decoderNames = names,
                isHardwareBacked = hasHw,
                isLossless = isLossless,
            )
        }
    }

    private fun encodingToLabel(enc: Int): String = when {
        enc == AudioFormat.ENCODING_PCM_16BIT -> "16-bit PCM"
        enc == AudioFormat.ENCODING_PCM_FLOAT -> "32-bit Float"
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && enc == AudioFormat.ENCODING_PCM_24BIT_PACKED -> "24-bit Packed"
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && enc == AudioFormat.ENCODING_PCM_32BIT -> "32-bit PCM"
        enc == AudioFormat.ENCODING_MP3 -> "MP3 Offload"
        enc == AudioFormat.ENCODING_AAC_LC -> "AAC-LC"
        else -> "PCM #$enc"
    }

    private fun typeToLabel(type: Int): String = when (type) {
        AudioDeviceInfo.TYPE_BUILTIN_SPEAKER -> "Built-in Speaker"
        AudioDeviceInfo.TYPE_BUILTIN_EARPIECE -> "Earpiece"
        AudioDeviceInfo.TYPE_WIRED_HEADSET -> "Wired Headset (3.5mm)"
        AudioDeviceInfo.TYPE_WIRED_HEADPHONES -> "Wired Headphones"
        AudioDeviceInfo.TYPE_USB_DEVICE, AudioDeviceInfo.TYPE_USB_HEADSET, AudioDeviceInfo.TYPE_USB_ACCESSORY -> "USB Audio / External DAC"
        AudioDeviceInfo.TYPE_BLUETOOTH_A2DP -> "Bluetooth A2DP"
        AudioDeviceInfo.TYPE_BLUETOOTH_SCO -> "Bluetooth SCO"
        AudioDeviceInfo.TYPE_HDMI, AudioDeviceInfo.TYPE_HDMI_ARC -> "HDMI Audio"
        else -> if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && type == AudioDeviceInfo.TYPE_BLE_HEADSET) {
            "Bluetooth LE Audio"
        } else {
            "Audio Output #$type"
        }
    }
}
"""

PIXELPLAYER_IMPORTER_KT = """\
package com.metrolist.music.ditch.pixelplayer

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import androidx.datastore.preferences.core.edit
import com.metrolist.music.constants.DitchImportedPlaylistsJsonKey
import com.metrolist.music.constants.DitchPublicDownloadTreeUriKey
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
import java.io.BufferedInputStream
import java.nio.charset.StandardCharsets
import java.util.UUID
import java.util.zip.ZipInputStream

data class ImportedPixelTrack(
    val id: String,
    val title: String,
    val artist: String,
    val album: String = "",
    val matchedLocalUri: String? = null,
    val matchedFileName: String? = null,
)

data class ImportedPixelPlaylist(
    val id: String,
    val name: String,
    val sourceFormat: String,
    val importedAtMs: Long,
    val tracks: List<ImportedPixelTrack>,
) {
    val matchedCount: Int get() = tracks.count { !it.matchedLocalUri.isNullOrBlank() }
    val missingCount: Int get() = tracks.size - matchedCount
}

data class PixelPlayerImportResult(
    val importedPlaylists: List<ImportedPixelPlaylist>,
    val totalTracks: Int,
    val matchedLocalTracks: Int,
)

/**
 * Imports PixelPlayer backups (`.json` or `.zip` archives) and standard
 * `.m3u`/`.m3u8` playlists cleanly into DataStore (`DitchImportedPlaylistsJsonKey`),
 * matching tracks against local files in Tier 2 public storage without touching
 * Meld's Room database (`InternalDatabase` v41).
 */
object PixelPlayerImporter {

    fun observeImportedPlaylists(context: Context): Flow<List<ImportedPixelPlaylist>> =
        context.dataStore.data.map { prefs ->
            parseStoredPlaylists(prefs[DitchImportedPlaylistsJsonKey])
        }

    suspend fun getImportedPlaylists(context: Context): List<ImportedPixelPlaylist> {
        val raw = context.dataStore.data.first()[DitchImportedPlaylistsJsonKey]
        return parseStoredPlaylists(raw)
    }

    suspend fun deleteImportedPlaylist(context: Context, playlistId: String) {
        val updated = getImportedPlaylists(context).filterNot { it.id == playlistId }
        saveStoredPlaylists(context, updated)
    }

    suspend fun importFromUri(
        context: Context,
        uri: Uri,
    ): Result<PixelPlayerImportResult> = withContext(Dispatchers.IO) {
        runCatching {
            val fileName = resolveFileName(context, uri)
            val prefs = context.dataStore.data.first()
            val localEntries = MornyeDuplicateFilter.scanTargetFolderAudioEntries(
                context = context,
                treeUriString = prefs[DitchPublicDownloadTreeUriKey],
            )

            val rawBytes = context.contentResolver.openInputStream(uri)?.use { stream ->
                BufferedInputStream(stream).readBytes()
            } ?: throw IllegalStateException("Cannot read selected backup file.")

            val parsedRawPlaylists: List<Triple<String, String, List<ImportedPixelTrack>>> = when {
                isZipBytes(rawBytes) || fileName.endsWith(".zip", ignoreCase = true) -> {
                    parsePixelPlayerZip(rawBytes, fileName)
                }
                fileName.endsWith(".m3u", ignoreCase = true) ||
                    fileName.endsWith(".m3u8", ignoreCase = true) -> {
                    val text = rawBytes.toString(StandardCharsets.UTF_8)
                    val tracks = parseM3uText(text)
                    listOf(Triple(fileName.substringBeforeLast('.'), "M3U Playlist", tracks))
                }
                else -> {
                    val text = rawBytes.toString(StandardCharsets.UTF_8).trim()
                    if (text.startsWith("{") || text.startsWith("[")) {
                        parsePixelPlayerJson(text, fileName)
                    } else {
                        val tracks = parseM3uText(text)
                        listOf(Triple(fileName.substringBeforeLast('.'), "Playlist Text", tracks))
                    }
                }
            }

            val now = System.currentTimeMillis()
            val matchedPlaylists = parsedRawPlaylists
                .filter { it.third.isNotEmpty() }
                .map { (plName, srcFormat, rawTracks) ->
                    val resolvedTracks = rawTracks.map { tr -> matchTrackToLocal(tr, localEntries) }
                    ImportedPixelPlaylist(
                        id = "px_${UUID.randomUUID().toString().take(8)}",
                        name = plName.ifBlank { "PixelPlayer Playlist" },
                        sourceFormat = srcFormat,
                        importedAtMs = now,
                        tracks = resolvedTracks,
                    )
                }

            if (matchedPlaylists.isEmpty()) {
                throw IllegalStateException("No playable playlists or tracks found in $fileName.")
            }

            val existing = getImportedPlaylists(context)
            saveStoredPlaylists(context, matchedPlaylists + existing)

            val totalTracks = matchedPlaylists.sumOf { it.tracks.size }
            val matchedLocal = matchedPlaylists.sumOf { it.matchedCount }
            PixelPlayerImportResult(
                importedPlaylists = matchedPlaylists,
                totalTracks = totalTracks,
                matchedLocalTracks = matchedLocal,
            )
        }.onFailure { err ->
            Timber.tag("PixelPlayerImport").e(err, "Import failed for %s", uri)
        }
    }

    private fun isZipBytes(bytes: ByteArray): Boolean =
        bytes.size >= 4 && bytes[0] == 0x50.toByte() && bytes[1] == 0x4B.toByte()

    private fun parsePixelPlayerZip(
        bytes: ByteArray,
        fallbackName: String,
    ): List<Triple<String, String, List<ImportedPixelTrack>>> {
        val out = mutableListOf<Triple<String, String, List<ImportedPixelTrack>>>()
        ZipInputStream(bytes.inputStream()).use { zis ->
            var entry = zis.nextEntry
            while (entry != null) {
                if (!entry.isDirectory) {
                    val ename = entry.name.substringAfterLast('/')
                    when {
                        ename.endsWith(".json", ignoreCase = true) -> {
                            val text = zis.readBytes().toString(StandardCharsets.UTF_8).trim()
                            if (text.startsWith("{") || text.startsWith("[")) {
                                out.addAll(parsePixelPlayerJson(text, ename))
                            }
                        }
                        ename.endsWith(".m3u", ignoreCase = true) ||
                            ename.endsWith(".m3u8", ignoreCase = true) -> {
                            val text = zis.readBytes().toString(StandardCharsets.UTF_8)
                            val tracks = parseM3uText(text)
                            if (tracks.isNotEmpty()) {
                                out.add(
                                    Triple(
                                        ename.substringBeforeLast('.').ifBlank { fallbackName },
                                        "PixelPlayer ZIP (M3U)",
                                        tracks,
                                    ),
                                )
                            }
                        }
                    }
                }
                zis.closeEntry()
                entry = zis.nextEntry
            }
        }
        return out
    }

    private fun parsePixelPlayerJson(
        jsonText: String,
        fallbackName: String,
    ): List<Triple<String, String, List<ImportedPixelTrack>>> {
        val out = mutableListOf<Triple<String, String, List<ImportedPixelTrack>>>()
        if (jsonText.startsWith("[")) {
            val arr = JSONArray(jsonText)
            val tracks = extractTracksFromArray(arr)
            if (tracks.isNotEmpty()) {
                out.add(Triple(fallbackName.substringBeforeLast('.'), "PixelPlayer JSON", tracks))
            }
            return out
        }

        val root = JSONObject(jsonText)
        val playlistsArr = root.optJSONArray("playlists")
            ?: root.optJSONArray("localPlaylists")
            ?: root.optJSONArray("customPlaylists")

        if (playlistsArr != null) {
            for (i in 0 until playlistsArr.length()) {
                val obj = playlistsArr.optJSONObject(i) ?: continue
                val name = obj.optString("name")
                    .ifBlank { obj.optString("title") }
                    .ifBlank { "PixelPlayer Playlist ${i + 1}" }
                val tracksArr = obj.optJSONArray("songs")
                    ?: obj.optJSONArray("tracks")
                    ?: obj.optJSONArray("items")
                    ?: JSONArray()
                val tracks = extractTracksFromArray(tracksArr)
                if (tracks.isNotEmpty()) {
                    out.add(Triple(name, "PixelPlayer Backup", tracks))
                }
            }
        }

        val favoritesArr = root.optJSONArray("favorites")
            ?: root.optJSONArray("likedSongs")
            ?: root.optJSONArray("tracks")
            ?: root.optJSONArray("songs")
        if (favoritesArr != null) {
            val favTracks = extractTracksFromArray(favoritesArr)
            if (favTracks.isNotEmpty()) {
                val title = root.optString("name")
                    .ifBlank { root.optString("title") }
                    .ifBlank { "PixelPlayer Favorites" }
                out.add(Triple(title, "PixelPlayer Backup", favTracks))
            }
        }

        return out
    }

    private fun extractTracksFromArray(array: JSONArray): List<ImportedPixelTrack> {
        val result = mutableListOf<ImportedPixelTrack>()
        for (i in 0 until array.length()) {
            val item = array.opt(i)
            when (item) {
                is JSONObject -> {
                    val title = item.optString("title")
                        .ifBlank { item.optString("name") }
                        .ifBlank { item.optString("displayName").substringBeforeLast('.') }
                    val artist = item.optString("artist")
                        .ifBlank { item.optString("artistName") }
                        .ifBlank { item.optString("artists") }
                    val album = item.optString("album").ifBlank { item.optString("albumName") }
                    val id = item.optString("id").ifBlank { "pxt_${UUID.randomUUID().toString().take(8)}" }
                    if (title.isNotBlank()) {
                        result.add(ImportedPixelTrack(id = id, title = title, artist = artist, album = album))
                    }
                }
                is String -> {
                    val clean = item.substringAfterLast('/').substringBeforeLast('.').trim()
                    if (clean.isNotBlank()) {
                        val (artist, title) = splitArtistTitle(clean)
                        result.add(
                            ImportedPixelTrack(
                                id = "pxt_${UUID.randomUUID().toString().take(8)}",
                                title = title,
                                artist = artist,
                            ),
                        )
                    }
                }
            }
        }
        return result
    }

    private fun parseM3uText(text: String): List<ImportedPixelTrack> {
        val tracks = mutableListOf<ImportedPixelTrack>()
        var pendingMeta: Pair<String, String>? = null

        text.lineSequence().forEach { rawLine ->
            val line = rawLine.trim()
            if (line.isBlank()) return@forEach
            if (line.startsWith("#EXTINF:", ignoreCase = true)) {
                val label = line.substringAfter(',', "").trim()
                if (label.isNotBlank()) {
                    pendingMeta = splitArtistTitle(label)
                }
            } else if (!line.startsWith("#")) {
                val baseName = line.substringAfterLast('/').substringAfterLast('\\').substringBeforeLast('.')
                val (artist, title) = pendingMeta ?: splitArtistTitle(baseName)
                if (title.isNotBlank()) {
                    tracks.add(
                        ImportedPixelTrack(
                            id = "m3u_${UUID.randomUUID().toString().take(8)}",
                            title = title,
                            artist = artist,
                        ),
                    )
                }
                pendingMeta = null
            }
        }
        return tracks
    }

    private fun splitArtistTitle(raw: String): Pair<String, String> {
        val idx = raw.indexOf(" - ")
        return if (idx > 0) {
            raw.substring(0, idx).trim() to raw.substring(idx + 3).trim()
        } else {
            "" to raw.trim()
        }
    }

    private fun matchTrackToLocal(
        track: ImportedPixelTrack,
        localEntries: List<PublicFolderAudioEntry>,
    ): ImportedPixelTrack {
        val normTitle = MornyeDuplicateFilter.normalizeKey(track.title)
        val normArtist = MornyeDuplicateFilter.normalizeKey(track.artist)
        val normCombined = MornyeDuplicateFilter.normalizeKey("${track.artist} ${track.title}")

        val matched = localEntries.firstOrNull { entry ->
            val fileNorm = MornyeDuplicateFilter.normalizeKey(entry.displayName)
            val tagTitleNorm = MornyeDuplicateFilter.normalizeKey(entry.titleTag)
            val tagArtistNorm = MornyeDuplicateFilter.normalizeKey(entry.artistTag)
            (normCombined.length >= 5 && fileNorm == normCombined) ||
                (normTitle.length >= 3 && tagTitleNorm == normTitle && (normArtist.isBlank() || tagArtistNorm.contains(normArtist))) ||
                (normTitle.length >= 4 && fileNorm.contains(normTitle) && (normArtist.length < 3 || fileNorm.contains(normArtist)))
        }

        return if (matched != null) {
            track.copy(
                matchedLocalUri = matched.uri.toString(),
                matchedFileName = matched.displayName,
            )
        } else {
            track
        }
    }

    private fun resolveFileName(context: Context, uri: Uri): String {
        var name = uri.lastPathSegment?.substringAfterLast('/') ?: "pixelplayer_backup.json"
        runCatching {
            context.contentResolver.query(
                uri,
                arrayOf(OpenableColumns.DISPLAY_NAME),
                null,
                null,
                null,
            )?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    if (idx >= 0 && !cursor.isNull(idx)) {
                        name = cursor.getString(idx)
                    }
                }
            }
        }
        return name
    }

    private suspend fun saveStoredPlaylists(
        context: Context,
        playlists: List<ImportedPixelPlaylist>,
    ) {
        val arr = JSONArray()
        playlists.forEach { pl ->
            val trArr = JSONArray()
            pl.tracks.forEach { tr ->
                trArr.put(
                    JSONObject()
                        .put("id", tr.id)
                        .put("title", tr.title)
                        .put("artist", tr.artist)
                        .put("album", tr.album)
                        .put("matchedLocalUri", tr.matchedLocalUri ?: "")
                        .put("matchedFileName", tr.matchedFileName ?: ""),
                )
            }
            arr.put(
                JSONObject()
                    .put("id", pl.id)
                    .put("name", pl.name)
                    .put("sourceFormat", pl.sourceFormat)
                    .put("importedAtMs", pl.importedAtMs)
                    .put("tracks", trArr),
            )
        }
        context.dataStore.edit { prefs ->
            prefs[DitchImportedPlaylistsJsonKey] = arr.toString()
        }
    }

    private fun parseStoredPlaylists(raw: String?): List<ImportedPixelPlaylist> {
        if (raw.isNullOrBlank()) return emptyList()
        return runCatching {
            val arr = JSONArray(raw)
            val result = ArrayList<ImportedPixelPlaylist>(arr.length())
            for (i in 0 until arr.length()) {
                val obj = arr.optJSONObject(i) ?: continue
                val trArr = obj.optJSONArray("tracks") ?: JSONArray()
                val tracks = ArrayList<ImportedPixelTrack>(trArr.length())
                for (j in 0 until trArr.length()) {
                    val t = trArr.optJSONObject(j) ?: continue
                    tracks.add(
                        ImportedPixelTrack(
                            id = t.optString("id", "tr_$j"),
                            title = t.optString("title", ""),
                            artist = t.optString("artist", ""),
                            album = t.optString("album", ""),
                            matchedLocalUri = t.optString("matchedLocalUri").takeIf { it.isNotBlank() },
                            matchedFileName = t.optString("matchedFileName").takeIf { it.isNotBlank() },
                        ),
                    )
                }
                result.add(
                    ImportedPixelPlaylist(
                        id = obj.optString("id", "pl_$i"),
                        name = obj.optString("name", "Imported Playlist"),
                        sourceFormat = obj.optString("sourceFormat", "PixelPlayer"),
                        importedAtMs = obj.optLong("importedAtMs", 0L),
                        tracks = tracks,
                    ),
                )
            }
            result
        }.getOrDefault(emptyList())
    }
}
"""

DITCH_OFFLINE_MODE_BAR_KT = """\
package com.metrolist.music.ui.component

import android.app.Activity
import android.text.format.Formatter
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.metrolist.music.R
import com.metrolist.music.constants.DITCH_DEFAULT_PUBLIC_DISPLAY_PATH
import com.metrolist.music.constants.DitchPublicDownloadDisplayPathKey
import com.metrolist.music.constants.DitchPublicDownloadTreeUriKey
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.ditch.storage.DitchStorageManager
import com.metrolist.music.ditch.storage.PublicFolderStats
import com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine
import com.metrolist.music.ui.ditch.glass.MornyeAccentBlue
import com.metrolist.music.ui.ditch.glass.MornyeLiquidGlassSurface
import com.metrolist.music.utils.rememberPreference
import kotlinx.coroutines.launch

/**
 * Global CompositionLocals for Ditch's One-Tap Online / Offline Mode.
 */
val LocalDitchOfflineMode = compositionLocalOf { false }
val LocalDitchOfflineToggle = compositionLocalOf<() -> Unit> { {} }

/**
 * Compact One-Tap Online / Offline Mode pill rendered in BOTH Material You's
 * TopAppBar and Mornye Liquid Glass's MornyeGlassHomeTopBar.
 */
@Composable
fun DitchOfflineModeTogglePill(
    useLiquidGlass: Boolean,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val isOffline = LocalDitchOfflineMode.current
    val onToggle = LocalDitchOfflineToggle.current

    val scale by animateFloatAsState(
        targetValue = if (isOffline) 1.03f else 1f,
        animationSpec = spring(
            dampingRatio = Spring.DampingRatioMediumBouncy,
            stiffness = Spring.StiffnessMediumLow,
        ),
        label = "ditchOfflinePillScale",
    )

    val handleToggle: () -> Unit = {
        val nextOffline = !isOffline
        onToggle()
        Toast.makeText(
            context,
            if (nextOffline) R.string.ditch_mode_switched_offline else R.string.ditch_mode_switched_online,
            Toast.LENGTH_SHORT,
        ).show()
    }

    val iconRes = if (isOffline) R.drawable.ic_ditch_offline else R.drawable.ic_ditch_online
    val labelRes = if (isOffline) R.string.ditch_mode_offline else R.string.ditch_mode_online

    if (useLiquidGlass) {
        val accentTint = if (isOffline) Color(0xFFFFA726) else MornyeAccentBlue
        MornyeLiquidGlassSurface(
            modifier = modifier
                .height(38.dp)
                .graphicsLayer {
                    scaleX = scale
                    scaleY = scale
                },
            shape = RoundedCornerShape(19.dp),
            tintColor = if (isOffline) Color(0xFF281C10) else Color(0xFF141820),
            accentTint = accentTint,
            onClick = handleToggle,
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 11.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(5.dp),
            ) {
                Icon(
                    painter = painterResource(id = iconRes),
                    contentDescription = stringResource(id = labelRes),
                    tint = if (isOffline) Color(0xFFFFCC80) else MornyeAccentBlue,
                    modifier = Modifier.size(16.dp),
                )
                Text(
                    text = stringResource(id = labelRes),
                    color = Color.White,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                )
            }
        }
    } else {
        val bgColor by animateColorAsState(
            targetValue = if (isOffline) {
                MaterialTheme.colorScheme.tertiaryContainer
            } else {
                MaterialTheme.colorScheme.secondaryContainer
            },
            label = "ditchOfflineM3Bg",
        )
        val contentColor by animateColorAsState(
            targetValue = if (isOffline) {
                MaterialTheme.colorScheme.onTertiaryContainer
            } else {
                MaterialTheme.colorScheme.onSecondaryContainer
            },
            label = "ditchOfflineM3Fg",
        )
        Surface(
            modifier = modifier
                .padding(end = 4.dp)
                .graphicsLayer {
                    scaleX = scale
                    scaleY = scale
                }
                .clip(RoundedCornerShape(18.dp))
                .clickable(onClick = handleToggle),
            shape = RoundedCornerShape(18.dp),
            color = bgColor,
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(5.dp),
            ) {
                Icon(
                    painter = painterResource(id = iconRes),
                    contentDescription = stringResource(id = labelRes),
                    tint = contentColor,
                    modifier = Modifier.size(16.dp),
                )
                Text(
                    text = stringResource(id = labelRes),
                    color = contentColor,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                )
            }
        }
    }
}

/**
 * Two-Tier Storage section embedded directly inside `StorageSettings.kt`:
 *   - Tier 1: Hidden Private Streaming Cache (`.nomedia` isolated)
 *   - Tier 2: Public Download Folder (`ACTION_OPEN_DOCUMENT_TREE` picker,
 *     default `/Music/Ditch/`, persisted SAF permissions, wired directly to
 *     Part 3's Mornye lossless downloader).
 */
@Composable
fun DitchTwoTierStorageSection(
    privateCacheSizeBytes: Long,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val isGlass = LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS

    val publicTreeUri by rememberPreference(DitchPublicDownloadTreeUriKey, defaultValue = "")
    val publicDisplayPath by rememberPreference(
        DitchPublicDownloadDisplayPathKey,
        defaultValue = DITCH_DEFAULT_PUBLIC_DISPLAY_PATH,
    )

    var folderStats by remember { mutableStateOf<PublicFolderStats?>(null) }
    var privateHiddenReady by remember { mutableStateOf(true) }

    LaunchedEffect(publicTreeUri, publicDisplayPath) {
        privateHiddenReady = DitchStorageManager.ensurePrivateCacheHidden(context)
        folderStats = DitchStorageManager.inspectPublicFolderStats(
            context = context,
            treeUriString = publicTreeUri,
            displayPath = publicDisplayPath,
        )
    }

    val folderPickerLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.StartActivityForResult(),
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            val treeUri = result.data?.data
            if (treeUri != null) {
                scope.launch {
                    DitchStorageManager.persistPublicDownloadTree(context, treeUri)
                        .onSuccess { newPath ->
                            folderStats = DitchStorageManager.inspectPublicFolderStats(
                                context = context,
                                treeUriString = treeUri.toString(),
                                displayPath = newPath,
                            )
                            Toast.makeText(
                                context,
                                R.string.ditch_tier2_folder_updated,
                                Toast.LENGTH_SHORT,
                            ).show()
                        }
                }
            }
        }
    }

    val primaryText = if (isGlass) Color.White else MaterialTheme.colorScheme.onSurface
    val secondaryText = if (isGlass) {
        Color.White.copy(alpha = 0.72f)
    } else {
        MaterialTheme.colorScheme.onSurfaceVariant
    }
    val cardColor = if (isGlass) {
        Color.White.copy(alpha = 0.08f)
    } else {
        MaterialTheme.colorScheme.surfaceContainerHigh
    }
    val cardBorder = if (isGlass) {
        BorderStroke(
            1.dp,
            Brush.linearGradient(
                listOf(Color.White.copy(alpha = 0.28f), Color.White.copy(alpha = 0.07f)),
            ),
        )
    } else {
        null
    }

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(22.dp),
        color = cardColor,
        border = cardBorder,
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Icon(
                    painter = painterResource(id = R.drawable.ic_ditch_storage_tier),
                    contentDescription = null,
                    tint = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                    modifier = Modifier.size(20.dp),
                )
                Text(
                    text = stringResource(R.string.ditch_two_tier_section_title),
                    color = primaryText,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
            }

            Spacer(modifier = Modifier.height(12.dp))

            // Tier 1: Hidden Private Streaming Cache
            Text(
                text = stringResource(R.string.ditch_tier1_title),
                color = primaryText,
                fontWeight = FontWeight.SemiBold,
                fontSize = 14.sp,
            )
            Spacer(modifier = Modifier.height(2.dp))
            Text(
                text = stringResource(R.string.ditch_tier1_desc),
                color = secondaryText,
                style = MaterialTheme.typography.bodySmall,
            )
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = "Private buffer size: ${Formatter.formatShortFileSize(context, privateCacheSizeBytes)} • " +
                    if (privateHiddenReady) ".nomedia Active" else "Private App Storage",
                color = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                style = MaterialTheme.typography.labelMedium,
            )

            Spacer(modifier = Modifier.height(14.dp))

            // Tier 2: Public Download Folder
            Text(
                text = stringResource(R.string.ditch_tier2_title),
                color = primaryText,
                fontWeight = FontWeight.SemiBold,
                fontSize = 14.sp,
            )
            Spacer(modifier = Modifier.height(2.dp))
            Text(
                text = stringResource(R.string.ditch_tier2_desc),
                color = secondaryText,
                style = MaterialTheme.typography.bodySmall,
            )
            Spacer(modifier = Modifier.height(6.dp))

            val stats = folderStats
            Text(
                text = "Folder: ${stats?.displayPath ?: publicDisplayPath}",
                color = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                fontWeight = FontWeight.SemiBold,
                fontSize = 13.5.sp,
            )
            if (stats != null) {
                Text(
                    text = "${stats.audioFileCount} lossless/local files (${Formatter.formatShortFileSize(context, stats.totalSizeBytes)})" +
                        if (stats.isCustomSafTree) {
                            if (stats.hasPersistedPermission) " • SAF Persisted" else " • Re-select to grant access"
                        } else {
                            " • Default Public Music"
                        },
                    color = secondaryText,
                    style = MaterialTheme.typography.bodySmall,
                )
            }

            Spacer(modifier = Modifier.height(12.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Button(
                    onClick = {
                        val intent = DitchStorageManager.buildPublicFolderPickerIntent(publicTreeUri)
                        folderPickerLauncher.launch(intent)
                    },
                    shape = RoundedCornerShape(16.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(
                        painter = painterResource(id = R.drawable.ic_ditch_folder),
                        contentDescription = null,
                        modifier = Modifier.size(16.dp),
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text(
                        text = stringResource(R.string.ditch_tier2_choose_folder),
                        fontSize = 12.5.sp,
                        maxLines = 1,
                    )
                }

                if (publicTreeUri.isNotBlank()) {
                    OutlinedButton(
                        onClick = {
                            scope.launch {
                                DitchStorageManager.resetPublicDownloadToDefault(context)
                                folderStats = DitchStorageManager.inspectPublicFolderStats(
                                    context = context,
                                    treeUriString = "",
                                    displayPath = DITCH_DEFAULT_PUBLIC_DISPLAY_PATH,
                                )
                                Toast.makeText(
                                    context,
                                    R.string.ditch_tier2_folder_reset,
                                    Toast.LENGTH_SHORT,
                                ).show()
                            }
                        },
                        shape = RoundedCornerShape(16.dp),
                    ) {
                        Text(
                            text = "Reset",
                            fontSize = 12.5.sp,
                        )
                    }
                }
            }
        }
    }
}
"""

DITCH_OFFLINE_HOME_SCREEN_KT = """\
package com.metrolist.music.ui.screens.ditch

import android.net.Uri
import android.text.format.Formatter
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata as Media3Metadata
import androidx.navigation.NavController
import com.metrolist.music.LocalDatabase
import com.metrolist.music.LocalPlayerAwareWindowInsets
import com.metrolist.music.LocalPlayerConnection
import com.metrolist.music.R
import com.metrolist.music.constants.DITCH_DEFAULT_PUBLIC_DISPLAY_PATH
import com.metrolist.music.constants.DitchPublicDownloadDisplayPathKey
import com.metrolist.music.constants.DitchPublicDownloadTreeUriKey
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.ditch.mornye.MornyeDuplicateFilter
import com.metrolist.music.ditch.mornye.PublicFolderAudioEntry
import com.metrolist.music.ditch.pixelplayer.PixelPlayerImporter
import com.metrolist.music.extensions.toMediaItem
import com.metrolist.music.playback.PlayerConnection
import com.metrolist.music.playback.queues.ListQueue
import com.metrolist.music.ui.component.DitchAudioQualityBadge
import com.metrolist.music.ui.component.LocalDitchOfflineToggle
import com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine
import com.metrolist.music.ui.ditch.glass.MornyeAccentBlue
import com.metrolist.music.ui.ditch.glass.MornyeEditorialHeader
import com.metrolist.music.ui.ditch.glass.MornyeGlassPlayShuffleRow
import com.metrolist.music.utils.rememberPreference
import kotlinx.coroutines.launch

/**
 * Clean Offline Home screen displayed when One-Tap Offline Mode is active.
 * Hides online YouTube feeds completely and renders local public-folder FLACs,
 * Room downloaded songs, and imported PixelPlayer playlists cleanly.
 */
@Composable
fun DitchOfflineHomeScreen(
    navController: NavController,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val database = LocalDatabase.current
    val playerConnection = LocalPlayerConnection.current
    val onToggleOffline = LocalDitchOfflineToggle.current
    val isGlass = LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS

    val publicTreeUri by rememberPreference(DitchPublicDownloadTreeUriKey, defaultValue = "")
    val publicDisplayPath by rememberPreference(
        DitchPublicDownloadDisplayPathKey,
        defaultValue = DITCH_DEFAULT_PUBLIC_DISPLAY_PATH,
    )

    var localEntries by remember { mutableStateOf<List<PublicFolderAudioEntry>>(emptyList()) }
    val roomDownloadedSongs by remember(database) {
        database.downloadedSongsByNameAsc()
    }.collectAsStateWithLifecycle(initialValue = emptyList())
    val importedPlaylists by remember(context) {
        PixelPlayerImporter.observeImportedPlaylists(context)
    }.collectAsStateWithLifecycle(initialValue = emptyList())

    LaunchedEffect(publicTreeUri) {
        localEntries = MornyeDuplicateFilter.scanTargetFolderAudioEntries(
            context = context,
            treeUriString = publicTreeUri.takeIf { it.isNotBlank() },
        )
    }

    val primaryText = if (isGlass) Color.White else MaterialTheme.colorScheme.onSurface
    val secondaryText = if (isGlass) {
        Color.White.copy(alpha = 0.72f)
    } else {
        MaterialTheme.colorScheme.onSurfaceVariant
    }

    val insetsPadding = LocalPlayerAwareWindowInsets.current
        .only(WindowInsetsSides.Horizontal + WindowInsetsSides.Top + WindowInsetsSides.Bottom)
        .asPaddingValues()

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(
            start = 16.dp,
            end = 16.dp,
            top = insetsPadding.calculateTopPadding() + 10.dp,
            bottom = insetsPadding.calculateBottomPadding() + 28.dp,
        ),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        // Offline Status & Controls Card
        item(key = "offline_banner") {
            DitchAdaptiveCard(isGlass = isGlass) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Icon(
                        painter = painterResource(id = R.drawable.ic_ditch_offline),
                        contentDescription = null,
                        tint = Color(0xFFFFB74D),
                        modifier = Modifier.size(20.dp),
                    )
                    if (isGlass) {
                        MornyeEditorialHeader(
                            text = stringResource(R.string.ditch_offline_home_title),
                            fontSize = 20.sp,
                        )
                    } else {
                        Text(
                            text = stringResource(R.string.ditch_offline_home_title),
                            color = primaryText,
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                        )
                    }
                }
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = stringResource(R.string.ditch_offline_home_subtitle),
                    color = secondaryText,
                    style = MaterialTheme.typography.bodySmall,
                )
                Spacer(modifier = Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        onClick = onToggleOffline,
                        shape = RoundedCornerShape(16.dp),
                    ) {
                        Text(stringResource(R.string.ditch_offline_switch_online_btn))
                    }
                    OutlinedButton(
                        onClick = {
                            scope.launch {
                                localEntries = MornyeDuplicateFilter.scanTargetFolderAudioEntries(
                                    context = context,
                                    treeUriString = publicTreeUri.takeIf { it.isNotBlank() },
                                )
                            }
                        },
                        shape = RoundedCornerShape(16.dp),
                    ) {
                        Text(stringResource(R.string.ditch_offline_rescan_btn))
                    }
                }
            }
        }

        // Play & Shuffle Row when local audio exists
        if (localEntries.isNotEmpty() || roomDownloadedSongs.isNotEmpty()) {
            item(key = "offline_play_shuffle") {
                val playAll = { shuffled: Boolean ->
                    if (localEntries.isNotEmpty()) {
                        val list = if (shuffled) localEntries.shuffled() else localEntries
                        playLocalEntries(playerConnection, list, startIndex = 0)
                    } else if (roomDownloadedSongs.isNotEmpty()) {
                        val items = roomDownloadedSongs.map { it.toMediaItem() }
                        playerConnection?.playQueue(
                            ListQueue(
                                title = "Offline Downloads",
                                items = if (shuffled) items.shuffled() else items,
                                startIndex = 0,
                            ),
                        )
                    }
                }
                if (isGlass) {
                    MornyeGlassPlayShuffleRow(
                        onPlay = { playAll(false) },
                        onShuffle = { playAll(true) },
                    )
                } else {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Button(
                            onClick = { playAll(false) },
                            shape = RoundedCornerShape(20.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Text(stringResource(R.string.mornye_glass_play))
                        }
                        OutlinedButton(
                            onClick = { playAll(true) },
                            shape = RoundedCornerShape(20.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Text(stringResource(R.string.mornye_glass_shuffle))
                        }
                    }
                }
            }
        }

        // Empty State
        if (localEntries.isEmpty() && roomDownloadedSongs.isEmpty() && importedPlaylists.isEmpty()) {
            item(key = "offline_empty") {
                DitchAdaptiveCard(isGlass = isGlass) {
                    Text(
                        text = stringResource(R.string.ditch_offline_empty_title),
                        color = primaryText,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 16.sp,
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = stringResource(R.string.ditch_offline_empty_desc),
                        color = secondaryText,
                        style = MaterialTheme.typography.bodySmall,
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    OutlinedButton(
                        onClick = { navController.navigate("settings/storage") },
                        shape = RoundedCornerShape(16.dp),
                    ) {
                        Text(stringResource(R.string.ditch_public_folder_configure))
                    }
                }
            }
        }

        // Tier 2 Public Folder Tracks
        if (localEntries.isNotEmpty()) {
            item(key = "public_folder_header") {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "${stringResource(R.string.ditch_offline_public_folder_header)} ($publicDisplayPath)",
                        color = primaryText,
                        fontWeight = FontWeight.Bold,
                        fontSize = 16.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f),
                    )
                    Text(
                        text = "${localEntries.size}",
                        color = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 13.sp,
                    )
                }
            }

            itemsIndexed(
                items = localEntries,
                key = { _, item -> "pub_${item.uri}" },
            ) { idx, entry ->
                OfflineLocalTrackRow(
                    title = entry.titleTag.ifBlank { entry.displayName.substringBeforeLast('.') },
                    subtitle = buildString {
                        if (entry.artistTag.isNotBlank()) append(entry.artistTag).append(" • ")
                        append(entry.displayName.substringAfterLast('.', "AUDIO").uppercase())
                        if (entry.sizeBytes > 0L) {
                            append(" • ").append(Formatter.formatShortFileSize(context, entry.sizeBytes))
                        }
                    },
                    isFlac = entry.displayName.endsWith(".flac", ignoreCase = true),
                    isGlass = isGlass,
                    primaryText = primaryText,
                    secondaryText = secondaryText,
                    onClick = { playLocalEntries(playerConnection, localEntries, startIndex = idx) },
                )
            }
        }

        // Room Downloaded Songs
        if (roomDownloadedSongs.isNotEmpty()) {
            item(key = "room_downloads_header") {
                Text(
                    text = "${stringResource(R.string.ditch_offline_meld_downloads_header)} (${roomDownloadedSongs.size})",
                    color = primaryText,
                    fontWeight = FontWeight.Bold,
                    fontSize = 16.sp,
                )
            }

            itemsIndexed(
                items = roomDownloadedSongs,
                key = { _, s -> "room_${s.song.id}" },
            ) { idx, song ->
                val artists = remember(song.artists) { song.artists.joinToString(", ") { it.name } }
                OfflineLocalTrackRow(
                    title = song.song.title,
                    subtitle = artists.ifBlank { "Downloaded Track" },
                    isFlac = false,
                    isGlass = isGlass,
                    primaryText = primaryText,
                    secondaryText = secondaryText,
                    onClick = {
                        playerConnection?.playQueue(
                            ListQueue(
                                title = "Offline Downloads",
                                items = roomDownloadedSongs.map { it.toMediaItem() },
                                startIndex = idx,
                            ),
                        )
                    },
                )
            }
        }

        // Imported PixelPlayer Playlists
        if (importedPlaylists.isNotEmpty()) {
            item(key = "imported_playlists_header") {
                Text(
                    text = stringResource(R.string.ditch_offline_imported_playlists_header),
                    color = primaryText,
                    fontWeight = FontWeight.Bold,
                    fontSize = 16.sp,
                )
            }

            itemsIndexed(
                items = importedPlaylists,
                key = { _, pl -> "pxpl_${pl.id}" },
            ) { _, pl ->
                DitchAdaptiveCard(
                    isGlass = isGlass,
                    modifier = Modifier.clickable {
                        val matchedUris = pl.tracks.mapNotNull { tr ->
                            tr.matchedLocalUri?.let { u ->
                                PublicFolderAudioEntry(
                                    uri = Uri.parse(u),
                                    displayName = tr.matchedFileName ?: tr.title,
                                    sizeBytes = 0L,
                                    artistTag = tr.artist,
                                    titleTag = tr.title,
                                )
                            }
                        }
                        if (matchedUris.isNotEmpty()) {
                            playLocalEntries(playerConnection, matchedUris, startIndex = 0)
                        } else {
                            navController.navigate("settings/ditch/pixelplayer_import")
                        }
                    },
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(
                            painter = painterResource(id = R.drawable.ic_ditch_playlist_music),
                            contentDescription = null,
                            tint = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(22.dp),
                        )
                        Spacer(modifier = Modifier.width(12.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = pl.name,
                                color = primaryText,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 14.5.sp,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                text = "${pl.matchedCount}/${pl.tracks.size} tracks available offline • ${pl.sourceFormat}",
                                color = secondaryText,
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                    }
                }
            }
        }
    }
}

/**
 * Clean Offline Search screen hiding online YouTube search and filtering local
 * public-folder files + downloaded Room songs instantaneously.
 */
@Composable
fun DitchOfflineSearchScreen(
    navController: NavController,
) {
    val context = LocalContext.current
    val database = LocalDatabase.current
    val playerConnection = LocalPlayerConnection.current
    val onToggleOffline = LocalDitchOfflineToggle.current
    val isGlass = LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS
    val publicTreeUri by rememberPreference(DitchPublicDownloadTreeUriKey, defaultValue = "")

    var query by rememberSaveable { mutableStateOf("") }
    var localEntries by remember { mutableStateOf<List<PublicFolderAudioEntry>>(emptyList()) }
    val roomDownloadedSongs by remember(database) {
        database.downloadedSongsByNameAsc()
    }.collectAsStateWithLifecycle(initialValue = emptyList())

    LaunchedEffect(publicTreeUri) {
        localEntries = MornyeDuplicateFilter.scanTargetFolderAudioEntries(
            context = context,
            treeUriString = publicTreeUri.takeIf { it.isNotBlank() },
        )
    }

    val filteredLocal = remember(localEntries, query) {
        val q = query.trim()
        if (q.isBlank()) localEntries else localEntries.filter {
            it.displayName.contains(q, ignoreCase = true) ||
                it.titleTag.contains(q, ignoreCase = true) ||
                it.artistTag.contains(q, ignoreCase = true)
        }
    }
    val filteredRoom = remember(roomDownloadedSongs, query) {
        val q = query.trim()
        if (q.isBlank()) roomDownloadedSongs else roomDownloadedSongs.filter { s ->
            s.song.title.contains(q, ignoreCase = true) ||
                s.artists.any { it.name.contains(q, ignoreCase = true) }
        }
    }

    val primaryText = if (isGlass) Color.White else MaterialTheme.colorScheme.onSurface
    val secondaryText = if (isGlass) Color.White.copy(alpha = 0.72f) else MaterialTheme.colorScheme.onSurfaceVariant
    val insetsPadding = LocalPlayerAwareWindowInsets.current
        .only(WindowInsetsSides.Horizontal + WindowInsetsSides.Top + WindowInsetsSides.Bottom)
        .asPaddingValues()

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(
            start = 16.dp,
            end = 16.dp,
            top = insetsPadding.calculateTopPadding() + 10.dp,
            bottom = insetsPadding.calculateBottomPadding() + 28.dp,
        ),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item(key = "offline_search_header") {
            DitchAdaptiveCard(isGlass = isGlass) {
                Text(
                    text = stringResource(R.string.ditch_offline_search_title),
                    color = primaryText,
                    fontWeight = FontWeight.Bold,
                    fontSize = 18.sp,
                )
                Spacer(modifier = Modifier.height(4.dp))
                Text(
                    text = stringResource(R.string.ditch_offline_search_online_hidden),
                    color = secondaryText,
                    style = MaterialTheme.typography.bodySmall,
                )
                Spacer(modifier = Modifier.height(10.dp))
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it },
                    placeholder = { Text(stringResource(R.string.ditch_offline_search_hint)) },
                    singleLine = true,
                    shape = RoundedCornerShape(16.dp),
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(modifier = Modifier.height(8.dp))
                OutlinedButton(
                    onClick = onToggleOffline,
                    shape = RoundedCornerShape(14.dp),
                ) {
                    Text(stringResource(R.string.ditch_offline_switch_online_btn))
                }
            }
        }

        itemsIndexed(
            items = filteredLocal,
            key = { _, item -> "os_pub_${item.uri}" },
        ) { idx, entry ->
            OfflineLocalTrackRow(
                title = entry.titleTag.ifBlank { entry.displayName.substringBeforeLast('.') },
                subtitle = entry.artistTag.ifBlank { entry.displayName },
                isFlac = entry.displayName.endsWith(".flac", ignoreCase = true),
                isGlass = isGlass,
                primaryText = primaryText,
                secondaryText = secondaryText,
                onClick = { playLocalEntries(playerConnection, filteredLocal, startIndex = idx) },
            )
        }

        itemsIndexed(
            items = filteredRoom,
            key = { _, song -> "os_room_${song.song.id}" },
        ) { idx, song ->
            val artists = remember(song.artists) { song.artists.joinToString(", ") { it.name } }
            OfflineLocalTrackRow(
                title = song.song.title,
                subtitle = artists.ifBlank { "Downloaded Track" },
                isFlac = false,
                isGlass = isGlass,
                primaryText = primaryText,
                secondaryText = secondaryText,
                onClick = {
                    playerConnection?.playQueue(
                        ListQueue(
                            title = "Offline Search",
                            items = filteredRoom.map { it.toMediaItem() },
                            startIndex = idx,
                        ),
                    )
                },
            )
        }
    }
}

@Composable
private fun OfflineLocalTrackRow(
    title: String,
    subtitle: String,
    isFlac: Boolean,
    isGlass: Boolean,
    primaryText: Color,
    secondaryText: Color,
    onClick: () -> Unit,
) {
    DitchAdaptiveCard(
        isGlass = isGlass,
        modifier = Modifier
            .clip(RoundedCornerShape(22.dp))
            .clickable(onClick = onClick),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(
                painter = painterResource(id = R.drawable.ic_ditch_offline_player),
                contentDescription = null,
                tint = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                modifier = Modifier.size(22.dp),
            )
            Spacer(modifier = Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = title,
                    color = primaryText,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 14.5.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = subtitle,
                    color = secondaryText,
                    style = MaterialTheme.typography.bodySmall,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            if (isFlac) {
                Spacer(modifier = Modifier.width(8.dp))
                DitchAudioQualityBadge(bitDepth = 16, compact = true)
            }
        }
    }
}

internal fun playLocalEntries(
    playerConnection: PlayerConnection?,
    entries: List<PublicFolderAudioEntry>,
    startIndex: Int,
) {
    val player = playerConnection?.player ?: return
    if (entries.isEmpty()) return
    val mediaItems = entries.map { entry ->
        MediaItem.Builder()
            .setMediaId(entry.uri.toString())
            .setUri(entry.uri)
            .setMediaMetadata(
                Media3Metadata.Builder()
                    .setTitle(entry.titleTag.ifBlank { entry.displayName.substringBeforeLast('.') })
                    .setArtist(entry.artistTag.ifBlank { "Local Lossless" })
                    .build(),
            )
            .build()
    }
    player.setMediaItems(mediaItems, startIndex.coerceIn(0, mediaItems.lastIndex), 0L)
    player.prepare()
    player.play()
}
"""

DITCH_PIXELPLAYER_SETTINGS_SCREENS_KT = """\
package com.metrolist.music.ui.screens.ditch

import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavController
import com.metrolist.music.LocalPlayerAwareWindowInsets
import com.metrolist.music.LocalPlayerConnection
import com.metrolist.music.R
import com.metrolist.music.constants.DitchAutoOfflineOnNoNetworkKey
import com.metrolist.music.constants.DitchCodecPriority
import com.metrolist.music.constants.DitchFfmpegEnabledCodecsKey
import com.metrolist.music.constants.DitchFfmpegFloatDspKey
import com.metrolist.music.constants.DitchFfmpegPriorityKey
import com.metrolist.music.constants.DitchFfmpegResamplerQualityKey
import com.metrolist.music.constants.DitchOfflineAutoScanFolderKey
import com.metrolist.music.constants.DitchOfflineCrossfadeSecKey
import com.metrolist.music.constants.DitchOfflineGaplessKey
import com.metrolist.music.constants.DitchOfflineHighPrecisionPcmKey
import com.metrolist.music.constants.DitchOfflineReplayGainModeKey
import com.metrolist.music.constants.DitchOfflineUsbDacWakelockKey
import com.metrolist.music.constants.DitchReplayGainMode
import com.metrolist.music.constants.DitchResamplerQuality
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.ditch.audio.DeviceAudioCapabilitiesReport
import com.metrolist.music.ditch.audio.DitchDeviceAudioInspector
import com.metrolist.music.ditch.mornye.LocalMornyeDownloader
import com.metrolist.music.ditch.mornye.PublicFolderAudioEntry
import com.metrolist.music.ditch.pixelplayer.PixelPlayerImporter
import com.metrolist.music.ui.component.DitchAudioQualityBadge
import com.metrolist.music.ui.component.IconButton
import com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine
import com.metrolist.music.ui.ditch.glass.MornyeAccentBlue
import com.metrolist.music.ui.ditch.glass.MornyeEditorialHeader
import com.metrolist.music.ui.ditch.glass.MornyeGlassBackPill
import com.metrolist.music.ui.utils.backToMain
import com.metrolist.music.utils.rememberEnumPreference
import com.metrolist.music.utils.rememberPreference
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

/**
 * Shared dual-theme Settings scaffold wrapper for Part 4 PixelPlayer screens.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DitchDualThemeSettingsScaffold(
    title: String,
    navController: NavController,
    content: @Composable (isGlass: Boolean, primaryText: Color, secondaryText: Color) -> Unit,
) {
    val isGlass = LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS
    val primaryText = if (isGlass) Color.White else MaterialTheme.colorScheme.onSurface
    val secondaryText = if (isGlass) {
        Color.White.copy(alpha = 0.72f)
    } else {
        MaterialTheme.colorScheme.onSurfaceVariant
    }

    Box(modifier = Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .windowInsetsPadding(
                    LocalPlayerAwareWindowInsets.current.only(
                        WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom,
                    ),
                )
                .verticalScroll(rememberScrollState())
                .then(if (isGlass) Modifier.statusBarsPadding() else Modifier)
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            if (isGlass) {
                Spacer(modifier = Modifier.height(68.dp))
            } else {
                Spacer(
                    Modifier.windowInsetsPadding(
                        LocalPlayerAwareWindowInsets.current.only(WindowInsetsSides.Top),
                    ),
                )
            }

            content(isGlass, primaryText, secondaryText)

            Spacer(modifier = Modifier.height(92.dp))
        }

        if (isGlass) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .statusBarsPadding()
                    .padding(horizontal = 16.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                MornyeGlassBackPill(
                    onBack = navController::navigateUp,
                    onBackLongClick = navController::backToMain,
                )
                Spacer(modifier = Modifier.width(14.dp))
                MornyeEditorialHeader(text = title, fontSize = 20.sp)
            }
        } else {
            TopAppBar(
                title = { Text(title) },
                navigationIcon = {
                    IconButton(
                        onClick = navController::navigateUp,
                        onLongClick = navController::backToMain,
                    ) {
                        Icon(painterResource(R.drawable.arrow_back), contentDescription = null)
                    }
                },
            )
        }
    }
}

@Composable
private fun DitchSettingToggleRow(
    title: String,
    subtitle: String,
    checked: Boolean,
    primaryText: Color,
    secondaryText: Color,
    onCheckedChange: (Boolean) -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .clickable { onCheckedChange(!checked) }
            .padding(vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                color = primaryText,
                fontWeight = FontWeight.Medium,
                fontSize = 14.5.sp,
            )
            Text(
                text = subtitle,
                color = secondaryText,
                style = MaterialTheme.typography.bodySmall,
            )
        }
        Spacer(modifier = Modifier.width(10.dp))
        Switch(checked = checked, onCheckedChange = onCheckedChange)
    }
}

/**
 * 1. Offline Player Settings Screen
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DitchOfflinePlayerSettingsScreen(
    navController: NavController,
) {
    val (gapless, setGapless) = rememberPreference(DitchOfflineGaplessKey, defaultValue = true)
    val (crossfadeSec, setCrossfadeSec) = rememberPreference(DitchOfflineCrossfadeSecKey, defaultValue = 0)
    val (replayGain, setReplayGain) = rememberEnumPreference(
        DitchOfflineReplayGainModeKey,
        defaultValue = DitchReplayGainMode.SMART,
    )
    val (highPrecisionPcm, setHighPrecisionPcm) = rememberPreference(
        DitchOfflineHighPrecisionPcmKey,
        defaultValue = true,
    )
    val (usbWakelock, setUsbWakelock) = rememberPreference(
        DitchOfflineUsbDacWakelockKey,
        defaultValue = false,
    )
    val (autoOffline, setAutoOffline) = rememberPreference(
        DitchAutoOfflineOnNoNetworkKey,
        defaultValue = false,
    )
    val (autoScan, setAutoScan) = rememberPreference(
        DitchOfflineAutoScanFolderKey,
        defaultValue = true,
    )

    DitchDualThemeSettingsScaffold(
        title = stringResource(R.string.ditch_settings_offline_player_title),
        navController = navController,
    ) { isGlass, primaryText, secondaryText ->
        DitchAdaptiveCard(isGlass = isGlass) {
            DitchSettingToggleRow(
                title = stringResource(R.string.ditch_offline_gapless_title),
                subtitle = stringResource(R.string.ditch_offline_gapless_desc),
                checked = gapless,
                primaryText = primaryText,
                secondaryText = secondaryText,
                onCheckedChange = setGapless,
            )

            Spacer(modifier = Modifier.height(6.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = stringResource(R.string.ditch_offline_crossfade_title),
                    color = primaryText,
                    fontWeight = FontWeight.Medium,
                    fontSize = 14.5.sp,
                )
                Text(
                    text = if (crossfadeSec == 0) "Off" else "${crossfadeSec}s",
                    color = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                    fontWeight = FontWeight.SemiBold,
                )
            }
            Slider(
                value = crossfadeSec.toFloat(),
                onValueChange = { setCrossfadeSec(it.roundToInt()) },
                valueRange = 0f..12f,
                steps = 11,
            )

            Spacer(modifier = Modifier.height(8.dp))

            Text(
                text = stringResource(R.string.ditch_offline_replaygain_title),
                color = primaryText,
                fontWeight = FontWeight.Medium,
                fontSize = 14.5.sp,
            )
            Spacer(modifier = Modifier.height(6.dp))
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                DitchReplayGainMode.entries.forEach { mode ->
                    FilterChip(
                        selected = replayGain == mode,
                        onClick = { setReplayGain(mode) },
                        label = { Text(mode.label) },
                    )
                }
            }
        }

        DitchAdaptiveCard(isGlass = isGlass) {
            DitchSettingToggleRow(
                title = stringResource(R.string.ditch_offline_high_precision_title),
                subtitle = stringResource(R.string.ditch_offline_high_precision_desc),
                checked = highPrecisionPcm,
                primaryText = primaryText,
                secondaryText = secondaryText,
                onCheckedChange = setHighPrecisionPcm,
            )
            DitchSettingToggleRow(
                title = stringResource(R.string.ditch_offline_usb_wakelock_title),
                subtitle = stringResource(R.string.ditch_offline_usb_wakelock_desc),
                checked = usbWakelock,
                primaryText = primaryText,
                secondaryText = secondaryText,
                onCheckedChange = setUsbWakelock,
            )
            DitchSettingToggleRow(
                title = stringResource(R.string.ditch_offline_auto_switch_title),
                subtitle = stringResource(R.string.ditch_offline_auto_switch_desc),
                checked = autoOffline,
                primaryText = primaryText,
                secondaryText = secondaryText,
                onCheckedChange = setAutoOffline,
            )
            DitchSettingToggleRow(
                title = stringResource(R.string.ditch_offline_auto_scan_title),
                subtitle = stringResource(R.string.ditch_offline_auto_scan_desc),
                checked = autoScan,
                primaryText = primaryText,
                secondaryText = secondaryText,
                onCheckedChange = setAutoScan,
            )
        }
    }
}

/**
 * 2. FFmpeg Lossless Codecs Settings Screen
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DitchFfmpegCodecsScreen(
    navController: NavController,
) {
    val context = LocalContext.current
    val (priority, setPriority) = rememberEnumPreference(
        DitchFfmpegPriorityKey,
        defaultValue = DitchCodecPriority.AUTO_HYBRID,
    )
    val (resampler, setResampler) = rememberEnumPreference(
        DitchFfmpegResamplerQualityKey,
        defaultValue = DitchResamplerQuality.PASSTHROUGH,
    )
    val (floatDsp, setFloatDsp) = rememberPreference(DitchFfmpegFloatDspKey, defaultValue = true)
    val (enabledCodecsCsv, setEnabledCodecsCsv) = rememberPreference(
        DitchFfmpegEnabledCodecsKey,
        defaultValue = "FLAC,ALAC,WAV,PCM,OPUS,VORBIS,AAC,APE,WV",
    )

    var capsReport by remember { mutableStateOf<DeviceAudioCapabilitiesReport?>(null) }
    LaunchedEffect(Unit) {
        capsReport = DitchDeviceAudioInspector.inspect(context)
    }

    val enabledSet = remember(enabledCodecsCsv) {
        enabledCodecsCsv.split(",").map { it.trim().uppercase() }.filter { it.isNotBlank() }.toSet()
    }

    val codecList = remember {
        listOf(
            Triple("FLAC", "Free Lossless Audio Codec (16/24-bit)", true),
            Triple("ALAC", "Apple Lossless (M4A container)", true),
            Triple("WAV", "Uncompressed RIFF/WAV", true),
            Triple("PCM", "Raw 16/24/32-bit Float PCM", true),
            Triple("APE", "Monkey's Audio Lossless", true),
            Triple("WV", "WavPack Hybrid Lossless", true),
            Triple("OPUS", "Opus Low-Latency Audio", false),
            Triple("VORBIS", "Ogg Vorbis", false),
            Triple("AAC", "AAC / M4A", false),
        )
    }

    DitchDualThemeSettingsScaffold(
        title = stringResource(R.string.ditch_settings_ffmpeg_title),
        navController = navController,
    ) { isGlass, primaryText, secondaryText ->
        // Runtime FFmpeg Extension Detection Banner
        DitchAdaptiveCard(isGlass = isGlass) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Icon(
                    painter = painterResource(id = R.drawable.ic_ditch_ffmpeg),
                    contentDescription = null,
                    tint = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                    modifier = Modifier.size(20.dp),
                )
                Text(
                    text = capsReport?.ffmpegEngineLabel ?: "Probing audio renderer...",
                    color = primaryText,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 14.5.sp,
                )
            }
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = if (capsReport?.ffmpegExtensionDetected == true) {
                    "Native FFmpeg audio extension detected and active for lossless decoding."
                } else {
                    "Platform MediaCodec lossless decoders active (FLAC/PCM native) with Ditch 24-bit pipeline."
                },
                color = secondaryText,
                style = MaterialTheme.typography.bodySmall,
            )
        }

        // Decoder Priority
        DitchAdaptiveCard(isGlass = isGlass) {
            Text(
                text = stringResource(R.string.ditch_ffmpeg_priority_title),
                color = primaryText,
                fontWeight = FontWeight.SemiBold,
                fontSize = 15.sp,
            )
            Spacer(modifier = Modifier.height(8.dp))
            DitchCodecPriority.entries.forEach { option ->
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(12.dp))
                        .clickable { setPriority(option) }
                        .padding(vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    RadioButton(
                        selected = priority == option,
                        onClick = { setPriority(option) },
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Column {
                        Text(text = option.label, color = primaryText, fontWeight = FontWeight.Medium)
                        Text(text = option.description, color = secondaryText, style = MaterialTheme.typography.bodySmall)
                    }
                }
            }

            Spacer(modifier = Modifier.height(10.dp))

            Text(
                text = stringResource(R.string.ditch_ffmpeg_resampler_title),
                color = primaryText,
                fontWeight = FontWeight.Medium,
                fontSize = 14.sp,
            )
            Spacer(modifier = Modifier.height(6.dp))
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                DitchResamplerQuality.entries.forEach { quality ->
                    FilterChip(
                        selected = resampler == quality,
                        onClick = { setResampler(quality) },
                        label = { Text(quality.label) },
                    )
                }
            }

            Spacer(modifier = Modifier.height(8.dp))

            DitchSettingToggleRow(
                title = stringResource(R.string.ditch_ffmpeg_float_dsp_title),
                subtitle = stringResource(R.string.ditch_ffmpeg_float_dsp_desc),
                checked = floatDsp,
                primaryText = primaryText,
                secondaryText = secondaryText,
                onCheckedChange = setFloatDsp,
            )
        }

        // Per-Codec Toggle Matrix
        DitchAdaptiveCard(isGlass = isGlass) {
            Text(
                text = stringResource(R.string.ditch_ffmpeg_codecs_list_title),
                color = primaryText,
                fontWeight = FontWeight.SemiBold,
                fontSize = 15.sp,
            )
            Spacer(modifier = Modifier.height(8.dp))
            codecList.forEach { (code, desc, isLossless) ->
                val isChecked = code in enabledSet
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Text(text = code, color = primaryText, fontWeight = FontWeight.SemiBold)
                            if (isLossless) {
                                DitchAudioQualityBadge(bitDepth = 24, compact = true)
                            }
                        }
                        Text(text = desc, color = secondaryText, style = MaterialTheme.typography.bodySmall)
                    }
                    Switch(
                        checked = isChecked,
                        onCheckedChange = { checked ->
                            val next = enabledSet.toMutableSet()
                            if (checked) next.add(code) else next.remove(code)
                            setEnabledCodecsCsv(next.joinToString(","))
                        },
                    )
                }
            }
        }
    }
}

/**
 * 3. Device Capabilities Screen (Live DAC / Sample Rate / MediaCodec Inspector)
 */
@Composable
fun DitchDeviceCapabilitiesScreen(
    navController: NavController,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var report by remember { mutableStateOf<DeviceAudioCapabilitiesReport?>(null) }
    var loading by remember { mutableStateOf(true) }

    val reload: () -> Unit = {
        scope.launch {
            loading = true
            report = DitchDeviceAudioInspector.inspect(context)
            loading = false
        }
    }

    LaunchedEffect(Unit) { reload() }

    DitchDualThemeSettingsScaffold(
        title = stringResource(R.string.ditch_settings_device_caps_title),
        navController = navController,
    ) { isGlass, primaryText, secondaryText ->
        OutlinedButton(
            onClick = reload,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Icon(
                painter = painterResource(id = R.drawable.ic_ditch_refresh),
                contentDescription = null,
                modifier = Modifier.size(16.dp),
            )
            Spacer(modifier = Modifier.width(6.dp))
            Text(stringResource(R.string.ditch_device_caps_refresh))
        }

        if (loading || report == null) {
            DitchAdaptiveCard(isGlass = isGlass) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    CircularProgressIndicator(modifier = Modifier.size(20.dp), strokeWidth = 2.dp)
                    Text("Inspecting audio hardware & DAC capabilities...", color = primaryText)
                }
            }
        } else {
            val r = report!!

            // Hardware Overview
            DitchAdaptiveCard(isGlass = isGlass) {
                Text(
                    text = r.deviceModel,
                    color = primaryText,
                    fontWeight = FontWeight.Bold,
                    fontSize = 16.sp,
                )
                Text(text = r.androidVersionLabel, color = secondaryText, style = MaterialTheme.typography.bodySmall)
                Spacer(modifier = Modifier.height(10.dp))

                CapabilityRow("Native Output Sample Rate", "${r.nativeOutputSampleRateHz} Hz", primaryText, secondaryText)
                CapabilityRow("Native Buffer Size", "${r.nativeFramesPerBuffer} frames", primaryText, secondaryText)
                CapabilityRow("32-bit Float PCM", if (r.supportsFloatPcm) "Supported" else "Unavailable", primaryText, secondaryText)
                CapabilityRow("24-bit Packed PCM", if (r.supports24BitPacked) "Supported" else "API 31+ Required", primaryText, secondaryText)
                CapabilityRow("Hardware Audio Offload", if (r.supportsFlacOffload) "Supported" else "Standard Mixer", primaryText, secondaryText)
                CapabilityRow("Audio Renderer", r.ffmpegEngineLabel, primaryText, secondaryText)
            }

            // Active Output Devices (Built-in, USB DAC, Bluetooth LDAC, Wired)
            DitchAdaptiveCard(isGlass = isGlass) {
                Text(
                    text = "Detected Audio Outputs (${r.outputDevices.size})",
                    color = primaryText,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 15.sp,
                )
                Spacer(modifier = Modifier.height(8.dp))
                r.outputDevices.forEach { dev ->
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 6.dp),
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Text(
                                text = dev.productName,
                                color = primaryText,
                                fontWeight = FontWeight.Medium,
                                modifier = Modifier.weight(1f),
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            if (dev.isHiResCapable) {
                                DitchAudioQualityBadge(bitDepth = 24, compact = true)
                            }
                        }
                        Text(
                            text = "${dev.deviceTypeLabel} • Max ${dev.maxSampleRateHz / 1000} kHz",
                            color = secondaryText,
                            style = MaterialTheme.typography.bodySmall,
                        )
                        if (dev.supportedEncodings.isNotEmpty()) {
                            Text(
                                text = "Encodings: ${dev.supportedEncodings.joinToString(", ")}",
                                color = secondaryText,
                                fontSize = 11.5.sp,
                            )
                        }
                    }
                }
            }

            // Installed MediaCodec Audio Decoders
            DitchAdaptiveCard(isGlass = isGlass) {
                Text(
                    text = "Platform Audio Decoders",
                    color = primaryText,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 15.sp,
                )
                Spacer(modifier = Modifier.height(8.dp))
                r.audioDecoders.forEach { dec ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 5.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(text = dec.displayName, color = primaryText, fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
                            Text(
                                text = if (dec.decoderNames.isEmpty()) {
                                    "Not exposed by MediaCodec (FFmpeg fallback)"
                                } else {
                                    dec.decoderNames.take(2).joinToString(", ")
                                },
                                color = secondaryText,
                                fontSize = 11.5.sp,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        Text(
                            text = when {
                                dec.decoderNames.isEmpty() -> "SW"
                                dec.isHardwareBacked -> "HW"
                                else -> "SW"
                            },
                            color = if (dec.isHardwareBacked) Color(0xFF66BB6A) else MornyeAccentBlue,
                            fontWeight = FontWeight.Bold,
                            fontSize = 12.sp,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun CapabilityRow(
    label: String,
    value: String,
    primaryText: Color,
    secondaryText: Color,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 3.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(text = label, color = secondaryText, fontSize = 13.sp)
        Text(text = value, color = primaryText, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
    }
}

/**
 * 4. Import PixelPlayer Backup & Playlists Screen
 */
@Composable
fun PixelPlayerImportScreen(
    navController: NavController,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val playerConnection = LocalPlayerConnection.current
    val mornyeDownloader = LocalMornyeDownloader.current

    val importedPlaylists by remember(context) {
        PixelPlayerImporter.observeImportedPlaylists(context)
    }.collectAsStateWithLifecycle(initialValue = emptyList())

    var isImporting by remember { mutableStateOf(false) }

    val picker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocument(),
    ) { uri ->
        if (uri != null) {
            scope.launch {
                isImporting = true
                PixelPlayerImporter.importFromUri(context, uri)
                    .onSuccess { res ->
                        Toast.makeText(
                            context,
                            context.getString(
                                R.string.ditch_pixelplayer_import_success,
                                res.importedPlaylists.size,
                                res.totalTracks,
                            ),
                            Toast.LENGTH_LONG,
                        ).show()
                    }
                    .onFailure {
                        Toast.makeText(
                            context,
                            R.string.ditch_pixelplayer_import_failed,
                            Toast.LENGTH_LONG,
                        ).show()
                    }
                isImporting = false
            }
        }
    }

    DitchDualThemeSettingsScaffold(
        title = stringResource(R.string.ditch_settings_pixelplayer_import_title),
        navController = navController,
    ) { isGlass, primaryText, secondaryText ->
        DitchAdaptiveCard(isGlass = isGlass) {
            Text(
                text = "PixelPlayer Backup & Playlist Migration",
                color = primaryText,
                fontWeight = FontWeight.SemiBold,
                fontSize = 15.5.sp,
            )
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = "Select a PixelPlayer JSON backup, ZIP archive, or M3U/M3U8 playlist. Ditch automatically matches tracks against your public music folder and lets you fetch any missing songs in lossless FLAC via Mornye.",
                color = secondaryText,
                style = MaterialTheme.typography.bodySmall,
            )
            Spacer(modifier = Modifier.height(12.dp))
            Button(
                enabled = !isImporting,
                onClick = {
                    picker.launch(
                        arrayOf(
                            "application/json",
                            "application/zip",
                            "audio/x-mpegurl",
                            "application/vnd.apple.mpegurl",
                            "text/plain",
                            "*/*",
                        ),
                    )
                },
                shape = RoundedCornerShape(18.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                if (isImporting) {
                    CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                } else {
                    Icon(
                        painter = painterResource(id = R.drawable.ic_ditch_pixelplayer_import),
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                }
                Spacer(modifier = Modifier.width(8.dp))
                Text(stringResource(R.string.ditch_pixelplayer_pick_file))
            }
        }

        if (importedPlaylists.isEmpty()) {
            DitchAdaptiveCard(isGlass = isGlass) {
                Text(
                    text = "No PixelPlayer backups imported yet.",
                    color = secondaryText,
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
        }

        importedPlaylists.forEach { playlist ->
            DitchAdaptiveCard(isGlass = isGlass) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = playlist.name,
                            color = primaryText,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 15.sp,
                        )
                        Text(
                            text = "${playlist.tracks.size} tracks • ${playlist.matchedCount} matched locally • ${playlist.sourceFormat}",
                            color = secondaryText,
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                    TextButton(
                        onClick = {
                            scope.launch {
                                PixelPlayerImporter.deleteImportedPlaylist(context, playlist.id)
                            }
                        },
                    ) {
                        Text("Remove")
                    }
                }

                Spacer(modifier = Modifier.height(10.dp))

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (playlist.matchedCount > 0) {
                        Button(
                            onClick = {
                                val entries = playlist.tracks.mapNotNull { tr ->
                                    tr.matchedLocalUri?.let { u ->
                                        PublicFolderAudioEntry(
                                            uri = Uri.parse(u),
                                            displayName = tr.matchedFileName ?: tr.title,
                                            sizeBytes = 0L,
                                            artistTag = tr.artist,
                                            titleTag = tr.title,
                                        )
                                    }
                                }
                                playLocalEntries(playerConnection, entries, startIndex = 0)
                            },
                            shape = RoundedCornerShape(14.dp),
                        ) {
                            Text("Play Matched (${playlist.matchedCount})")
                        }
                    }

                    if (playlist.missingCount > 0) {
                        OutlinedButton(
                            onClick = {
                                playlist.tracks
                                    .filter { it.matchedLocalUri.isNullOrBlank() }
                                    .forEach { missing ->
                                        mornyeDownloader.enqueueDownload(
                                            context = context,
                                            trackId = missing.id,
                                            title = missing.title,
                                            artist = missing.artist,
                                            album = missing.album.takeIf { it.isNotBlank() },
                                            showToast = false,
                                        )
                                    }
                                Toast.makeText(
                                    context,
                                    "Queued ${playlist.missingCount} missing track(s) in Mornye FLAC downloader",
                                    Toast.LENGTH_SHORT,
                                ).show()
                            },
                            shape = RoundedCornerShape(14.dp),
                        ) {
                            Text(stringResource(R.string.ditch_pixelplayer_download_missing))
                        }
                    }
                }
            }
        }
    }
}
"""


def resolve_kotlin_base_dir(repo_root: Path) -> Path:
    kt_dir = repo_root / "app" / "src" / "main" / "kotlin" / "com" / "metrolist" / "music"
    if kt_dir.exists():
        return kt_dir
    java_dir = repo_root / "app" / "src" / "main" / "java" / "com" / "metrolist" / "music"
    if java_dir.exists():
        return java_dir
    return kt_dir


def generate_kotlin_modules(base_kt: Path, logger: PatchLogger) -> None:
    """Write all new Part 4 Kotlin modules cleanly and idempotently."""
    write_text_idempotent(
        base_kt / "constants" / "DitchOfflineStoragePreferences.kt",
        DITCH_OFFLINE_STORAGE_PREFERENCES_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ditch" / "storage" / "DitchStorageManager.kt",
        DITCH_STORAGE_MANAGER_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ditch" / "audio" / "DitchDeviceAudioInspector.kt",
        DITCH_DEVICE_AUDIO_INSPECTOR_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ditch" / "pixelplayer" / "PixelPlayerImporter.kt",
        PIXELPLAYER_IMPORTER_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "component" / "DitchOfflineModeBar.kt",
        DITCH_OFFLINE_MODE_BAR_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "screens" / "ditch" / "DitchOfflineHomeScreen.kt",
        DITCH_OFFLINE_HOME_SCREEN_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "screens" / "ditch" / "DitchPixelPlayerSettingsScreens.kt",
        DITCH_PIXELPLAYER_SETTINGS_SCREENS_KT,
        logger,
    )


# ---------------------------------------------------------------------------
# Step 4: Idempotent Patchers for Existing Files
# ---------------------------------------------------------------------------


def ensure_imports(source: str, imports: Sequence[str], marker: str) -> str:
    """Insert or replace an idempotent import marker block."""
    begin_tag = f"// >>> {marker}"
    end_tag = f"// <<< {marker}"
    block = "\n".join([begin_tag, *[f"import {imp}" for imp in imports], end_tag])

    if begin_tag in source and end_tag in source:
        return re.sub(
            rf"{re.escape(begin_tag)}.*?{re.escape(end_tag)}",
            block,
            source,
            flags=re.DOTALL,
        )

    import_matches = list(re.finditer(r"^import\s+[^\n]+$", source, flags=re.MULTILINE))
    if import_matches:
        insert_at = import_matches[-1].end()
        return source[:insert_at] + "\n" + block + source[insert_at:]

    pkg_match = re.search(r"^package\s+[^\n]+$", source, flags=re.MULTILINE)
    if pkg_match:
        insert_at = pkg_match.end()
        return source[:insert_at] + "\n\n" + block + source[insert_at:]

    return block + "\n" + source


def patch_mornye_glass_top_bar(base_kt: Path, logger: PatchLogger) -> None:
    """
    Inject the One-Tap Online / Offline toggle pill into Part 2's
    `MornyeGlassHomeTopBar` cleanly via `LocalDitchOfflineMode` without
    breaking its function signature.
    """
    top_pills_file = base_kt / "ui" / "ditch" / "glass" / "MornyeGlassTopPills.kt"
    if not top_pills_file.exists():
        logger.warn(
            f"MornyeGlassTopPills.kt not found at {top_pills_file}; "
            "run Part 2 before Part 4 to wire the Liquid Glass offline pill."
        )
        return

    src = top_pills_file.read_text(encoding="utf-8")
    src = ensure_imports(
        src,
        imports=(
            "com.metrolist.music.ui.component.DitchOfflineModeTogglePill",
            "com.metrolist.music.ui.component.LocalDitchOfflineMode",
        ),
        marker="DITCH_OFFLINE_GLASS_TOP_IMPORTS",
    )

    begin_tag = "// >>> DITCH_OFFLINE_GLASS_PILL"
    end_tag = "// <<< DITCH_OFFLINE_GLASS_PILL"
    pill_block = "\n".join(
        [
            f"            {begin_tag}",
            "            DitchOfflineModeTogglePill(useLiquidGlass = true)",
            f"            {end_tag}",
        ]
    )

    if begin_tag in src and end_tag in src:
        src = re.sub(
            rf"[ \t]*{re.escape(begin_tag)}.*?{re.escape(end_tag)}",
            pill_block,
            src,
            flags=re.DOTALL,
        )
    else:
        anchor = "            if (showHistoryButton) {"
        if anchor in src:
            src = src.replace(anchor, pill_block + "\n" + anchor, 1)
        else:
            logger.warn("Could not find action row anchor in MornyeGlassTopPills.kt.")

    # Hide online-only Listen Together button in Liquid Glass top bar when Offline
    src = src.replace(
        "if (showListenTogether) {",
        "if (showListenTogether && !LocalDitchOfflineMode.current) {",
    )

    write_text_idempotent(top_pills_file, src, logger)


def patch_main_activity(base_kt: Path, logger: PatchLogger) -> None:
    """
    Patch `MainActivity.kt` idempotently to:
      - Track `DitchOfflineModeKey` & optional auto-offline on no network
      - Ensure Tier 1 private cache `.nomedia` isolation on launch
      - Provide `LocalDitchOfflineMode` & `LocalDitchOfflineToggle`
      - Add `DitchOfflineModeTogglePill(useLiquidGlass = false)` to Meld's
        native Material You `TopAppBar` actions
    """
    main_file = base_kt / "MainActivity.kt"
    if not main_file.exists():
        logger.warn(f"MainActivity.kt not found at {main_file}; skipping.")
        return

    src = main_file.read_text(encoding="utf-8")
    src = ensure_imports(
        src,
        imports=(
            "com.metrolist.music.constants.DitchAutoOfflineOnNoNetworkKey",
            "com.metrolist.music.constants.DitchOfflineModeKey",
            "com.metrolist.music.ditch.storage.DitchStorageManager",
            "com.metrolist.music.ui.component.DitchOfflineModeTogglePill",
            "com.metrolist.music.ui.component.LocalDitchOfflineMode",
            "com.metrolist.music.ui.component.LocalDitchOfflineToggle",
        ),
        marker="DITCH_OFFLINE_MAIN_IMPORTS",
    )

    # 1. Offline mode state + Tier 1 `.nomedia` guard
    state_begin = "// >>> DITCH_OFFLINE_MODE_STATE"
    state_end = "// <<< DITCH_OFFLINE_MODE_STATE"
    state_block = "\n".join(
        [
            f"                {state_begin}",
            "                val (ditchOfflineMode, setDitchOfflineMode) = rememberPreference(",
            "                    key = DitchOfflineModeKey,",
            "                    defaultValue = false,",
            "                )",
            "                val autoOfflineOnNoNetwork by rememberPreference(",
            "                    key = DitchAutoOfflineOnNoNetworkKey,",
            "                    defaultValue = false,",
            "                )",
            "                LaunchedEffect(autoOfflineOnNoNetwork) {",
            "                    DitchStorageManager.ensurePrivateCacheHidden(this@MainActivity)",
            "                    if (autoOfflineOnNoNetwork && !DitchStorageManager.isNetworkConnected(this@MainActivity)) {",
            "                        setDitchOfflineMode(true)",
            "                    }",
            "                }",
            f"                {state_end}",
        ]
    )

    if state_begin in src and state_end in src:
        src = re.sub(
            rf"[ \t]*{re.escape(state_begin)}.*?{re.escape(state_end)}",
            state_block,
            src,
            flags=re.DOTALL,
        )
    else:
        anchor = "val baseBg = if (pureBlack) Color.Black else MaterialTheme.colorScheme.surfaceContainer"
        if anchor in src:
            src = src.replace(anchor, anchor + "\n" + state_block, 1)
        else:
            logger.warn("Could not find `val baseBg = ...` anchor in MainActivity.kt.")

    # 2. CompositionLocalProvider entries
    local_begin = "// >>> DITCH_OFFLINE_MODE_LOCALS"
    local_end = "// <<< DITCH_OFFLINE_MODE_LOCALS"
    local_block = "\n".join(
        [
            f"                    {local_begin}",
            "                    LocalDitchOfflineMode provides ditchOfflineMode,",
            "                    LocalDitchOfflineToggle provides { setDitchOfflineMode(!ditchOfflineMode) },",
            f"                    {local_end}",
        ]
    )

    if local_begin in src and local_end in src:
        src = re.sub(
            rf"[ \t]*{re.escape(local_begin)}.*?{re.escape(local_end)}",
            local_block,
            src,
            flags=re.DOTALL,
        )
    else:
        anchor = "LocalArtistNameAliases provides artistNameAliases,"
        if anchor in src:
            src = src.replace(anchor, anchor + "\n" + local_block, 1)
        else:
            logger.warn("Could not find CompositionLocalProvider anchor in MainActivity.kt.")

    # 3. Material You TopAppBar actions: inject One-Tap Online / Offline pill
    action_begin = "// >>> DITCH_OFFLINE_M3_TOPBAR_ACTION"
    action_end = "// <<< DITCH_OFFLINE_M3_TOPBAR_ACTION"
    action_block = "\n".join(
        [
            f"                                            {action_begin}",
            "                                            DitchOfflineModeTogglePill(useLiquidGlass = false)",
            f"                                            {action_end}",
        ]
    )

    if action_begin in src and action_end in src:
        src = re.sub(
            rf"[ \t]*{re.escape(action_begin)}.*?{re.escape(action_end)}",
            action_block,
            src,
            flags=re.DOTALL,
        )
    else:
        actions_match = re.search(r"(actions\s*=\s*\{\n)(\s*if\s*\(showHistoryButton\))", src)
        if actions_match:
            src = (
                src[: actions_match.end(1)]
                + action_block
                + "\n"
                + src[actions_match.start(2) :]
            )
        else:
            logger.warn("Could not find TopAppBar `actions = {` anchor in MainActivity.kt.")

    # Hide online-only Listen Together button in Material You TopAppBar when Offline
    src = src.replace(
        "if (listenTogetherInTopBar) {",
        "if (listenTogetherInTopBar && !ditchOfflineMode) {",
    )

    write_text_idempotent(main_file, src, logger)


def patch_storage_settings(base_kt: Path, logger: PatchLogger) -> None:
    """
    Patch `StorageSettings.kt` idempotently to inject `DitchTwoTierStorageSection`
    (Tier 1 hidden private streaming cache + Tier 2 `ACTION_OPEN_DOCUMENT_TREE`
    public download folder picker defaulting to `/Music/Ditch/`).
    """
    storage_file = base_kt / "ui" / "screens" / "settings" / "StorageSettings.kt"
    if not storage_file.exists():
        logger.warn(f"StorageSettings.kt not found at {storage_file}; skipping.")
        return

    src = storage_file.read_text(encoding="utf-8")
    src = ensure_imports(
        src,
        imports=("com.metrolist.music.ui.component.DitchTwoTierStorageSection",),
        marker="DITCH_TWO_TIER_STORAGE_IMPORTS",
    )

    begin_tag = "// >>> DITCH_TWO_TIER_STORAGE_SECTION"
    end_tag = "// <<< DITCH_TWO_TIER_STORAGE_SECTION"
    section_block = "\n".join(
        [
            f"        {begin_tag}",
            "        DitchTwoTierStorageSection(",
            "            privateCacheSizeBytes = playerCacheSize + imageCacheSize,",
            "        )",
            "        Spacer(modifier = Modifier.padding(vertical = 8.dp))",
            f"        {end_tag}",
        ]
    )

    if begin_tag in src and end_tag in src:
        src = re.sub(
            rf"[ \t]*{re.escape(begin_tag)}.*?{re.escape(end_tag)}",
            section_block,
            src,
            flags=re.DOTALL,
        )
    else:
        anchor = "        Material3SettingsGroup(\n            title = stringResource(R.string.storage),"
        if anchor in src:
            src = src.replace(anchor, section_block + "\n\n" + anchor, 1)
        else:
            logger.warn("Could not find `R.string.storage` group anchor in StorageSettings.kt.")

    write_text_idempotent(storage_file, src, logger)


def patch_settings_screen(base_kt: Path, logger: PatchLogger) -> None:
    """
    Insert the top-level **PixelPlayer Audio & Offline Engine** section into
    `SettingsScreen.kt` (active across BOTH Material You and Mornye Liquid Glass):
      - Equalizer (`"equalizer"`)
      - Offline Player Settings
      - FFmpeg Lossless Codecs
      - Device Capabilities
      - Import PixelPlayer Backup & Playlists
    """
    settings_file = base_kt / "ui" / "screens" / "settings" / "SettingsScreen.kt"
    if not settings_file.exists():
        logger.warn(f"SettingsScreen.kt not found at {settings_file}; skipping.")
        return

    src = settings_file.read_text(encoding="utf-8")

    begin_tag = "// >>> DITCH_PIXELPLAYER_AUDIO_SETTINGS"
    end_tag = "// <<< DITCH_PIXELPLAYER_AUDIO_SETTINGS"
    section_block = "\n".join(
        [
            f"        {begin_tag}",
            "        Material3SettingsGroup(",
            "            title = stringResource(R.string.ditch_audio_engine_section),",
            "            items = listOf(",
            "                Material3SettingsItem(",
            "                    icon = painterResource(R.drawable.ic_ditch_equalizer),",
            "                    title = { Text(stringResource(R.string.ditch_settings_equalizer_title)) },",
            "                    description = { Text(stringResource(R.string.ditch_settings_equalizer_desc)) },",
            '                    onClick = { navController.navigate("equalizer") },',
            "                ),",
            "                Material3SettingsItem(",
            "                    icon = painterResource(R.drawable.ic_ditch_offline_player),",
            "                    title = { Text(stringResource(R.string.ditch_settings_offline_player_title)) },",
            "                    description = { Text(stringResource(R.string.ditch_settings_offline_player_desc)) },",
            '                    onClick = { navController.navigate("settings/ditch/offline_player") },',
            "                ),",
            "                Material3SettingsItem(",
            "                    icon = painterResource(R.drawable.ic_ditch_ffmpeg),",
            "                    title = { Text(stringResource(R.string.ditch_settings_ffmpeg_title)) },",
            "                    description = { Text(stringResource(R.string.ditch_settings_ffmpeg_desc)) },",
            '                    onClick = { navController.navigate("settings/ditch/ffmpeg_codecs") },',
            "                ),",
            "                Material3SettingsItem(",
            "                    icon = painterResource(R.drawable.ic_ditch_device_caps),",
            "                    title = { Text(stringResource(R.string.ditch_settings_device_caps_title)) },",
            "                    description = { Text(stringResource(R.string.ditch_settings_device_caps_desc)) },",
            '                    onClick = { navController.navigate("settings/ditch/device_capabilities") },',
            "                ),",
            "                Material3SettingsItem(",
            "                    icon = painterResource(R.drawable.ic_ditch_pixelplayer_import),",
            "                    title = { Text(stringResource(R.string.ditch_settings_pixelplayer_import_title)) },",
            "                    description = { Text(stringResource(R.string.ditch_settings_pixelplayer_import_desc)) },",
            '                    onClick = { navController.navigate("settings/ditch/pixelplayer_import") },',
            "                ),",
            "            ),",
            "        )",
            "",
            "        Spacer(modifier = Modifier.height(16.dp))",
            f"        {end_tag}",
        ]
    )

    if begin_tag in src and end_tag in src:
        src = re.sub(
            rf"[ \t]*{re.escape(begin_tag)}.*?{re.escape(end_tag)}",
            section_block,
            src,
            flags=re.DOTALL,
        )
    else:
        anchors = (
            "        // Android Auto Section",
            "        if (hasAndroidAuto) {",
            "        // Privacy & Security Section",
            "        // Storage & Data Section",
        )
        inserted = False
        for anchor in anchors:
            idx = src.find(anchor)
            if idx != -1:
                src = src[:idx] + section_block + "\n\n" + src[idx:]
                inserted = True
                break
        if not inserted:
            logger.warn("Could not locate anchor in SettingsScreen.kt for PixelPlayer section.")

    write_text_idempotent(settings_file, src, logger)


def patch_navigation_builder(base_kt: Path, logger: PatchLogger) -> None:
    """
    Patch `NavigationBuilder.kt` idempotently to:
      - Gate `Screens.Home.route` and `Screens.Search.route` cleanly with
        `LocalDitchOfflineMode.current` (Offline shows local/downloaded music
        and hides online YouTube feeds/search; Online renders native Meld 100%).
      - Register the 4 new Part 4 Settings routes (`offline_player`,
        `ffmpeg_codecs`, `device_capabilities`, `pixelplayer_import`).
    """
    nav_file = base_kt / "ui" / "screens" / "NavigationBuilder.kt"
    if not nav_file.exists():
        logger.warn(f"NavigationBuilder.kt not found at {nav_file}; skipping.")
        return

    src = nav_file.read_text(encoding="utf-8")
    src = ensure_imports(
        src,
        imports=(
            "com.metrolist.music.ui.component.LocalDitchOfflineMode",
            "com.metrolist.music.ui.screens.ditch.DitchDeviceCapabilitiesScreen",
            "com.metrolist.music.ui.screens.ditch.DitchFfmpegCodecsScreen",
            "com.metrolist.music.ui.screens.ditch.DitchOfflineHomeScreen",
            "com.metrolist.music.ui.screens.ditch.DitchOfflinePlayerSettingsScreen",
            "com.metrolist.music.ui.screens.ditch.DitchOfflineSearchScreen",
            "com.metrolist.music.ui.screens.ditch.PixelPlayerImportScreen",
        ),
        marker="DITCH_OFFLINE_STORAGE_NAV_IMPORTS",
    )

    # 1. Gate Home route on LocalDitchOfflineMode
    home_pattern = re.compile(
        r"composable\(Screens\.Home\.route\)\s*\{\s*HomeScreen\(snackbarHostState\s*=\s*snackbarHostState\)\s*\}",
        flags=re.DOTALL,
    )
    home_replacement = (
        "composable(Screens.Home.route) {\n"
        "        if (LocalDitchOfflineMode.current) {\n"
        "            DitchOfflineHomeScreen(navController = navController)\n"
        "        } else {\n"
        "            HomeScreen(snackbarHostState = snackbarHostState)\n"
        "        }\n"
        "    }"
    )
    if "DitchOfflineHomeScreen(navController = navController)" not in src:
        src, count = home_pattern.subn(home_replacement, src, count=1)
        if count == 0:
            logger.warn("Could not match `composable(Screens.Home.route)` anchor in NavigationBuilder.kt.")

    # 2. Gate Search route on LocalDitchOfflineMode
    search_call_pattern = re.compile(
        r"SearchScreen\(\s*pureBlack\s*=\s*pureBlack,\s*savedStateHandle\s*=\s*backStackEntry\.savedStateHandle\s*,?\s*\)",
        flags=re.DOTALL,
    )
    search_call_replacement = (
        "if (LocalDitchOfflineMode.current) {\n"
        "            DitchOfflineSearchScreen(navController = navController)\n"
        "        } else {\n"
        "            SearchScreen(\n"
        "                pureBlack = pureBlack,\n"
        "                savedStateHandle = backStackEntry.savedStateHandle,\n"
        "            )\n"
        "        }"
    )
    if "DitchOfflineSearchScreen(navController = navController)" not in src:
        src, count = search_call_pattern.subn(search_call_replacement, src, count=1)
        if count == 0:
            logger.warn("Could not match `SearchScreen(...)` anchor in NavigationBuilder.kt.")

    # 3. Register Part 4 Settings routes
    routes_begin = "// >>> DITCH_PIXELPLAYER_SETTINGS_ROUTES"
    routes_end = "// <<< DITCH_PIXELPLAYER_SETTINGS_ROUTES"
    routes_block = "\n".join(
        [
            f"    {routes_begin}",
            '    composable("settings/ditch/offline_player") {',
            "        DitchOfflinePlayerSettingsScreen(navController)",
            "    }",
            "",
            '    composable("settings/ditch/ffmpeg_codecs") {',
            "        DitchFfmpegCodecsScreen(navController)",
            "    }",
            "",
            '    composable("settings/ditch/device_capabilities") {',
            "        DitchDeviceCapabilitiesScreen(navController)",
            "    }",
            "",
            '    composable("settings/ditch/pixelplayer_import") {',
            "        PixelPlayerImportScreen(navController)",
            "    }",
            f"    {routes_end}",
        ]
    )

    if routes_begin in src and routes_end in src:
        src = re.sub(
            rf"[ \t]*{re.escape(routes_begin)}.*?{re.escape(routes_end)}",
            routes_block,
            src,
            flags=re.DOTALL,
        )
    else:
        anchor = '    composable("settings/storage") {\n        StorageSettings(navController)\n    }'
        if anchor in src:
            src = src.replace(anchor, anchor + "\n\n" + routes_block, 1)
        else:
            last_brace = src.rfind("}")
            if last_brace != -1:
                src = src[:last_brace] + "\n" + routes_block + "\n}\n"
            else:
                logger.warn("Could not find route anchor in NavigationBuilder.kt.")

    write_text_idempotent(nav_file, src, logger)


# ---------------------------------------------------------------------------
# Step 5: Verification & Entrypoint
# ---------------------------------------------------------------------------


def verify_outputs(repo_root: Path, base_kt: Path, logger: PatchLogger) -> List[str]:
    """Validate XML resources, manifest integrity, and Part 4 Kotlin modules."""
    errors: List[str] = []
    if logger.dry_run:
        return errors

    res_dir = repo_root / "app" / "src" / "main" / "res"
    manifest_path = repo_root / "app" / "src" / "main" / "AndroidManifest.xml"

    strings_xml = res_dir / "values" / "ditch_offline_storage_strings.xml"
    if not strings_xml.exists():
        errors.append(f"Missing strings XML: {strings_xml}")
    else:
        try:
            ET.parse(strings_xml)
        except ET.ParseError as exc:
            errors.append(f"Invalid XML in {strings_xml}: {exc}")

    for name in OFFLINE_STORAGE_VECTORS:
        vec = res_dir / "drawable" / f"{name}.xml"
        if not vec.exists():
            errors.append(f"Missing vector drawable: {vec}")
        else:
            try:
                ET.parse(vec)
            except ET.ParseError as exc:
                errors.append(f"Invalid XML in {vec}: {exc}")

    if manifest_path.exists():
        try:
            ET.parse(manifest_path)
        except ET.ParseError as exc:
            errors.append(f"AndroidManifest.xml failed XML validation: {exc}")

    required_kt = [
        base_kt / "constants" / "DitchOfflineStoragePreferences.kt",
        base_kt / "ditch" / "storage" / "DitchStorageManager.kt",
        base_kt / "ditch" / "audio" / "DitchDeviceAudioInspector.kt",
        base_kt / "ditch" / "pixelplayer" / "PixelPlayerImporter.kt",
        base_kt / "ui" / "component" / "DitchOfflineModeBar.kt",
        base_kt / "ui" / "screens" / "ditch" / "DitchOfflineHomeScreen.kt",
        base_kt / "ui" / "screens" / "ditch" / "DitchPixelPlayerSettingsScreens.kt",
    ]
    for path in required_kt:
        if not path.exists():
            errors.append(f"Missing generated Kotlin module: {path}")

    part3_dep = base_kt / "ditch" / "mornye" / "MornyeDuplicateFilter.kt"
    if not part3_dep.exists():
        logger.warn(
            "Part 3 file `MornyeDuplicateFilter.kt` not found yet. "
            "Run scripts 1, 2, 3, and 4 in order before compiling."
        )

    return errors


def detect_repo_root(explicit_root: Optional[str]) -> Path:
    if explicit_root:
        return Path(explicit_root).expanduser().resolve()
    cwd = Path.cwd().resolve()
    if (cwd / "app" / "src" / "main").exists():
        return cwd
    parent_root = Path(__file__).resolve().parent.parent
    if (parent_root / "app" / "src" / "main").exists():
        return parent_root
    return cwd


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Part 4: Implement One-Tap Online/Offline Mode, Two-Tier Storage & PixelPlayer Settings."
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
    base_kt = resolve_kotlin_base_dir(repo_root)

    logger.info(f"Repository root: {repo_root}")
    logger.info(f"Kotlin base dir: {base_kt}")

    # 1. Generate XML-validated vector drawables & strings
    generate_resources(res_dir, logger)

    # 2. Ensure required audio/network manifest permissions without altering DitchAlias1..3
    patch_manifest_permissions(manifest_path, logger)

    # 3. Generate Offline Mode, Two-Tier Storage, Device Capabilities, FFmpeg & PixelPlayer modules
    generate_kotlin_modules(base_kt, logger)

    # 4. Patch existing Meld & Part 2/3 files idempotently
    patch_mornye_glass_top_bar(base_kt, logger)
    patch_main_activity(base_kt, logger)
    patch_storage_settings(base_kt, logger)
    patch_settings_screen(base_kt, logger)
    patch_navigation_builder(base_kt, logger)

    # 5. Verify generated outputs
    errors = verify_outputs(repo_root, base_kt, logger)

    print("\n" + "=" * 68)
    print("Ditch Part 4 Summary (Offline Mode, Two-Tier Storage & PixelPlayer)")
    print("=" * 68)
    print(f"  Created  : {logger.created}")
    print(f"  Updated  : {logger.updated}")
    print(f"  Unchanged: {logger.unchanged}")
    print(f"  Warnings : {len(logger.warnings)}")
    print(f"  Errors   : {len(errors)}")

    if errors:
        print("\nVerification Errors:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("\nAll 4 Ditch build scripts are complete! Run scripts 1 -> 2 -> 3 -> 4 in order.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
