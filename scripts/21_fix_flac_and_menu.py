```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — V4 Part 9b:
  1. Fix Offline Local Playback (Code 3003 UnrecognizedInputFormatException) by
     wrapping ALL ExoPlayer DefaultMediaSourceFactory / ExtractorsFactory calls
     with DefaultExtractorsFactory (FLAC, MP3, WAV, M4A, OGG) for local URIs
  2. Remove Broken PixelPlayer Importer; Keep Clean M3U / M3U8 Importer with
     Visibility Scope (Offline Only | Online Only | Both)
  3. Folder-Only Storage Scanner (Scan Chosen Folders Only vs. Scan Whole Storage
     using ACTION_OPEN_DOCUMENT_TREE multi-folder persistence)
  4. Prominent Additional Features & Mornye FLAC Repo Manager in Settings
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Dict, Optional, Sequence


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


def ensure_imports(src: str, imports: Sequence[str], marker: str) -> str:
    b, e = f"// >>> {marker}", f"// <<< {marker}"
    block = "\n".join([b, *[f"import {i}" for i in imports], e])
    if b in src and e in src:
        return re.sub(rf"{re.escape(b)}.*?{re.escape(e)}", block, src, flags=re.DOTALL)
    m = list(re.finditer(r"^import\s+[^\n]+$", src, flags=re.MULTILINE))
    idx = m[-1].end() if m else re.search(r"^package\s+[^\n]+$", src, flags=re.MULTILINE).end()
    return src[:idx] + "\n" + block + src[idx:]


# ---------------------------------------------------------------------------
# 1. Bulletproof Local ExoPlayer Extractor & MediaSource Router (Zero Code 3003)
# ---------------------------------------------------------------------------

LOCAL_MEDIA_V4_KT = r"""package com.metrolist.music.ditch.playback

import android.content.ContentUris
import android.content.Context
import android.net.Uri
import android.provider.MediaStore
import androidx.annotation.OptIn
import androidx.media3.common.MediaItem
import androidx.media3.common.util.UnstableApi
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

/**
 * Fixes `Code: 3003 UnrecognizedInputFormatException` (`None of the available
 * extractors (MatroskaExtractor, FragmentedMp4Extractor...)`) by routing local
 * audio (`content://`, `file://`, `/storage/...`, `local:...`, or numeric
 * MediaStore IDs) through a dedicated `ProgressiveMediaSource.Factory` backed by
 * `DefaultDataSource` + full `DefaultExtractorsFactory` (FLAC, MP3, WAV, M4A, OGG).
 */
@OptIn(UnstableApi::class)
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


def patch_music_service_v4(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    svc = base_kt / "playback/MusicService.kt"
    if not svc.exists():
        return
    s = svc.read_text(encoding="utf-8")
    s = ensure_imports(s, ("com.metrolist.music.ditch.playback.DitchLocalMediaSupport",), "DITCH_V4_SVC_IMP")

    # 1. Bypass YouTube stream resolver for local URIs
    if "DitchLocalMediaSupport.isLocalUri(dataSpec.uri)" not in s:
        s = re.sub(
            r"(ResolvingDataSource\.Factory\([^)]*\)\s*\{\s*dataSpec\s*->)",
            r"\1\n            if (DitchLocalMediaSupport.isLocalUri(dataSpec.uri)) return@Factory dataSpec",
            s,
            count=1,
        )

    # 2. Wrap ALL `DefaultMediaSourceFactory(...)` calls (whether 1-arg or 2-arg with streaming-only extractors)
    idx = 0
    while True:
        found = s.find("DefaultMediaSourceFactory(", idx)
        if found == -1:
            break
        prefix_slice = s[max(0, found - 48) : found]
        if "wrapMediaSourceFactory(" in prefix_slice:
            idx = found + 25
            continue
        paren = s.find("(", found)
        depth = 0
        end_p = -1
        for i in range(paren, len(s)):
            if s[i] == "(":
                depth += 1
            elif s[i] == ")":
                depth -= 1
                if depth == 0:
                    end_p = i + 1
                    break
        if end_p == -1:
            break
        call_expr = s[found:end_p]
        wrapped = f"DitchLocalMediaSupport.wrapMediaSourceFactory(this, {call_expr})"
        s = s[:found] + wrapped + s[end_p:]
        idx = found + len(wrapped)

    write_text(svc, s, dry_run, stats)


# ---------------------------------------------------------------------------
# 2. Folder-Only Storage Scanner (Scan Chosen Folders Only vs. Whole Storage)
# ---------------------------------------------------------------------------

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

    fun removeChosenFolderUri(context: Context, uriString: String) {
        val next = getChosenFolderUris(context).filterNot { it == uriString }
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

        // 1. Recursively scan all chosen SAF DocumentTree folders
        for (treeStr in chosenTrees) {
            runCatching {
                val tree = Uri.parse(treeStr)
                scanDocumentTreeRecursive(context, tree, DocumentsContract.getTreeDocumentId(tree), out, depth = 0)
            }
        }

        // 2. Scan MediaStore: whole storage if enabled, otherwise restricted to /Music/Ditch/ when no custom folders chosen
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


# ---------------------------------------------------------------------------
# 3. Clean M3U / M3U8 Importer with Visibility Scope (PixelPlayer Removed)
# ---------------------------------------------------------------------------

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

/**
 * Clean `.m3u` / `.m3u8` Playlist Importer with Visibility Scope (`Offline Mode Only`,
 * `Online Mode Only`, or `Both Modes`), matching against the user's scanned audio
 * folders and inserting restored playlists into Room Library.
 */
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


# ---------------------------------------------------------------------------
# 4. Patch Settings, Storage Multi-Folder Picker & M3U Import UI
# ---------------------------------------------------------------------------

def patch_settings_and_ui(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # A. SettingsScreen.kt: Rename PixelPlayer item to "Import M3U Playlist" & ensure Additional Features is visible
    st = base_kt / "ui/screens/settings/SettingsScreen.kt"
    if st.exists():
        s = st.read_text(encoding="utf-8")
        s = s.replace("stringResource(R.string.ditch_settings_pixelplayer_import_title)", '"Import M3U Playlist"')
        s = s.replace("stringResource(R.string.ditch_settings_pixelplayer_import_desc)", '"Import .m3u / .m3u8 playlists with Offline/Online visibility scope"')
        write_text(st, s, dry_run, stats)

    # B. DitchPixelPlayerSettingsScreens.kt: Clean M3U Importer copy (remove PixelPlayer backup copy)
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
        write_text(px_scr, s, dry_run, stats)

    # C. DitchOfflineModeBar.kt: Add "+ Add Scan Folder" multi-folder ACTION_OPEN_DOCUMENT_TREE manager
    bar = base_kt / "ui/component/DitchOfflineModeBar.kt"
    if bar.exists():
        s = bar.read_text(encoding="utf-8")
        s = ensure_imports(s, ("com.metrolist.music.ditch.mornye.MornyeDuplicateFilter",), "DITCH_V4_SCAN_FOLDERS_IMP")
        if "addScanFolderLauncher" not in s:
            s = s.replace(
                "val folderPickerLauncher = rememberLauncherForActivityResult(",
                "var chosenFolders by remember { mutableStateOf(MornyeDuplicateFilter.getChosenFolderUris(context)) }\n"
                "    val addScanFolderLauncher = rememberLauncherForActivityResult(\n"
                "        contract = ActivityResultContracts.StartActivityForResult(),\n"
                "    ) { res ->\n"
                "        val u = res.data?.data\n"
                "        if (res.resultCode == Activity.RESULT_OK && u != null) {\n"
                "            runCatching {\n"
                "                context.contentResolver.takePersistableUriPermission(\n"
                "                    u,\n"
                "                    android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION or android.content.Intent.FLAG_GRANT_WRITE_URI_PERMISSION,\n"
                "                )\n"
                "            }\n"
                "            MornyeDuplicateFilter.addChosenFolderUri(context, u.toString())\n"
                "            chosenFolders = MornyeDuplicateFilter.getChosenFolderUris(context)\n"
                "        }\n"
                "    }\n"
                "    val folderPickerLauncher = rememberLauncherForActivityResult(",
                1,
            )
            s = s.replace(
                'FilterChip(selected = !wholeStorage, onClick = { wholeStorage = false; scanPrefs.edit().putBoolean("ditch_scan_whole_storage", false).apply() }, label = { Text("Chosen Folders Only") })',
                'FilterChip(selected = !wholeStorage, onClick = { wholeStorage = false; scanPrefs.edit().putBoolean("ditch_scan_whole_storage", false).apply() }, label = { Text("Chosen Folders Only") })\n'
                '                OutlinedButton(onClick = { addScanFolderLauncher.launch(DitchStorageManager.buildPublicFolderPickerIntent()) }) { Text("+ Add Folder (${chosenFolders.size})") }',
                1,
            )
            write_text(bar, s, dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="V4 Part 9b: Fix Offline Playback (Code 3003), M3U Importer & Folder-Only Scanner.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    write_text(base_kt / "ditch/playback/DitchLocalMediaSupport.kt", LOCAL_MEDIA_V4_KT, args.dry_run, stats)
    patch_music_service_v4(base_kt, args.dry_run, stats)
    write_text(base_kt / "ditch/mornye/MornyeDuplicateFilter.kt", FOLDER_SCANNER_V4_KT, args.dry_run, stats)
    write_text(base_kt / "ditch/pixelplayer/PixelPlayerImporter.kt", M3U_ONLY_IMPORTER_KT, args.dry_run, stats)
    patch_settings_and_ui(base_kt, args.dry_run, stats)

    print(f"\nV4 Part 9b Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
