```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 5: Kotlin Compile & Import Fixer
=====================================================================

Compact, idempotent Python 3 script that scans all generated Ditch/Mornye
Kotlin files under `app/src/main/kotlin/com/metrolist/music/` (plus
`MainActivity.kt`) and fixes:
  1. `MainActivity.kt`: resolves `ditchOfflineMode` (imports top-level symbol
     if defined in another package, reverts any premature usage inside
     `remember(listenTogetherInTopBar)`, and ensures `ditchOfflineMode` is
     declared with its `DitchOfflineModeKey` import before first use).
  2. `DitchIconPreferences.kt`: replaces invalid `@MipmapRes` + import with
     `@DrawableRes` (`androidx.annotation.DrawableRes`).
  3. Regex/escape repairs in `MornyeDuplicateFilter.kt`,
     `MornyeExtensionRepository.kt`, and `PixelPlayerImporter.kt` using raw
     Python strings (`r\"\"\"...\"\"\"`) so backslashes are never unescaped.
  4. Dynamic package discovery & import injection for `AudioQualityReport`,
     `HiResAudioAnalyzer`, `AudioAuthenticityVerdict`, and
     `DitchAudioQualityBadge` across `MornyeLosslessDownloader.kt`,
     `DitchOfflineHomeScreen.kt`, `DitchPixelPlayerSettingsScreens.kt`, and
     `MornyeDownloaderScreens.kt`.
  5. Icon resource ID alignment, `Circle` -> `CircleShape`, and missing
     Android/Java/Compose imports.

Usage:
    python3 scripts/5_fix_ditch_compile.py
    python3 scripts/5_fix_ditch_compile.py --dry-run
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple


# Symbol -> exact import statement (explicit imports avoid MediaMetadata clashes)
SYMBOL_IMPORTS: Dict[str, str] = {
    # Java NIO & IO
    "ByteBuffer": "java.nio.ByteBuffer",
    "ByteOrder": "java.nio.ByteOrder",
    "StandardCharsets": "java.nio.charset.StandardCharsets",
    "BufferedInputStream": "java.io.BufferedInputStream",
    "File": "java.io.File",
    "FileOutputStream": "java.io.FileOutputStream",
    "InputStream": "java.io.InputStream",
    "OutputStream": "java.io.OutputStream",
    # Android Media / Net / Provider / Content / OS
    "AudioAttributes": "android.media.AudioAttributes",
    "AudioDeviceInfo": "android.media.AudioDeviceInfo",
    "AudioFormat": "android.media.AudioFormat",
    "AudioManager": "android.media.AudioManager",
    "AudioTrack": "android.media.AudioTrack",
    "MediaCodec": "android.media.MediaCodec",
    "MediaCodecList": "android.media.MediaCodecList",
    "MediaExtractor": "android.media.MediaExtractor",
    "MediaFormat": "android.media.MediaFormat",
    "Uri": "android.net.Uri",
    "ConnectivityManager": "android.net.ConnectivityManager",
    "NetworkCapabilities": "android.net.NetworkCapabilities",
    "DocumentsContract": "android.provider.DocumentsContract",
    "MediaStore": "android.provider.MediaStore",
    "OpenableColumns": "android.provider.OpenableColumns",
    "ContentUris": "android.content.ContentUris",
    "ContentValues": "android.content.ContentValues",
    "Intent": "android.content.Intent",
    "ComponentName": "android.content.ComponentName",
    "PackageManager": "android.content.pm.PackageManager",
    "Build": "android.os.Build",
    "Environment": "android.os.Environment",
    # Compose Shapes, Geometry, Graphics & Draw
    "CircleShape": "androidx.compose.foundation.shape.CircleShape",
    "RoundedCornerShape": "androidx.compose.foundation.shape.RoundedCornerShape",
    "BorderStroke": "androidx.compose.foundation.BorderStroke",
    "Offset": "androidx.compose.ui.geometry.Offset",
    "Size": "androidx.compose.ui.geometry.Size",
    "CornerRadius": "androidx.compose.ui.geometry.CornerRadius",
    "Rect": "androidx.compose.ui.geometry.Rect",
    "Brush": "androidx.compose.ui.graphics.Brush",
    "Color": "androidx.compose.ui.graphics.Color",
    "Shape": "androidx.compose.ui.graphics.Shape",
    "StrokeCap": "androidx.compose.ui.graphics.StrokeCap",
    "graphicsLayer": "androidx.compose.ui.graphics.graphicsLayer",
    "lerp": "androidx.compose.ui.graphics.lerp",
    "drawBehind": "androidx.compose.ui.draw.drawBehind",
    "drawWithContent": "androidx.compose.ui.draw.drawWithContent",
    "drawWithCache": "androidx.compose.ui.draw.drawWithCache",
    "blur": "androidx.compose.ui.draw.blur",
    "BlurredEdgeTreatment": "androidx.compose.ui.draw.BlurredEdgeTreatment",
    "clip": "androidx.compose.ui.draw.clip",
    "Icons": "androidx.compose.material.icons.Icons",
}

# Qualified icon-pack prefix -> wildcard import
ICON_PACK_IMPORTS: Sequence[Tuple[str, str]] = (
    ("Icons.Rounded.", "androidx.compose.material.icons.rounded.*"),
    ("Icons.Outlined.", "androidx.compose.material.icons.outlined.*"),
    ("Icons.Filled.", "androidx.compose.material.icons.filled.*"),
    ("Icons.AutoMirrored.Rounded.", "androidx.compose.material.icons.automirrored.rounded.*"),
    ("Icons.Default.", "androidx.compose.material.icons.filled.*"),
)

# File-name keywords identifying Ditch/Mornye generated files to inspect
TARGET_NAME_RE = re.compile(r"(ditch|mornye|hires|pixelplayer)", re.IGNORECASE)

# Dynamic cross-module Kotlin symbols to locate across `app/src/main`
DYNAMIC_SYMBOLS: Tuple[str, ...] = (
    "AudioQualityReport",
    "HiResAudioAnalyzer",
    "AudioAuthenticityVerdict",
    "DitchAudioQualityBadge",
    "DitchOfflineModeKey",
    "LocalDitchOfflineMode",
    "LocalDitchOfflineToggle",
    "ditchOfflineMode",
)

# Exact 4 files requiring unconditional import guarantees for Part 3b symbols
FORCED_FILE_IMPORTS: Dict[str, Tuple[str, ...]] = {
    "MornyeLosslessDownloader.kt": ("AudioQualityReport", "HiResAudioAnalyzer"),
    "DitchOfflineHomeScreen.kt": ("DitchAudioQualityBadge",),
    "DitchPixelPlayerSettingsScreens.kt": ("DitchAudioQualityBadge",),
    "MornyeDownloaderScreens.kt": ("DitchAudioQualityBadge",),
}

DEFAULT_SYMBOL_PACKAGES: Dict[str, str] = {
    "AudioQualityReport": "com.metrolist.music.ditch.audio.AudioQualityReport",
    "HiResAudioAnalyzer": "com.metrolist.music.ditch.audio.HiResAudioAnalyzer",
    "AudioAuthenticityVerdict": "com.metrolist.music.ditch.audio.AudioAuthenticityVerdict",
    "DitchAudioQualityBadge": "com.metrolist.music.ui.component.DitchAudioQualityBadge",
}

FALLBACK_WAVEFORM_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="24dp"
    android:height="24dp"
    android:viewportWidth="24"
    android:viewportHeight="24">
    <path
        android:fillColor="#FFFFFFFF"
        android:pathData="M7,18h2V6H7v12zM11,22h2V2h-2v20zM3,14h2v-4H3v4zM15,18h2V6h-2v12zM19,10v4h2v-4h-2z" />
</vector>
"""

FALLBACK_HIRES_ANALYZER_KT = r"""package com.metrolist.music.ditch.audio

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
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.*

enum class AudioAuthenticityVerdict { VERIFIED_HI_RES_24, VERIFIED_LOSSLESS_16, SUSPECTED_UPSCALE, LOSSY_TRANSCODE, LOSSY_STANDARD }

data class AudioQualityReport(
    val uriString: String, val displayName: String, val codec: String, val container: String,
    val bitDepth: Int, val sampleRateHz: Int, val bitrateKbps: Int, val channels: Int,
    val durationMs: Long, val fileSizeBytes: Long, val estimatedCutoffHz: Int,
    val verdict: AudioAuthenticityVerdict, val summaryReason: String, val spectrumBins: List<Float>,
) {
    val isAuthenticLossless get() = verdict == AudioAuthenticityVerdict.VERIFIED_HI_RES_24 || verdict == AudioAuthenticityVerdict.VERIFIED_LOSSLESS_16
    val formattedSampleRate get() = if (sampleRateHz > 0) (if (sampleRateHz % 1000 == 0) "${sampleRateHz / 1000} kHz" else String.format("%.1f kHz", sampleRateHz / 1000.0)) else "N/A"
}

object HiResAudioAnalyzer {
    private const val FFT_N = 4096
    private const val BARS = 32
    private val cache = ConcurrentHashMap<String, AudioQualityReport>()

    suspend fun analyzeUri(context: Context, uri: Uri, forceRefresh: Boolean = false): AudioQualityReport = withContext(Dispatchers.IO) {
        val key = uri.toString()
        if (!forceRefresh) cache[key]?.let { return@withContext it }
        val (name, size) = queryMeta(context, uri)
        val hdr = inspectHeader(context, uri)
        val ext = inspectExtractor(context, uri)
        val codec = hdr?.codec ?: ext.codec; val container = hdr?.container ?: ext.container
        val sr = hdr?.sr?.takeIf { it > 0 } ?: ext.sr
        val ch = hdr?.ch?.takeIf { it > 0 } ?: ext.ch.coerceAtLeast(1)
        val bd = hdr?.bd?.takeIf { it > 0 } ?: ext.bd
        val dur = hdr?.durMs?.takeIf { it > 0L } ?: ext.durMs
        val kbps = when { ext.kbps > 0 -> ext.kbps; size > 0L && dur > 0L -> ((size * 8L) / dur).toInt(); else -> 0 }
        val spec = runCatching { runFft(context, uri, sr, dur) }.getOrNull()
        val effSr = spec?.sr?.takeIf { it > 0 } ?: sr
        val cutoff = spec?.cutoffHz ?: 0
        val (verdict, reason) = judge(codec, bd, effSr, kbps, cutoff, spec?.baseDb ?: -24f, spec?.cdDb ?: -48f, spec?.ultraDb ?: -90f, spec != null)
        AudioQualityReport(key, name, codec, container, bd, effSr, kbps, ch, dur, size, cutoff, verdict, reason, spec?.bars ?: List(BARS) { 0.08f }).also { cache[key] = it }
    }

    private data class Hdr(val codec: String, val container: String, val bd: Int, val sr: Int, val ch: Int, val durMs: Long)
    private data class Ext(val codec: String = "Unknown", val container: String = "Unknown", val bd: Int = 0, val sr: Int = 0, val ch: Int = 2, val kbps: Int = 0, val durMs: Long = 0L)
    private data class Spec(val sr: Int, val cutoffHz: Int, val baseDb: Float, val cdDb: Float, val ultraDb: Float, val bars: List<Float>)

    private fun queryMeta(ctx: Context, uri: Uri): Pair<String, Long> {
        var n = uri.lastPathSegment?.substringAfterLast('/') ?: "Audio"; var sz = 0L
        runCatching { ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { if (it.moveToFirst()) { n = it.getString(0) ?: n; if (!it.isNull(1)) sz = it.getLong(1) } } }
        return n to sz
    }

    private fun inspectHeader(ctx: Context, uri: Uri): Hdr? {
        val b = ByteArray(16384)
        val n = runCatching { ctx.contentResolver.openInputStream(uri)?.use { readAll(it, b) } ?: 0 }.getOrDefault(0)
        if (n < 42) return null
        if (b[0] == 'f'.code.toByte() && b[1] == 'L'.code.toByte() && b[2] == 'a'.code.toByte() && b[3] == 'C'.code.toByte() && (b[4].toInt() and 0x7F) == 0) {
            val o = 18
            val sr = ((b[o].toInt() and 0xFF) shl 12) or ((b[o + 1].toInt() and 0xFF) shl 4) or ((b[o + 2].toInt() and 0xFF) ushr 4)
            val ch = (((b[o + 2].toInt() and 0xFF) ushr 1) and 7) + 1
            val bd = ((((b[o + 2].toInt() and 1) shl 4) or ((b[o + 3].toInt() and 0xFF) ushr 4)) + 1)
            val tot = ((b[o + 3].toLong() and 0xFL) shl 32) or ((b[o + 4].toLong() and 0xFFL) shl 24) or ((b[o + 5].toLong() and 0xFFL) shl 16) or ((b[o + 6].toLong() and 0xFFL) shl 8) or (b[o + 7].toLong() and 0xFFL)
            return Hdr("FLAC", "FLAC", bd, sr, ch, if (sr > 0 && tot > 0) (tot * 1000L) / sr else 0L)
        }
        if (String(b, 0, 4) == "RIFF" && String(b, 8, 4) == "WAVE") {
            val bb = ByteBuffer.wrap(b, 0, n).order(ByteOrder.LITTLE_ENDIAN); var p = 12
            while (p + 8 <= n) {
                val id = String(b, p, 4); val sz = bb.getInt(p + 4).coerceAtLeast(0)
                if (id == "fmt " && p + 24 <= n) return Hdr("PCM", "WAV", bb.getShort(p + 22).toInt() and 0xFFFF, bb.getInt(p + 12), bb.getShort(p + 10).toInt() and 0xFFFF, 0L)
                p += 8 + sz + (sz and 1)
            }
        }
        return null
    }
    private fun readAll(s: InputStream, buf: ByteArray): Int { var t = 0; while (t < buf.size) { val r = s.read(buf, t, buf.size - t); if (r <= 0) break; t += r }; return t }

    private fun inspectExtractor(ctx: Context, uri: Uri): Ext {
        val ex = MediaExtractor()
        return try {
            ex.setDataSource(ctx, uri, null)
            for (i in 0 until ex.trackCount) {
                val f = ex.getTrackFormat(i); val m = f.getString(MediaFormat.KEY_MIME).orEmpty()
                if (m.startsWith("audio/")) {
                    val gi = { k: String, d: Int -> if (f.containsKey(k)) runCatching { f.getInteger(k) }.getOrDefault(d) else d }
                    val enc = if (Build.VERSION.SDK_INT >= 24) gi(MediaFormat.KEY_PCM_ENCODING, 0) else 0
                    val bd = when { Build.VERSION.SDK_INT >= 31 && enc == AudioFormat.ENCODING_PCM_24BIT_PACKED -> 24; Build.VERSION.SDK_INT >= 31 && enc == AudioFormat.ENCODING_PCM_32BIT -> 32; enc == AudioFormat.ENCODING_PCM_FLOAT -> 24; enc == AudioFormat.ENCODING_PCM_16BIT || m.contains("flac", true) -> 16; else -> 0 }
                    val c = when { m.contains("flac", true) -> "FLAC"; m.contains("alac", true) -> "ALAC"; m.contains("opus", true) -> "Opus"; m.contains("mpeg", true) -> "MP3"; m.contains("mp4a", true) -> "AAC"; m.contains("raw", true) -> "PCM"; else -> m.removePrefix("audio/").uppercase() }
                    val dur = if (f.containsKey(MediaFormat.KEY_DURATION)) f.getLong(MediaFormat.KEY_DURATION) / 1000L else 0L
                    return Ext(c, c, bd, gi(MediaFormat.KEY_SAMPLE_RATE, 0), gi(MediaFormat.KEY_CHANNEL_COUNT, 2), gi(MediaFormat.KEY_BIT_RATE, 0) / 1000, dur)
                }
            }
            Ext()
        } catch (_: Exception) { Ext() } finally { runCatching { ex.release() } }
    }

    private fun runFft(ctx: Context, uri: Uri, expSr: Int, durMs: Long): Spec? {
        val ex = MediaExtractor(); var dec: MediaCodec? = null
        try {
            ex.setDataSource(ctx, uri, null)
            val idx = (0 until ex.trackCount).firstOrNull { ex.getTrackFormat(it).getString(MediaFormat.KEY_MIME).orEmpty().startsWith("audio/") } ?: return null
            val fmt = ex.getTrackFormat(idx); ex.selectTrack(idx)
            var sr = if (fmt.containsKey(MediaFormat.KEY_SAMPLE_RATE)) fmt.getInteger(MediaFormat.KEY_SAMPLE_RATE) else expSr.coerceAtLeast(44100)
            var ch = if (fmt.containsKey(MediaFormat.KEY_CHANNEL_COUNT)) fmt.getInteger(MediaFormat.KEY_CHANNEL_COUNT).coerceAtLeast(1) else 2
            var flt = false
            dec = MediaCodec.createDecoderByType(fmt.getString(MediaFormat.KEY_MIME)!!).apply { configure(fmt, null, null, 0); start() }
            if (durMs > 8000L) ex.seekTo(durMs * 300L, MediaExtractor.SEEK_TO_CLOSEST_SYNC)
            val pcm = FloatArray(FFT_N); var fill = 0; val acc = DoubleArray(FFT_N / 2); var frames = 0
            val bi = MediaCodec.BufferInfo(); var inEos = false; var outEos = false; var guard = 0
            while (!outEos && frames < 6 && guard++ < 420) {
                if (!inEos) { val ii = dec.dequeueInputBuffer(8000L); if (ii >= 0) { val n = ex.readSampleData(dec.getInputBuffer(ii)!!, 0); if (n < 0) { dec.queueInputBuffer(ii, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM); inEos = true } else { dec.queueInputBuffer(ii, 0, n, ex.sampleTime, 0); ex.advance() } } }
                val oi = dec.dequeueOutputBuffer(bi, 8000L)
                if (oi == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    val of = dec.outputFormat; if (of.containsKey(MediaFormat.KEY_SAMPLE_RATE)) sr = of.getInteger(MediaFormat.KEY_SAMPLE_RATE); if (of.containsKey(MediaFormat.KEY_CHANNEL_COUNT)) ch = of.getInteger(MediaFormat.KEY_CHANNEL_COUNT).coerceAtLeast(1)
                    if (Build.VERSION.SDK_INT >= 24 && of.containsKey(MediaFormat.KEY_PCM_ENCODING)) flt = of.getInteger(MediaFormat.KEY_PCM_ENCODING) == AudioFormat.ENCODING_PCM_FLOAT
                } else if (oi >= 0) {
                    val ob = dec.getOutputBuffer(oi)
                    if (ob != null && bi.size > 0) {
                        ob.position(bi.offset); ob.limit(bi.offset + bi.size); val sl = ob.slice().order(ByteOrder.LITTLE_ENDIAN)
                        if (flt) { val fb = sl.asFloatBuffer(); while (fb.remaining() >= ch && frames < 6) { var m = 0f; repeat(ch) { m += fb.get() }; pcm[fill++] = m / ch; if (fill == FFT_N) { fftAccum(pcm, acc); frames++; fill = 0 } } }
                        else { val sb = sl.asShortBuffer(); while (sb.remaining() >= ch && frames < 6) { var m = 0f; repeat(ch) { m += sb.get() / 32768f }; pcm[fill++] = m / ch; if (fill == FFT_N) { fftAccum(pcm, acc); frames++; fill = 0 } } }
                    }
                    dec.releaseOutputBuffer(oi, false); if ((bi.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) outEos = true
                }
            }
            if (frames == 0) return null
            val half = FFT_N / 2; val db = FloatArray(half) { (20.0 * log10(acc[it] / frames + 1e-12)).toFloat().coerceIn(-120f, 0f) }
            val pk = (5 until half).maxOfOrNull { db[it] } ?: -20f
            val rel = FloatArray(half) { (db[it] - pk).coerceIn(-110f, 0f) }
            val nyq = sr / 2.0; val hzBin = sr.toDouble() / FFT_N
            fun band(lo: Double, hi: Double): Float { val a = max(1, (lo / hzBin).toInt()); val z = min(half - 1, (hi / hzBin).toInt()); return if (z <= a) -110f else (a..z).map { rel[it] }.average().toFloat() }
            val base = band(1000.0, 10000.0); val cd = band(16500.0, min(19800.0, nyq - 400.0)); val ultra = if (sr >= 80000) band(22400.0, min(38000.0, nyq - 600.0)) else -110f
            val thr = (base - 48f).coerceIn(-86f, -45f); val win = max(2, (500.0 / hzBin).toInt()); var cut = 0
            for (k in min(half - 1, ((nyq - 300.0) / hzBin).toInt()) downTo win) { if ((0 until win).sumOf { rel[k - it].toDouble() } / win >= thr) { cut = (k * hzBin).toInt(); break } }
            val bars = List(BARS) { i -> val a = (i * half) / BARS; val z = max(a + 1, ((i + 1) * half) / BARS); (((a until min(half, z)).maxOf { rel[it] } + 96f) / 96f).coerceIn(0.03f, 1f) }
            return Spec(sr, cut, base, cd, ultra, bars)
        } finally { runCatching { dec?.stop(); dec?.release() }; runCatching { ex.release() } }
    }

    private fun fftAccum(pcm: FloatArray, acc: DoubleArray) {
        val re = DoubleArray(FFT_N) { i -> pcm[i] * 0.5 * (1.0 - cos(2.0 * PI * i / (FFT_N - 1))) }; val im = DoubleArray(FFT_N)
        var j = 0; for (i in 1 until FFT_N) { var bit = FFT_N shr 1; while ((j and bit) != 0) { j = j xor bit; bit = bit shr 1 }; j = j xor bit; if (i < j) { val t = re[i]; re[i] = re[j]; re[j] = t } }
        var len = 2
        while (len <= FFT_N) {
            val h = len shr 1; val a = -2.0 * PI / len; val wlr = cos(a); val wli = sin(a); var i = 0
            while (i < FFT_N) {
                var wr = 1.0; var wi = 0.0
                for (k in 0 until h) {
                    val ur = re[i + k]; val ui = im[i + k]; val vr = re[i + k + h] * wr - im[i + k + h] * wi; val vi = re[i + k + h] * wi + im[i + k + h] * wr
                    re[i + k] = ur + vr; im[i + k] = ui + vi; re[i + k + h] = ur - vr; im[i + k + h] = ui - vi
                    val nr = wr * wlr - wi * wli; wi = wr * wli + wi * wlr; wr = nr
                }; i += len
            }; len = len shl 1
        }
        val sc = 2.0 / FFT_N; for (k in 0 until FFT_N / 2) acc[k] += hypot(re[k], im[k]) * sc
    }

    private fun judge(codec: String, bd: Int, sr: Int, kbps: Int, cut: Int, base: Float, cd: Float, ultra: Float, hasSpec: Boolean): Pair<AudioAuthenticityVerdict, String> {
        val lossless = codec.uppercase() in setOf("FLAC", "ALAC", "PCM", "WAV")
        if (!lossless) return AudioAuthenticityVerdict.LOSSY_STANDARD to "$codec ($kbps kbps) perceptual lossy stream."
        if (hasSpec && cut in 1..17200 && cd < base - 54f) return AudioAuthenticityVerdict.LOSSY_TRANSCODE to "Lossless $codec header, but FFT brickwall cutoff at ${String.format("%.1f", cut / 1000.0)} kHz indicates a lossy transcode."
        if (bd >= 24 || sr >= 88200) {
            if (hasSpec && sr >= 88200 && cut in 1..22600 && ultra < base - 58f) return AudioAuthenticityVerdict.SUSPECTED_UPSCALE to "Header claims ${bd}-bit/${sr / 1000} kHz, but FFT drops near ${String.format("%.1f", cut / 1000.0)} kHz (likely upscaled from 44.1 kHz)."
            return AudioAuthenticityVerdict.VERIFIED_HI_RES_24 to "Verified authentic Hi-Res $codec (${bd.coerceAtLeast(24)}-bit / ${String.format("%.1f", sr / 1000.0)} kHz)."
        }
        return AudioAuthenticityVerdict.VERIFIED_LOSSLESS_16 to "Verified 16-bit lossless $codec (${String.format("%.1f", sr / 1000.0)} kHz)."
    }
}
"""

FALLBACK_QUALITY_BADGE_KT = r"""package com.metrolist.music.ui.component

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import com.metrolist.music.R
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.ditch.audio.AudioAuthenticityVerdict
import com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine
import com.metrolist.music.ui.ditch.glass.MornyeAccentBlue

@Composable
fun DitchAudioQualityBadge(bitDepth: Int, verdict: AudioAuthenticityVerdict? = null, modifier: Modifier = Modifier, compact: Boolean = false) {
    val isGlass = LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS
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
    Surface(modifier, shape = RoundedCornerShape(10.dp), color = accent.copy(0.15f), border = BorderStroke(0.8.dp, accent.copy(0.45f))) {
        Row(Modifier.padding(horizontal = if (compact) 6.dp else 8.dp, vertical = if (compact) 2.dp else 4.dp), Arrangement.spacedBy(4.dp), Alignment.CenterVertically) {
            Icon(painterResource(R.drawable.ic_ditch_waveform), null, tint = accent, modifier = Modifier.size(if (compact) 12.dp else 14.dp))
            Text(label, color = if (isGlass) Color.White else accent, fontSize = if (compact) 10.5.sp else 11.5.sp, fontWeight = FontWeight.SemiBold, maxLines = 1)
        }
    }
}
"""

# Clean Kotlin replacements stored in Python RAW strings so backslashes stay literal
CLEAN_NORMALIZE_KEY_KT = r"""    fun normalizeKey(raw: String): String = Normalizer.normalize(raw, Normalizer.Form.NFD)
        .replace(Regex(""" + '"""' + r"""\p{InCombiningDiacriticalMarks}+""" + '"""' + r"""), "")
        .replace(Regex(""" + '"""' + r"""\.(flac|wav|alac|m4a|mp3|opus|ogg|aac)$""" + '"""' + r""", RegexOption.IGNORE_CASE), "")
        .replace(
            Regex(
                """ + '"""' + r"""[\(\[\{].*?(official|audio|video|lyric|remaster|explicit|clean|hi-res|24-?bit|16-?bit|flac).*?[\)\]\}]""" + '"""' + r""",
                RegexOption.IGNORE_CASE,
            ),
            " ",
        )
        .replace(Regex(""" + '"""' + r"""[^a-zA-Z0-9\s]""" + '"""' + r"""), " ")
        .replace(Regex(""" + '"""' + r"""\s+""" + '"""' + r"""), " ")
        .trim()
        .lowercase()"""

CLEAN_SAFE_NAME_KT = r"""    private fun safeName(artist: String, title: String, ext: String): String {
        val raw = (if (artist.isNotBlank()) "$artist - $title" else title)
            .replace(Regex(""" + '"""' + r"""[\\/:*?"<>|]""" + '"""' + r"""), "_")
            .replace(Regex(""" + '"""' + r"""\s+""" + '"""' + r"""), " ")
            .trim()
            .take(120)
            .ifBlank { "Ditch_Lossless" }
        return "$raw.${ext.trim().trimStart('.').lowercase().ifBlank { "flac" }}"
    }"""

CLEAN_BUILD_SAFE_FILENAME_KT = r"""    fun buildSafeFileName(artist: String, title: String, extension: String): String {
        val raw = if (artist.isNotBlank()) "$artist - $title" else title
        val sanitized = raw
            .replace(Regex(""" + '"""' + r"""[\\/:*?"<>|]""" + '"""' + r"""), "_")
            .replace(Regex(""" + '"""' + r"""\s+""" + '"""' + r"""), " ")
            .trim()
            .take(120)
            .ifBlank { "Ditch_Lossless_Track" }
        val cleanExt = extension.trim().trimStart('.').lowercase().ifBlank { "flac" }
        return "$sanitized.$cleanExt"
    }"""


def detect_repo_root(explicit: Optional[str]) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    cwd = Path.cwd().resolve()
    if (cwd / "app" / "src" / "main").exists():
        return cwd
    parent = Path(__file__).resolve().parent.parent
    if (parent / "app" / "src" / "main").exists():
        return parent
    return cwd


def discover_kotlin_symbol_packages(repo_root: Path, base_kt: Path) -> Tuple[Dict[str, str], Dict[str, Path]]:
    """
    Scan ALL `.kt` files across `app/src/` (kotlin & java roots) to locate the
    exact `package` declaration of `AudioQualityReport`, `HiResAudioAnalyzer`,
    `AudioAuthenticityVerdict`, `DitchAudioQualityBadge`, etc.
    """
    symbol_to_fqn: Dict[str, str] = {}
    symbol_to_file: Dict[str, Path] = {}
    scan_root = repo_root / "app" / "src"
    if not scan_root.exists():
        scan_root = base_kt
    if not scan_root.exists():
        return symbol_to_fqn, symbol_to_file

    pkg_re = re.compile(r"(?m)^\s*package\s+([A-Za-z0-9_.]+)")
    decl_patterns = {
        sym: re.compile(
            rf"(?m)^\s*(?:@[A-Za-z0-9_]+(?:\([^)]*\))?\s+)*"
            rf"(?:(?:public|internal|data|sealed|enum|open|abstract|inline)\s+)*"
            rf"(?:class|object|interface|fun|val|var|typealias)\s+{re.escape(sym)}\b"
        )
        for sym in DYNAMIC_SYMBOLS
    }
    # For `ditchOfflineMode`, require top-level declaration at column 0
    decl_patterns["ditchOfflineMode"] = re.compile(
        r"(?m)^(?:(?:public|internal|const)\s+)*(?:val|var|fun)\s+ditchOfflineMode\b"
    )

    for kt_file in sorted(scan_root.rglob("*.kt")):
        try:
            text = kt_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        pkg_match = pkg_re.search(text)
        if not pkg_match:
            continue
        pkg = pkg_match.group(1)
        for sym, pat in decl_patterns.items():
            if sym not in symbol_to_fqn and pat.search(text):
                symbol_to_fqn[sym] = f"{pkg}.{sym}"
                symbol_to_file[sym] = kt_file

    return symbol_to_fqn, symbol_to_file


def ensure_missing_part3b_declarations(
    repo_root: Path,
    base_kt: Path,
    res_dir: Path,
    symbol_packages: Dict[str, str],
    dry_run: bool,
) -> bool:
    """
    If `HiResAudioAnalyzer` / `AudioQualityReport` or `DitchAudioQualityBadge`
    are completely absent anywhere under `app/src/`, generate them in their
    canonical Part 3b packages so imports can never fail.
    """
    created_any = False
    prefix = "[DRY-RUN] " if dry_run else ""

    if "AudioQualityReport" not in symbol_packages or "HiResAudioAnalyzer" not in symbol_packages:
        target = base_kt / "ditch" / "audio" / "HiResAudioAnalyzer.kt"
        print(f"{prefix}[CREATED] Missing Part 3b declaration -> {target.relative_to(repo_root)}")
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(FALLBACK_HIRES_ANALYZER_KT, encoding="utf-8", newline="\n")
        created_any = True

    if "DitchAudioQualityBadge" not in symbol_packages:
        waveform = res_dir / "drawable" / "ic_ditch_waveform.xml"
        if not waveform.exists():
            print(f"{prefix}[CREATED] Missing drawable -> {waveform.relative_to(repo_root)}")
            if not dry_run:
                waveform.parent.mkdir(parents=True, exist_ok=True)
                waveform.write_text(FALLBACK_WAVEFORM_XML, encoding="utf-8", newline="\n")
        target = base_kt / "ui" / "component" / "DitchAudioQualityBadge.kt"
        badge_src = FALLBACK_QUALITY_BADGE_KT
        verdict_fqn = symbol_packages.get("AudioAuthenticityVerdict")
        if verdict_fqn and verdict_fqn != "com.metrolist.music.ditch.audio.AudioAuthenticityVerdict":
            badge_src = badge_src.replace(
                "import com.metrolist.music.ditch.audio.AudioAuthenticityVerdict",
                f"import {verdict_fqn}",
            )
        print(f"{prefix}[CREATED] Missing Part 3b declaration -> {target.relative_to(repo_root)}")
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(badge_src, encoding="utf-8", newline="\n")
        created_any = True

    return created_any


def insert_import_line(src: str, fqn: str, force_explicit: bool = False) -> Tuple[str, bool]:
    """
    Insert `import <fqn>` cleanly, removing any stale import for the same simple
    name from a different package. When `force_explicit` is True, inserts the
    explicit `import <fqn>` even if a wildcard import exists.
    """
    pkg, simple = fqn.rsplit(".", 1)
    pkg_match = re.search(r"(?m)^\s*package\s+([A-Za-z0-9_.]+)", src)
    if pkg_match and pkg_match.group(1) == pkg:
        return src, False

    existing_imports = set(re.findall(r"^import\s+([^\s]+)", src, flags=re.MULTILINE))
    if fqn in existing_imports:
        return src, False
    if not force_explicit and f"{pkg}.*" in existing_imports:
        return src, False

    # Remove stale wrong-package import for the same simple symbol name
    src = re.sub(
        rf"(?m)^import\s+[A-Za-z0-9_.]+\.{re.escape(simple)}\s*\n",
        "",
        src,
    )

    import_line = f"import {fqn}"
    existing_matches = list(re.finditer(r"^import\s+[^\n]+$", src, flags=re.MULTILINE))
    if existing_matches:
        insert_pos = existing_matches[-1].end()
        return src[:insert_pos] + "\n" + import_line + src[insert_pos:], True
    if pkg_match:
        insert_pos = pkg_match.end()
        return src[:insert_pos] + "\n\n" + import_line + src[insert_pos:], True
    return import_line + "\n" + src, True


def fix_mipmap_res(src: str) -> Tuple[str, bool]:
    """Replace invalid `androidx.annotation.MipmapRes` / `@MipmapRes` with `@DrawableRes`."""
    if "MipmapRes" not in src:
        return src, False
    patched = re.sub(r"(?m)^import\s+androidx\.annotation\.MipmapRes\s*\n", "", src)
    patched = patched.replace("@MipmapRes", "@DrawableRes")
    patched, _ = insert_import_line(patched, "androidx.annotation.DrawableRes")
    return patched, patched != src


def fix_regex_and_escapes(path: Path, src: str) -> Tuple[str, List[str]]:
    """
    Repair Python-unescaped backslashes & broken regex literals in:
      - `MornyeDuplicateFilter.kt` (`normalizeKey`)
      - `MornyeExtensionRepository.kt` (`safeName` / `buildSafeFileName`)
      - `PixelPlayerImporter.kt` (`substringAfterLast('\\')` in `parseM3uText`)
    """
    notes: List[str] = []
    name = path.name

    if name == "MornyeDuplicateFilter.kt":
        norm_pat = re.compile(
            r"[ \t]*fun\s+normalizeKey\s*\(\s*raw\s*:\s*String\s*\)\s*:\s*String.*?(?=\n\s*suspend\s+fun\s+scanTargetFolderAudioEntries)",
            flags=re.DOTALL,
        )
        new_src, count = norm_pat.subn(lambda _m: CLEAN_NORMALIZE_KEY_KT + "\n", src, count=1)
        if count > 0 and new_src != src:
            src = new_src
            notes.append("Repaired Kotlin raw-string regexes in normalizeKey()")

    elif name == "MornyeExtensionRepository.kt":
        safe_pat = re.compile(
            r"[ \t]*private\s+fun\s+safeName\s*\([^)]*\)\s*:\s*String\s*\{.*?\n[ \t]*\}",
            flags=re.DOTALL,
        )
        new_src, count = safe_pat.subn(lambda _m: CLEAN_SAFE_NAME_KT, src, count=1)
        if count > 0 and new_src != src:
            src = new_src
            notes.append("Repaired broken regex string in safeName()")

        build_safe_pat = re.compile(
            r"[ \t]*fun\s+buildSafeFileName\s*\([^)]*\)\s*:\s*String\s*\{.*?\n[ \t]*\}",
            flags=re.DOTALL,
        )
        new_src2, count2 = build_safe_pat.subn(lambda _m: CLEAN_BUILD_SAFE_FILENAME_KT, src, count=1)
        if count2 > 0 and new_src2 != src:
            src = new_src2
            notes.append("Repaired regex literals in buildSafeFileName()")

    elif name == "PixelPlayerImporter.kt":
        broken_char = r"'\'"
        fixed_char = r"'\\'"
        if broken_char in src:
            src = src.replace(broken_char, fixed_char)
            notes.append(r"Repaired broken backslash char literal `'\'` -> `'\\'`")

        # Safeguard for any unescaped `\s` inside Kotlin Regex("...") in this file
        new_src = src.replace(r'Regex("\s+")', 'Regex("""' + r'\s+' + '""")')
        if new_src != src:
            src = new_src
            notes.append("Repaired Regex whitespace escape in PixelPlayerImporter.kt")

    return src, notes


def fix_dynamic_symbol_imports(
    path: Path,
    src: str,
    symbol_packages: Dict[str, str],
    symbols_to_check: Sequence[str],
) -> Tuple[str, List[str]]:
    """
    Inject dynamically discovered package imports for any referenced symbols in
    `symbols_to_check`, and UNCONDITIONALLY inject exact imports for the 4 known
    Part 3/4 files (`MornyeLosslessDownloader.kt`, `DitchOfflineHomeScreen.kt`,
    `DitchPixelPlayerSettingsScreens.kt`, `MornyeDownloaderScreens.kt`).
    """
    added: List[str] = []

    # 1. Unconditional explicit imports for the 4 target files
    forced_syms = FORCED_FILE_IMPORTS.get(path.name, ())
    for sym in forced_syms:
        fqn = symbol_packages.get(sym) or DEFAULT_SYMBOL_PACKAGES.get(sym)
        if not fqn:
            continue
        src, did_add = insert_import_line(src, fqn, force_explicit=True)
        if did_add:
            added.append(fqn)

    # 2. General symbol-reference scan for all other Ditch/Mornye files
    body_only = re.sub(r"^(?:package|import)\s+[^\n]+$", "", src, flags=re.MULTILINE)
    code_scan = strip_comments_and_strings(body_only)

    for sym in symbols_to_check:
        if sym in forced_syms:
            continue
        fqn = symbol_packages.get(sym)
        if not fqn:
            continue
        if re.search(rf"\b(?:class|object|interface|enum\s+class|fun|val|var)\s+{re.escape(sym)}\b", code_scan):
            continue
        if re.search(rf"(?<![.\w]){re.escape(sym)}(?!\w)", code_scan):
            src, did_add = insert_import_line(src, fqn)
            if did_add:
                added.append(fqn)

    return src, added


def fix_main_activity_offline_mode(
    main_kt: Path,
    symbol_packages: Dict[str, str],
    dry_run: bool,
) -> Tuple[bool, List[str]]:
    """
    Fix `MainActivity.kt` unresolved `ditchOfflineMode`:
      1. If `ditchOfflineMode` is defined as a top-level symbol in another
         package, inject its exact import.
      2. Revert any accidental premature replacement of `if (listenTogetherInTopBar)`
         inside `remember(listenTogetherInTopBar)` before `ditchOfflineMode` is in scope.
      3. Ensure `val (ditchOfflineMode, setDitchOfflineMode)` + `DitchOfflineModeKey`
         import exist in `MetrolistApp` before any remaining usage of `ditchOfflineMode`.
    """
    if not main_kt.exists():
        return False, []

    original = main_kt.read_text(encoding="utf-8")
    patched = original
    notes: List[str] = []

    if "ditchOfflineMode" not in patched:
        return False, []

    # 1. Revert premature `&& !ditchOfflineMode` inside `remember(listenTogetherInTopBar)`
    nav_items_pat = re.compile(
        r"(remember\(listenTogetherInTopBar\)\s*\{\s*if\s*\(listenTogetherInTopBar)\s*&&\s*!ditchOfflineMode(\)\s*\{)",
        flags=re.DOTALL,
    )
    new_patched, nav_reverted = nav_items_pat.subn(r"\1\2", patched)
    if nav_reverted > 0:
        patched = new_patched
        notes.append("Reverted premature `ditchOfflineMode` inside remember(listenTogetherInTopBar)")

    # 2. If another file defines top-level `ditchOfflineMode`, import it directly
    top_level_fqn = symbol_packages.get("ditchOfflineMode")
    if top_level_fqn:
        patched, did_imp = insert_import_line(patched, top_level_fqn)
        if did_imp:
            notes.append(f"Added import {top_level_fqn}")

    # 3. Otherwise ensure `val (ditchOfflineMode, setDitchOfflineMode)` is declared before first use
    has_local_decl = bool(
        re.search(r"\bval\s*\(\s*ditchOfflineMode\b|\bval\s+ditchOfflineMode\b", patched)
    )
    if not top_level_fqn and not has_local_decl:
        key_fqn = symbol_packages.get(
            "DitchOfflineModeKey",
            "com.metrolist.music.constants.DitchOfflineModeKey",
        )
        patched, did_key_imp = insert_import_line(patched, key_fqn)
        if did_key_imp:
            notes.append(f"Added import {key_fqn}")

        decl_block = (
            "\n                // >>> DITCH_OFFLINE_MODE_FIX_DECL\n"
            "                val (ditchOfflineMode, setDitchOfflineMode) = rememberPreference(\n"
            "                    key = DitchOfflineModeKey,\n"
            "                    defaultValue = false,\n"
            "                )\n"
            "                // <<< DITCH_OFFLINE_MODE_FIX_DECL\n"
        )
        anchors = (
            "val (listenTogetherInTopBar)",
            "val pauseListenHistory by",
            "val baseBg =",
            "CompositionLocalProvider(",
        )
        for anchor in anchors:
            idx = patched.find(anchor)
            if idx != -1:
                line_start = patched.rfind("\n", 0, idx)
                insert_at = line_start if line_start != -1 else idx
                patched = patched[:insert_at] + decl_block + patched[insert_at:]
                notes.append(f"Injected missing `ditchOfflineMode` state before `{anchor}`")
                break
    elif has_local_decl:
        # Ensure declaration appears BEFORE the first remaining usage of `ditchOfflineMode`
        decl_match = re.search(
            r"(?m)^([ \t]*val\s*\(\s*ditchOfflineMode\s*,\s*setDitchOfflineMode\s*\)\s*=\s*rememberPreference\([^)]*\))",
            patched,
            flags=re.DOTALL,
        )
        use_match = re.search(r"(?<![.\w])ditchOfflineMode(?!\w)", patched)
        if decl_match and use_match and use_match.start() < decl_match.start():
            # Hoist declaration before the earliest usage line
            decl_text = decl_match.group(1)
            patched_no_decl = patched[: decl_match.start()] + patched[decl_match.end() :]
            first_use = re.search(r"(?<![.\w])ditchOfflineMode(?!\w)", patched_no_decl)
            if first_use:
                line_start = patched_no_decl.rfind("\n", 0, first_use.start())
                insert_at = line_start if line_start != -1 else 0
                patched = (
                    patched_no_decl[:insert_at]
                    + "\n"
                    + decl_text
                    + "\n"
                    + patched_no_decl[insert_at:]
                )
                notes.append("Hoisted `ditchOfflineMode` declaration above its first reference")

    if patched != original:
        if not dry_run:
            main_kt.write_text(patched, encoding="utf-8", newline="\n")
        return True, notes
    return False, []


def fix_icon_references(
    src: str,
    drawable_stems: Set[str],
    mipmap_stems: Set[str],
    best_drawable: Dict[str, str],
    best_mipmap: Dict[str, str],
) -> Tuple[str, List[str]]:
    """Patch unresolved `R.drawable.ic_ditch_icon_1..3` / mipmap IDs to exact on-disk resources."""
    notes: List[str] = []

    def _replace_drawable(match: re.Match[str]) -> str:
        stem, idx = match.group(1), match.group(2)
        if stem in drawable_stems:
            return match.group(0)
        if idx in best_drawable:
            notes.append(f"R.drawable.{stem} -> R.drawable.{best_drawable[idx]}")
            return f"R.drawable.{best_drawable[idx]}"
        if idx in best_mipmap:
            notes.append(f"R.drawable.{stem} -> R.mipmap.{best_mipmap[idx]}")
            return f"R.mipmap.{best_mipmap[idx]}"
        return match.group(0)

    def _replace_mipmap(match: re.Match[str]) -> str:
        stem, idx = match.group(1), match.group(2)
        if stem in mipmap_stems:
            return match.group(0)
        if idx in best_mipmap:
            notes.append(f"R.mipmap.{stem} -> R.mipmap.{best_mipmap[idx]}")
            return f"R.mipmap.{best_mipmap[idx]}"
        return match.group(0)

    src = re.sub(
        r"\bR\.drawable\.((?:ic_)?ditch_(?:icon_)?([123])(?:_preview)?)\b",
        _replace_drawable,
        src,
    )
    src = re.sub(
        r"\bR\.mipmap\.((?:ic_(?:launcher_)?)?ditch_(?:icon_)?([123])(?:_round)?)\b",
        _replace_mipmap,
        src,
    )
    return src, notes


def strip_comments_and_strings(code: str) -> str:
    """Mask string literals and comments so symbol scanning never triggers false positives."""
    out = re.sub(r"/\*.*?\*/", " ", code, flags=re.DOTALL)
    out = re.sub(r"//[^\n]*", " ", out)
    out = re.sub(r'"""[\s\S]*?"""', '""', out)
    out = re.sub(r'"(?:\\.|[^"\\])*"', '""', out)
    return out


def fix_circle_to_circleshape(src: str) -> Tuple[str, bool]:
    """Replace unresolved standalone `Circle` shape references with `CircleShape`."""
    changed = False
    new_lines: List[str] = []
    circle_token = re.compile(r"(?<![.\w])Circle(?!\w)")

    for line in src.splitlines():
        stripped = line.lstrip()
        # Fix bogus `import ...Circle` (unless Material Icon)
        if stripped.startswith("import ") and stripped.endswith(".Circle") and "material.icons" not in stripped:
            new_lines.append("import androidx.compose.foundation.shape.CircleShape")
            changed = True
            continue

        if stripped.startswith("//") or stripped.startswith("*") or stripped.startswith("import ") or stripped.startswith("package "):
            new_lines.append(line)
            continue

        # Split inline comment so we only rewrite code part
        code_part, sep, comment_part = line.partition("//")
        if re.search(r"\b(class|object|interface|fun)\s+Circle\b", code_part):
            new_lines.append(line)
            continue

        # Replace standalone `Circle` outside double-quoted strings
        parts = re.split(r'("(?:\\.|[^"\\])*")', code_part)
        line_changed = False
        for i in range(0, len(parts), 2):
            replaced = circle_token.sub("CircleShape", parts[i])
            if replaced != parts[i]:
                parts[i] = replaced
                line_changed = True
        if line_changed:
            changed = True
            new_lines.append("".join(parts) + sep + comment_part)
        else:
            new_lines.append(line)

    result = "\n".join(new_lines) + ("\n" if src.endswith("\n") else "")
    return result, changed


def ensure_missing_imports(src: str) -> Tuple[str, List[str]]:
    """Add any missing Android/Java/Compose imports for symbols referenced in `src`."""
    existing_imports = set(re.findall(r"^import\s+([^\s]+)", src, flags=re.MULTILINE))
    existing_simple_names = {
        imp.rsplit(".", 1)[-1] for imp in existing_imports if not imp.endswith(".*")
    }
    wildcard_pkgs = {imp[:-2] for imp in existing_imports if imp.endswith(".*")}

    # Strip package/import lines, comments, and strings before scanning symbols
    body_only = re.sub(r"^(?:package|import)\s+[^\n]+$", "", src, flags=re.MULTILINE)
    code_scan = strip_comments_and_strings(body_only)

    to_add: List[str] = []

    for symbol, fqn in SYMBOL_IMPORTS.items():
        pkg, simple = fqn.rsplit(".", 1)
        if fqn in existing_imports or pkg in wildcard_pkgs or simple in existing_simple_names:
            continue
        # Skip if locally declared in this file
        if re.search(rf"\b(?:class|object|interface|enum\s+class|typealias|fun|val)\s+{re.escape(symbol)}\b", code_scan):
            continue
        # Match standalone symbol reference (not a member access like `.Size` or `.Color`)
        if re.search(rf"(?<![.\w]){re.escape(symbol)}(?!\w)", code_scan):
            to_add.append(fqn)
            existing_imports.add(fqn)
            existing_simple_names.add(simple)

    for prefix, wildcard_import in ICON_PACK_IMPORTS:
        if prefix in code_scan and wildcard_import not in existing_imports:
            to_add.append(wildcard_import)
            existing_imports.add(wildcard_import)

    if not to_add:
        return src, []

    import_lines = "\n".join(f"import {imp}" for imp in sorted(set(to_add)))
    existing_matches = list(re.finditer(r"^import\s+[^\n]+$", src, flags=re.MULTILINE))
    if existing_matches:
        insert_pos = existing_matches[-1].end()
        patched = src[:insert_pos] + "\n" + import_lines + src[insert_pos:]
    else:
        pkg_match = re.search(r"^package\s+[^\n]+$", src, flags=re.MULTILINE)
        insert_pos = pkg_match.end() if pkg_match else 0
        patched = src[:insert_pos] + "\n\n" + import_lines + src[insert_pos:]

    return patched, sorted(set(to_add))


def resolve_kotlin_base(repo_root: Path) -> Path:
    """Resolve `app/src/main/kotlin/com/metrolist/music` (falling back to `java` if needed)."""
    kt = repo_root / "app" / "src" / "main" / "kotlin" / "com" / "metrolist" / "music"
    if kt.exists():
        return kt
    java = repo_root / "app" / "src" / "main" / "java" / "com" / "metrolist" / "music"
    return java if java.exists() else kt


def discover_icon_resources(
    res_dir: Path,
) -> Tuple[Set[str], Set[str], Dict[str, str], Dict[str, str]]:
    """Scan `app/src/main/res/drawable*` and `mipmap*` for exact generated Ditch icon resource names."""
    drawable_stems: Set[str] = set()
    mipmap_stems: Set[str] = set()
    if res_dir.exists():
        for sub in res_dir.iterdir():
            if not sub.is_dir():
                continue
            if sub.name.startswith("drawable"):
                for f in sub.iterdir():
                    if f.is_file():
                        drawable_stems.add(f.stem)
            elif sub.name.startswith("mipmap"):
                for f in sub.iterdir():
                    if f.is_file():
                        mipmap_stems.add(f.stem)

    best_drawable: Dict[str, str] = {}
    best_mipmap: Dict[str, str] = {}
    for idx in ("1", "2", "3"):
        for cand in (
            f"ditch_icon_{idx}_preview",
            f"ic_ditch_{idx}_preview",
            f"ic_ditch_icon_{idx}",
            f"ditch_icon_{idx}",
        ):
            if cand in drawable_stems:
                best_drawable[idx] = cand
                break
        if idx not in best_drawable:
            for stem in sorted(drawable_stems):
                if "ditch" in stem.lower() and idx in stem:
                    best_drawable[idx] = stem
                    break

        for cand in (
            f"ic_launcher_ditch_{idx}",
            f"ic_ditch_icon_{idx}",
            f"ditch_icon_{idx}",
        ):
            if cand in mipmap_stems:
                best_mipmap[idx] = cand
                break
        if idx not in best_mipmap:
            for stem in sorted(mipmap_stems):
                low = stem.lower()
                if "ditch" in low and idx in low and not low.endswith(("_round", "_foreground")):
                    best_mipmap[idx] = stem
                    break

    return drawable_stems, mipmap_stems, best_drawable, best_mipmap


def collect_target_kotlin_files(base_kt: Path) -> List[Path]:
    """Collect ONLY generated Ditch/Mornye/HiRes/PixelPlayer Kotlin files under `base_kt`."""
    if not base_kt.exists():
        return []
    targets: List[Path] = []
    for kt_file in sorted(base_kt.rglob("*.kt")):
        rel_path = kt_file.relative_to(base_kt)
        rel_posix = rel_path.as_posix()
        # Never touch upstream Meld wrapped screens
        if rel_posix.startswith("ui/screens/wrapped/"):
            continue
        rel_parts_lower = {p.lower() for p in rel_path.parts}
        if (
            "ditch" in rel_parts_lower
            or TARGET_NAME_RE.search(kt_file.name)
            or kt_file.name in FORCED_FILE_IMPORTS
        ):
            targets.append(kt_file)
    return targets


def is_ditch_circle_fix_target(kt_file: Path, base_kt: Path) -> bool:
    """
    Return True ONLY for files inside `com/metrolist/music/ditch/` or
    `com/metrolist/music/ui/ditch/` so `Circle` -> `CircleShape` never touches
    upstream Meld files (such as `ui/screens/wrapped/`).
    """
    try:
        rel_posix = kt_file.relative_to(base_kt).as_posix()
    except ValueError:
        return False
    return rel_posix.startswith("ditch/") or rel_posix.startswith("ui/ditch/")


def restore_wrapped_circle_references(
    base_kt: Path,
    repo_root: Path,
    dry_run: bool,
) -> int:
    """
    Safely restore any `ShapeType.Circle` references in the 4 upstream Meld
    `ui/screens/wrapped/` files that were previously rewritten to `CircleShape`,
    without altering genuine Compose `CircleShape` usages.
    """
    wrapped_rel_paths = (
        "ui/screens/wrapped/components/AnimatedBackground.kt",
        "ui/screens/wrapped/pages/AlbumPages.kt",
        "ui/screens/wrapped/pages/ConclusionPage.kt",
        "ui/screens/wrapped/pages/PlaylistPage.kt",
    )
    restored_count = 0

    for rel_str in wrapped_rel_paths:
        kt_file = base_kt / rel_str
        if not kt_file.exists():
            continue
        original = kt_file.read_text(encoding="utf-8")
        patched = original

        # 1. Restore explicit qualified `ShapeType.CircleShape` -> `ShapeType.Circle`
        patched = re.sub(r"\bShapeType\.CircleShape\b", "ShapeType.Circle", patched)

        # 2. Restore `CircleShape` enum entry inside `enum class ShapeType { ... }`
        patched = re.sub(
            r"(enum\s+class\s+ShapeType\s*\{[^}]*)\bCircleShape\b",
            r"\1Circle",
            patched,
            flags=re.DOTALL,
        )

        # 3. Restore `ShapeType` parameter assignments (`shapeType = CircleShape`, `shapes = listOf(CircleShape, ...)`)
        if "ShapeType" in patched:
            patched = re.sub(
                r"(\bshapeType\s*=\s*)CircleShape\b",
                r"\1ShapeType.Circle",
                patched,
            )
            patched = re.sub(
                r"(?m)^([ \t]*)CircleShape(\s*->)",
                r"\1ShapeType.Circle\2",
                patched,
            )

        # 4. Drop stray `CircleShape` import if `CircleShape` is no longer referenced in the body
        body_no_imports = re.sub(r"^(?:package|import)\s+[^\n]+$", "", patched, flags=re.MULTILINE)
        if not re.search(r"\bCircleShape\b", body_no_imports):
            patched = re.sub(
                r"(?m)^import\s+androidx\.compose\.foundation\.shape\.CircleShape\s*\n",
                "",
                patched,
            )

        if patched != original:
            restored_count += 1
            prefix = "[DRY-RUN] " if dry_run else ""
            print(f"{prefix}[RESTORED] {kt_file.relative_to(repo_root)} (ShapeType.Circle)")
            if not dry_run:
                kt_file.write_text(patched, encoding="utf-8", newline="\n")

    return restored_count


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Part 5: Fix Ditch/Mornye Kotlin resource & import errors.")
    parser.add_argument("--repo-root", type=str, default=None, help="Path to Meld repo root.")
    parser.add_argument("--dry-run", action="store_true", help="Preview patches without writing.")
    args = parser.parse_args(argv)

    repo_root = detect_repo_root(args.repo_root)
    res_dir = repo_root / "app" / "src" / "main" / "res"
    base_kt = resolve_kotlin_base(repo_root)

    drawable_stems, mipmap_stems, best_drawable, best_mipmap = discover_icon_resources(res_dir)
    symbol_packages, symbol_files = discover_kotlin_symbol_packages(repo_root, base_kt)
    if ensure_missing_part3b_declarations(repo_root, base_kt, res_dir, symbol_packages, args.dry_run):
        symbol_packages, symbol_files = discover_kotlin_symbol_packages(repo_root, base_kt)
        for sym, default_fqn in DEFAULT_SYMBOL_PACKAGES.items():
            symbol_packages.setdefault(sym, default_fqn)

    targets = collect_target_kotlin_files(base_kt)

    print(f"[INFO] Repo root      : {repo_root}")
    print(f"[INFO] Icon drawables : {best_drawable}")
    print(f"[INFO] Icon mipmaps   : {best_mipmap}")
    print("[INFO] Discovered Part 3b / Ditch symbol declarations:")
    for sym in ("AudioQualityReport", "HiResAudioAnalyzer", "AudioAuthenticityVerdict", "DitchAudioQualityBadge"):
        loc = symbol_files.get(sym)
        loc_str = str(loc.relative_to(repo_root)) if loc else "(synthesized fallback)"
        print(f"        - {sym:26s} -> {symbol_packages.get(sym, 'NOT FOUND')} [{loc_str}]")
    print(f"[INFO] Scanning {len(targets)} Ditch/Mornye Kotlin file(s) + MainActivity.kt...\n")

    updated = 0

    # Safeguard: restore any previously touched upstream `ui/screens/wrapped/` files
    updated += restore_wrapped_circle_references(base_kt, repo_root, args.dry_run)

    # Fix 1: MainActivity.kt (`ditchOfflineMode` import / declaration scope)
    main_kt = base_kt / "MainActivity.kt"
    main_changed, main_notes = fix_main_activity_offline_mode(main_kt, symbol_packages, args.dry_run)
    if main_changed:
        updated += 1
        prefix = "[DRY-RUN] " if args.dry_run else ""
        print(f"{prefix}[FIXED] {main_kt.relative_to(repo_root)}")
        for note in main_notes:
            print(f"        - {note}")

    dynamic_check_list = (
        "AudioQualityReport",
        "HiResAudioAnalyzer",
        "AudioAuthenticityVerdict",
        "DitchAudioQualityBadge",
    )

    for kt_file in targets:
        original = kt_file.read_text(encoding="utf-8")
        patched = original
        changes: List[str] = []

        # Fix 2: `@MipmapRes` -> `@DrawableRes`
        patched, mipmap_fixed = fix_mipmap_res(patched)
        if mipmap_fixed:
            changes.append("@MipmapRes -> @DrawableRes")

        # Fix 3: Backslash & regex escapes in MornyeDuplicateFilter, MornyeExtensionRepository, PixelPlayerImporter
        patched, regex_notes = fix_regex_and_escapes(kt_file, patched)
        changes.extend(regex_notes)

        # Fix 4 & 5: Dynamic package discovery + unconditional imports for the 4 target files
        patched, dyn_imports = fix_dynamic_symbol_imports(kt_file, patched, symbol_packages, dynamic_check_list)
        if dyn_imports:
            changes.append(f"+{len(dyn_imports)} dynamic import(s): {', '.join(dyn_imports)}")

        patched, icon_notes = fix_icon_references(
            patched, drawable_stems, mipmap_stems, best_drawable, best_mipmap
        )
        changes.extend(icon_notes)

        if is_ditch_circle_fix_target(kt_file, base_kt):
            patched, circle_fixed = fix_circle_to_circleshape(patched)
            if circle_fixed:
                changes.append("Circle -> CircleShape")

        patched, added_imports = ensure_missing_imports(patched)
        if added_imports:
            changes.append(f"+{len(added_imports)} import(s): {', '.join(added_imports)}")

        if patched != original:
            updated += 1
            rel = kt_file.relative_to(repo_root)
            prefix = "[DRY-RUN] " if args.dry_run else ""
            print(f"{prefix}[FIXED] {rel}")
            for note in changes:
                print(f"        - {note}")
            if not args.dry_run:
                kt_file.write_text(patched, encoding="utf-8", newline="\n")

    print("\n" + "=" * 60)
    print(f"Part 5 Compile Fixer Done — {updated} file(s) patched.")
    print("Run: ./gradlew assembleFossDebug")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
