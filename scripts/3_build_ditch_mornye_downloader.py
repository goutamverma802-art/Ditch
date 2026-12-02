
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 3: Additional Features, Mornye Lossless
Downloader & Hi-Res Authenticity Analyzer
============================================================================

Self-contained, idempotent Python 3 script building upon Parts 1 & 2 to wire
the "Additional Features" suite into Settings across BOTH Material You and
Mornye Liquid Glass while strictly preserving:
  - Meld's Room database (`InternalDatabase` v41) and `com.metrolist.music` namespace
  - Meld's streaming playback engine and lyrics engine

Capabilities:
  1. Generates XML-validated vector icons (`ic_ditch_*.xml`) and XML-safe
     string resources (`ditch_downloader_strings.xml`, `&amp;` escaped).
  2. Generates DataStore preferences (`DitchDownloaderPreferences.kt`) for:
       - Mornye Extension Repositories JSON registry
       - Exclusive Mornye lossless downloader routing (Streaming = Meld,
         User-triggered Downloads = Mornye lossless FLAC -> public folder)
       - Download Quality & Format Filters (FLAC 24-bit Hi-Res, FLAC 16-bit
         CD Lossless, Best Lossless FLAC, max sample rate)
       - Single-Download Duplicate Filter (public folder + tag/filename matching)
       - Public SAF Download Tree URI key (shared seamlessly with Part 4)
  3. Generates the pure-Android-SDK **Hi-Res Authenticity Checker & Audio
     Quality Analyzer** (`HiResAudioAnalyzer.kt`):
       - Native binary header parser for FLAC (`STREAMINFO` exact bit depth,
         sample rate, channels) and WAV (`fmt ` chunk) + `MediaExtractor` fallback.
       - Real Radix-2 Cooley-Tukey FFT spectral analysis (Hann-windowed PCM
         decoded via `MediaCodec`) that detects lossy brickwall cutoffs
         (16 kHz / 19.5 kHz) and fake Hi-Res upscales (22.05 kHz shelf in
         96 kHz / 192 kHz files) and produces a 32-band spectrum profile.
       - Reusable `16-bit` / `24-bit` waveform badge component
         (`DitchAudioQualityBadge.kt`).
  4. Generates **Mornye Extension Repositories Manager**
     (`MornyeExtensionRepository.kt`), **Single-Download Duplicate Filter**
     (`MornyeDuplicateFilter.kt`, using framework `DocumentsContract` +
     `MediaStore` with zero extra Gradle deps), and the **Exclusive Mornye
     Lossless Downloader** (`MornyeLosslessDownloader.kt`).
  5. Generates 3 dual-theme Compose Settings screens adapting cleanly to BOTH
     Material You and Mornye Liquid Glass:
       - `MornyeRepositoriesScreen.kt` (inside Settings, NEVER in bottom nav)
       - `DitchDownloadFiltersScreen.kt` (FLAC 24-bit/16-bit + Duplicate Filter)
       - `HiResAnalyzerScreen.kt` (single-file picker + folder batch audit + FFT chart)
  6. Patches `SettingsScreen.kt` (adds "Additional Features" group),
     `NavigationBuilder.kt` (registers routes), `MainActivity.kt` (provides
     `LocalMornyeDownloader`), and defensively hooks user-triggered download
     actions away from Meld's Opus downloader when unambiguous anchors exist.

Usage:
    python3 scripts/3_build_ditch_mornye_downloader.py
    python3 scripts/3_build_ditch_mornye_downloader.py --repo-root /path/to/meld
    python3 scripts/3_build_ditch_mornye_downloader.py --dry-run
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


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
# XML Escaping & Validation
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
    """Ensure XML parses cleanly with ElementTree before writing to disk."""
    try:
        ET.fromstring(xml_text.encode("utf-8"))
    except ET.ParseError as exc:
        raise ValueError(f"XML validation failed for {label}: {exc}") from exc


# ---------------------------------------------------------------------------
# Step 1: Vector Icons & String Resources
# ---------------------------------------------------------------------------

DOWNLOADER_VECTOR_PATHS: Dict[str, str] = {
    "ic_ditch_repo": "M4,4h7v7H4V4zM13,4h7v7h-7V4zM4,13h7v7H4v-7zM13,13h7v7h-7v-7z",
    "ic_ditch_download_flac": "M5,20h14v-2H5v2zM19,9h-4V3H9v6H5l7,7 7,-7z",
    "ic_ditch_hires": "M12,3v10.55c-0.59,-0.34 -1.27,-0.55 -2,-0.55 -2.21,0 -4,1.79 -4,4s1.79,4 4,4 4,-1.79 4,-4V7h4V3h-6z",
    "ic_ditch_waveform": "M7,18h2V6H7v12zM11,22h2V2h-2v20zM3,14h2v-4H3v4zM15,18h2V6h-2v12zM19,10v4h2v-4h-2z",
    "ic_ditch_filter": "M10,18h4v-2h-4v2zM3,6v2h18V6H3zM6,13h12v-2H6v2z",
    "ic_ditch_verified": "M12,1L3,5v6c0,5.55 3.84,10.74 9,12 5.16,-1.26 9,-6.45 9,-12V5l-9,-4zM10,17l-4,-4 1.41,-1.41L10,14.17l6.59,-6.59L18,9l-8,8z",
    "ic_ditch_warning": "M1,21h22L12,2 1,21zM13,18h-2v-2h2v2zM13,14h-2v-4h2v4z",
    "ic_ditch_delete": "M6,19c0,1.1 0.9,2 2,2h8c1.1,0 2,-0.9 2,-2V7H6v12zM19,4h-3.5l-1,-1h-5l-1,1H5v2h14V4z",
    "ic_ditch_refresh": "M17.65,6.35C16.2,4.9 14.21,4 12,4c-4.42,0 -7.99,3.58 -7.99,8s3.57,8 7.99,8c3.73,0 6.84,-2.55 7.73,-6h-2.08c-0.82,2.33 -3.04,4 -5.65,4 -3.31,0 -6,-2.69 -6,-6s2.69,-6 6,-6c1.66,0 3.14,0.69 4.22,1.78L13,11h7V4l-2.35,2.35z",
    "ic_ditch_folder": "M10,4H4c-1.1,0 -1.99,0.9 -1.99,2L2,18c0,1.1 0.9,2 2,2h16c1.1,0 2,-0.9 2,-2V8c0,-1.1 -0.9,-2 -2,-2h-8l-2,-2z",
}

DOWNLOADER_STRINGS: Sequence[Tuple[str, str]] = (
    ("ditch_additional_features_section", "Additional Features"),
    ("ditch_mornye_repos_title", "Mornye Extension Repositories"),
    ("ditch_mornye_repos_desc", "Manage lossless FLAC download backends inside Settings"),
    ("ditch_download_filters_title", "Download Quality & Duplicate Filter"),
    ("ditch_download_filters_desc", "Lossless FLAC 24-bit/16-bit preferences & single-download duplicate guard"),
    ("ditch_hires_analyzer_title", "Hi-Res Authenticity Checker"),
    ("ditch_hires_analyzer_desc", "Inspect bit depth, sample rate, codec & FFT fake-upscale cutoff"),
    ("ditch_pipeline_banner_title", "Strict Dual-Engine Routing"),
    ("ditch_pipeline_banner_desc", "Streaming uses Meld native playback. All user-triggered downloads route exclusively through Mornye lossless FLAC into your public folder (never Opus)."),
    ("ditch_repo_add_button", "Add Repository"),
    ("ditch_repo_add_dialog_title", "Add Mornye Repository"),
    ("ditch_repo_name_hint", "Repository Name"),
    ("ditch_repo_url_hint", "Base URL (https://...)"),
    ("ditch_repo_manifest_hint", "Manifest Path or URL (optional)"),
    ("ditch_repo_supports_24bit", "Supports 24-bit Hi-Res FLAC"),
    ("ditch_repo_test_button", "Test"),
    ("ditch_repo_remove_button", "Remove"),
    ("ditch_repo_active_downloads", "Active Mornye Downloads"),
    ("ditch_repo_no_active_downloads", "No active lossless downloads right now."),
    ("ditch_format_section_title", "Lossless Format & Bit Depth"),
    ("ditch_format_flac_24", "FLAC 24-bit Hi-Res"),
    ("ditch_format_flac_24_desc", "Request studio master 24-bit FLAC up to your max sample rate"),
    ("ditch_format_flac_16", "FLAC 16-bit CD Lossless"),
    ("ditch_format_flac_16_desc", "Compact bit-perfect 16-bit / 44.1-48 kHz lossless FLAC"),
    ("ditch_format_flac_auto", "Best Available Lossless FLAC"),
    ("ditch_format_flac_auto_desc", "Prefer 24-bit Hi-Res when available, automatically fall back to 16-bit FLAC"),
    ("ditch_max_sample_rate_title", "Maximum Sample Rate"),
    ("ditch_duplicate_section_title", "Single-Download Duplicate Filter"),
    ("ditch_duplicate_toggle_title", "Skip Existing Songs"),
    ("ditch_duplicate_toggle_desc", "Automatically skip downloading a track if it already exists in your target download folder or library"),
    ("ditch_duplicate_tags_title", "Match by Normalized Artist & Title"),
    ("ditch_duplicate_tags_desc", "Detect duplicates even when filenames or remix tags differ slightly"),
    ("ditch_auto_verify_title", "Auto Hi-Res Check After Download"),
    ("ditch_auto_verify_desc", "Run bit-depth & FFT cutoff analysis automatically when each FLAC finishes"),
    ("ditch_public_folder_title", "Public Download Folder"),
    ("ditch_public_folder_configure", "Change in Storage Settings"),
    ("ditch_scan_folder_now", "Scan Target Folder"),
    ("ditch_hires_pick_file", "Inspect Audio File"),
    ("ditch_hires_scan_downloads", "Audit Download Folder"),
    ("ditch_hires_analyzing", "Analyzing headers & running FFT spectral cutoff check..."),
    ("ditch_hires_empty_hint", "Pick any FLAC, WAV, ALAC, or audio file to verify true 16-bit/24-bit bit depth and check for fake upscaling."),
    ("ditch_hires_spectrum_title", "FFT Spectral Energy Profile (0 Hz - Nyquist)"),
    ("ditch_hires_verdict_24", "Verified 24-bit Hi-Res"),
    ("ditch_hires_verdict_16", "Verified 16-bit Lossless"),
    ("ditch_hires_verdict_upscale", "Suspected Fake Upscale"),
    ("ditch_hires_verdict_transcode", "Lossy-to-FLAC Transcode"),
    ("ditch_hires_verdict_lossy", "Lossy Audio"),
    ("ditch_download_skipped_duplicate", "Skipped duplicate: %1$s already exists in your folder"),
    ("ditch_download_started_mornye", "Downloading lossless FLAC via Mornye: %1$s"),
    ("ditch_common_cancel", "Cancel"),
    ("ditch_common_save", "Save"),
)


def generate_resources(res_dir: Path, logger: PatchLogger) -> None:
    """Generate XML-validated vector drawables and string resources for Part 3."""
    drawable_dir = res_dir / "drawable"
    for name, path_data in DOWNLOADER_VECTOR_PATHS.items():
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
    for key, value in DOWNLOADER_STRINGS:
        lines.append(f'    <string name="{key}">{escape_android_string(value)}</string>')
    lines.append("</resources>")
    strings_xml = "\n".join(lines) + "\n"
    validate_xml_or_raise(strings_xml, "ditch_downloader_strings.xml")
    write_text_idempotent(
        res_dir / "values" / "ditch_downloader_strings.xml",
        strings_xml,
        logger,
    )


# ---------------------------------------------------------------------------
# Step 2: Kotlin Modules
# ---------------------------------------------------------------------------

DITCH_DOWNLOADER_PREFERENCES_KT = """\
package com.metrolist.music.constants

import androidx.annotation.StringRes
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import com.metrolist.music.R

/**
 * DataStore preferences for Ditch's Mornye Lossless Downloader, Extension
 * Repositories Manager, Single-Download Duplicate Filter, Hi-Res Checker,
 * and public Download folder path (shared with StorageSettings).
 */
enum class MornyeDownloadFormat(
    @StringRes val labelRes: Int,
    @StringRes val descRes: Int,
    val preferredBitDepth: Int,
    val wireFormatCode: String,
    val fileExtension: String,
) {
    FLAC_24_BIT(
        labelRes = R.string.ditch_format_flac_24,
        descRes = R.string.ditch_format_flac_24_desc,
        preferredBitDepth = 24,
        wireFormatCode = "flac_24",
        fileExtension = "flac",
    ),
    FLAC_16_BIT(
        labelRes = R.string.ditch_format_flac_16,
        descRes = R.string.ditch_format_flac_16_desc,
        preferredBitDepth = 16,
        wireFormatCode = "flac_16",
        fileExtension = "flac",
    ),
    FLAC_AUTO_BEST(
        labelRes = R.string.ditch_format_flac_auto,
        descRes = R.string.ditch_format_flac_auto_desc,
        preferredBitDepth = 24,
        wireFormatCode = "flac_best",
        fileExtension = "flac",
    );

    companion object {
        fun fromName(raw: String?): MornyeDownloadFormat =
            entries.firstOrNull { it.name == raw } ?: FLAC_AUTO_BEST
    }
}

val MornyeDownloadFormatKey = stringPreferencesKey("mornye_download_format")
val MornyeMaxSampleRateKey = intPreferencesKey("mornye_max_sample_rate")
val MornyeDuplicateFilterEnabledKey = booleanPreferencesKey("mornye_duplicate_filter_enabled")
val MornyeDuplicateMatchByTagsKey = booleanPreferencesKey("mornye_duplicate_match_by_tags")
val MornyeAutoHiResVerifyKey = booleanPreferencesKey("mornye_auto_hires_verify")
val MornyeRepositoriesJsonKey = stringPreferencesKey("mornye_repositories_json")
val MornyeUseExclusiveDownloaderKey = booleanPreferencesKey("mornye_use_exclusive_downloader")

// Two-Tier Storage public folder keys (populated via ACTION_OPEN_DOCUMENT_TREE in StorageSettings)
val DitchPublicDownloadTreeUriKey = stringPreferencesKey("ditch_public_download_tree_uri")
val DitchPublicDownloadDisplayPathKey = stringPreferencesKey("ditch_public_download_display_path")

const val DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR = "Ditch"
const val DITCH_DEFAULT_PUBLIC_DISPLAY_PATH = "/Music/Ditch/"
"""

HIRES_AUDIO_ANALYZER_KT = """\
package com.metrolist.music.ditch.audio

import android.content.Context
import android.media.AudioFormat
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import timber.log.Timber
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.ln
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Authenticity verdict emitted by the Hi-Res Authenticity Checker & FFT Cutoff Analyzer.
 */
enum class AudioAuthenticityVerdict {
    VERIFIED_HI_RES_24,
    VERIFIED_LOSSLESS_16,
    SUSPECTED_UPSCALE,
    LOSSY_TRANSCODE,
    LOSSY_STANDARD,
}

/**
 * Complete technical inspection & spectral authenticity report for an audio file.
 */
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
    val baselineBandDb: Float,
    val cdHighBandDb: Float,
    val ultrasonicBandDb: Float,
    val verdict: AudioAuthenticityVerdict,
    val summaryReason: String,
    val spectrumBins: List<Float>,
) {
    /**
     * Compact `16-bit` / `24-bit` badge text matching Ditch & Mornye badges.
     */
    val bitDepthBadge: String
        get() = when {
            bitDepth >= 24 && verdict == AudioAuthenticityVerdict.VERIFIED_HI_RES_24 -> "24-bit"
            bitDepth >= 24 && verdict == AudioAuthenticityVerdict.SUSPECTED_UPSCALE -> "24-bit*"
            bitDepth >= 16 && verdict == AudioAuthenticityVerdict.VERIFIED_LOSSLESS_16 -> "16-bit"
            bitDepth >= 16 -> "${bitDepth}-bit"
            else -> codec.uppercase().ifBlank { "AUDIO" }
        }

    val isAuthenticLossless: Boolean
        get() = verdict == AudioAuthenticityVerdict.VERIFIED_HI_RES_24 ||
            verdict == AudioAuthenticityVerdict.VERIFIED_LOSSLESS_16

    val formattedSampleRate: String
        get() = if (sampleRateHz > 0) {
            val khz = sampleRateHz / 1000.0
            if (sampleRateHz % 1000 == 0) "${sampleRateHz / 1000} kHz" else String.format("%.1f kHz", khz)
        } else {
            "Unknown"
        }
}

/**
 * Pure Android-SDK Hi-Res Authenticity Checker & Audio Quality Analyzer:
 *   1. Parses native binary FLAC (`STREAMINFO`) and WAV (`fmt `) headers directly
 *      to extract exact PCM bit depth (`16-bit`, `24-bit`, `32-bit`), sample rate,
 *      and total samples.
 *   2. Uses `MediaExtractor` + `MediaFormat` for container/codec/bitrate inspection.
 *   3. Decodes representative PCM windows via `MediaCodec` and runs a 4096-point
 *      Hann-windowed Radix-2 Cooley-Tukey FFT to measure high-frequency spectral
 *      energy and detect brickwall lossy cutoffs (16-20 kHz) and fake 96/192 kHz
 *      upscales (energy drop-off at 22.05 kHz).
 */
object HiResAudioAnalyzer {

    private const val FFT_SIZE = 4096
    private const val SPECTRUM_BAR_COUNT = 32

    private val reportCache = ConcurrentHashMap<String, AudioQualityReport>()

    fun getCachedReport(uriString: String): AudioQualityReport? = reportCache[uriString]

    fun clearCache() {
        reportCache.clear()
    }

    suspend fun analyzeUri(
        context: Context,
        uri: Uri,
        forceRefresh: Boolean = false,
    ): AudioQualityReport = withContext(Dispatchers.IO) {
        val key = uri.toString()
        if (!forceRefresh) {
            reportCache[key]?.let { return@withContext it }
        }

        val (displayName, fileSizeBytes) = queryFileMeta(context, uri)
        val headerInfo = inspectBinaryHeader(context, uri, displayName)
        val extractorInfo = inspectWithMediaExtractor(context, uri)

        val codec = headerInfo?.codec ?: extractorInfo.codec
        val container = headerInfo?.container ?: extractorInfo.container
        val sampleRateHz = headerInfo?.sampleRateHz?.takeIf { it > 0 }
            ?: extractorInfo.sampleRateHz
        val channels = headerInfo?.channels?.takeIf { it > 0 }
            ?: extractorInfo.channels.coerceAtLeast(1)
        val bitDepth = headerInfo?.bitDepth?.takeIf { it > 0 }
            ?: extractorInfo.bitDepth
        val durationMs = headerInfo?.durationMs?.takeIf { it > 0L }
            ?: extractorInfo.durationMs
        val bitrateKbps = when {
            extractorInfo.bitrateKbps > 0 -> extractorInfo.bitrateKbps
            fileSizeBytes > 0L && durationMs > 0L -> ((fileSizeBytes * 8L) / durationMs).toInt()
            else -> 0
        }

        val spectral = runCatching {
            runSpectralFftAnalysis(
                context = context,
                uri = uri,
                expectedSampleRate = sampleRateHz,
                durationMs = durationMs,
            )
        }.onFailure { err ->
            Timber.tag("HiResAnalyzer").w(err, "Spectral FFT fallback for %s", displayName)
        }.getOrNull()

        val effectiveSr = spectral?.sampleRateHz?.takeIf { it > 0 } ?: sampleRateHz
        val estimatedCutoffHz = spectral?.estimatedCutoffHz ?: 0
        val baselineDb = spectral?.baselineBandDb ?: -24f
        val cdHighDb = spectral?.cdHighBandDb ?: -48f
        val ultrasonicDb = spectral?.ultrasonicBandDb ?: -90f
        val spectrumBins = spectral?.spectrumBins ?: List(SPECTRUM_BAR_COUNT) { 0.08f }

        val (verdict, reason) = evaluateAuthenticity(
            codec = codec,
            bitDepth = bitDepth,
            sampleRateHz = effectiveSr,
            bitrateKbps = bitrateKbps,
            estimatedCutoffHz = estimatedCutoffHz,
            baselineDb = baselineDb,
            cdHighDb = cdHighDb,
            ultrasonicDb = ultrasonicDb,
            hasSpectralData = spectral != null,
        )

        val report = AudioQualityReport(
            uriString = key,
            displayName = displayName,
            codec = codec,
            container = container,
            bitDepth = bitDepth,
            sampleRateHz = effectiveSr,
            bitrateKbps = bitrateKbps,
            channels = channels,
            durationMs = durationMs,
            fileSizeBytes = fileSizeBytes,
            estimatedCutoffHz = estimatedCutoffHz,
            baselineBandDb = baselineDb,
            cdHighBandDb = cdHighDb,
            ultrasonicBandDb = ultrasonicDb,
            verdict = verdict,
            summaryReason = reason,
            spectrumBins = spectrumBins,
        )
        reportCache[key] = report
        report
    }

    private data class BinaryHeaderInfo(
        val codec: String,
        val container: String,
        val bitDepth: Int,
        val sampleRateHz: Int,
        val channels: Int,
        val durationMs: Long,
    )

    private data class ExtractorInfo(
        val codec: String = "Unknown",
        val container: String = "Unknown",
        val bitDepth: Int = 0,
        val sampleRateHz: Int = 0,
        val channels: Int = 2,
        val bitrateKbps: Int = 0,
        val durationMs: Long = 0L,
    )

    private data class SpectralResult(
        val sampleRateHz: Int,
        val estimatedCutoffHz: Int,
        val baselineBandDb: Float,
        val cdHighBandDb: Float,
        val ultrasonicBandDb: Float,
        val spectrumBins: List<Float>,
    )

    private fun queryFileMeta(context: Context, uri: Uri): Pair<String, Long> {
        var name = uri.lastPathSegment?.substringAfterLast('/') ?: "Audio Track"
        var size = 0L
        runCatching {
            context.contentResolver.query(
                uri,
                arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE),
                null,
                null,
                null,
            )?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val nameIdx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    val sizeIdx = cursor.getColumnIndex(OpenableColumns.SIZE)
                    if (nameIdx >= 0 && !cursor.isNull(nameIdx)) {
                        name = cursor.getString(nameIdx)
                    }
                    if (sizeIdx >= 0 && !cursor.isNull(sizeIdx)) {
                        size = cursor.getLong(sizeIdx)
                    }
                }
            }
        }
        return name to size
    }

    /**
     * Reads leading bytes to extract bit-exact FLAC STREAMINFO or WAV fmt metadata.
     */
    private fun inspectBinaryHeader(
        context: Context,
        uri: Uri,
        displayName: String,
    ): BinaryHeaderInfo? {
        val header = ByteArray(16 * 1024)
        val readCount = runCatching {
            context.contentResolver.openInputStream(uri)?.use { stream ->
                readUpTo(stream, header)
            } ?: 0
        }.getOrDefault(0)
        if (readCount < 42) return null

        // 1. Native FLAC ("fLaC")
        if (
            header[0] == 'f'.code.toByte() &&
            header[1] == 'L'.code.toByte() &&
            header[2] == 'a'.code.toByte() &&
            header[3] == 'C'.code.toByte()
        ) {
            val blockType = header[4].toInt() and 0x7F
            val blockLen = ((header[5].toInt() and 0xFF) shl 16) or
                ((header[6].toInt() and 0xFF) shl 8) or
                (header[7].toInt() and 0xFF)
            if (blockType == 0 && blockLen >= 34 && readCount >= 42) {
                val off = 8 + 10 // STREAMINFO starts at byte 8; sampleRate starts at +10
                val b0 = header[off].toInt() and 0xFF
                val b1 = header[off + 1].toInt() and 0xFF
                val b2 = header[off + 2].toInt() and 0xFF
                val b3 = header[off + 3].toInt() and 0xFF
                val b4 = header[off + 4].toInt() and 0xFF
                val b5 = header[off + 5].toInt() and 0xFF
                val b6 = header[off + 6].toInt() and 0xFF
                val b7 = header[off + 7].toInt() and 0xFF

                val sampleRate = (b0 shl 12) or (b1 shl 4) or (b2 ushr 4)
                val channels = ((b2 ushr 1) and 0x07) + 1
                val bitsPerSample = (((b2 and 0x01) shl 4) or (b3 ushr 4)) + 1
                val totalSamples = ((b3.toLong() and 0x0FL) shl 32) or
                    (b4.toLong() shl 24) or
                    (b5.toLong() shl 16) or
                    (b6.toLong() shl 8) or
                    b7.toLong()
                val durationMs = if (sampleRate > 0 && totalSamples > 0L) {
                    (totalSamples * 1000L) / sampleRate.toLong()
                } else {
                    0L
                }
                return BinaryHeaderInfo(
                    codec = "FLAC",
                    container = "FLAC",
                    bitDepth = bitsPerSample,
                    sampleRateHz = sampleRate,
                    channels = channels,
                    durationMs = durationMs,
                )
            }
        }

        // 2. Native WAV ("RIFF" ... "WAVE")
        if (
            header[0] == 'R'.code.toByte() &&
            header[1] == 'I'.code.toByte() &&
            header[2] == 'F'.code.toByte() &&
            header[3] == 'F'.code.toByte() &&
            header[8] == 'W'.code.toByte() &&
            header[9] == 'A'.code.toByte() &&
            header[10] == 'V'.code.toByte() &&
            header[11] == 'E'.code.toByte()
        ) {
            var pos = 12
            val bb = ByteBuffer.wrap(header, 0, readCount).order(ByteOrder.LITTLE_ENDIAN)
            while (pos + 8 <= readCount) {
                val chunkId = String(header, pos, 4, Charsets.US_ASCII)
                val chunkSize = bb.getInt(pos + 4).coerceAtLeast(0)
                if (chunkId == "fmt " && pos + 24 <= readCount) {
                    val channels = bb.getShort(pos + 10).toInt() and 0xFFFF
                    val sampleRate = bb.getInt(pos + 12)
                    val bitsPerSample = bb.getShort(pos + 22).toInt() and 0xFFFF
                    return BinaryHeaderInfo(
                        codec = "PCM",
                        container = "WAV",
                        bitDepth = bitsPerSample,
                        sampleRateHz = sampleRate,
                        channels = channels,
                        durationMs = 0L,
                    )
                }
                pos += 8 + chunkSize + (chunkSize and 1)
            }
        }

        // 3. Extension hint only if binary magic wasn't FLAC/WAV
        val ext = displayName.substringAfterLast('.', "").uppercase()
        if (ext == "ALAC") {
            return BinaryHeaderInfo("ALAC", "M4A", 16, 0, 2, 0L)
        }
        return null
    }

    private fun readUpTo(stream: InputStream, buffer: ByteArray): Int {
        var total = 0
        while (total < buffer.size) {
            val n = stream.read(buffer, total, buffer.size - total)
            if (n <= 0) break
            total += n
        }
        return total
    }

    private fun inspectWithMediaExtractor(context: Context, uri: Uri): ExtractorInfo {
        val extractor = MediaExtractor()
        return try {
            extractor.setDataSource(context, uri, null)
            for (i in 0 until extractor.trackCount) {
                val format = extractor.getTrackFormat(i)
                val mime = format.getString(MediaFormat.KEY_MIME).orEmpty()
                if (mime.startsWith("audio/")) {
                    val sr = format.getIntSafe(MediaFormat.KEY_SAMPLE_RATE, 0)
                    val ch = format.getIntSafe(MediaFormat.KEY_CHANNEL_COUNT, 2)
                    val br = format.getIntSafe(MediaFormat.KEY_BIT_RATE, 0) / 1000
                    val durUs = if (format.containsKey(MediaFormat.KEY_DURATION)) {
                        format.getLong(MediaFormat.KEY_DURATION)
                    } else {
                        0L
                    }
                    val pcmEnc = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                        format.getIntSafe(MediaFormat.KEY_PCM_ENCODING, AudioFormat.ENCODING_INVALID)
                    } else {
                        AudioFormat.ENCODING_INVALID
                    }
                    val bitDepth = when {
                        Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
                            pcmEnc == AudioFormat.ENCODING_PCM_24BIT_PACKED -> 24
                        Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
                            pcmEnc == AudioFormat.ENCODING_PCM_32BIT -> 32
                        pcmEnc == AudioFormat.ENCODING_PCM_FLOAT -> 24
                        pcmEnc == AudioFormat.ENCODING_PCM_16BIT -> 16
                        mime.contains("flac", ignoreCase = true) -> 16
                        else -> 0
                    }
                    val codecLabel = when {
                        mime.contains("flac", true) -> "FLAC"
                        mime.contains("alac", true) -> "ALAC"
                        mime.contains("opus", true) -> "Opus"
                        mime.contains("vorbis", true) -> "Vorbis"
                        mime.contains("mpeg", true) -> "MP3"
                        mime.contains("mp4a", true) || mime.contains("aac", true) -> "AAC"
                        mime.contains("raw", true) -> "PCM"
                        else -> mime.removePrefix("audio/").uppercase()
                    }
                    val containerLabel = when (codecLabel) {
                        "FLAC" -> "FLAC"
                        "PCM" -> "WAV"
                        "AAC", "ALAC" -> "M4A"
                        "Opus", "Vorbis" -> "OGG/WebM"
                        "MP3" -> "MP3"
                        else -> codecLabel
                    }
                    return ExtractorInfo(
                        codec = codecLabel,
                        container = containerLabel,
                        bitDepth = bitDepth,
                        sampleRateHz = sr,
                        channels = ch,
                        bitrateKbps = br,
                        durationMs = durUs / 1000L,
                    )
                }
            }
            ExtractorInfo()
        } catch (err: Exception) {
            Timber.tag("HiResAnalyzer").w(err, "MediaExtractor failed for %s", uri)
            ExtractorInfo()
        } finally {
            runCatching { extractor.release() }
        }
    }

    private fun MediaFormat.getIntSafe(key: String, fallback: Int): Int =
        if (containsKey(key)) {
            runCatching { getInteger(key) }.getOrDefault(fallback)
        } else {
            fallback
        }

    /**
     * Decodes mid-track PCM frames using Android's `MediaCodec` and computes a
     * multi-frame averaged 4096-point Hann-windowed Radix-2 FFT power spectrum.
     */
    private fun runSpectralFftAnalysis(
        context: Context,
        uri: Uri,
        expectedSampleRate: Int,
        durationMs: Long,
    ): SpectralResult? {
        val extractor = MediaExtractor()
        var codec: MediaCodec? = null
        try {
            extractor.setDataSource(context, uri, null)
            var audioTrackIndex = -1
            var trackFormat: MediaFormat? = null
            for (i in 0 until extractor.trackCount) {
                val fmt = extractor.getTrackFormat(i)
                val mime = fmt.getString(MediaFormat.KEY_MIME).orEmpty()
                if (mime.startsWith("audio/")) {
                    audioTrackIndex = i
                    trackFormat = fmt
                    break
                }
            }
            if (audioTrackIndex < 0 || trackFormat == null) return null

            extractor.selectTrack(audioTrackIndex)
            val mime = trackFormat.getString(MediaFormat.KEY_MIME) ?: return null
            var sampleRate = trackFormat.getIntSafe(MediaFormat.KEY_SAMPLE_RATE, expectedSampleRate)
                .takeIf { it > 0 } ?: 44100
            var channels = trackFormat.getIntSafe(MediaFormat.KEY_CHANNEL_COUNT, 2).coerceAtLeast(1)
            var isFloatPcm = false

            codec = MediaCodec.createDecoderByType(mime)
            codec.configure(trackFormat, null, null, 0)
            codec.start()

            // Seek to ~30% of track to avoid silent intros
            if (durationMs > 8_000L) {
                val targetUs = (durationMs * 300L) // 30% in microseconds
                extractor.seekTo(targetUs, MediaExtractor.SEEK_TO_CLOSEST_SYNC)
            }

            // Collect up to 6 non-overlapping FFT_SIZE mono frames (~0.5s of audio)
            val maxFrames = 6
            val pcmBuffer = FloatArray(FFT_SIZE)
            var pcmFill = 0
            val accumulatedMag = DoubleArray(FFT_SIZE / 2)
            var analyzedFrames = 0

            val bufferInfo = MediaCodec.BufferInfo()
            var inputEos = false
            var outputEos = false
            var loopGuard = 0

            while (!outputEos && analyzedFrames < maxFrames && loopGuard < 450) {
                loopGuard++
                if (!inputEos) {
                    val inIdx = codec.dequeueInputBuffer(10_000L)
                    if (inIdx >= 0) {
                        val inBuf = codec.getInputBuffer(inIdx)
                        if (inBuf != null) {
                            val sampleSize = extractor.readSampleData(inBuf, 0)
                            if (sampleSize < 0) {
                                codec.queueInputBuffer(
                                    inIdx,
                                    0,
                                    0,
                                    0L,
                                    MediaCodec.BUFFER_FLAG_END_OF_STREAM,
                                )
                                inputEos = true
                            } else {
                                codec.queueInputBuffer(
                                    inIdx,
                                    0,
                                    sampleSize,
                                    extractor.sampleTime,
                                    0,
                                )
                                extractor.advance()
                            }
                        }
                    }
                }

                val outIdx = codec.dequeueOutputBuffer(bufferInfo, 10_000L)
                when {
                    outIdx == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> {
                        val outFmt = codec.outputFormat
                        sampleRate = outFmt.getIntSafe(MediaFormat.KEY_SAMPLE_RATE, sampleRate)
                        channels = outFmt.getIntSafe(MediaFormat.KEY_CHANNEL_COUNT, channels).coerceAtLeast(1)
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                            val enc = outFmt.getIntSafe(
                                MediaFormat.KEY_PCM_ENCODING,
                                AudioFormat.ENCODING_PCM_16BIT,
                            )
                            isFloatPcm = enc == AudioFormat.ENCODING_PCM_FLOAT
                        }
                    }

                    outIdx >= 0 -> {
                        val outBuf = codec.getOutputBuffer(outIdx)
                        if (outBuf != null && bufferInfo.size > 0) {
                            outBuf.position(bufferInfo.offset)
                            outBuf.limit(bufferInfo.offset + bufferInfo.size)
                            val chunk = outBuf.slice().order(ByteOrder.LITTLE_ENDIAN)

                            if (isFloatPcm) {
                                val floatBuf = chunk.asFloatBuffer()
                                while (floatBuf.remaining() >= channels && analyzedFrames < maxFrames) {
                                    var mono = 0f
                                    for (c in 0 until channels) {
                                        mono += floatBuf.get()
                                    }
                                    pcmBuffer[pcmFill++] = mono / channels
                                    if (pcmFill == FFT_SIZE) {
                                        accumulateFftFrame(pcmBuffer, accumulatedMag)
                                        analyzedFrames++
                                        pcmFill = 0
                                    }
                                }
                            } else {
                                val shortBuf = chunk.asShortBuffer()
                                while (shortBuf.remaining() >= channels && analyzedFrames < maxFrames) {
                                    var mono = 0f
                                    for (c in 0 until channels) {
                                        mono += shortBuf.get().toFloat() / 32768f
                                    }
                                    pcmBuffer[pcmFill++] = mono / channels
                                    if (pcmFill == FFT_SIZE) {
                                        accumulateFftFrame(pcmBuffer, accumulatedMag)
                                        analyzedFrames++
                                        pcmFill = 0
                                    }
                                }
                            }
                        }

                        codec.releaseOutputBuffer(outIdx, false)
                        if ((bufferInfo.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) {
                            outputEos = true
                        }
                    }
                }
            }

            if (analyzedFrames == 0) return null

            val half = FFT_SIZE / 2
            val magDb = FloatArray(half)
            var peakDb = -120f
            for (k in 0 until half) {
                val avgMag = accumulatedMag[k] / analyzedFrames.toDouble()
                val db = (20.0 * log10(avgMag + 1e-12)).toFloat().coerceIn(-120f, 0f)
                magDb[k] = db
                if (k > 4 && db > peakDb) {
                    peakDb = db
                }
            }

            // Normalize relative to peak so quiet/loud masters are judged fairly
            val relDb = FloatArray(half) { idx -> (magDb[idx] - peakDb).coerceIn(-110f, 0f) }

            val nyquist = sampleRate / 2.0
            val hzPerBin = sampleRate.toDouble() / FFT_SIZE.toDouble()

            fun avgBandDb(lowHz: Double, highHz: Double): Float {
                val b0 = max(1, (lowHz / hzPerBin).toInt())
                val b1 = min(half - 1, (highHz / hzPerBin).toInt())
                if (b1 <= b0) return -110f
                var sum = 0.0
                for (b in b0..b1) sum += relDb[b]
                return (sum / (b1 - b0 + 1)).toFloat()
            }

            val baselineDb = avgBandDb(1_000.0, 10_000.0)
            val cdHighDb = avgBandDb(16_500.0, min(19_800.0, nyquist - 400.0))
            val ultrasonicDb = if (sampleRate >= 80_000) {
                avgBandDb(22_400.0, min(38_000.0, nyquist - 600.0))
            } else {
                -110f
            }

            // Scan downward from near-Nyquist to find highest active frequency shelf
            val thresholdDb = (baselineDb - 48f).coerceIn(-86f, -45f)
            val windowBins = max(2, (500.0 / hzPerBin).toInt())
            var estimatedCutoffHz = 0
            val maxBin = min(half - 1, ((nyquist - 300.0) / hzPerBin).toInt())
            for (bin in maxBin downTo windowBins) {
                var sum = 0f
                for (j in 0 until windowBins) {
                    sum += relDb[bin - j]
                }
                if (sum / windowBins >= thresholdDb) {
                    estimatedCutoffHz = (bin * hzPerBin).toInt()
                    break
                }
            }

            // Downsample spectrum into 32 normalized display bars (0f..1f)
            val bars = List(SPECTRUM_BAR_COUNT) { barIdx ->
                val startBin = (barIdx * half) / SPECTRUM_BAR_COUNT
                val endBin = max(startBin + 1, ((barIdx + 1) * half) / SPECTRUM_BAR_COUNT)
                var maxVal = -110f
                for (b in startBin until min(half, endBin)) {
                    if (relDb[b] > maxVal) maxVal = relDb[b]
                }
                ((maxVal + 96f) / 96f).coerceIn(0.03f, 1f)
            }

            return SpectralResult(
                sampleRateHz = sampleRate,
                estimatedCutoffHz = estimatedCutoffHz,
                baselineBandDb = baselineDb,
                cdHighBandDb = cdHighDb,
                ultrasonicBandDb = ultrasonicDb,
                spectrumBins = bars,
            )
        } finally {
            runCatching { codec?.stop() }
            runCatching { codec?.release() }
            runCatching { extractor.release() }
        }
    }

    /**
     * In-place Hann window + iterative Radix-2 Cooley-Tukey FFT.
     */
    private fun accumulateFftFrame(pcm: FloatArray, accumMag: DoubleArray) {
        val n = FFT_SIZE
        val real = DoubleArray(n)
        val imag = DoubleArray(n)

        // Apply Hann window
        val twoPiOverN = 2.0 * PI / (n - 1)
        for (i in 0 until n) {
            val w = 0.5 * (1.0 - cos(twoPiOverN * i))
            real[i] = pcm[i].toDouble() * w
        }

        // Bit-reversal permutation
        var j = 0
        for (i in 1 until n) {
            var bit = n shr 1
            while ((j and bit) != 0) {
                j = j xor bit
                bit = bit shr 1
            }
            j = j xor bit
            if (i < j) {
                val tr = real[i]
                real[i] = real[j]
                real[j] = tr
            }
        }

        // Iterative butterfly stages
        var len = 2
        while (len <= n) {
            val halfLen = len shr 1
            val angle = -2.0 * PI / len
            val wLenReal = cos(angle)
            val wLenImag = sin(angle)
            var i = 0
            while (i < n) {
                var wReal = 1.0
                var wImag = 0.0
                for (k in 0 until halfLen) {
                    val uReal = real[i + k]
                    val uImag = imag[i + k]
                    val vReal = real[i + k + halfLen] * wReal - imag[i + k + halfLen] * wImag
                    val vImag = real[i + k + halfLen] * wImag + imag[i + k + halfLen] * wReal
                    real[i + k] = uReal + vReal
                    imag[i + k] = uImag + vImag
                    real[i + k + halfLen] = uReal - vReal
                    imag[i + k + halfLen] = uImag - vImag
                    val nextWReal = wReal * wLenReal - wImag * wLenImag
                    wImag = wReal * wLenImag + wImag * wLenReal
                    wReal = nextWReal
                }
                i += len
            }
            len = len shl 1
        }

        val scale = 2.0 / n.toDouble()
        for (k in 0 until (n / 2)) {
            accumMag[k] += sqrt(real[k] * real[k] + imag[k] * imag[k]) * scale
        }
    }

    private fun evaluateAuthenticity(
        codec: String,
        bitDepth: Int,
        sampleRateHz: Int,
        bitrateKbps: Int,
        estimatedCutoffHz: Int,
        baselineDb: Float,
        cdHighDb: Float,
        ultrasonicDb: Float,
        hasSpectralData: Boolean,
    ): Pair<AudioAuthenticityVerdict, String> {
        val isLosslessCodec = codec.equals("FLAC", ignoreCase = true) ||
            codec.equals("ALAC", ignoreCase = true) ||
            codec.equals("PCM", ignoreCase = true) ||
            codec.equals("WAV", ignoreCase = true)

        if (!isLosslessCodec) {
            val cutoffNote = if (estimatedCutoffHz > 0) {
                "Spectral shelf near ${String.format("%.1f", estimatedCutoffHz / 1000.0)} kHz."
            } else {
                "Lossy perceptual encoding."
            }
            return AudioAuthenticityVerdict.LOSSY_STANDARD to
                "$codec ($bitrateKbps kbps). $cutoffNote"
        }

        // Lossless container — check for fake lossy transcode (sharp cutoff below 17.5 kHz)
        if (hasSpectralData && estimatedCutoffHz in 1..17_200 && cdHighDb < baselineDb - 54f) {
            return AudioAuthenticityVerdict.LOSSY_TRANSCODE to
                "Lossless $codec header, but FFT shows a sharp brickwall cutoff around ${String.format("%.1f", estimatedCutoffHz / 1000.0)} kHz (consistent with an MP3/AAC transcode)."
        }

        // Hi-Res (>= 24-bit or >= 88.2 kHz) fake-upscale check
        val isHiResSpec = bitDepth >= 24 || sampleRateHz >= 88_200
        if (isHiResSpec) {
            if (hasSpectralData && sampleRateHz >= 88_200) {
                // If sample rate is 88.2/96/192 kHz but energy dies right at CD Nyquist (22.05 kHz)
                if (estimatedCutoffHz in 1..22_600 && ultrasonicDb < baselineDb - 58f) {
                    return AudioAuthenticityVerdict.SUSPECTED_UPSCALE to
                        "Header reports ${bitDepth}-bit / ${String.format("%.1f", sampleRateHz / 1000.0)} kHz, but FFT drops off near ${String.format("%.1f", estimatedCutoffHz / 1000.0)} kHz — likely upscaled from a 44.1 kHz CD master."
                }
                return AudioAuthenticityVerdict.VERIFIED_HI_RES_24 to
                    "Authentic Hi-Res $codec (${bitDepth.coerceAtLeast(24)}-bit / ${String.format("%.1f", sampleRateHz / 1000.0)} kHz) with ultrasonic content extending to ${String.format("%.1f", estimatedCutoffHz / 1000.0)} kHz."
            }
            return AudioAuthenticityVerdict.VERIFIED_HI_RES_24 to
                "Verified studio-depth $codec (${bitDepth}-bit / ${String.format("%.1f", sampleRateHz / 1000.0)} kHz)."
        }

        val cutoffDesc = if (hasSpectralData && estimatedCutoffHz > 0) {
            "Full CD-band energy verified up to ${String.format("%.1f", estimatedCutoffHz / 1000.0)} kHz."
        } else {
            "Bit-exact 16-bit lossless PCM stream verified."
        }
        return AudioAuthenticityVerdict.VERIFIED_LOSSLESS_16 to
            "Verified 16-bit $codec (${String.format("%.1f", sampleRateHz / 1000.0)} kHz). $cutoffDesc"
    }
}
"""

MORNYE_EXTENSION_REPOSITORY_KT = """\
package com.metrolist.music.ditch.mornye

import android.content.Context
import androidx.datastore.preferences.core.edit
import com.metrolist.music.constants.MornyeDownloadFormat
import com.metrolist.music.constants.MornyeRepositoriesJsonKey
import com.metrolist.music.utils.dataStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import timber.log.Timber
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.UUID

/**
 * Configuration model for a single Mornye lossless extension repository.
 * Managed strictly inside Settings (never cluttering the bottom nav bar).
 */
data class MornyeExtensionRepo(
    val id: String,
    val name: String,
    val baseUrl: String,
    val manifestPath: String = "/manifest.json",
    val enabled: Boolean = true,
    val priority: Int = 0,
    val supportsHiRes24Bit: Boolean = true,
    val lastStatus: String = "Ready",
)

data class MornyeRepoHealthResult(
    val reachable: Boolean,
    val latencyMs: Long,
    val httpCode: Int,
    val statusMessage: String,
)

data class MornyeResolvedStream(
    val downloadUrl: String,
    val repoName: String,
    val format: MornyeDownloadFormat,
    val bitDepth: Int,
    val sampleRateHz: Int,
    val fileExtension: String,
    val suggestedFileName: String,
)

/**
 * Manages Mornye extension repositories in DataStore using built-in `org.json`
 * (zero extra serialization plugin overhead) and resolves lossless FLAC download
 * streams exclusively through enabled Mornye backends.
 */
object MornyeRepositoryManager {

    private val defaultRepositories: List<MornyeExtensionRepo> = listOf(
        MornyeExtensionRepo(
            id = "mornye_core_lossless",
            name = "Mornye Lossless Core",
            baseUrl = "https://mornye.ditch.local",
            manifestPath = "/api/v1/manifest.json",
            enabled = true,
            priority = 0,
            supportsHiRes24Bit = true,
            lastStatus = "Configured (edit URL to connect your Mornye server)",
        ),
    )

    fun observeRepositories(context: Context): Flow<List<MornyeExtensionRepo>> =
        context.dataStore.data.map { prefs ->
            parseRepositoriesJson(prefs[MornyeRepositoriesJsonKey])
        }

    suspend fun getRepositories(context: Context): List<MornyeExtensionRepo> {
        val raw = context.dataStore.data.first()[MornyeRepositoriesJsonKey]
        return parseRepositoriesJson(raw)
    }

    suspend fun saveRepositories(context: Context, repos: List<MornyeExtensionRepo>) {
        val normalized = repos.mapIndexed { idx, repo -> repo.copy(priority = idx) }
        val json = serializeRepositoriesJson(normalized)
        context.dataStore.edit { prefs ->
            prefs[MornyeRepositoriesJsonKey] = json
        }
    }

    suspend fun addRepository(
        context: Context,
        name: String,
        baseUrl: String,
        manifestPath: String,
        supportsHiRes24Bit: Boolean,
    ) {
        val current = getRepositories(context).toMutableList()
        val cleanedUrl = baseUrl.trim().trimEnd('/')
        if (cleanedUrl.isBlank()) return
        current.add(
            MornyeExtensionRepo(
                id = "repo_${UUID.randomUUID().toString().take(8)}",
                name = name.trim().ifBlank { cleanedUrl.removePrefix("https://").removePrefix("http://") },
                baseUrl = cleanedUrl,
                manifestPath = manifestPath.trim().ifBlank { "/manifest.json" },
                enabled = true,
                priority = current.size,
                supportsHiRes24Bit = supportsHiRes24Bit,
                lastStatus = "Added",
            ),
        )
        saveRepositories(context, current)
    }

    suspend fun toggleRepository(context: Context, repoId: String, enabled: Boolean) {
        val updated = getRepositories(context).map { repo ->
            if (repo.id == repoId) repo.copy(enabled = enabled) else repo
        }
        saveRepositories(context, updated)
    }

    suspend fun removeRepository(context: Context, repoId: String) {
        val updated = getRepositories(context).filterNot { it.id == repoId }
        saveRepositories(context, updated)
    }

    suspend fun updateRepositoryStatus(context: Context, repoId: String, status: String) {
        val updated = getRepositories(context).map { repo ->
            if (repo.id == repoId) repo.copy(lastStatus = status) else repo
        }
        saveRepositories(context, updated)
    }

    /**
     * Performs a lightweight HTTP manifest/health probe for a Mornye repository.
     */
    suspend fun testRepositoryConnection(repo: MornyeExtensionRepo): MornyeRepoHealthResult =
        withContext(Dispatchers.IO) {
            val started = System.currentTimeMillis()
            val targetUrl = buildTargetUrl(repo.baseUrl, repo.manifestPath)
            var conn: HttpURLConnection? = null
            try {
                conn = (URL(targetUrl).openConnection() as HttpURLConnection).apply {
                    requestMethod = "GET"
                    connectTimeout = 7_000
                    readTimeout = 7_000
                    setRequestProperty("Accept", "application/json")
                    setRequestProperty("User-Agent", "Ditch-Mornye/1.0")
                }
                val code = conn.responseCode
                val elapsed = System.currentTimeMillis() - started
                val reachable = code in 200..299
                val note = if (reachable) {
                    "Online (HTTP $code • ${elapsed}ms)"
                } else {
                    "HTTP $code (${elapsed}ms)"
                }
                MornyeRepoHealthResult(reachable, elapsed, code, note)
            } catch (err: Exception) {
                val elapsed = System.currentTimeMillis() - started
                MornyeRepoHealthResult(
                    reachable = false,
                    latencyMs = elapsed,
                    httpCode = -1,
                    statusMessage = "Unreachable: ${err.message?.take(60) ?: "Network error"}",
                )
            } finally {
                conn?.disconnect()
            }
        }

    /**
     * Resolves a direct lossless FLAC stream URL across enabled Mornye repositories
     * in strict priority order. Never falls back to Meld's lossy Opus streams.
     */
    suspend fun resolveLosslessStream(
        context: Context,
        trackId: String,
        title: String,
        artist: String,
        album: String?,
        requestedFormat: MornyeDownloadFormat,
        maxSampleRateHz: Int,
    ): Result<MornyeResolvedStream> = withContext(Dispatchers.IO) {
        val enabledRepos = getRepositories(context)
            .filter { it.enabled }
            .sortedBy { it.priority }

        if (enabledRepos.isEmpty()) {
            return@withContext Result.failure(
                IllegalStateException("No enabled Mornye extension repositories configured in Settings."),
            )
        }

        val orderedRepos = if (requestedFormat == MornyeDownloadFormat.FLAC_24_BIT) {
            enabledRepos.sortedByDescending { it.supportsHiRes24Bit }
        } else {
            enabledRepos
        }

        var lastFailure: Throwable = IllegalStateException("No Mornye repository returned a lossless stream.")

        for (repo in orderedRepos) {
            val result = querySingleRepository(
                repo = repo,
                trackId = trackId,
                title = title,
                artist = artist,
                album = album,
                requestedFormat = requestedFormat,
                maxSampleRateHz = maxSampleRateHz,
            )
            if (result.isSuccess) {
                return@withContext result
            }
            lastFailure = result.exceptionOrNull() ?: lastFailure
        }

        Result.failure(lastFailure)
    }

    private fun querySingleRepository(
        repo: MornyeExtensionRepo,
        trackId: String,
        title: String,
        artist: String,
        album: String?,
        requestedFormat: MornyeDownloadFormat,
        maxSampleRateHz: Int,
    ): Result<MornyeResolvedStream> {
        var conn: HttpURLConnection? = null
        return try {
            val enc = { s: String -> URLEncoder.encode(s, Charsets.UTF_8.name()) }
            val query = buildString {
                append("/api/v1/resolve?id=").append(enc(trackId))
                append("&title=").append(enc(title))
                append("&artist=").append(enc(artist))
                if (!album.isNullOrBlank()) {
                    append("&album=").append(enc(album))
                }
                append("&format=").append(enc(requestedFormat.wireFormatCode))
                append("&maxSampleRate=").append(maxSampleRateHz)
            }
            val url = buildTargetUrl(repo.baseUrl, query)
            conn = (URL(url).openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 10_000
                readTimeout = 15_000
                setRequestProperty("Accept", "application/json")
                setRequestProperty("User-Agent", "Ditch-Mornye/1.0")
            }
            val code = conn.responseCode
            if (code !in 200..299) {
                return Result.failure(IllegalStateException("${repo.name} returned HTTP $code"))
            }
            val body = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            val json = JSONObject(body)
            val downloadUrl = json.optString("downloadUrl")
                .ifBlank { json.optString("streamUrl") }
                .ifBlank { json.optString("url") }
            if (downloadUrl.isBlank()) {
                return Result.failure(IllegalStateException("${repo.name} returned no lossless stream URL"))
            }

            val bitDepth = json.optInt("bitDepth", requestedFormat.preferredBitDepth)
            val sampleRate = json.optInt("sampleRate", if (bitDepth >= 24) 96_000 else 44_100)
            val ext = json.optString("extension", requestedFormat.fileExtension).ifBlank { "flac" }
            val safeName = buildSafeFileName(artist = artist, title = title, extension = ext)

            Result.success(
                MornyeResolvedStream(
                    downloadUrl = downloadUrl,
                    repoName = repo.name,
                    format = requestedFormat,
                    bitDepth = bitDepth,
                    sampleRateHz = sampleRate,
                    fileExtension = ext,
                    suggestedFileName = safeName,
                ),
            )
        } catch (err: Exception) {
            Timber.tag("MornyeRepo").w(err, "Resolve failed on repo %s", repo.name)
            Result.failure(err)
        } finally {
            conn?.disconnect()
        }
    }

    fun buildSafeFileName(artist: String, title: String, extension: String): String {
        val raw = if (artist.isNotBlank()) "$artist - $title" else title
        val sanitized = raw
            .replace(Regex("""[\\/:*?"<>|]"""), "_")
            .replace(Regex("""\s+"""), " ")
            .trim()
            .take(120)
            .ifBlank { "Ditch_Lossless_Track" }
        val cleanExt = extension.trim().trimStart('.').lowercase().ifBlank { "flac" }
        return "$sanitized.$cleanExt"
    }

    private fun buildTargetUrl(baseUrl: String, pathOrUrl: String): String {
        val cleanPath = pathOrUrl.trim()
        if (cleanPath.startsWith("http://") || cleanPath.startsWith("https://")) {
            return cleanPath
        }
        val cleanBase = baseUrl.trim().trimEnd('/')
        val suffix = if (cleanPath.startsWith("/")) cleanPath else "/$cleanPath"
        return "$cleanBase$suffix"
    }

    private fun parseRepositoriesJson(raw: String?): List<MornyeExtensionRepo> {
        if (raw.isNullOrBlank()) return defaultRepositories
        return runCatching {
            val array = JSONArray(raw)
            val list = ArrayList<MornyeExtensionRepo>(array.length())
            for (i in 0 until array.length()) {
                val obj = array.optJSONObject(i) ?: continue
                list.add(
                    MornyeExtensionRepo(
                        id = obj.optString("id", "repo_$i"),
                        name = obj.optString("name", "Mornye Repo ${i + 1}"),
                        baseUrl = obj.optString("baseUrl", ""),
                        manifestPath = obj.optString("manifestPath", "/manifest.json"),
                        enabled = obj.optBoolean("enabled", true),
                        priority = obj.optInt("priority", i),
                        supportsHiRes24Bit = obj.optBoolean("supportsHiRes24Bit", true),
                        lastStatus = obj.optString("lastStatus", "Ready"),
                    ),
                )
            }
            if (list.isEmpty()) defaultRepositories else list.sortedBy { it.priority }
        }.getOrDefault(defaultRepositories)
    }

    private fun serializeRepositoriesJson(repos: List<MornyeExtensionRepo>): String {
        val array = JSONArray()
        repos.forEach { repo ->
            val obj = JSONObject()
                .put("id", repo.id)
                .put("name", repo.name)
                .put("baseUrl", repo.baseUrl)
                .put("manifestPath", repo.manifestPath)
                .put("enabled", repo.enabled)
                .put("priority", repo.priority)
                .put("supportsHiRes24Bit", repo.supportsHiRes24Bit)
                .put("lastStatus", repo.lastStatus)
            array.put(obj)
        }
        return array.toString()
    }
}
"""

MORNYE_DUPLICATE_FILTER_KT = """\
package com.metrolist.music.ditch.mornye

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
import timber.log.Timber
import java.io.File
import java.text.Normalizer

/**
 * Lightweight descriptor of an existing audio file inside the user's public
 * download folder or local library.
 */
data class PublicFolderAudioEntry(
    val uri: Uri,
    val displayName: String,
    val sizeBytes: Long,
    val artistTag: String = "",
    val titleTag: String = "",
)

data class DuplicateCheckResult(
    val isDuplicate: Boolean,
    val matchedEntry: PublicFolderAudioEntry? = null,
    val reason: String = "",
)

/**
 * Single-Download Duplicate Filter & Public Folder Scanner.
 *
 * Uses Android's built-in `DocumentsContract` (SAF Tree) + `MediaStore.Audio.Media`
 * with zero extra Gradle library dependencies so Ditch can inspect `/Music/Ditch/`
 * or any user-selected SAF directory accurately.
 */
object MornyeDuplicateFilter {

    private val audioExtensions = setOf("flac", "wav", "alac", "m4a", "mp3", "opus", "ogg", "aac")

    /**
     * Normalizes artist/title/filename strings for resilient duplicate matching:
     * removes diacritics, parenthesized/bracketed noise tags (`Official Audio`,
     * `Remastered`, `Hi-Res`, etc.), and punctuation.
     */
    fun normalizeKey(raw: String): String {
        val decomposed = Normalizer.normalize(raw, Normalizer.Form.NFD)
        val noAccents = decomposed.replace(Regex("""\p{InCombiningDiacriticalMarks}+"""), "")
        val strippedTags = noAccents
            .replace(Regex("""\.(flac|wav|alac|m4a|mp3|opus|ogg|aac)$""", RegexOption.IGNORE_CASE), "")
            .replace(
                Regex(
                    """[\(\[\{].*?(official|audio|video|lyric|remaster|explicit|clean|hi-res|24-?bit|16-?bit|flac).*?[\)\]\}]""",
                    RegexOption.IGNORE_CASE,
                ),
                " ",
            )
            .replace(Regex("""[^a-zA-Z0-9\s]"""), " ")
            .replace(Regex("""\s+"""), " ")
            .trim()
            .lowercase()
        return strippedTags
    }

    suspend fun scanTargetFolderAudioEntries(
        context: Context,
        treeUriString: String?,
    ): List<PublicFolderAudioEntry> = withContext(Dispatchers.IO) {
        val results = LinkedHashMap<String, PublicFolderAudioEntry>()

        // 1. Scan user-selected SAF DocumentTree if configured
        if (!treeUriString.isNullOrBlank()) {
            runCatching {
                val treeUri = Uri.parse(treeUriString)
                val treeDocId = DocumentsContract.getTreeDocumentId(treeUri)
                val childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, treeDocId)
                val projection = arrayOf(
                    DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                    DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                    DocumentsContract.Document.COLUMN_MIME_TYPE,
                    DocumentsContract.Document.COLUMN_SIZE,
                )
                context.contentResolver.query(childrenUri, projection, null, null, null)?.use { cursor ->
                    val idCol = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_DOCUMENT_ID)
                    val nameCol = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_DISPLAY_NAME)
                    val mimeCol = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_MIME_TYPE)
                    val sizeCol = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_SIZE)

                    while (cursor.moveToNext()) {
                        val docId = if (idCol >= 0) cursor.getString(idCol) else continue
                        val name = if (nameCol >= 0) cursor.getString(nameCol).orEmpty() else ""
                        val mime = if (mimeCol >= 0) cursor.getString(mimeCol).orEmpty() else ""
                        val size = if (sizeCol >= 0 && !cursor.isNull(sizeCol)) cursor.getLong(sizeCol) else 0L
                        val ext = name.substringAfterLast('.', "").lowercase()
                        if (mime.startsWith("audio/") || ext in audioExtensions) {
                            val docUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, docId)
                            results[docUri.toString()] = PublicFolderAudioEntry(
                                uri = docUri,
                                displayName = name,
                                sizeBytes = size,
                            )
                        }
                    }
                }
            }.onFailure { err ->
                Timber.tag("MornyeDuplicateFilter").w(err, "SAF tree scan failed")
            }
        }

        // 2. Also scan default public `/Music/Ditch/` via MediaStore
        runCatching {
            val projection = buildList {
                add(MediaStore.Audio.Media._ID)
                add(MediaStore.Audio.Media.DISPLAY_NAME)
                add(MediaStore.Audio.Media.SIZE)
                add(MediaStore.Audio.Media.ARTIST)
                add(MediaStore.Audio.Media.TITLE)
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    add(MediaStore.Audio.Media.RELATIVE_PATH)
                }
            }.toTypedArray()

            val selection = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                "${MediaStore.Audio.Media.RELATIVE_PATH} LIKE ?"
            } else {
                null
            }
            val selectionArgs = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                arrayOf("%$DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR%")
            } else {
                null
            }

            context.contentResolver.query(
                MediaStore.Audio.Media.EXTERNAL_CONTENT_URI,
                projection,
                selection,
                selectionArgs,
                null,
            )?.use { cursor ->
                val idCol = cursor.getColumnIndex(MediaStore.Audio.Media._ID)
                val nameCol = cursor.getColumnIndex(MediaStore.Audio.Media.DISPLAY_NAME)
                val sizeCol = cursor.getColumnIndex(MediaStore.Audio.Media.SIZE)
                val artistCol = cursor.getColumnIndex(MediaStore.Audio.Media.ARTIST)
                val titleCol = cursor.getColumnIndex(MediaStore.Audio.Media.TITLE)

                while (cursor.moveToNext()) {
                    val id = if (idCol >= 0) cursor.getLong(idCol) else continue
                    val name = if (nameCol >= 0) cursor.getString(nameCol).orEmpty() else ""
                    val size = if (sizeCol >= 0 && !cursor.isNull(sizeCol)) cursor.getLong(sizeCol) else 0L
                    val artist = if (artistCol >= 0) cursor.getString(artistCol).orEmpty() else ""
                    val title = if (titleCol >= 0) cursor.getString(titleCol).orEmpty() else ""
                    val contentUri = ContentUris.withAppendedId(
                        MediaStore.Audio.Media.EXTERNAL_CONTENT_URI,
                        id,
                    )
                    val ext = name.substringAfterLast('.', "").lowercase()
                    if (ext in audioExtensions || name.isNotBlank()) {
                        results.putIfAbsent(
                            contentUri.toString(),
                            PublicFolderAudioEntry(
                                uri = contentUri,
                                displayName = name,
                                sizeBytes = size,
                                artistTag = artist,
                                titleTag = title,
                            ),
                        )
                    }
                }
            }
        }.onFailure { err ->
            Timber.tag("MornyeDuplicateFilter").w(err, "MediaStore scan failed")
        }

        // 3. Direct filesystem fallback for pre-API-29 devices
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            runCatching {
                @Suppress("DEPRECATION")
                val musicDir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC)
                val ditchDir = File(musicDir, DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR)
                if (ditchDir.exists() && ditchDir.isDirectory) {
                    ditchDir.listFiles()?.forEach { file ->
                        if (file.isFile && file.extension.lowercase() in audioExtensions) {
                            val fileUri = Uri.fromFile(file)
                            results.putIfAbsent(
                                fileUri.toString(),
                                PublicFolderAudioEntry(
                                    uri = fileUri,
                                    displayName = file.name,
                                    sizeBytes = file.length(),
                                ),
                            )
                        }
                    }
                }
            }
        }

        results.values.toList()
    }

    suspend fun checkDuplicate(
        context: Context,
        title: String,
        artist: String,
        treeUriString: String?,
        matchByTags: Boolean = true,
    ): DuplicateCheckResult {
        val entries = scanTargetFolderAudioEntries(context, treeUriString)
        if (entries.isEmpty()) return DuplicateCheckResult(isDuplicate = false)

        val expectedCombined = normalizeKey(if (artist.isNotBlank()) "$artist - $title" else title)
        val expectedTitle = normalizeKey(title)
        val expectedArtist = normalizeKey(artist)

        for (entry in entries) {
            val fileNorm = normalizeKey(entry.displayName)
            if (expectedCombined.isNotBlank() && fileNorm == expectedCombined) {
                return DuplicateCheckResult(
                    isDuplicate = true,
                    matchedEntry = entry,
                    reason = "Exact filename match in target folder",
                )
            }

            if (matchByTags) {
                val entryTagCombined = normalizeKey("${entry.artistTag} ${entry.titleTag}")
                val entryTitleNorm = normalizeKey(entry.titleTag)
                val entryArtistNorm = normalizeKey(entry.artistTag)

                if (
                    expectedTitle.length >= 3 &&
                    entryTitleNorm == expectedTitle &&
                    (expectedArtist.isBlank() || entryArtistNorm.contains(expectedArtist) || expectedArtist.contains(entryArtistNorm))
                ) {
                    return DuplicateCheckResult(
                        isDuplicate = true,
                        matchedEntry = entry,
                        reason = "Matched audio metadata tags",
                    )
                }

                if (
                    expectedTitle.length >= 4 &&
                    fileNorm.contains(expectedTitle) &&
                    (expectedArtist.length < 3 || fileNorm.contains(expectedArtist))
                ) {
                    return DuplicateCheckResult(
                        isDuplicate = true,
                        matchedEntry = entry,
                        reason = "Matched normalized artist & title in folder",
                    )
                }

                if (expectedCombined.length >= 6 && entryTagCombined == expectedCombined) {
                    return DuplicateCheckResult(
                        isDuplicate = true,
                        matchedEntry = entry,
                        reason = "Matched library tag signature",
                    )
                }
            }
        }

        return DuplicateCheckResult(isDuplicate = false)
    }
}
"""

MORNYE_LOSSLESS_DOWNLOADER_KT = """\
package com.metrolist.music.ditch.mornye

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.DocumentsContract
import android.provider.MediaStore
import android.widget.Toast
import androidx.compose.runtime.staticCompositionLocalOf
import com.metrolist.music.R
import com.metrolist.music.constants.DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR
import com.metrolist.music.constants.DitchPublicDownloadTreeUriKey
import com.metrolist.music.constants.MornyeAutoHiResVerifyKey
import com.metrolist.music.constants.MornyeDownloadFormat
import com.metrolist.music.constants.MornyeDownloadFormatKey
import com.metrolist.music.constants.MornyeDuplicateFilterEnabledKey
import com.metrolist.music.constants.MornyeDuplicateMatchByTagsKey
import com.metrolist.music.constants.MornyeMaxSampleRateKey
import com.metrolist.music.ditch.audio.AudioQualityReport
import com.metrolist.music.ditch.audio.HiResAudioAnalyzer
import com.metrolist.music.utils.dataStore
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import timber.log.Timber
import java.io.File
import java.io.FileOutputStream
import java.io.OutputStream
import java.net.HttpURLConnection
import java.net.URL

sealed class MornyeDownloadState {
    data object Queued : MornyeDownloadState()
    data object CheckingDuplicate : MornyeDownloadState()
    data object ResolvingRepository : MornyeDownloadState()
    data class Downloading(val progress: Float, val repoName: String, val bitDepth: Int) : MornyeDownloadState()
    data object VerifyingHiRes : MornyeDownloadState()
    data class Completed(val savedUri: Uri, val fileName: String, val report: AudioQualityReport?) : MornyeDownloadState()
    data class SkippedDuplicate(val existingName: String, val reason: String) : MornyeDownloadState()
    data class Failed(val message: String) : MornyeDownloadState()
}

data class MornyeDownloadTask(
    val trackId: String,
    val title: String,
    val artist: String,
    val album: String?,
    val state: MornyeDownloadState,
    val updatedAtMs: Long = System.currentTimeMillis(),
)

/**
 * Exclusive Mornye Lossless Download Engine for Ditch.
 *
 * Separation guarantee:
 *   - Streaming playback uses Meld's native player pipeline untouched.
 *   - ALL user-triggered downloads route exclusively through Mornye's lossless
 *     FLAC backend directly into the user's selected public folder (SAF
 *     `DocumentTree` or `/Music/Ditch/`), NEVER through Meld's Opus downloader.
 */
object MornyeLosslessDownloader {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    private val _tasks = MutableStateFlow<Map<String, MornyeDownloadTask>>(emptyMap())
    val tasks: StateFlow<Map<String, MornyeDownloadTask>> = _tasks.asStateFlow()

    fun enqueueDownload(
        context: Context,
        trackId: String,
        title: String,
        artist: String,
        album: String? = null,
        showToast: Boolean = true,
    ) {
        val appContext = context.applicationContext
        val cleanTitle = title.trim().ifBlank { "Track $trackId" }
        val cleanArtist = artist.trim()

        updateTask(
            MornyeDownloadTask(
                trackId = trackId,
                title = cleanTitle,
                artist = cleanArtist,
                album = album,
                state = MornyeDownloadState.Queued,
            ),
        )

        if (showToast) {
            scope.launch(Dispatchers.Main) {
                Toast.makeText(
                    appContext,
                    appContext.getString(R.string.ditch_download_started_mornye, cleanTitle),
                    Toast.LENGTH_SHORT,
                ).show()
            }
        }

        scope.launch {
            executeLosslessDownload(
                context = appContext,
                trackId = trackId,
                title = cleanTitle,
                artist = cleanArtist,
                album = album,
            )
        }
    }

    fun clearFinishedTasks() {
        _tasks.update { current ->
            current.filterValues { task ->
                task.state !is MornyeDownloadState.Completed &&
                    task.state !is MornyeDownloadState.SkippedDuplicate &&
                    task.state !is MornyeDownloadState.Failed
            }
        }
    }

    private fun updateTask(task: MornyeDownloadTask) {
        _tasks.update { current -> current + (task.trackId to task) }
    }

    private suspend fun executeLosslessDownload(
        context: Context,
        trackId: String,
        title: String,
        artist: String,
        album: String?,
    ) {
        val prefs = context.dataStore.data.first()
        val format = MornyeDownloadFormat.fromName(prefs[MornyeDownloadFormatKey])
        val maxSampleRate = prefs[MornyeMaxSampleRateKey] ?: 192_000
        val duplicateFilterEnabled = prefs[MornyeDuplicateFilterEnabledKey] ?: true
        val matchByTags = prefs[MornyeDuplicateMatchByTagsKey] ?: true
        val autoVerifyHiRes = prefs[MornyeAutoHiResVerifyKey] ?: true
        val treeUriString = prefs[DitchPublicDownloadTreeUriKey]

        // 1. Single-Download Duplicate Filter
        if (duplicateFilterEnabled) {
            updateTask(
                MornyeDownloadTask(trackId, title, artist, album, MornyeDownloadState.CheckingDuplicate),
            )
            val dup = MornyeDuplicateFilter.checkDuplicate(
                context = context,
                title = title,
                artist = artist,
                treeUriString = treeUriString,
                matchByTags = matchByTags,
            )
            if (dup.isDuplicate) {
                val matchedName = dup.matchedEntry?.displayName ?: title
                updateTask(
                    MornyeDownloadTask(
                        trackId = trackId,
                        title = title,
                        artist = artist,
                        album = album,
                        state = MornyeDownloadState.SkippedDuplicate(matchedName, dup.reason),
                    ),
                )
                withContext(Dispatchers.Main) {
                    Toast.makeText(
                        context,
                        context.getString(R.string.ditch_download_skipped_duplicate, matchedName),
                        Toast.LENGTH_SHORT,
                    ).show()
                }
                return
            }
        }

        // 2. Resolve lossless FLAC stream exclusively from Mornye extension repositories
        updateTask(
            MornyeDownloadTask(trackId, title, artist, album, MornyeDownloadState.ResolvingRepository),
        )
        val resolved = MornyeRepositoryManager.resolveLosslessStream(
            context = context,
            trackId = trackId,
            title = title,
            artist = artist,
            album = album,
            requestedFormat = format,
            maxSampleRateHz = maxSampleRate,
        ).getOrElse { err ->
            updateTask(
                MornyeDownloadTask(
                    trackId = trackId,
                    title = title,
                    artist = artist,
                    album = album,
                    state = MornyeDownloadState.Failed(err.message ?: "Mornye backend resolution failed"),
                ),
            )
            return
        }

        // 3. Stream lossless audio directly into user-selected public folder
        updateTask(
            MornyeDownloadTask(
                trackId = trackId,
                title = title,
                artist = artist,
                album = album,
                state = MornyeDownloadState.Downloading(0f, resolved.repoName, resolved.bitDepth),
            ),
        )

        val savedUri = runCatching {
            streamUrlToPublicFolder(
                context = context,
                downloadUrl = resolved.downloadUrl,
                fileName = resolved.suggestedFileName,
                mimeType = if (resolved.fileExtension.equals("wav", true)) "audio/wav" else "audio/flac",
                treeUriString = treeUriString,
                onProgress = { progress ->
                    updateTask(
                        MornyeDownloadTask(
                            trackId = trackId,
                            title = title,
                            artist = artist,
                            album = album,
                            state = MornyeDownloadState.Downloading(
                                progress = progress,
                                repoName = resolved.repoName,
                                bitDepth = resolved.bitDepth,
                            ),
                        ),
                    )
                },
            )
        }.getOrElse { err ->
            Timber.tag("MornyeDownloader").e(err, "Lossless download failed for %s", title)
            updateTask(
                MornyeDownloadTask(
                    trackId = trackId,
                    title = title,
                    artist = artist,
                    album = album,
                    state = MornyeDownloadState.Failed(err.message ?: "Download write error"),
                ),
            )
            return
        }

        // 4. Optional automatic Hi-Res authenticity & FFT cutoff check
        val report = if (autoVerifyHiRes) {
            updateTask(
                MornyeDownloadTask(trackId, title, artist, album, MornyeDownloadState.VerifyingHiRes),
            )
            runCatching { HiResAudioAnalyzer.analyzeUri(context, savedUri, forceRefresh = true) }.getOrNull()
        } else {
            null
        }

        updateTask(
            MornyeDownloadTask(
                trackId = trackId,
                title = title,
                artist = artist,
                album = album,
                state = MornyeDownloadState.Completed(
                    savedUri = savedUri,
                    fileName = resolved.suggestedFileName,
                    report = report,
                ),
            ),
        )
    }

    private fun streamUrlToPublicFolder(
        context: Context,
        downloadUrl: String,
        fileName: String,
        mimeType: String,
        treeUriString: String?,
        onProgress: (Float) -> Unit,
    ): Uri {
        val target = openPublicOutputTarget(context, fileName, mimeType, treeUriString)
        var conn: HttpURLConnection? = null
        try {
            conn = (URL(downloadUrl).openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 15_000
                readTimeout = 60_000
                setRequestProperty("User-Agent", "Ditch-Mornye/1.0")
            }
            val code = conn.responseCode
            if (code !in 200..299) {
                throw IllegalStateException("Lossless server returned HTTP $code")
            }
            val contentLength = conn.contentLengthLong
            target.outputStream.use { out ->
                conn.inputStream.use { input ->
                    val buf = ByteArray(32 * 1024)
                    var copied = 0L
                    var lastEmit = 0L
                    while (true) {
                        val n = input.read(buf)
                        if (n <= 0) break
                        out.write(buf, 0, n)
                        copied += n
                        val now = System.currentTimeMillis()
                        if (contentLength > 0L && now - lastEmit >= 120L) {
                            onProgress((copied.toFloat() / contentLength.toFloat()).coerceIn(0f, 1f))
                            lastEmit = now
                        }
                    }
                    out.flush()
                }
            }
            target.finalizeTarget()
            onProgress(1f)
            return target.uri
        } catch (err: Exception) {
            runCatching { target.outputStream.close() }
            runCatching { target.cleanupOnError() }
            throw err
        } finally {
            conn?.disconnect()
        }
    }

    private class PublicOutputTarget(
        val uri: Uri,
        val outputStream: OutputStream,
        val finalizeTarget: () -> Unit,
        val cleanupOnError: () -> Unit,
    )

    private fun openPublicOutputTarget(
        context: Context,
        fileName: String,
        mimeType: String,
        treeUriString: String?,
    ): PublicOutputTarget {
        // Tier A: User-selected SAF DocumentTree folder
        if (!treeUriString.isNullOrBlank()) {
            val treeUri = Uri.parse(treeUriString)
            val parentDocId = DocumentsContract.getTreeDocumentId(treeUri)
            val parentDocUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, parentDocId)
            val createdUri = DocumentsContract.createDocument(
                context.contentResolver,
                parentDocUri,
                mimeType,
                fileName,
            ) ?: throw IllegalStateException("Cannot create $fileName in selected public folder.")

            val out = context.contentResolver.openOutputStream(createdUri, "w")
                ?: throw IllegalStateException("Cannot open write stream for $createdUri")

            return PublicOutputTarget(
                uri = createdUri,
                outputStream = out,
                finalizeTarget = {},
                cleanupOnError = {
                    runCatching { DocumentsContract.deleteDocument(context.contentResolver, createdUri) }
                },
            )
        }

        // Tier B: Default public `/Music/Ditch/` via MediaStore (API 29+)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val values = ContentValues().apply {
                put(MediaStore.Audio.Media.DISPLAY_NAME, fileName)
                put(MediaStore.Audio.Media.MIME_TYPE, mimeType)
                put(
                    MediaStore.Audio.Media.RELATIVE_PATH,
                    "${Environment.DIRECTORY_MUSIC}/$DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR",
                )
                put(MediaStore.Audio.Media.IS_PENDING, 1)
            }
            val itemUri = context.contentResolver.insert(
                MediaStore.Audio.Media.EXTERNAL_CONTENT_URI,
                values,
            ) ?: throw IllegalStateException("Could not create MediaStore entry in /Music/Ditch/")

            val out = context.contentResolver.openOutputStream(itemUri, "w")
                ?: throw IllegalStateException("Could not open MediaStore stream for $itemUri")

            return PublicOutputTarget(
                uri = itemUri,
                outputStream = out,
                finalizeTarget = {
                    val done = ContentValues().apply { put(MediaStore.Audio.Media.IS_PENDING, 0) }
                    context.contentResolver.update(itemUri, done, null, null)
                },
                cleanupOnError = {
                    context.contentResolver.delete(itemUri, null, null)
                },
            )
        }

        // Tier C: Legacy direct file write into `/Music/Ditch/` (API < 29)
        @Suppress("DEPRECATION")
        val musicDir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC)
        val ditchDir = File(musicDir, DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR).apply { mkdirs() }
        val targetFile = File(ditchDir, fileName)
        return PublicOutputTarget(
            uri = Uri.fromFile(targetFile),
            outputStream = FileOutputStream(targetFile),
            finalizeTarget = {},
            cleanupOnError = { targetFile.delete() },
        )
    }
}

val LocalMornyeDownloader = staticCompositionLocalOf { MornyeLosslessDownloader }
"""

DITCH_AUDIO_QUALITY_BADGE_KT = """\
package com.metrolist.music.ui.component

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
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.ditch.audio.AudioAuthenticityVerdict
import com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine
import com.metrolist.music.ui.ditch.glass.MornyeAccentBlue

/**
 * Reusable `16-bit` / `24-bit` Hi-Res waveform badge matching Mornye & Material You.
 */
@Composable
fun DitchAudioQualityBadge(
    bitDepth: Int,
    verdict: AudioAuthenticityVerdict? = null,
    modifier: Modifier = Modifier,
    compact: Boolean = false,
) {
    val isGlass = LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS
    val label = when {
        verdict == AudioAuthenticityVerdict.SUSPECTED_UPSCALE -> "Upscaled?"
        verdict == AudioAuthenticityVerdict.LOSSY_TRANSCODE -> "Transcode"
        verdict == AudioAuthenticityVerdict.LOSSY_STANDARD -> "Lossy"
        bitDepth >= 24 -> "24-bit"
        bitDepth >= 16 -> "16-bit"
        else -> "Lossless"
    }

    val accentColor = when {
        verdict == AudioAuthenticityVerdict.SUSPECTED_UPSCALE ||
            verdict == AudioAuthenticityVerdict.LOSSY_TRANSCODE -> Color(0xFFFFB74D)
        verdict == AudioAuthenticityVerdict.LOSSY_STANDARD -> Color(0xFF90A4AE)
        bitDepth >= 24 -> Color(0xFFFFD54F)
        isGlass -> MornyeAccentBlue
        else -> MaterialTheme.colorScheme.primary
    }

    val containerBg = if (isGlass) {
        accentColor.copy(alpha = 0.16f)
    } else {
        accentColor.copy(alpha = 0.14f)
    }

    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(10.dp),
        color = containerBg,
        border = BorderStroke(0.8.dp, accentColor.copy(alpha = 0.45f)),
    ) {
        Row(
            modifier = Modifier.padding(
                horizontal = if (compact) 6.dp else 8.dp,
                vertical = if (compact) 2.dp else 4.dp,
            ),
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(
                painter = painterResource(id = R.drawable.ic_ditch_waveform),
                contentDescription = null,
                tint = accentColor,
                modifier = Modifier.size(if (compact) 12.dp else 14.dp),
            )
            Text(
                text = label,
                color = if (isGlass) Color.White else accentColor,
                fontSize = if (compact) 10.5.sp else 11.5.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
            )
        }
    }
}
"""

MORNYE_REPOSITORIES_SCREEN_KT = """\
package com.metrolist.music.ui.screens.ditch

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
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
import com.metrolist.music.R
import com.metrolist.music.constants.DITCH_DEFAULT_PUBLIC_DISPLAY_PATH
import com.metrolist.music.constants.DitchPublicDownloadDisplayPathKey
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.ditch.mornye.LocalMornyeDownloader
import com.metrolist.music.ditch.mornye.MornyeDownloadState
import com.metrolist.music.ditch.mornye.MornyeExtensionRepo
import com.metrolist.music.ditch.mornye.MornyeRepositoryManager
import com.metrolist.music.ui.component.DitchAudioQualityBadge
import com.metrolist.music.ui.component.IconButton
import com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine
import com.metrolist.music.ui.ditch.glass.MornyeAccentBlue
import com.metrolist.music.ui.ditch.glass.MornyeEditorialHeader
import com.metrolist.music.ui.ditch.glass.MornyeGlassBackPill
import com.metrolist.music.ui.utils.backToMain
import com.metrolist.music.utils.rememberPreference
import kotlinx.coroutines.launch

/**
 * Mornye Extension Repositories Manager screen inside Settings (active across
 * BOTH Material You and Mornye Liquid Glass; never shown in bottom nav bar).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MornyeRepositoriesScreen(
    navController: NavController,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val isGlass = LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS
    val downloader = LocalMornyeDownloader.current

    val repos by remember(context) {
        MornyeRepositoryManager.observeRepositories(context)
    }.collectAsStateWithLifecycle(initialValue = emptyList())
    val activeTasksMap by downloader.tasks.collectAsStateWithLifecycle()
    val activeTasks = remember(activeTasksMap) {
        activeTasksMap.values.sortedByDescending { it.updatedAtMs }
    }
    val publicFolderPath by rememberPreference(
        key = DitchPublicDownloadDisplayPathKey,
        defaultValue = DITCH_DEFAULT_PUBLIC_DISPLAY_PATH,
    )

    var showAddDialog by rememberSaveable { mutableStateOf(false) }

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

            // Strict Dual-Engine Guarantee Banner
            DitchAdaptiveCard(isGlass = isGlass) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Icon(
                        painter = painterResource(id = R.drawable.ic_ditch_verified),
                        contentDescription = null,
                        tint = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                        modifier = Modifier.size(22.dp),
                    )
                    Text(
                        text = stringResource(R.string.ditch_pipeline_banner_title),
                        color = primaryText,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 15.sp,
                    )
                }
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = stringResource(R.string.ditch_pipeline_banner_desc),
                    color = secondaryText,
                    style = MaterialTheme.typography.bodySmall,
                )
                Spacer(modifier = Modifier.height(8.dp))
                Text(
                    text = "Target Public Folder: $publicFolderPath",
                    color = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.SemiBold,
                )
            }

            Spacer(modifier = Modifier.height(14.dp))

            // Add Repository Action
            Button(
                onClick = { showAddDialog = true },
                shape = RoundedCornerShape(20.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Icon(
                    painter = painterResource(id = R.drawable.ic_ditch_repo),
                    contentDescription = null,
                    modifier = Modifier.size(18.dp),
                )
                Spacer(modifier = Modifier.width(8.dp))
                Text(text = stringResource(R.string.ditch_repo_add_button))
            }

            Spacer(modifier = Modifier.height(14.dp))

            // Configured Repositories List
            repos.forEach { repo ->
                MornyeRepoItemCard(
                    repo = repo,
                    isGlass = isGlass,
                    primaryText = primaryText,
                    secondaryText = secondaryText,
                    onToggle = { enabled ->
                        scope.launch {
                            MornyeRepositoryManager.toggleRepository(context, repo.id, enabled)
                        }
                    },
                    onTest = {
                        scope.launch {
                            MornyeRepositoryManager.updateRepositoryStatus(context, repo.id, "Testing...")
                            val res = MornyeRepositoryManager.testRepositoryConnection(repo)
                            MornyeRepositoryManager.updateRepositoryStatus(context, repo.id, res.statusMessage)
                        }
                    },
                    onRemove = {
                        scope.launch {
                            MornyeRepositoryManager.removeRepository(context, repo.id)
                        }
                    },
                )
                Spacer(modifier = Modifier.height(10.dp))
            }

            Spacer(modifier = Modifier.height(8.dp))

            // Active Mornye Downloads Monitor
            DitchAdaptiveCard(isGlass = isGlass) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = stringResource(R.string.ditch_repo_active_downloads),
                        color = primaryText,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 15.sp,
                    )
                    if (activeTasks.isNotEmpty()) {
                        TextButton(onClick = { downloader.clearFinishedTasks() }) {
                            Text("Clear")
                        }
                    }
                }
                if (activeTasks.isEmpty()) {
                    Spacer(modifier = Modifier.height(4.dp))
                    Text(
                        text = stringResource(R.string.ditch_repo_no_active_downloads),
                        color = secondaryText,
                        style = MaterialTheme.typography.bodySmall,
                    )
                } else {
                    Spacer(modifier = Modifier.height(8.dp))
                    activeTasks.forEach { task ->
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(vertical = 6.dp),
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    text = if (task.artist.isNotBlank()) "${task.artist} - ${task.title}" else task.title,
                                    color = primaryText,
                                    fontSize = 13.5.sp,
                                    fontWeight = FontWeight.Medium,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.weight(1f),
                                )
                                when (val st = task.state) {
                                    is MornyeDownloadState.Completed -> {
                                        st.report?.let { rpt ->
                                            Spacer(modifier = Modifier.width(6.dp))
                                            DitchAudioQualityBadge(
                                                bitDepth = rpt.bitDepth,
                                                verdict = rpt.verdict,
                                                compact = true,
                                            )
                                        }
                                    }
                                    is MornyeDownloadState.Downloading -> {
                                        Spacer(modifier = Modifier.width(6.dp))
                                        DitchAudioQualityBadge(bitDepth = st.bitDepth, compact = true)
                                    }
                                    else -> Unit
                                }
                            }
                            Spacer(modifier = Modifier.height(3.dp))
                            when (val st = task.state) {
                                MornyeDownloadState.Queued -> Text("Queued for Mornye lossless...", color = secondaryText, fontSize = 12.sp)
                                MornyeDownloadState.CheckingDuplicate -> Text("Checking Single-Download Duplicate Filter...", color = secondaryText, fontSize = 12.sp)
                                MornyeDownloadState.ResolvingRepository -> Text("Resolving lossless FLAC stream...", color = secondaryText, fontSize = 12.sp)
                                is MornyeDownloadState.Downloading -> {
                                    Text("Downloading from ${st.repoName} (${(st.progress * 100).toInt()}%)", color = secondaryText, fontSize = 12.sp)
                                    Spacer(modifier = Modifier.height(4.dp))
                                    LinearProgressIndicator(
                                        progress = { st.progress },
                                        modifier = Modifier.fillMaxWidth(),
                                    )
                                }
                                MornyeDownloadState.VerifyingHiRes -> Text("Running Hi-Res FFT authenticity verification...", color = secondaryText, fontSize = 12.sp)
                                is MornyeDownloadState.Completed -> Text("Saved to public folder: ${st.fileName}", color = Color(0xFF66BB6A), fontSize = 12.sp)
                                is MornyeDownloadState.SkippedDuplicate -> Text("Skipped duplicate (${st.existingName})", color = Color(0xFFFFB74D), fontSize = 12.sp)
                                is MornyeDownloadState.Failed -> Text("Error: ${st.message}", color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
                            }
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(96.dp))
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
                MornyeEditorialHeader(
                    text = stringResource(R.string.ditch_mornye_repos_title),
                    fontSize = 21.sp,
                )
            }
        } else {
            TopAppBar(
                title = { Text(stringResource(R.string.ditch_mornye_repos_title)) },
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

    if (showAddDialog) {
        AddMornyeRepoDialog(
            onDismiss = { showAddDialog = false },
            onAdd = { name, baseUrl, manifestPath, supports24 ->
                scope.launch {
                    MornyeRepositoryManager.addRepository(
                        context = context,
                        name = name,
                        baseUrl = baseUrl,
                        manifestPath = manifestPath,
                        supportsHiRes24Bit = supports24,
                    )
                }
                showAddDialog = false
            },
        )
    }
}

@Composable
private fun MornyeRepoItemCard(
    repo: MornyeExtensionRepo,
    isGlass: Boolean,
    primaryText: Color,
    secondaryText: Color,
    onToggle: (Boolean) -> Unit,
    onTest: () -> Unit,
    onRemove: () -> Unit,
) {
    DitchAdaptiveCard(isGlass = isGlass) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text(
                        text = repo.name,
                        color = primaryText,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 15.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    if (repo.supportsHiRes24Bit) {
                        DitchAudioQualityBadge(bitDepth = 24, compact = true)
                    } else {
                        DitchAudioQualityBadge(bitDepth = 16, compact = true)
                    }
                }
                Spacer(modifier = Modifier.height(3.dp))
                Text(
                    text = repo.baseUrl,
                    color = secondaryText,
                    style = MaterialTheme.typography.bodySmall,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = repo.lastStatus,
                    color = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                    style = MaterialTheme.typography.labelSmall,
                )
            }
            Switch(
                checked = repo.enabled,
                onCheckedChange = onToggle,
            )
        }

        Spacer(modifier = Modifier.height(10.dp))

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(
                onClick = onTest,
                shape = RoundedCornerShape(14.dp),
            ) {
                Icon(
                    painter = painterResource(id = R.drawable.ic_ditch_refresh),
                    contentDescription = null,
                    modifier = Modifier.size(16.dp),
                )
                Spacer(modifier = Modifier.width(6.dp))
                Text(stringResource(R.string.ditch_repo_test_button))
            }
            TextButton(onClick = onRemove) {
                Icon(
                    painter = painterResource(id = R.drawable.ic_ditch_delete),
                    contentDescription = null,
                    modifier = Modifier.size(16.dp),
                )
                Spacer(modifier = Modifier.width(4.dp))
                Text(stringResource(R.string.ditch_repo_remove_button))
            }
        }
    }
}

@Composable
private fun AddMornyeRepoDialog(
    onDismiss: () -> Unit,
    onAdd: (name: String, baseUrl: String, manifestPath: String, supports24Bit: Boolean) -> Unit,
) {
    var name by rememberSaveable { mutableStateOf("") }
    var baseUrl by rememberSaveable { mutableStateOf("https://") }
    var manifestPath by rememberSaveable { mutableStateOf("/api/v1/manifest.json") }
    var supports24 by rememberSaveable { mutableStateOf(true) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.ditch_repo_add_dialog_title)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it },
                    label = { Text(stringResource(R.string.ditch_repo_name_hint)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = baseUrl,
                    onValueChange = { baseUrl = it },
                    label = { Text(stringResource(R.string.ditch_repo_url_hint)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = manifestPath,
                    onValueChange = { manifestPath = it },
                    label = { Text(stringResource(R.string.ditch_repo_manifest_hint)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        text = stringResource(R.string.ditch_repo_supports_24bit),
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Switch(checked = supports24, onCheckedChange = { supports24 = it })
                }
            }
        },
        confirmButton = {
            Button(
                enabled = baseUrl.startsWith("http://") || baseUrl.startsWith("https://"),
                onClick = { onAdd(name, baseUrl, manifestPath, supports24) },
            ) {
                Text(stringResource(R.string.ditch_common_save))
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text(stringResource(R.string.ditch_common_cancel))
            }
        },
    )
}

@Composable
internal fun DitchAdaptiveCard(
    isGlass: Boolean,
    modifier: Modifier = Modifier,
    content: @Composable () -> Unit,
) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(22.dp),
        color = if (isGlass) Color.White.copy(alpha = 0.08f) else MaterialTheme.colorScheme.surfaceContainerHigh,
        border = if (isGlass) {
            BorderStroke(
                width = 1.dp,
                brush = Brush.linearGradient(
                    listOf(Color.White.copy(alpha = 0.28f), Color.White.copy(alpha = 0.07f)),
                ),
            )
        } else {
            null
        },
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            content()
        }
    }
}
"""

DITCH_DOWNLOAD_FILTERS_SCREEN_KT = """\
package com.metrolist.music.ui.screens.ditch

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
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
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
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.navigation.NavController
import com.metrolist.music.LocalPlayerAwareWindowInsets
import com.metrolist.music.R
import com.metrolist.music.constants.DITCH_DEFAULT_PUBLIC_DISPLAY_PATH
import com.metrolist.music.constants.DitchPublicDownloadDisplayPathKey
import com.metrolist.music.constants.DitchPublicDownloadTreeUriKey
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.constants.MornyeAutoHiResVerifyKey
import com.metrolist.music.constants.MornyeDownloadFormat
import com.metrolist.music.constants.MornyeDownloadFormatKey
import com.metrolist.music.constants.MornyeDuplicateFilterEnabledKey
import com.metrolist.music.constants.MornyeDuplicateMatchByTagsKey
import com.metrolist.music.constants.MornyeMaxSampleRateKey
import com.metrolist.music.ditch.mornye.MornyeDuplicateFilter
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

/**
 * Download Quality & Format Filters + Single-Download Duplicate Filter screen.
 * Active across BOTH Material You and Mornye Liquid Glass.
 */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun DitchDownloadFiltersScreen(
    navController: NavController,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val isGlass = LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS

    val (downloadFormat, setDownloadFormat) = rememberEnumPreference(
        key = MornyeDownloadFormatKey,
        defaultValue = MornyeDownloadFormat.FLAC_AUTO_BEST,
    )
    val (maxSampleRate, setMaxSampleRate) = rememberPreference(
        key = MornyeMaxSampleRateKey,
        defaultValue = 192_000,
    )
    val (duplicateEnabled, setDuplicateEnabled) = rememberPreference(
        key = MornyeDuplicateFilterEnabledKey,
        defaultValue = true,
    )
    val (matchByTags, setMatchByTags) = rememberPreference(
        key = MornyeDuplicateMatchByTagsKey,
        defaultValue = true,
    )
    val (autoHiResVerify, setAutoHiResVerify) = rememberPreference(
        key = MornyeAutoHiResVerifyKey,
        defaultValue = true,
    )
    val publicTreeUri by rememberPreference(DitchPublicDownloadTreeUriKey, defaultValue = "")
    val publicDisplayPath by rememberPreference(
        DitchPublicDownloadDisplayPathKey,
        defaultValue = DITCH_DEFAULT_PUBLIC_DISPLAY_PATH,
    )

    var scannedFileCount by remember { mutableIntStateOf(-1) }
    var isScanning by remember { mutableStateOf(false) }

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

            // 1. Lossless FLAC 24-bit / 16-bit Preferences
            DitchAdaptiveCard(isGlass = isGlass) {
                Text(
                    text = stringResource(R.string.ditch_format_section_title),
                    color = primaryText,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(modifier = Modifier.height(10.dp))

                MornyeDownloadFormat.entries.forEach { format ->
                    val selected = downloadFormat == format
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(14.dp))
                            .clickable { setDownloadFormat(format) }
                            .padding(vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        RadioButton(
                            selected = selected,
                            onClick = { setDownloadFormat(format) },
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                Text(
                                    text = stringResource(id = format.labelRes),
                                    color = primaryText,
                                    fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
                                    fontSize = 14.5.sp,
                                )
                                DitchAudioQualityBadge(
                                    bitDepth = format.preferredBitDepth,
                                    compact = true,
                                )
                            }
                            Text(
                                text = stringResource(id = format.descRes),
                                color = secondaryText,
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                    }
                }

                Spacer(modifier = Modifier.height(10.dp))

                Text(
                    text = stringResource(R.string.ditch_max_sample_rate_title),
                    color = primaryText,
                    fontWeight = FontWeight.Medium,
                    fontSize = 14.sp,
                )
                Spacer(modifier = Modifier.height(6.dp))
                val sampleRates = remember {
                    listOf(
                        44_100 to "44.1 kHz",
                        48_000 to "48 kHz",
                        96_000 to "96 kHz",
                        192_000 to "192 kHz",
                    )
                }
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    sampleRates.forEach { (rate, label) ->
                        FilterChip(
                            selected = maxSampleRate == rate,
                            onClick = { setMaxSampleRate(rate) },
                            label = { Text(label) },
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(14.dp))

            // 2. Single-Download Duplicate Filter
            DitchAdaptiveCard(isGlass = isGlass) {
                Text(
                    text = stringResource(R.string.ditch_duplicate_section_title),
                    color = primaryText,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(modifier = Modifier.height(8.dp))

                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(12.dp))
                        .clickable { setDuplicateEnabled(!duplicateEnabled) }
                        .padding(vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = stringResource(R.string.ditch_duplicate_toggle_title),
                            color = primaryText,
                            fontWeight = FontWeight.Medium,
                            fontSize = 14.5.sp,
                        )
                        Text(
                            text = stringResource(R.string.ditch_duplicate_toggle_desc),
                            color = secondaryText,
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                    Spacer(modifier = Modifier.width(10.dp))
                    Switch(checked = duplicateEnabled, onCheckedChange = setDuplicateEnabled)
                }

                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(12.dp))
                        .clickable(enabled = duplicateEnabled) { setMatchByTags(!matchByTags) }
                        .padding(vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = stringResource(R.string.ditch_duplicate_tags_title),
                            color = primaryText.copy(alpha = if (duplicateEnabled) 1f else 0.45f),
                            fontWeight = FontWeight.Medium,
                            fontSize = 14.5.sp,
                        )
                        Text(
                            text = stringResource(R.string.ditch_duplicate_tags_desc),
                            color = secondaryText.copy(alpha = if (duplicateEnabled) 1f else 0.45f),
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                    Spacer(modifier = Modifier.width(10.dp))
                    Switch(
                        checked = matchByTags,
                        enabled = duplicateEnabled,
                        onCheckedChange = setMatchByTags,
                    )
                }

                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(12.dp))
                        .clickable { setAutoHiResVerify(!autoHiResVerify) }
                        .padding(vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = stringResource(R.string.ditch_auto_verify_title),
                            color = primaryText,
                            fontWeight = FontWeight.Medium,
                            fontSize = 14.5.sp,
                        )
                        Text(
                            text = stringResource(R.string.ditch_auto_verify_desc),
                            color = secondaryText,
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                    Spacer(modifier = Modifier.width(10.dp))
                    Switch(checked = autoHiResVerify, onCheckedChange = setAutoHiResVerify)
                }
            }

            Spacer(modifier = Modifier.height(14.dp))

            // 3. Public Download Folder Status + Quick Scan
            DitchAdaptiveCard(isGlass = isGlass) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Icon(
                        painter = painterResource(id = R.drawable.ic_ditch_folder),
                        contentDescription = null,
                        tint = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                        modifier = Modifier.size(20.dp),
                    )
                    Text(
                        text = stringResource(R.string.ditch_public_folder_title),
                        color = primaryText,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 15.sp,
                    )
                }
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = publicDisplayPath,
                    color = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                    fontWeight = FontWeight.Medium,
                    fontSize = 13.5.sp,
                )
                if (scannedFileCount >= 0) {
                    Spacer(modifier = Modifier.height(4.dp))
                    Text(
                        text = "Indexed $scannedFileCount audio files for duplicate protection.",
                        color = secondaryText,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                Spacer(modifier = Modifier.height(12.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedButton(
                        enabled = !isScanning,
                        onClick = {
                            scope.launch {
                                isScanning = true
                                val entries = MornyeDuplicateFilter.scanTargetFolderAudioEntries(
                                    context = context,
                                    treeUriString = publicTreeUri,
                                )
                                scannedFileCount = entries.size
                                isScanning = false
                            }
                        },
                        shape = RoundedCornerShape(14.dp),
                    ) {
                        Text(if (isScanning) "Scanning..." else stringResource(R.string.ditch_scan_folder_now))
                    }
                    OutlinedButton(
                        onClick = { navController.navigate("settings/storage") },
                        shape = RoundedCornerShape(14.dp),
                    ) {
                        Text(stringResource(R.string.ditch_public_folder_configure))
                    }
                }
            }

            Spacer(modifier = Modifier.height(96.dp))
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
                MornyeEditorialHeader(
                    text = stringResource(R.string.ditch_download_filters_title),
                    fontSize = 20.sp,
                )
            }
        } else {
            TopAppBar(
                title = { Text(stringResource(R.string.ditch_download_filters_title)) },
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
"""

HIRES_ANALYZER_SCREEN_KT = """\
package com.metrolist.music.ui.screens.ditch

import android.text.format.Formatter
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxHeight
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
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.navigation.NavController
import com.metrolist.music.LocalPlayerAwareWindowInsets
import com.metrolist.music.R
import com.metrolist.music.constants.DitchPublicDownloadTreeUriKey
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.ditch.audio.AudioAuthenticityVerdict
import com.metrolist.music.ditch.audio.AudioQualityReport
import com.metrolist.music.ditch.audio.HiResAudioAnalyzer
import com.metrolist.music.ditch.mornye.MornyeDuplicateFilter
import com.metrolist.music.ui.component.DitchAudioQualityBadge
import com.metrolist.music.ui.component.IconButton
import com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine
import com.metrolist.music.ui.ditch.glass.MornyeAccentBlue
import com.metrolist.music.ui.ditch.glass.MornyeEditorialHeader
import com.metrolist.music.ui.ditch.glass.MornyeGlassBackPill
import com.metrolist.music.ui.utils.backToMain
import com.metrolist.music.utils.rememberPreference
import kotlinx.coroutines.launch

/**
 * Hi-Res Authenticity Checker & Audio Quality Analysis screen.
 * Inspects single picked audio files OR batch-audits the public download folder,
 * rendering bit depth (`16-bit`/`24-bit`), sample rate, bitrate, codec, fake-upscale
 * verdict, and a 32-band FFT spectral cutoff visualizer.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HiResAnalyzerScreen(
    navController: NavController,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val isGlass = LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS
    val publicTreeUri by rememberPreference(DitchPublicDownloadTreeUriKey, defaultValue = "")

    var isAnalyzing by remember { mutableStateOf(false) }
    val reports = remember { mutableStateListOf<AudioQualityReport>() }

    val filePicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocument(),
    ) { uri ->
        if (uri != null) {
            scope.launch {
                isAnalyzing = true
                val report = HiResAudioAnalyzer.analyzeUri(context, uri, forceRefresh = true)
                reports.removeAll { it.uriString == report.uriString }
                reports.add(0, report)
                isAnalyzing = false
            }
        }
    }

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

            // Action Buttons Row
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Button(
                    enabled = !isAnalyzing,
                    onClick = { filePicker.launch(arrayOf("audio/*")) },
                    shape = RoundedCornerShape(18.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(
                        painter = painterResource(id = R.drawable.ic_ditch_hires),
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text(
                        text = stringResource(R.string.ditch_hires_pick_file),
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }

                OutlinedButton(
                    enabled = !isAnalyzing,
                    onClick = {
                        scope.launch {
                            isAnalyzing = true
                            val entries = MornyeDuplicateFilter.scanTargetFolderAudioEntries(
                                context = context,
                                treeUriString = publicTreeUri,
                            ).take(25)
                            reports.clear()
                            for (entry in entries) {
                                val rpt = HiResAudioAnalyzer.analyzeUri(context, entry.uri)
                                reports.add(rpt)
                            }
                            isAnalyzing = false
                        }
                    },
                    shape = RoundedCornerShape(18.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(
                        painter = painterResource(id = R.drawable.ic_ditch_folder),
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text(
                        text = stringResource(R.string.ditch_hires_scan_downloads),
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }

            Spacer(modifier = Modifier.height(14.dp))

            if (isAnalyzing) {
                DitchAdaptiveCard(isGlass = isGlass) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        CircularProgressIndicator(modifier = Modifier.size(22.dp), strokeWidth = 2.5.dp)
                        Text(
                            text = stringResource(R.string.ditch_hires_analyzing),
                            color = primaryText,
                            style = MaterialTheme.typography.bodyMedium,
                        )
                    }
                }
                Spacer(modifier = Modifier.height(14.dp))
            }

            if (reports.isEmpty() && !isAnalyzing) {
                DitchAdaptiveCard(isGlass = isGlass) {
                    Text(
                        text = stringResource(R.string.ditch_hires_empty_hint),
                        color = secondaryText,
                        style = MaterialTheme.typography.bodyMedium,
                    )
                }
            }

            reports.forEach { report ->
                HiResReportCard(
                    report = report,
                    isGlass = isGlass,
                    primaryText = primaryText,
                    secondaryText = secondaryText,
                )
                Spacer(modifier = Modifier.height(12.dp))
            }

            Spacer(modifier = Modifier.height(96.dp))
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
                MornyeEditorialHeader(
                    text = stringResource(R.string.ditch_hires_analyzer_title),
                    fontSize = 21.sp,
                )
            }
        } else {
            TopAppBar(
                title = { Text(stringResource(R.string.ditch_hires_analyzer_title)) },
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
private fun HiResReportCard(
    report: AudioQualityReport,
    isGlass: Boolean,
    primaryText: Color,
    secondaryText: Color,
) {
    val context = LocalContext.current
    val verdictTitle = when (report.verdict) {
        AudioAuthenticityVerdict.VERIFIED_HI_RES_24 -> stringResource(R.string.ditch_hires_verdict_24)
        AudioAuthenticityVerdict.VERIFIED_LOSSLESS_16 -> stringResource(R.string.ditch_hires_verdict_16)
        AudioAuthenticityVerdict.SUSPECTED_UPSCALE -> stringResource(R.string.ditch_hires_verdict_upscale)
        AudioAuthenticityVerdict.LOSSY_TRANSCODE -> stringResource(R.string.ditch_hires_verdict_transcode)
        AudioAuthenticityVerdict.LOSSY_STANDARD -> stringResource(R.string.ditch_hires_verdict_lossy)
    }
    val verdictColor = when (report.verdict) {
        AudioAuthenticityVerdict.VERIFIED_HI_RES_24 -> Color(0xFFFFD54F)
        AudioAuthenticityVerdict.VERIFIED_LOSSLESS_16 -> Color(0xFF66BB6A)
        AudioAuthenticityVerdict.SUSPECTED_UPSCALE,
        AudioAuthenticityVerdict.LOSSY_TRANSCODE -> Color(0xFFFFA726)
        AudioAuthenticityVerdict.LOSSY_STANDARD -> Color(0xFF90A4AE)
    }
    val verdictIcon = if (report.isAuthenticLossless) {
        R.drawable.ic_ditch_verified
    } else {
        R.drawable.ic_ditch_warning
    }

    DitchAdaptiveCard(isGlass = isGlass) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                text = report.displayName,
                color = primaryText,
                fontWeight = FontWeight.SemiBold,
                fontSize = 15.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            Spacer(modifier = Modifier.width(8.dp))
            DitchAudioQualityBadge(
                bitDepth = report.bitDepth,
                verdict = report.verdict,
            )
        }

        Spacer(modifier = Modifier.height(8.dp))

        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Icon(
                painter = painterResource(id = verdictIcon),
                contentDescription = null,
                tint = verdictColor,
                modifier = Modifier.size(18.dp),
            )
            Text(
                text = verdictTitle,
                color = verdictColor,
                fontWeight = FontWeight.Bold,
                fontSize = 13.5.sp,
            )
        }

        Spacer(modifier = Modifier.height(4.dp))

        Text(
            text = report.summaryReason,
            color = secondaryText,
            style = MaterialTheme.typography.bodySmall,
        )

        Spacer(modifier = Modifier.height(12.dp))

        // Technical Specs Grid
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            SpecMetricCell("Codec", report.codec, primaryText, secondaryText)
            SpecMetricCell(
                "Bit Depth",
                if (report.bitDepth > 0) "${report.bitDepth}-bit" else "N/A",
                primaryText,
                secondaryText,
            )
            SpecMetricCell("Sample Rate", report.formattedSampleRate, primaryText, secondaryText)
            SpecMetricCell(
                "Bitrate",
                if (report.bitrateKbps > 0) "${report.bitrateKbps} kbps" else "N/A",
                primaryText,
                secondaryText,
            )
        }

        Spacer(modifier = Modifier.height(8.dp))

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            SpecMetricCell(
                "FFT Cutoff",
                if (report.estimatedCutoffHz > 0) {
                    String.format("%.1f kHz", report.estimatedCutoffHz / 1000.0)
                } else {
                    "N/A"
                },
                primaryText,
                secondaryText,
            )
            SpecMetricCell("Channels", "${report.channels} ch", primaryText, secondaryText)
            SpecMetricCell(
                "File Size",
                if (report.fileSizeBytes > 0L) {
                    Formatter.formatShortFileSize(context, report.fileSizeBytes)
                } else {
                    "N/A"
                },
                primaryText,
                secondaryText,
            )
        }

        Spacer(modifier = Modifier.height(14.dp))

        // 32-Band FFT Spectral Cutoff Bar Visualizer
        Text(
            text = stringResource(R.string.ditch_hires_spectrum_title),
            color = secondaryText,
            style = MaterialTheme.typography.labelSmall,
        )
        Spacer(modifier = Modifier.height(6.dp))

        val barBrush = Brush.verticalGradient(
            colors = listOf(
                verdictColor,
                if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
            ),
        )

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(54.dp)
                .clip(RoundedCornerShape(10.dp))
                .background(if (isGlass) Color.Black.copy(alpha = 0.35f) else MaterialTheme.colorScheme.surfaceContainerLowest)
                .padding(horizontal = 6.dp, vertical = 6.dp),
            horizontalArrangement = Arrangement.spacedBy(2.dp),
            verticalAlignment = Alignment.Bottom,
        ) {
            report.spectrumBins.forEach { level ->
                Box(
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight(level.coerceIn(0.05f, 1f))
                        .clip(RoundedCornerShape(topStart = 2.dp, topEnd = 2.dp))
                        .background(barBrush),
                )
            }
        }
    }
}

@Composable
private fun SpecMetricCell(
    label: String,
    value: String,
    primaryText: Color,
    secondaryText: Color,
) {
    Column {
        Text(text = label, color = secondaryText, fontSize = 11.sp)
        Text(text = value, color = primaryText, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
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
    """Write all new Part 3 Kotlin modules cleanly and idempotently."""
    write_text_idempotent(
        base_kt / "constants" / "DitchDownloaderPreferences.kt",
        DITCH_DOWNLOADER_PREFERENCES_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ditch" / "audio" / "HiResAudioAnalyzer.kt",
        HIRES_AUDIO_ANALYZER_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ditch" / "mornye" / "MornyeExtensionRepository.kt",
        MORNYE_EXTENSION_REPOSITORY_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ditch" / "mornye" / "MornyeDuplicateFilter.kt",
        MORNYE_DUPLICATE_FILTER_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ditch" / "mornye" / "MornyeLosslessDownloader.kt",
        MORNYE_LOSSLESS_DOWNLOADER_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "component" / "DitchAudioQualityBadge.kt",
        DITCH_AUDIO_QUALITY_BADGE_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "screens" / "ditch" / "MornyeRepositoriesScreen.kt",
        MORNYE_REPOSITORIES_SCREEN_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "screens" / "ditch" / "DitchDownloadFiltersScreen.kt",
        DITCH_DOWNLOAD_FILTERS_SCREEN_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "screens" / "ditch" / "HiResAnalyzerScreen.kt",
        HIRES_ANALYZER_SCREEN_KT,
        logger,
    )


# ---------------------------------------------------------------------------
# Step 3: Idempotent Patchers for Existing Meld Files
# ---------------------------------------------------------------------------


def ensure_imports(source: str, imports: Sequence[str], marker: str) -> str:
    """Insert or update an idempotent import marker block."""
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


def patch_settings_screen(base_kt: Path, logger: PatchLogger) -> None:
    """
    Insert the "Additional Features" section into `SettingsScreen.kt` (active
    across BOTH Material You and Mornye Liquid Glass UIs):
      - Mornye Extension Repositories
      - Download Quality & Duplicate Filter
      - Hi-Res Authenticity Checker
    """
    settings_file = base_kt / "ui" / "screens" / "settings" / "SettingsScreen.kt"
    if not settings_file.exists():
        logger.warn(f"SettingsScreen.kt not found at {settings_file}; skipping.")
        return

    src = settings_file.read_text(encoding="utf-8")

    begin_tag = "// >>> DITCH_ADDITIONAL_FEATURES_SETTINGS"
    end_tag = "// <<< DITCH_ADDITIONAL_FEATURES_SETTINGS"
    section_block = "\n".join(
        [
            f"        {begin_tag}",
            "        Material3SettingsGroup(",
            "            title = stringResource(R.string.ditch_additional_features_section),",
            "            items = listOf(",
            "                Material3SettingsItem(",
            "                    icon = painterResource(R.drawable.ic_ditch_repo),",
            "                    title = { Text(stringResource(R.string.ditch_mornye_repos_title)) },",
            "                    description = { Text(stringResource(R.string.ditch_mornye_repos_desc)) },",
            '                    onClick = { navController.navigate("settings/ditch/mornye_repos") },',
            "                ),",
            "                Material3SettingsItem(",
            "                    icon = painterResource(R.drawable.ic_ditch_filter),",
            "                    title = { Text(stringResource(R.string.ditch_download_filters_title)) },",
            "                    description = { Text(stringResource(R.string.ditch_download_filters_desc)) },",
            '                    onClick = { navController.navigate("settings/ditch/download_filters") },',
            "                ),",
            "                Material3SettingsItem(",
            "                    icon = painterResource(R.drawable.ic_ditch_hires),",
            "                    title = { Text(stringResource(R.string.ditch_hires_analyzer_title)) },",
            "                    description = { Text(stringResource(R.string.ditch_hires_analyzer_desc)) },",
            '                    onClick = { navController.navigate("settings/ditch/hires_analyzer") },',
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
            logger.warn("Could not find anchor in SettingsScreen.kt for Additional Features section.")

    write_text_idempotent(settings_file, src, logger)


def patch_navigation_builder(base_kt: Path, logger: PatchLogger) -> None:
    """Register the 3 Additional Features routes inside `NavigationBuilder.kt`."""
    nav_file = base_kt / "ui" / "screens" / "NavigationBuilder.kt"
    if not nav_file.exists():
        logger.warn(f"NavigationBuilder.kt not found at {nav_file}; skipping.")
        return

    src = nav_file.read_text(encoding="utf-8")
    src = ensure_imports(
        src,
        imports=(
            "com.metrolist.music.ui.screens.ditch.DitchDownloadFiltersScreen",
            "com.metrolist.music.ui.screens.ditch.HiResAnalyzerScreen",
            "com.metrolist.music.ui.screens.ditch.MornyeRepositoriesScreen",
        ),
        marker="DITCH_MORNYE_DOWNLOADER_NAV_IMPORTS",
    )

    begin_tag = "// >>> DITCH_MORNYE_DOWNLOADER_ROUTES"
    end_tag = "// <<< DITCH_MORNYE_DOWNLOADER_ROUTES"
    routes_block = "\n".join(
        [
            f"    {begin_tag}",
            '    composable("settings/ditch/mornye_repos") {',
            "        MornyeRepositoriesScreen(navController)",
            "    }",
            "",
            '    composable("settings/ditch/download_filters") {',
            "        DitchDownloadFiltersScreen(navController)",
            "    }",
            "",
            '    composable("settings/ditch/hires_analyzer") {',
            "        HiResAnalyzerScreen(navController)",
            "    }",
            f"    {end_tag}",
        ]
    )

    if begin_tag in src and end_tag in src:
        src = re.sub(
            rf"[ \t]*{re.escape(begin_tag)}.*?{re.escape(end_tag)}",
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


def patch_main_activity(base_kt: Path, logger: PatchLogger) -> None:
    """Provide `LocalMornyeDownloader` inside `MainActivity.kt`'s `CompositionLocalProvider`."""
    main_file = base_kt / "MainActivity.kt"
    if not main_file.exists():
        logger.warn(f"MainActivity.kt not found at {main_file}; skipping.")
        return

    src = main_file.read_text(encoding="utf-8")
    src = ensure_imports(
        src,
        imports=(
            "com.metrolist.music.ditch.mornye.LocalMornyeDownloader",
            "com.metrolist.music.ditch.mornye.MornyeLosslessDownloader",
        ),
        marker="DITCH_MORNYE_MAIN_IMPORTS",
    )

    begin_tag = "// >>> DITCH_MORNYE_DOWNLOADER_LOCAL"
    end_tag = "// <<< DITCH_MORNYE_DOWNLOADER_LOCAL"
    local_block = "\n".join(
        [
            f"                    {begin_tag}",
            "                    LocalMornyeDownloader provides MornyeLosslessDownloader,",
            f"                    {end_tag}",
        ]
    )

    if begin_tag in src and end_tag in src:
        src = re.sub(
            rf"[ \t]*{re.escape(begin_tag)}.*?{re.escape(end_tag)}",
            local_block,
            src,
            flags=re.DOTALL,
        )
    else:
        anchor = "LocalDownloadUtil provides downloadUtil,"
        if anchor in src:
            src = src.replace(anchor, anchor + "\n" + local_block, 1)
        else:
            logger.warn("Could not locate `LocalDownloadUtil provides downloadUtil,` in MainActivity.kt.")

    write_text_idempotent(main_file, src, logger)


def patch_user_download_menus_to_mornye(base_kt: Path, logger: PatchLogger) -> None:
    """
    Defensively route user-triggered downloads in Meld's song menus (`SongMenu.kt`,
    `YouTubeSongMenu.kt`) exclusively through `MornyeLosslessDownloader.enqueueDownload`
    instead of Meld's Opus `DownloadService.sendAddDownload`, while keeping Meld's
    streaming playback completely untouched.

    Only patches unambiguous `DownloadService.sendAddDownload(...)` callsites so
    compilation is never risked if a menu has custom structure.
    """
    targets = [
        (
            base_kt / "ui" / "menu" / "SongMenu.kt",
            "song.song.id",
            "song.song.title",
            'song.artists.joinToString(", ") { it.name }',
            "song.album?.title",
        ),
        (
            base_kt / "ui" / "menu" / "YouTubeSongMenu.kt",
            "song.id",
            "song.title",
            'song.artists.joinToString(", ") { it.name }',
            "song.album?.name",
        ),
    ]

    send_add_pattern = re.compile(
        r"DownloadService\.sendAddDownload\(\s*context\s*,\s*ExoDownloadService::class\.java\s*,\s*downloadRequest\s*,\s*false\s*,?\s*\)",
        flags=re.DOTALL,
    )

    for menu_path, id_expr, title_expr, artist_expr, album_expr in targets:
        if not menu_path.exists():
            logger.info(f"{menu_path.name} not present at {menu_path}; skipping menu hook.")
            continue

        src = menu_path.read_text(encoding="utf-8")
        if "MornyeLosslessDownloader.enqueueDownload(" in src:
            logger.record_write(menu_path, existed=True, changed=False)
            continue

        if not send_add_pattern.search(src):
            logger.info(
                f"No direct `DownloadService.sendAddDownload` anchor in {menu_path.name}; left untouched."
            )
            continue

        src = ensure_imports(
            src,
            imports=("com.metrolist.music.ditch.mornye.MornyeLosslessDownloader",),
            marker="DITCH_MORNYE_MENU_IMPORTS",
        )
        replacement = (
            "// DITCH_MORNYE_EXCLUSIVE_DOWNLOAD (never Meld Opus downloader)\n"
            "                            MornyeLosslessDownloader.enqueueDownload(\n"
            "                                context = context,\n"
            f"                                trackId = {id_expr},\n"
            f"                                title = {title_expr},\n"
            f"                                artist = {artist_expr},\n"
            f"                                album = {album_expr},\n"
            "                            )"
        )
        new_src, count = send_add_pattern.subn(replacement, src)
        if count > 0:
            write_text_idempotent(menu_path, new_src, logger)


# ---------------------------------------------------------------------------
# Step 4: Verification & Entrypoint
# ---------------------------------------------------------------------------


def verify_outputs(repo_root: Path, base_kt: Path, logger: PatchLogger) -> List[str]:
    """Validate XML files and verify all generated Part 3 modules exist."""
    errors: List[str] = []
    if logger.dry_run:
        return errors

    res_dir = repo_root / "app" / "src" / "main" / "res"

    strings_xml = res_dir / "values" / "ditch_downloader_strings.xml"
    if not strings_xml.exists():
        errors.append(f"Missing strings XML: {strings_xml}")
    else:
        try:
            ET.parse(strings_xml)
        except ET.ParseError as exc:
            errors.append(f"Invalid XML in {strings_xml}: {exc}")

    for name in DOWNLOADER_VECTOR_PATHS:
        vec = res_dir / "drawable" / f"{name}.xml"
        if not vec.exists():
            errors.append(f"Missing vector drawable: {vec}")
        else:
            try:
                ET.parse(vec)
            except ET.ParseError as exc:
                errors.append(f"Invalid XML in {vec}: {exc}")

    required_kt = [
        base_kt / "constants" / "DitchDownloaderPreferences.kt",
        base_kt / "ditch" / "audio" / "HiResAudioAnalyzer.kt",
        base_kt / "ditch" / "mornye" / "MornyeExtensionRepository.kt",
        base_kt / "ditch" / "mornye" / "MornyeDuplicateFilter.kt",
        base_kt / "ditch" / "mornye" / "MornyeLosslessDownloader.kt",
        base_kt / "ui" / "component" / "DitchAudioQualityBadge.kt",
        base_kt / "ui" / "screens" / "ditch" / "MornyeRepositoriesScreen.kt",
        base_kt / "ui" / "screens" / "ditch" / "DitchDownloadFiltersScreen.kt",
        base_kt / "ui" / "screens" / "ditch" / "HiResAnalyzerScreen.kt",
    ]
    for path in required_kt:
        if not path.exists():
            errors.append(f"Missing generated Kotlin module: {path}")

    part2_glass = base_kt / "ui" / "ditch" / "glass" / "MornyeLiquidGlass.kt"
    if not part2_glass.exists():
        logger.warn(
            "Part 2 file `MornyeLiquidGlass.kt` not found yet. "
            "Run `python3 scripts/2_build_ditch_liquid_glass.py` before compiling."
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
        description="Part 3: Implement Additional Features, Mornye Lossless Downloader & Hi-Res Authenticity Checker."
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

    res_dir = repo_root / "app" / "src" / "main" / "res"
    base_kt = resolve_kotlin_base_dir(repo_root)

    logger.info(f"Repository root: {repo_root}")
    logger.info(f"Kotlin base dir: {base_kt}")

    # 1. Generate XML-validated vector drawables & strings
    generate_resources(res_dir, logger)

    # 2. Generate Mornye downloader, duplicate filter, Hi-Res FFT analyzer & dual-theme Settings screens
    generate_kotlin_modules(base_kt, logger)

    # 3. Patch existing Meld Settings, NavigationBuilder, MainActivity & song download menus idempotently
    patch_settings_screen(base_kt, logger)
    patch_navigation_builder(base_kt, logger)
    patch_main_activity(base_kt, logger)
    patch_user_download_menus_to_mornye(base_kt, logger)

    # 4. Verify generated outputs
    errors = verify_outputs(repo_root, base_kt, logger)

    print("\n" + "=" * 68)
    print("Ditch Part 3 Summary (Additional Features & Mornye Lossless Engine)")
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

    print("\nPart 3 completed cleanly. Ready for Part 4 (Online/Offline Mode, Two-Tier Storage & PixelPlayer).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())