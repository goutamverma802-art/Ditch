```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 3a: Mornye Extension Repositories,
Exclusive Lossless FLAC Downloader, Duplicate Filter & Quality Filters.
Idempotent, self-contained (<350 lines). Preserves Room InternalDatabase v41.
"""
from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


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


def esc_android_xml(raw: str) -> str:
    s = raw.replace("\\", "")
    s = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", s)
    return s.replace("<", "&lt;").replace(">", "&gt;").replace("'", "\\'").replace('"', '\\"')


def check_xml(xml_text: str, label: str) -> None:
    try:
        ET.fromstring(xml_text.encode("utf-8"))
    except ET.ParseError as exc:
        raise ValueError(f"Invalid XML ({label}): {exc}") from exc


def ensure_imports(src: str, imports: Sequence[str], marker: str) -> str:
    b, e = f"// >>> {marker}", f"// <<< {marker}"
    block = "\n".join([b, *[f"import {i}" for i in imports], e])
    if b in src and e in src:
        return re.sub(rf"{re.escape(b)}.*?{re.escape(e)}", block, src, flags=re.DOTALL)
    m = list(re.finditer(r"^import\s+[^\n]+$", src, flags=re.MULTILINE))
    idx = m[-1].end() if m else (re.search(r"^package\s+[^\n]+$", src, flags=re.MULTILINE).end())
    return src[:idx] + "\n" + block + src[idx:]


VECTORS: Dict[str, str] = {
    "ic_ditch_repo": "M4,4h7v7H4V4zM13,4h7v7h-7V4zM4,13h7v7H4v-7zM13,13h7v7h-7v-7z",
    "ic_ditch_download_flac": "M5,20h14v-2H5v2zM19,9h-4V3H9v6H5l7,7 7,-7z",
    "ic_ditch_filter": "M10,18h4v-2h-4v2zM3,6v2h18V6H3zM6,13h12v-2H6v2z",
    "ic_ditch_delete": "M6,19c0,1.1 0.9,2 2,2h8c1.1,0 2,-0.9 2,-2V7H6v12zM19,4h-3.5l-1,-1h-5l-1,1H5v2h14V4z",
    "ic_ditch_refresh": "M17.65,6.35C16.2,4.9 14.21,4 12,4c-4.42,0 -7.99,3.58 -7.99,8s3.57,8 7.99,8c3.73,0 6.84,-2.55 7.73,-6h-2.08c-0.82,2.33 -3.04,4 -5.65,4 -3.31,0 -6,-2.69 -6,-6s2.69,-6 6,-6c1.66,0 3.14,0.69 4.22,1.78L13,11h7V4l-2.35,2.35z",
    "ic_ditch_folder": "M10,4H4c-1.1,0 -1.99,0.9 -1.99,2L2,18c0,1.1 0.9,2 2,2h16c1.1,0 2,-0.9 2,-2V8c0,-1.1 -0.9,-2 -2,-2h-8l-2,-2z",
}

STRINGS: Sequence[Tuple[str, str]] = (
    ("ditch_mornye_repos_title", "Mornye Extension Repositories"),
    ("ditch_mornye_repos_desc", "Manage lossless FLAC download backends inside Settings"),
    ("ditch_download_filters_title", "Download Quality & Duplicate Filter"),
    ("ditch_download_filters_desc", "Lossless FLAC 24-bit/16-bit preferences & single-download duplicate guard"),
    ("ditch_pipeline_banner_title", "Strict Dual-Engine Routing"),
    ("ditch_pipeline_banner_desc", "Streaming uses Meld native playback. All user downloads route exclusively through Mornye lossless FLAC into your public folder (never Opus)."),
    ("ditch_repo_add_button", "Add Repository"),
    ("ditch_repo_add_dialog_title", "Add Mornye Repository"),
    ("ditch_format_section_title", "Lossless Format & Bit Depth"),
    ("ditch_format_flac_24", "FLAC 24-bit Hi-Res"),
    ("ditch_format_flac_24_desc", "Request studio master 24-bit FLAC up to your max sample rate"),
    ("ditch_format_flac_16", "FLAC 16-bit CD Lossless"),
    ("ditch_format_flac_16_desc", "Bit-perfect 16-bit / 44.1-48 kHz lossless FLAC"),
    ("ditch_format_flac_auto", "Best Available Lossless FLAC"),
    ("ditch_format_flac_auto_desc", "Prefer 24-bit Hi-Res, automatically fall back to 16-bit FLAC"),
    ("ditch_max_sample_rate_title", "Maximum Sample Rate"),
    ("ditch_duplicate_section_title", "Single-Download Duplicate Filter"),
    ("ditch_duplicate_toggle_title", "Skip Existing Songs"),
    ("ditch_duplicate_toggle_desc", "Skip downloading songs that already exist in your target folder or library"),
    ("ditch_duplicate_tags_title", "Match by Normalized Artist & Title"),
    ("ditch_duplicate_tags_desc", "Detect duplicates even when filenames or remix tags differ"),
    ("ditch_auto_verify_title", "Auto Hi-Res Check After Download"),
    ("ditch_auto_verify_desc", "Run bit-depth & FFT cutoff analysis automatically after each download"),
    ("ditch_public_folder_title", "Public Download Folder"),
    ("ditch_public_folder_configure", "Change in Storage Settings"),
    ("ditch_download_skipped_duplicate", "Skipped duplicate: %1$s already exists"),
    ("ditch_download_started_mornye", "Downloading lossless FLAC via Mornye: %1$s"),
)

PREFS_KT = """\
package com.metrolist.music.constants

import androidx.annotation.StringRes
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import com.metrolist.music.R

enum class MornyeDownloadFormat(
    @StringRes val labelRes: Int,
    @StringRes val descRes: Int,
    val preferredBitDepth: Int,
    val wireFormatCode: String,
    val fileExtension: String,
) {
    FLAC_24_BIT(R.string.ditch_format_flac_24, R.string.ditch_format_flac_24_desc, 24, "flac_24", "flac"),
    FLAC_16_BIT(R.string.ditch_format_flac_16, R.string.ditch_format_flac_16_desc, 16, "flac_16", "flac"),
    FLAC_AUTO_BEST(R.string.ditch_format_flac_auto, R.string.ditch_format_flac_auto_desc, 24, "flac_best", "flac");
    companion object { fun fromName(raw: String?) = entries.firstOrNull { it.name == raw } ?: FLAC_AUTO_BEST }
}

val MornyeDownloadFormatKey = stringPreferencesKey("mornye_download_format")
val MornyeMaxSampleRateKey = intPreferencesKey("mornye_max_sample_rate")
val MornyeDuplicateFilterEnabledKey = booleanPreferencesKey("mornye_duplicate_filter_enabled")
val MornyeDuplicateMatchByTagsKey = booleanPreferencesKey("mornye_duplicate_match_by_tags")
val MornyeAutoHiResVerifyKey = booleanPreferencesKey("mornye_auto_hires_verify")
val MornyeRepositoriesJsonKey = stringPreferencesKey("mornye_repositories_json")
val MornyeUseExclusiveDownloaderKey = booleanPreferencesKey("mornye_use_exclusive_downloader")
val DitchPublicDownloadTreeUriKey = stringPreferencesKey("ditch_public_download_tree_uri")
val DitchPublicDownloadDisplayPathKey = stringPreferencesKey("ditch_public_download_display_path")
const val DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR = "Ditch"
const val DITCH_DEFAULT_PUBLIC_DISPLAY_PATH = "/Music/Ditch/"
"""

REPO_KT = """\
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

data class MornyeExtensionRepo(
    val id: String, val name: String, val baseUrl: String,
    val manifestPath: String = "/manifest.json", val enabled: Boolean = true,
    val priority: Int = 0, val supportsHiRes24Bit: Boolean = true, val lastStatus: String = "Ready",
)
data class MornyeRepoHealthResult(val reachable: Boolean, val latencyMs: Long, val httpCode: Int, val statusMessage: String)
data class MornyeResolvedStream(
    val downloadUrl: String, val repoName: String, val format: MornyeDownloadFormat,
    val bitDepth: Int, val sampleRateHz: Int, val fileExtension: String, val suggestedFileName: String,
)

object MornyeRepositoryManager {
    private val defaults = listOf(
        MornyeExtensionRepo("mornye_core_lossless", "Mornye Lossless Core", "https://mornye.ditch.local", "/api/v1/manifest.json", true, 0, true, "Configured (edit URL to connect server)"),
    )
    fun observeRepositories(ctx: Context): Flow<List<MornyeExtensionRepo>> = ctx.dataStore.data.map { parse(it[MornyeRepositoriesJsonKey]) }
    suspend fun getRepositories(ctx: Context): List<MornyeExtensionRepo> = parse(ctx.dataStore.data.first()[MornyeRepositoriesJsonKey])
    suspend fun saveRepositories(ctx: Context, repos: List<MornyeExtensionRepo>) {
        val arr = JSONArray()
        repos.forEachIndexed { i, r -> arr.put(JSONObject().put("id", r.id).put("name", r.name).put("baseUrl", r.baseUrl).put("manifestPath", r.manifestPath).put("enabled", r.enabled).put("priority", i).put("supportsHiRes24Bit", r.supportsHiRes24Bit).put("lastStatus", r.lastStatus)) }
        ctx.dataStore.edit { it[MornyeRepositoriesJsonKey] = arr.toString() }
    }
    suspend fun addRepository(ctx: Context, name: String, baseUrl: String, manifestPath: String, hiRes: Boolean) {
        val url = baseUrl.trim().trimEnd('/'); if (url.isBlank()) return
        val cur = getRepositories(ctx).toMutableList()
        cur.add(MornyeExtensionRepo("repo_${UUID.randomUUID().toString().take(8)}", name.trim().ifBlank { url.removePrefix("https://").removePrefix("http://") }, url, manifestPath.trim().ifBlank { "/manifest.json" }, true, cur.size, hiRes, "Added"))
        saveRepositories(ctx, cur)
    }
    suspend fun toggleRepository(ctx: Context, id: String, enabled: Boolean) = saveRepositories(ctx, getRepositories(ctx).map { if (it.id == id) it.copy(enabled = enabled) else it })
    suspend fun removeRepository(ctx: Context, id: String) = saveRepositories(ctx, getRepositories(ctx).filterNot { it.id == id })
    suspend fun updateRepositoryStatus(ctx: Context, id: String, st: String) = saveRepositories(ctx, getRepositories(ctx).map { if (it.id == id) it.copy(lastStatus = st) else it })

    suspend fun testRepositoryConnection(repo: MornyeExtensionRepo): MornyeRepoHealthResult = withContext(Dispatchers.IO) {
        val t0 = System.currentTimeMillis(); var conn: HttpURLConnection? = null
        try {
            conn = (URL(joinUrl(repo.baseUrl, repo.manifestPath)).openConnection() as HttpURLConnection).apply { connectTimeout = 7000; readTimeout = 7000; setRequestProperty("User-Agent", "Ditch-Mornye/1.0") }
            val code = conn.responseCode; val dt = System.currentTimeMillis() - t0
            MornyeRepoHealthResult(code in 200..299, dt, code, if (code in 200..299) "Online (HTTP $code • ${dt}ms)" else "HTTP $code (${dt}ms)")
        } catch (e: Exception) {
            MornyeRepoHealthResult(false, System.currentTimeMillis() - t0, -1, "Unreachable: ${e.message?.take(50) ?: "Error"}")
        } finally { conn?.disconnect() }
    }

    suspend fun resolveLosslessStream(ctx: Context, trackId: String, title: String, artist: String, album: String?, fmt: MornyeDownloadFormat, maxSr: Int): Result<MornyeResolvedStream> = withContext(Dispatchers.IO) {
        val enabled = getRepositories(ctx).filter { it.enabled }.sortedBy { it.priority }
        if (enabled.isEmpty()) return@withContext Result.failure(IllegalStateException("No enabled Mornye repositories in Settings."))
        val ordered = if (fmt == MornyeDownloadFormat.FLAC_24_BIT) enabled.sortedByDescending { it.supportsHiRes24Bit } else enabled
        var lastErr: Throwable = IllegalStateException("No lossless stream returned.")
        for (repo in ordered) {
            val res = queryRepo(repo, trackId, title, artist, album, fmt, maxSr)
            if (res.isSuccess) return@withContext res
            lastErr = res.exceptionOrNull() ?: lastErr
        }
        Result.failure(lastErr)
    }

    private fun queryRepo(repo: MornyeExtensionRepo, id: String, title: String, artist: String, album: String?, fmt: MornyeDownloadFormat, maxSr: Int): Result<MornyeResolvedStream> {
        var conn: HttpURLConnection? = null
        return try {
            val enc = { s: String -> URLEncoder.encode(s, Charsets.UTF_8.name()) }
            val q = "/api/v1/resolve?id=${enc(id)}&title=${enc(title)}&artist=${enc(artist)}" + (if (!album.isNullOrBlank()) "&album=${enc(album)}" else "") + "&format=${enc(fmt.wireFormatCode)}&maxSampleRate=$maxSr"
            conn = (URL(joinUrl(repo.baseUrl, q)).openConnection() as HttpURLConnection).apply { connectTimeout = 10000; readTimeout = 15000; setRequestProperty("Accept", "application/json"); setRequestProperty("User-Agent", "Ditch-Mornye/1.0") }
            if (conn.responseCode !in 200..299) return Result.failure(IllegalStateException("${repo.name} HTTP ${conn.responseCode}"))
            val json = JSONObject(conn.inputStream.bufferedReader().use { it.readText() })
            val dl = json.optString("downloadUrl").ifBlank { json.optString("streamUrl").ifBlank { json.optString("url") } }
            if (dl.isBlank()) return Result.failure(IllegalStateException("${repo.name} returned no stream URL"))
            val bd = json.optInt("bitDepth", fmt.preferredBitDepth); val sr = json.optInt("sampleRate", if (bd >= 24) 96000 else 44100)
            val ext = json.optString("extension", fmt.fileExtension).ifBlank { "flac" }
            Result.success(MornyeResolvedStream(dl, repo.name, fmt, bd, sr, ext, safeName(artist, title, ext)))
        } catch (e: Exception) { Timber.tag("MornyeRepo").w(e, "Resolve failed"); Result.failure(e) } finally { conn?.disconnect() }
    }

    private fun safeName(artist: String, title: String, ext: String): String {
        val raw = (if (artist.isNotBlank()) "$artist - $title" else title).replace(Regex("[\\\\/:*?\"<>|]"), "_").replace(Regex("\\s+"), " ").trim().take(120).ifBlank { "Ditch_Lossless" }
        return "$raw.${ext.trim().trimStart('.').lowercase().ifBlank { "flac" }}"
    }
    private fun joinUrl(base: String, p: String) = if (p.startsWith("http://") || p.startsWith("https://")) p else "${base.trimEnd('/')}/${p.trimStart('/')}"
    private fun parse(raw: String?): List<MornyeExtensionRepo> = if (raw.isNullOrBlank()) defaults else runCatching {
        val arr = JSONArray(raw); List(arr.length()) { i -> val o = arr.getJSONObject(i); MornyeExtensionRepo(o.optString("id", "r$i"), o.optString("name", "Repo"), o.optString("baseUrl"), o.optString("manifestPath", "/manifest.json"), o.optBoolean("enabled", true), o.optInt("priority", i), o.optBoolean("supportsHiRes24Bit", true), o.optString("lastStatus", "Ready")) }.ifEmpty { defaults }
    }.getOrDefault(defaults)
}
"""

DUP_FILTER_KT = """\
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
import java.io.File
import java.text.Normalizer

data class PublicFolderAudioEntry(val uri: Uri, val displayName: String, val sizeBytes: Long, val artistTag: String = "", val titleTag: String = "")
data class DuplicateCheckResult(val isDuplicate: Boolean, val matchedEntry: PublicFolderAudioEntry? = null, val reason: String = "")

object MornyeDuplicateFilter {
    private val audioExts = setOf("flac", "wav", "alac", "m4a", "mp3", "opus", "ogg", "aac")

    fun normalizeKey(raw: String): String = Normalizer.normalize(raw, Normalizer.Form.NFD)
        .replace(Regex("\\p{InCombiningDiacriticalMarks}+"), "")
        .replace(Regex("\\.(flac|wav|alac|m4a|mp3|opus|ogg|aac)$", RegexOption.IGNORE_CASE), "")
        .replace(Regex("[(\\[{].*?(official|audio|video|lyric|remaster|explicit|hi-res|24-?bit|16-?bit|flac).*?[)\\]}]"), " ")
        .replace(Regex("[^a-zA-Z0-9\\s]"), " ").replace(Regex("\\s+"), " ").trim().lowercase()

    suspend fun scanTargetFolderAudioEntries(context: Context, treeUriString: String?): List<PublicFolderAudioEntry> = withContext(Dispatchers.IO) {
        val out = LinkedHashMap<String, PublicFolderAudioEntry>()
        if (!treeUriString.isNullOrBlank()) runCatching {
            val tree = Uri.parse(treeUriString)
            val kids = DocumentsContract.buildChildDocumentsUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))
            val cols = arrayOf(DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_DISPLAY_NAME, DocumentsContract.Document.COLUMN_MIME_TYPE, DocumentsContract.Document.COLUMN_SIZE)
            context.contentResolver.query(kids, cols, null, null, null)?.use { c ->
                while (c.moveToNext()) {
                    val id = c.getString(0); val name = c.getString(1).orEmpty(); val mime = c.getString(2).orEmpty(); val sz = if (!c.isNull(3)) c.getLong(3) else 0L
                    if (mime.startsWith("audio/") || name.substringAfterLast('.', "").lowercase() in audioExts) {
                        val u = DocumentsContract.buildDocumentUriUsingTree(tree, id)
                        out[u.toString()] = PublicFolderAudioEntry(u, name, sz)
                    }
                }
            }
        }
        runCatching {
            val proj = arrayOf(MediaStore.Audio.Media._ID, MediaStore.Audio.Media.DISPLAY_NAME, MediaStore.Audio.Media.SIZE, MediaStore.Audio.Media.ARTIST, MediaStore.Audio.Media.TITLE)
            val sel = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) "${MediaStore.Audio.Media.RELATIVE_PATH} LIKE ?" else null
            val args = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) arrayOf("%$DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR%") else null
            context.contentResolver.query(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, proj, sel, args, null)?.use { c ->
                while (c.moveToNext()) {
                    val u = ContentUris.withAppendedId(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, c.getLong(0))
                    out.putIfAbsent(u.toString(), PublicFolderAudioEntry(u, c.getString(1).orEmpty(), c.getLong(2), c.getString(3).orEmpty(), c.getString(4).orEmpty()))
                }
            }
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) runCatching {
            @Suppress("DEPRECATION")
            val dir = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC), DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR)
            dir.listFiles()?.filter { it.isFile && it.extension.lowercase() in audioExts }?.forEach { f ->
                val u = Uri.fromFile(f); out.putIfAbsent(u.toString(), PublicFolderAudioEntry(u, f.name, f.length()))
            }
        }
        out.values.toList()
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

DOWNLOADER_KT = """\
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
import com.metrolist.music.constants.*
import com.metrolist.music.ditch.audio.AudioQualityReport
import com.metrolist.music.ditch.audio.HiResAudioAnalyzer
import com.metrolist.music.utils.dataStore
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.*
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
data class MornyeDownloadTask(val trackId: String, val title: String, val artist: String, val album: String?, val state: MornyeDownloadState, val updatedAtMs: Long = System.currentTimeMillis())

object MornyeLosslessDownloader {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val _tasks = MutableStateFlow<Map<String, MornyeDownloadTask>>(emptyMap())
    val tasks: StateFlow<Map<String, MornyeDownloadTask>> = _tasks.asStateFlow()

    fun enqueueDownload(context: Context, trackId: String, title: String, artist: String, album: String? = null, showToast: Boolean = true) {
        val app = context.applicationContext; val t = title.trim().ifBlank { "Track $trackId" }; val a = artist.trim()
        put(MornyeDownloadTask(trackId, t, a, album, MornyeDownloadState.Queued))
        if (showToast) scope.launch(Dispatchers.Main) { Toast.makeText(app, app.getString(R.string.ditch_download_started_mornye, t), Toast.LENGTH_SHORT).show() }
        scope.launch { runDownload(app, trackId, t, a, album) }
    }
    fun clearFinishedTasks() = _tasks.update { m -> m.filterValues { it.state !is MornyeDownloadState.Completed && it.state !is MornyeDownloadState.SkippedDuplicate && it.state !is MornyeDownloadState.Failed } }
    private fun put(task: MornyeDownloadTask) = _tasks.update { it + (task.trackId to task) }

    private suspend fun runDownload(ctx: Context, id: String, title: String, artist: String, album: String?) {
        val p = ctx.dataStore.data.first()
        val fmt = MornyeDownloadFormat.fromName(p[MornyeDownloadFormatKey]); val maxSr = p[MornyeMaxSampleRateKey] ?: 192000
        val dupOn = p[MornyeDuplicateFilterEnabledKey] ?: true; val byTags = p[MornyeDuplicateMatchByTagsKey] ?: true
        val verify = p[MornyeAutoHiResVerifyKey] ?: true; val tree = p[DitchPublicDownloadTreeUriKey]

        if (dupOn) {
            put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.CheckingDuplicate))
            val dup = MornyeDuplicateFilter.checkDuplicate(ctx, title, artist, tree, byTags)
            if (dup.isDuplicate) {
                val nm = dup.matchedEntry?.displayName ?: title
                put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.SkippedDuplicate(nm, dup.reason)))
                withContext(Dispatchers.Main) { Toast.makeText(ctx, ctx.getString(R.string.ditch_download_skipped_duplicate, nm), Toast.LENGTH_SHORT).show() }
                return
            }
        }
        put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.ResolvingRepository))
        val stream = MornyeRepositoryManager.resolveLosslessStream(ctx, id, title, artist, album, fmt, maxSr).getOrElse {
            put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Failed(it.message ?: "Resolve failed"))); return
        }
        put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Downloading(0f, stream.repoName, stream.bitDepth)))
        val saved = runCatching {
            writeUrlToPublic(ctx, stream.downloadUrl, stream.suggestedFileName, if (stream.fileExtension.equals("wav", true)) "audio/wav" else "audio/flac", tree) { prog ->
                put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Downloading(prog, stream.repoName, stream.bitDepth)))
            }
        }.getOrElse { put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Failed(it.message ?: "Write error"))); return }

        val rpt = if (verify) { put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.VerifyingHiRes)); runCatching { HiResAudioAnalyzer.analyzeUri(ctx, saved, true) }.getOrNull() } else null
        put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Completed(saved, stream.suggestedFileName, rpt)))
    }

    private fun writeUrlToPublic(ctx: Context, url: String, name: String, mime: String, tree: String?, onProg: (Float) -> Unit): Uri {
        val (uri, out, done, fail) = openTarget(ctx, name, mime, tree)
        var conn: HttpURLConnection? = null
        try {
            conn = (URL(url).openConnection() as HttpURLConnection).apply { connectTimeout = 15000; readTimeout = 60000; setRequestProperty("User-Agent", "Ditch-Mornye/1.0") }
            if (conn.responseCode !in 200..299) throw IllegalStateException("HTTP ${conn.responseCode}")
            val len = conn.contentLengthLong
            out.use { o -> conn.inputStream.use { i -> val b = ByteArray(32768); var c = 0L; var t = 0L; while (true) { val n = i.read(b); if (n <= 0) break; o.write(b, 0, n); c += n; val now = System.currentTimeMillis(); if (len > 0 && now - t > 120) { onProg((c.toFloat() / len).coerceIn(0f, 1f)); t = now } }; o.flush() } }
            done(); onProg(1f); return uri
        } catch (e: Exception) { runCatching { out.close() }; runCatching { fail() }; throw e } finally { conn?.disconnect() }
    }

    private data class Target(val uri: Uri, val out: OutputStream, val done: () -> Unit, val fail: () -> Unit)
    private fun openTarget(ctx: Context, name: String, mime: String, tree: String?): Target {
        if (!tree.isNullOrBlank()) {
            val tu = Uri.parse(tree); val p = DocumentsContract.buildDocumentUriUsingTree(tu, DocumentsContract.getTreeDocumentId(tu))
            val u = DocumentsContract.createDocument(ctx.contentResolver, p, mime, name) ?: error("Cannot create $name in folder")
            return Target(u, ctx.contentResolver.openOutputStream(u, "w")!!, {}, { DocumentsContract.deleteDocument(ctx.contentResolver, u) })
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val cv = ContentValues().apply { put(MediaStore.Audio.Media.DISPLAY_NAME, name); put(MediaStore.Audio.Media.MIME_TYPE, mime); put(MediaStore.Audio.Media.RELATIVE_PATH, "${Environment.DIRECTORY_MUSIC}/$DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR"); put(MediaStore.Audio.Media.IS_PENDING, 1) }
            val u = ctx.contentResolver.insert(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, cv) ?: error("MediaStore insert failed")
            return Target(u, ctx.contentResolver.openOutputStream(u, "w")!!, { ctx.contentResolver.update(u, ContentValues().apply { put(MediaStore.Audio.Media.IS_PENDING, 0) }, null, null) }, { ctx.contentResolver.delete(u, null, null) })
        }
        @Suppress("DEPRECATION")
        val f = File(File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC), DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR).apply { mkdirs() }, name)
        return Target(Uri.fromFile(f), FileOutputStream(f), {}, { f.delete() })
    }
}
val LocalMornyeDownloader = staticCompositionLocalOf { MornyeLosslessDownloader }
"""

SCREENS_3A_KT = """\
package com.metrolist.music.ui.screens.ditch

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavController
import com.metrolist.music.LocalPlayerAwareWindowInsets
import com.metrolist.music.R
import com.metrolist.music.constants.*
import com.metrolist.music.ditch.mornye.*
import com.metrolist.music.ui.component.DitchAudioQualityBadge
import com.metrolist.music.ui.component.IconButton
import com.metrolist.music.ui.ditch.glass.*
import com.metrolist.music.ui.utils.backToMain
import com.metrolist.music.utils.rememberEnumPreference
import com.metrolist.music.utils.rememberPreference
import kotlinx.coroutines.launch

@Composable
internal fun DitchAdaptiveCard(isGlass: Boolean, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Surface(
        modifier = modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp),
        color = if (isGlass) Color.White.copy(alpha = 0.08f) else MaterialTheme.colorScheme.surfaceContainerHigh,
        border = if (isGlass) BorderStroke(1.dp, Brush.linearGradient(listOf(Color.White.copy(0.28f), Color.White.copy(0.07f)))) else null,
    ) { Column(Modifier.padding(16.dp)) { content() } }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MornyeRepositoriesScreen(navController: NavController) {
    val ctx = LocalContext.current; val scope = rememberCoroutineScope()
    val isGlass = LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS
    val dl = LocalMornyeDownloader.current
    val repos by remember(ctx) { MornyeRepositoryManager.observeRepositories(ctx) }.collectAsStateWithLifecycle(emptyList())
    val tasksMap by dl.tasks.collectAsStateWithLifecycle()
    val tasks = remember(tasksMap) { tasksMap.values.sortedByDescending { it.updatedAtMs } }
    val folder by rememberPreference(DitchPublicDownloadDisplayPathKey, DITCH_DEFAULT_PUBLIC_DISPLAY_PATH)
    var showAdd by rememberSaveable { mutableStateOf(false) }
    val fg = if (isGlass) Color.White else MaterialTheme.colorScheme.onSurface
    val sub = if (isGlass) Color.White.copy(0.72f) else MaterialTheme.colorScheme.onSurfaceVariant

    Box(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().windowInsetsPadding(LocalPlayerAwareWindowInsets.current.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)).verticalScroll(rememberScrollState()).then(if (isGlass) Modifier.statusBarsPadding() else Modifier).padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (isGlass) Spacer(Modifier.height(68.dp)) else Spacer(Modifier.windowInsetsPadding(LocalPlayerAwareWindowInsets.current.only(WindowInsetsSides.Top)))
            DitchAdaptiveCard(isGlass) {
                Text(stringResource(R.string.ditch_pipeline_banner_title), color = fg, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
                Spacer(Modifier.height(4.dp)); Text(stringResource(R.string.ditch_pipeline_banner_desc), color = sub, style = MaterialTheme.typography.bodySmall)
                Spacer(Modifier.height(6.dp)); Text("Public Folder: $folder", color = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.labelMedium)
            }
            Button(onClick = { showAdd = true }, shape = RoundedCornerShape(18.dp), modifier = Modifier.fillMaxWidth()) {
                Icon(painterResource(R.drawable.ic_ditch_repo), null, Modifier.size(18.dp)); Spacer(Modifier.width(8.dp)); Text(stringResource(R.string.ditch_repo_add_button))
            }
            repos.forEach { repo ->
                DitchAdaptiveCard(isGlass) {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Text(repo.name, color = fg, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                DitchAudioQualityBadge(if (repo.supportsHiRes24Bit) 24 else 16, compact = true)
                            }
                            Text(repo.baseUrl, color = sub, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(repo.lastStatus, color = if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.labelSmall)
                        }
                        Switch(repo.enabled, { scope.launch { MornyeRepositoryManager.toggleRepository(ctx, repo.id, it) } })
                    }
                    Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = { scope.launch { MornyeRepositoryManager.updateRepositoryStatus(ctx, repo.id, "Testing..."); val r = MornyeRepositoryManager.testRepositoryConnection(repo); MornyeRepositoryManager.updateRepositoryStatus(ctx, repo.id, r.statusMessage) } }) { Text("Test") }
                        TextButton(onClick = { scope.launch { MornyeRepositoryManager.removeRepository(ctx, repo.id) } }) { Text("Remove") }
                    }
                }
            }
            if (tasks.isNotEmpty()) DitchAdaptiveCard(isGlass) {
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    Text("Active Mornye Downloads", color = fg, fontWeight = FontWeight.SemiBold)
                    TextButton(onClick = { dl.clearFinishedTasks() }) { Text("Clear") }
                }
                tasks.forEach { t ->
                    val statusText = when (val st = t.state) {
                        is MornyeDownloadState.Downloading -> "${st.repoName} ${(st.progress * 100).toInt()}%"
                        is MornyeDownloadState.Completed -> "Saved: ${st.fileName}"
                        is MornyeDownloadState.SkippedDuplicate -> "Skipped duplicate (${st.existingName})"
                        is MornyeDownloadState.Failed -> "Error: ${st.message}"
                        else -> st::class.simpleName.orEmpty()
                    }
                    Text("${t.artist.ifBlank { "Track" }} - ${t.title}", color = fg, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(statusText, color = sub, fontSize = 12.sp); Spacer(Modifier.height(6.dp))
                }
            }
            Spacer(Modifier.height(92.dp))
        }
        if (isGlass) Row(Modifier.fillMaxWidth().statusBarsPadding().padding(16.dp, 10.dp), verticalAlignment = Alignment.CenterVertically) {
            MornyeGlassBackPill(navController::navigateUp, onBackLongClick = navController::backToMain); Spacer(Modifier.width(12.dp)); MornyeEditorialHeader(stringResource(R.string.ditch_mornye_repos_title), fontSize = 20.sp)
        } else TopAppBar(title = { Text(stringResource(R.string.ditch_mornye_repos_title)) }, navigationIcon = { IconButton(onClick = navController::navigateUp, onLongClick = navController::backToMain) { Icon(painterResource(R.drawable.arrow_back), null) } })
    }
    if (showAdd) {
        var nm by rememberSaveable { mutableStateOf("") }; var url by rememberSaveable { mutableStateOf("https://") }; var man by rememberSaveable { mutableStateOf("/api/v1/manifest.json") }; var hi by rememberSaveable { mutableStateOf(true) }
        AlertDialog(onDismissRequest = { showAdd = false }, title = { Text(stringResource(R.string.ditch_repo_add_dialog_title)) }, text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(nm, { nm = it }, label = { Text("Name") }, singleLine = true)
                OutlinedTextField(url, { url = it }, label = { Text("Base URL") }, singleLine = true)
                OutlinedTextField(man, { man = it }, label = { Text("Manifest Path") }, singleLine = true)
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) { Text("24-bit Hi-Res FLAC"); Switch(hi, { hi = it }) }
            }
        }, confirmButton = { Button(enabled = url.startsWith("http"), onClick = { scope.launch { MornyeRepositoryManager.addRepository(ctx, nm, url, man, hi) }; showAdd = false }) { Text("Save") } }, dismissButton = { TextButton({ showAdd = false }) { Text("Cancel") } })
    }
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun DitchDownloadFiltersScreen(navController: NavController) {
    val ctx = LocalContext.current; val scope = rememberCoroutineScope()
    val isGlass = LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS
    val (fmt, setFmt) = rememberEnumPreference(MornyeDownloadFormatKey, MornyeDownloadFormat.FLAC_AUTO_BEST)
    val (maxSr, setMaxSr) = rememberPreference(MornyeMaxSampleRateKey, 192000)
    val (dupOn, setDupOn) = rememberPreference(MornyeDuplicateFilterEnabledKey, true)
    val (byTags, setByTags) = rememberPreference(MornyeDuplicateMatchByTagsKey, true)
    val (autoVer, setAutoVer) = rememberPreference(MornyeAutoHiResVerifyKey, true)
    val tree by rememberPreference(DitchPublicDownloadTreeUriKey, ""); val path by rememberPreference(DitchPublicDownloadDisplayPathKey, DITCH_DEFAULT_PUBLIC_DISPLAY_PATH)
    var count by remember { mutableIntStateOf(-1) }
    val fg = if (isGlass) Color.White else MaterialTheme.colorScheme.onSurface
    val sub = if (isGlass) Color.White.copy(0.72f) else MaterialTheme.colorScheme.onSurfaceVariant

    Box(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().windowInsetsPadding(LocalPlayerAwareWindowInsets.current.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)).verticalScroll(rememberScrollState()).then(if (isGlass) Modifier.statusBarsPadding() else Modifier).padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (isGlass) Spacer(Modifier.height(68.dp)) else Spacer(Modifier.windowInsetsPadding(LocalPlayerAwareWindowInsets.current.only(WindowInsetsSides.Top)))
            DitchAdaptiveCard(isGlass) {
                Text(stringResource(R.string.ditch_format_section_title), color = fg, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
                MornyeDownloadFormat.entries.forEach { f ->
                    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).clickable { setFmt(f) }.padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(fmt == f, { setFmt(f) })
                        Column(Modifier.weight(1f)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) { Text(stringResource(f.labelRes), color = fg, fontWeight = FontWeight.Medium); DitchAudioQualityBadge(f.preferredBitDepth, compact = true) }
                            Text(stringResource(f.descRes), color = sub, style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
                Spacer(Modifier.height(6.dp)); Text(stringResource(R.string.ditch_max_sample_rate_title), color = fg, fontWeight = FontWeight.Medium)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) { listOf(44100 to "44.1 kHz", 48000 to "48 kHz", 96000 to "96 kHz", 192000 to "192 kHz").forEach { (r, l) -> FilterChip(maxSr == r, { setMaxSr(r) }, label = { Text(l) }) } }
            }
            DitchAdaptiveCard(isGlass) {
                Text(stringResource(R.string.ditch_duplicate_section_title), color = fg, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
                listOf(Triple(R.string.ditch_duplicate_toggle_title, R.string.ditch_duplicate_toggle_desc, dupOn to setDupOn), Triple(R.string.ditch_duplicate_tags_title, R.string.ditch_duplicate_tags_desc, byTags to setByTags), Triple(R.string.ditch_auto_verify_title, R.string.ditch_auto_verify_desc, autoVer to setAutoVer)).forEach { (t, d, st) ->
                    Row(Modifier.fillMaxWidth().clickable { st.second(!st.first) }.padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) { Text(stringResource(t), color = fg, fontWeight = FontWeight.Medium); Text(stringResource(d), color = sub, style = MaterialTheme.typography.bodySmall) }
                        Switch(st.first, st.second)
                    }
                }
            }
            DitchAdaptiveCard(isGlass) {
                Text("${stringResource(R.string.ditch_public_folder_title)}: $path", color = fg, fontWeight = FontWeight.SemiBold)
                if (count >= 0) Text("Indexed $count audio files for duplicate filtering.", color = sub, style = MaterialTheme.typography.bodySmall)
                Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { scope.launch { count = MornyeDuplicateFilter.scanTargetFolderAudioEntries(ctx, tree).size } }) { Text("Scan Folder") }
                    OutlinedButton(onClick = { navController.navigate("settings/storage") }) { Text(stringResource(R.string.ditch_public_folder_configure)) }
                }
            }
            Spacer(Modifier.height(92.dp))
        }
        if (isGlass) Row(Modifier.fillMaxWidth().statusBarsPadding().padding(16.dp, 10.dp), verticalAlignment = Alignment.CenterVertically) {
            MornyeGlassBackPill(navController::navigateUp, onBackLongClick = navController::backToMain); Spacer(Modifier.width(12.dp)); MornyeEditorialHeader(stringResource(R.string.ditch_download_filters_title), fontSize = 19.sp)
        } else TopAppBar(title = { Text(stringResource(R.string.ditch_download_filters_title)) }, navigationIcon = { IconButton(onClick = navController::navigateUp, onLongClick = navController::backToMain) { Icon(painterResource(R.drawable.arrow_back), null) } })
    }
}
"""


def patch_main_and_menus(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    main_kt = base_kt / "MainActivity.kt"
    if main_kt.exists():
        src = main_kt.read_text(encoding="utf-8")
        src = ensure_imports(src, ("com.metrolist.music.ditch.mornye.LocalMornyeDownloader", "com.metrolist.music.ditch.mornye.MornyeLosslessDownloader"), "DITCH_MORNYE_MAIN_IMPORTS")
        b, e = "// >>> DITCH_MORNYE_DOWNLOADER_LOCAL", "// <<< DITCH_MORNYE_DOWNLOADER_LOCAL"
        blk = f"                    {b}\n                    LocalMornyeDownloader provides MornyeLosslessDownloader,\n                    {e}"
        if b in src and e in src:
            src = re.sub(rf"[ \t]*{re.escape(b)}.*?{re.escape(e)}", blk, src, flags=re.DOTALL)
        elif "LocalDownloadUtil provides downloadUtil," in src:
            src = src.replace("LocalDownloadUtil provides downloadUtil,", "LocalDownloadUtil provides downloadUtil,\n" + blk, 1)
        write_idempotent(main_kt, src, dry_run, stats)

    pat = re.compile(r"DownloadService\.sendAddDownload\(\s*context\s*,\s*ExoDownloadService::class\.java\s*,\s*downloadRequest\s*,\s*false\s*,?\s*\)", re.DOTALL)
    for rel, id_e, t_e, a_e, alb_e in (
        ("ui/menu/SongMenu.kt", "song.song.id", "song.song.title", 'song.artists.joinToString(", ") { it.name }', "song.album?.title"),
        ("ui/menu/YouTubeSongMenu.kt", "song.id", "song.title", 'song.artists.joinToString(", ") { it.name }', "song.album?.name"),
    ):
        p = base_kt / rel
        if not p.exists():
            continue
        s = p.read_text(encoding="utf-8")
        if "MornyeLosslessDownloader.enqueueDownload(" in s or not pat.search(s):
            continue
        s = ensure_imports(s, ("com.metrolist.music.ditch.mornye.MornyeLosslessDownloader",), "DITCH_MORNYE_MENU_IMPORTS")
        rep = f"MornyeLosslessDownloader.enqueueDownload(context, {id_e}, {t_e}, {a_e}, {alb_e})"
        write_idempotent(p, pat.sub(rep, s), dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 3a: Mornye Extension Repos, Exclusive FLAC Downloader & Duplicate Filter.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent)
    res_dir = root / "app/src/main/res"
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    if not base_kt.exists() and (root / "app/src/main/java/com/metrolist/music").exists():
        base_kt = root / "app/src/main/java/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    for name, path_data in VECTORS.items():
        vx = f'<?xml version="1.0" encoding="utf-8"?>\n<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="24dp" android:height="24dp" android:viewportWidth="24" android:viewportHeight="24">\n    <path android:fillColor="#FFFFFFFF" android:pathData="{path_data}" />\n</vector>\n'
        check_xml(vx, name)
        write_idempotent(res_dir / "drawable" / f"{name}.xml", vx, args.dry_run, stats)

    sx = '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n' + "\n".join(f'    <string name="{k}">{esc_android_xml(v)}</string>' for k, v in STRINGS) + "\n</resources>\n"
    check_xml(sx, "ditch_mornye_repo_strings.xml")
    write_idempotent(res_dir / "values/ditch_mornye_repo_strings.xml", sx, args.dry_run, stats)

    write_idempotent(base_kt / "constants/DitchDownloaderPreferences.kt", PREFS_KT, args.dry_run, stats)
    write_idempotent(base_kt / "ditch/mornye/MornyeExtensionRepository.kt", REPO_KT, args.dry_run, stats)
    write_idempotent(base_kt / "ditch/mornye/MornyeDuplicateFilter.kt", DUP_FILTER_KT, args.dry_run, stats)
    write_idempotent(base_kt / "ditch/mornye/MornyeLosslessDownloader.kt", DOWNLOADER_KT, args.dry_run, stats)
    write_idempotent(base_kt / "ui/screens/ditch/MornyeDownloaderScreens.kt", SCREENS_3A_KT, args.dry_run, stats)
    patch_main_and_menus(base_kt, args.dry_run, stats)

    print(f"\nPart 3a Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}. Run Part 3b next.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
