```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 6b:
  1. Fix Local Offline Playback (Code 3003 UnrecognizedInputFormatException)
  2. Mornye Extension Repo Catalog Refresh + Exclusive FLAC Download Hooks
  3. PixelPlayer Backup Importer -> Room PlaylistEntity & PlaylistSongMap
  4. Native Multi-Band Equalizer + Preset Importer & Auto-Offline NetworkCallback
"""
from __future__ import annotations

import argparse
import re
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


def ensure_imports(src: str, imports: Sequence[str], marker: str) -> str:
    b, e = f"// >>> {marker}", f"// <<< {marker}"
    block = "\n".join([b, *[f"import {i}" for i in imports], e])
    if b in src and e in src:
        return re.sub(rf"{re.escape(b)}.*?{re.escape(e)}", block, src, flags=re.DOTALL)
    m = list(re.finditer(r"^import\s+[^\n]+$", src, flags=re.MULTILINE))
    idx = m[-1].end() if m else re.search(r"^package\s+[^\n]+$", src, flags=re.MULTILINE).end()
    return src[:idx] + "\n" + block + src[idx:]


# ---------------------------------------------------------------------------
# 1. Local Offline Playback Fix (Bypass YouTube Resolver -> DefaultDataSource)
# ---------------------------------------------------------------------------

LOCAL_MEDIA_SUPPORT_KT = r"""package com.metrolist.music.ditch.playback

import android.content.Context
import android.net.Uri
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
 * Fixes ExoPlayer `Code: 3003 UnrecognizedInputFormatException` for offline local
 * audio files (`content://`, `file://`, `/storage/...`) by routing them directly
 * to `DefaultDataSource` + `ProgressiveMediaSource` and bypassing Meld's YouTube
 * stream URL resolver and HTTP/cache data sources.
 */
@OptIn(UnstableApi::class)
object DitchLocalMediaSupport {

    fun isLocalUri(uri: Uri?): Boolean {
        if (uri == null) return false
        val scheme = uri.scheme?.lowercase().orEmpty()
        if (scheme == "content" || scheme == "file" || scheme == "android.resource") return true
        val raw = uri.toString()
        return raw.startsWith("/storage/") || raw.startsWith("/sdcard/") || raw.startsWith("/mnt/")
    }

    fun normalizeLocalUri(raw: String): Uri =
        if (raw.startsWith("/")) Uri.fromFile(File(raw)) else Uri.parse(raw)

    fun wrapDataSourceFactory(context: Context, upstream: DataSource.Factory): DataSource.Factory {
        val localFactory = DefaultDataSource.Factory(context.applicationContext)
        return DataSource.Factory { LocalRoutingDataSource(localFactory, upstream) }
    }

    fun wrapMediaSourceFactory(context: Context, upstream: MediaSource.Factory): MediaSource.Factory {
        val extractors = DefaultExtractorsFactory().setConstantBitrateSeekingEnabled(true)
        val localSourceFactory = ProgressiveMediaSource.Factory(
            DefaultDataSource.Factory(context.applicationContext),
            extractors,
        )
        return object : MediaSource.Factory {
            override fun setDrmSessionManagerProvider(provider: DrmSessionManagerProvider): MediaSource.Factory {
                upstream.setDrmSessionManagerProvider(provider); return this
            }
            override fun setLoadErrorHandlingPolicy(policy: LoadErrorHandlingPolicy): MediaSource.Factory {
                upstream.setLoadErrorHandlingPolicy(policy); localSourceFactory.setLoadErrorHandlingPolicy(policy); return this
            }
            override fun getSupportedTypes(): IntArray = upstream.supportedTypes
            override fun createMediaSource(mediaItem: MediaItem): MediaSource {
                val uri = mediaItem.localConfiguration?.uri
                return if (isLocalUri(uri)) {
                    val fixed = if (uri != null && uri.scheme.isNullOrBlank()) {
                        mediaItem.buildUpon().setUri(normalizeLocalUri(uri.toString())).build()
                    } else mediaItem
                    localSourceFactory.createMediaSource(fixed)
                } else {
                    upstream.createMediaSource(mediaItem)
                }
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
            val fixedSpec = if (isLocal && dataSpec.uri.scheme.isNullOrBlank()) {
                dataSpec.buildUpon().setUri(normalizeLocalUri(dataSpec.uri.toString())).build()
            } else dataSpec
            return ds.open(fixedSpec)
        }
        override fun read(buffer: ByteArray, offset: Int, length: Int): Int = active?.read(buffer, offset, length) ?: -1
        override fun getUri(): Uri? = active?.uri
        override fun close() { try { active?.close() } finally { active = null } }
    }
}
"""


def patch_music_service_local_playback(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    svc = base_kt / "playback" / "MusicService.kt"
    if not svc.exists():
        print(f"[WARN] MusicService.kt not found at {svc}")
        return
    src = svc.read_text(encoding="utf-8")
    src = ensure_imports(src, ("com.metrolist.music.ditch.playback.DitchLocalMediaSupport",), "DITCH_LOCAL_PLAYBACK_IMPORT")

    # 1. Bypass YouTube ResolvingDataSource when URI is local
    if "DitchLocalMediaSupport.isLocalUri(dataSpec.uri)" not in src:
        src = re.sub(
            r"(ResolvingDataSource\.Factory\([^)]*\)\s*\{\s*dataSpec\s*->)",
            r"\1\n            if (DitchLocalMediaSupport.isLocalUri(dataSpec.uri)) return@Factory dataSpec",
            src,
            count=1,
        )

    # 2. Wrap createDataSourceFactory() return with LocalRoutingDataSource
    if "DitchLocalMediaSupport.wrapDataSourceFactory(" not in src:
        src = re.sub(
            r"(private\s+fun\s+createDataSourceFactory\([^)]*\)\s*:\s*DataSource\.Factory\s*=\s*\n?\s*)(ResolvingDataSource\.Factory\()",
            r"\1DitchLocalMediaSupport.wrapDataSourceFactory(this, \2",
            src,
            count=1,
        )
        # If matched above, close the extra parenthesis before next `private fun` / `fun `
        if "DitchLocalMediaSupport.wrapDataSourceFactory(this, ResolvingDataSource.Factory(" in src:
            start = src.index("DitchLocalMediaSupport.wrapDataSourceFactory(this, ResolvingDataSource.Factory(")
            # Find matching closing brace of ResolvingDataSource.Factory(...) { ... }
            brace = src.find("{", start)
            depth = 0; end_i = -1
            for i in range(brace, len(src)):
                if src[i] == "{": depth += 1
                elif src[i] == "}":
                    depth -= 1
                    if depth == 0: end_i = i + 1; break
            if end_i != -1:
                src = src[:end_i] + ")" + src[end_i:]

    # 3. Wrap DefaultMediaSourceFactory(...) with ProgressiveMediaSource local router
    if "DitchLocalMediaSupport.wrapMediaSourceFactory(" not in src:
        src = re.sub(
            r"(setMediaSourceFactory\s*\(\s*)(createMediaSourceFactory\(\)|DefaultMediaSourceFactory\([^)]*\))",
            r"\1DitchLocalMediaSupport.wrapMediaSourceFactory(this, \2)",
            src,
            count=1,
        )

    write_idempotent(svc, src, dry_run, stats)


# ---------------------------------------------------------------------------
# 2. Exclusive Mornye FLAC Hook Helper (Zero-Risk DownloadRequest Interceptor)
# ---------------------------------------------------------------------------

MORNYE_BRIDGE_KT = r"""package com.metrolist.music.ditch.mornye

import android.content.Context
import androidx.annotation.OptIn
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.offline.DownloadRequest
import com.metrolist.music.db.MusicDatabase
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch

/**
 * Bridges any Meld Download button directly into Mornye's exclusive lossless
 * FLAC pipeline (resolving exact title/artist/album from Room when available)
 * so user-triggered downloads NEVER invoke Meld's YouTube Opus downloader.
 */
object MornyeDownloadBridge {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    @OptIn(UnstableApi::class)
    fun enqueueFromRequest(context: Context, request: DownloadRequest, database: MusicDatabase? = null) {
        val app = context.applicationContext
        val trackId = request.id
        scope.launch {
            val song = runCatching { database?.song(trackId)?.first() }.getOrNull()
            val title = song?.song?.title?.takeIf { it.isNotBlank() } ?: request.customCacheKey ?: trackId
            val artist = song?.artists?.joinToString(", ") { it.name }.orEmpty()
            val album = song?.album?.title
            MornyeLosslessDownloader.enqueueDownload(app, trackId, title, artist, album)
        }
    }

    suspend fun refreshAllRepositories(context: Context): Int {
        val repos = MornyeRepositoryManager.getRepositories(context)
        var onlineCount = 0
        for (repo in repos) {
            MornyeRepositoryManager.updateRepositoryStatus(context, repo.id, "Refreshing catalog...")
            val res = MornyeRepositoryManager.testRepositoryConnection(repo)
            if (res.reachable) onlineCount++
            MornyeRepositoryManager.updateRepositoryStatus(context, repo.id, res.statusMessage)
        }
        return onlineCount
    }
}
"""


def hook_all_download_buttons_to_mornye(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    pat = re.compile(
        r"DownloadService\.sendAddDownload\(\s*([A-Za-z0-9_@]+)\s*,\s*ExoDownloadService::class\.java\s*,\s*([A-Za-z0-9_]+)\s*,\s*false\s*,?\s*\)",
        flags=re.DOTALL,
    )
    ui_dir = base_kt / "ui"
    if not ui_dir.exists():
        return
    for kt in sorted(ui_dir.rglob("*.kt")):
        src = kt.read_text(encoding="utf-8")
        if not pat.search(src):
            continue
        has_db = bool(re.search(r"\bval\s+database\b|\bdatabase\s*:", src))
        src = ensure_imports(src, ("com.metrolist.music.ditch.mornye.MornyeDownloadBridge",), "DITCH_MORNYE_BRIDGE_IMP")
        db_arg = "database" if has_db else "null"
        new_src = pat.sub(rf"MornyeDownloadBridge.enqueueFromRequest(\1, \2, {db_arg})", src)
        write_idempotent(kt, new_src, dry_run, stats)

    # Add Refresh All Repos button inside MornyeDownloaderScreens.kt
    scr = base_kt / "ui/screens/ditch/MornyeDownloaderScreens.kt"
    if scr.exists():
        s = scr.read_text(encoding="utf-8")
        if "MornyeDownloadBridge.refreshAllRepositories" not in s:
            s = s.replace(
                'Button(onClick = { showAdd = true }, shape = RoundedCornerShape(18.dp), modifier = Modifier.fillMaxWidth()) {',
                'Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {\n'
                '                OutlinedButton(onClick = { scope.launch { MornyeDownloadBridge.refreshAllRepositories(ctx) } }, shape = RoundedCornerShape(18.dp)) { Text("Refresh All") }\n'
                '                Button(onClick = { showAdd = true }, shape = RoundedCornerShape(18.dp), modifier = Modifier.weight(1f)) {',
                1,
            )
            s = s.replace(
                'Text(stringResource(R.string.ditch_repo_add_button))\n            }',
                'Text(stringResource(R.string.ditch_repo_add_button))\n                }\n            }',
                1,
            )
            write_idempotent(scr, s, dry_run, stats)


# ---------------------------------------------------------------------------
# 3. PixelPlayer Importer -> MediaStore Scan + Room PlaylistEntity / PlaylistSongMap
# ---------------------------------------------------------------------------

def build_pixelplayer_room_importer_kt(base_kt: Path) -> str:
    """Inspect Meld's Room SongEntity / PlaylistEntity / PlaylistSongMap so generated Room inserts compile 100%."""
    db_file = base_kt / "db/MusicDatabase.kt"
    db_text = db_file.read_text(encoding="utf-8", errors="ignore") if db_file.exists() else ""
    use_tx = "fun transaction(" in db_text
    tx_call = "database.transaction {" if use_tx else "database.query {"

    # Check if SongEntity has `isLocal` field
    song_ent = base_kt / "db/entities/SongEntity.kt"
    song_txt = song_ent.read_text(encoding="utf-8", errors="ignore") if song_ent.exists() else ""
    has_is_local = "val isLocal" in song_txt
    local_arg = ", isLocal = true" if has_is_local else ""

    return r"""package com.metrolist.music.ditch.pixelplayer

import android.content.ContentUris
import android.content.Context
import android.net.Uri
import android.provider.MediaStore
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
import java.io.BufferedInputStream
import java.nio.charset.StandardCharsets
import java.util.UUID
import java.util.zip.ZipInputStream

data class ImportedPixelTrack(
    val id: String, val title: String, val artist: String, val album: String = "",
    val matchedLocalUri: String? = null, val matchedFileName: String? = null,
)
data class ImportedPixelPlaylist(
    val id: String, val name: String, val sourceFormat: String,
    val importedAtMs: Long, val tracks: List<ImportedPixelTrack>,
) {
    val matchedCount: Int get() = tracks.count { !it.matchedLocalUri.isNullOrBlank() }
    val missingCount: Int get() = tracks.size - matchedCount
}
data class PixelPlayerImportResult(
    val importedPlaylists: List<ImportedPixelPlaylist>, val totalTracks: Int, val matchedLocalTracks: Int,
)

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
    ): Result<PixelPlayerImportResult> = withContext(Dispatchers.IO) {
        runCatching {
            val fileName = queryName(context, uri)
            val allLocal = scanAllDeviceAudio(context)
            val bytes = context.contentResolver.openInputStream(uri)?.use { BufferedInputStream(it).readBytes() }
                ?: error("Cannot open selected file")

            val rawPlaylists = when {
                (bytes.size >= 4 && bytes[0] == 0x50.toByte() && bytes[1] == 0x4B.toByte()) || fileName.endsWith(".zip", true) -> parseZip(bytes, fileName)
                fileName.endsWith(".m3u", true) || fileName.endsWith(".m3u8", true) -> listOf(Triple(fileName.substringBeforeLast('.'), "M3U", parseM3u(bytes.toString(StandardCharsets.UTF_8))))
                else -> {
                    val txt = bytes.toString(StandardCharsets.UTF_8).trim()
                    if (txt.startsWith("{") || txt.startsWith("[")) parseJson(txt, fileName)
                    else listOf(Triple(fileName.substringBeforeLast('.'), "Playlist", parseM3u(txt)))
                }
            }

            val now = System.currentTimeMillis()
            val resolved = rawPlaylists.filter { it.third.isNotEmpty() }.map { (plName, fmt, trs) ->
                ImportedPixelPlaylist(
                    id = "px_${UUID.randomUUID().toString().take(8)}",
                    name = plName.ifBlank { "PixelPlayer Playlist" },
                    sourceFormat = fmt,
                    importedAtMs = now,
                    tracks = trs.map { matchLocal(it, allLocal) },
                )
            }
            if (resolved.isEmpty()) error("No playlists or tracks found in $fileName")

            // Insert matched playlists & tracks into Meld Room DB so they appear in Library
            if (database != null) {
                resolved.forEach { pl ->
                    val matched = pl.tracks.filter { !it.matchedLocalUri.isNullOrBlank() }
                    if (matched.isNotEmpty()) {
                        runCatching {
                            val entity = PlaylistEntity(name = pl.name)
                            __TX_CALL__
                                insert(entity)
                                matched.forEachIndexed { pos, tr ->
                                    val sid = tr.matchedLocalUri!!
                                    insert(SongEntity(id = sid, title = tr.title__LOCAL_ARG__))
                                    insert(PlaylistSongMap(songId = sid, playlistId = entity.id, position = pos))
                                }
                            }
                        }.onFailure { Timber.tag("PixelPlayerImport").w(it, "Room insert fallback for %s", pl.name) }
                    }
                }
            }

            saveStored(context, resolved + getImportedPlaylists(context))
            PixelPlayerImportResult(resolved, resolved.sumOf { it.tracks.size }, resolved.sumOf { it.matchedCount })
        }
    }

    private suspend fun scanAllDeviceAudio(context: Context): List<PublicFolderAudioEntry> {
        val out = LinkedHashMap<String, PublicFolderAudioEntry>()
        val tree = context.dataStore.data.first()[DitchPublicDownloadTreeUriKey]
        MornyeDuplicateFilter.scanTargetFolderAudioEntries(context, tree).forEach { out[it.uri.toString()] = it }
        runCatching {
            val cols = arrayOf(MediaStore.Audio.Media._ID, MediaStore.Audio.Media.DISPLAY_NAME, MediaStore.Audio.Media.SIZE, MediaStore.Audio.Media.ARTIST, MediaStore.Audio.Media.TITLE)
            context.contentResolver.query(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, cols, null, null, null)?.use { c ->
                while (c.moveToNext()) {
                    val u = ContentUris.withAppendedId(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, c.getLong(0))
                    out.putIfAbsent(u.toString(), PublicFolderAudioEntry(u, c.getString(1).orEmpty(), c.getLong(2), c.getString(3).orEmpty(), c.getString(4).orEmpty()))
                }
            }
        }
        return out.values.toList()
    }

    private fun parseZip(bytes: ByteArray, fallback: String): List<Triple<String, String, List<ImportedPixelTrack>>> {
        val out = mutableListOf<Triple<String, String, List<ImportedPixelTrack>>>()
        ZipInputStream(bytes.inputStream()).use { zis ->
            var e = zis.nextEntry
            while (e != null) {
                if (!e.isDirectory) {
                    val nm = e.name.substringAfterLast('/')
                    if (nm.endsWith(".json", true)) {
                        val t = zis.readBytes().toString(StandardCharsets.UTF_8).trim()
                        if (t.startsWith("{") || t.startsWith("[")) out.addAll(parseJson(t, nm))
                    } else if (nm.endsWith(".m3u", true) || nm.endsWith(".m3u8", true)) {
                        val tr = parseM3u(zis.readBytes().toString(StandardCharsets.UTF_8))
                        if (tr.isNotEmpty()) out.add(Triple(nm.substringBeforeLast('.').ifBlank { fallback }, "PixelPlayer ZIP", tr))
                    }
                }
                zis.closeEntry(); e = zis.nextEntry
            }
        }
        return out
    }

    private fun parseJson(text: String, fallback: String): List<Triple<String, String, List<ImportedPixelTrack>>> {
        val out = mutableListOf<Triple<String, String, List<ImportedPixelTrack>>>()
        if (text.startsWith("[")) {
            val tr = extractTracks(JSONArray(text), emptyMap())
            if (tr.isNotEmpty()) out.add(Triple(fallback.substringBeforeLast('.'), "PixelPlayer JSON", tr))
            return out
        }
        val root = JSONObject(text)
        // Build optional songId -> track lookup table for PixelPlayer relational backups
        val songMap = HashMap<String, ImportedPixelTrack>()
        (root.optJSONArray("songs") ?: root.optJSONArray("tracks"))?.let { arr ->
            extractTracks(arr, emptyMap()).forEach { songMap[it.id] = it }
        }
        val pls = root.optJSONArray("playlists") ?: root.optJSONArray("localPlaylists") ?: root.optJSONArray("customPlaylists")
        if (pls != null) {
            for (i in 0 until pls.length()) {
                val o = pls.optJSONObject(i) ?: continue
                val nm = o.optString("name").ifBlank { o.optString("title").ifBlank { "Playlist ${i + 1}" } }
                val arr = o.optJSONArray("songs") ?: o.optJSONArray("tracks") ?: o.optJSONArray("songIds") ?: o.optJSONArray("items") ?: JSONArray()
                val tr = extractTracks(arr, songMap)
                if (tr.isNotEmpty()) out.add(Triple(nm, "PixelPlayer Backup", tr))
            }
        }
        if (out.isEmpty() && songMap.isNotEmpty()) {
            out.add(Triple(root.optString("name").ifBlank { fallback.substringBeforeLast('.') }, "PixelPlayer Songs", songMap.values.toList()))
        }
        return out
    }

    private fun extractTracks(arr: JSONArray, songMap: Map<String, ImportedPixelTrack>): List<ImportedPixelTrack> {
        val res = mutableListOf<ImportedPixelTrack>()
        for (i in 0 until arr.length()) {
            when (val it = arr.opt(i)) {
                is JSONObject -> {
                    val t = it.optString("title").ifBlank { it.optString("name").ifBlank { it.optString("displayName").substringBeforeLast('.') } }
                    val a = it.optString("artist").ifBlank { it.optString("artistName").ifBlank { it.optString("artists") } }
                    val id = it.optString("id").ifBlank { "pxt_${UUID.randomUUID().toString().take(8)}" }
                    if (t.isNotBlank()) res.add(ImportedPixelTrack(id, t, a, it.optString("album")))
                }
                is String -> songMap[it]?.let(res::add) ?: run {
                    val clean = it.substringAfterLast('/').substringAfterLast('\\').substringBeforeLast('.').trim()
                    if (clean.isNotBlank()) { val (a, t) = splitDash(clean); res.add(ImportedPixelTrack("pxt_${UUID.randomUUID().toString().take(8)}", t, a)) }
                }
            }
        }
        return res
    }

    private fun parseM3u(text: String): List<ImportedPixelTrack> {
        val out = mutableListOf<ImportedPixelTrack>(); var meta: Pair<String, String>? = null
        text.lineSequence().forEach { raw ->
            val l = raw.trim()
            if (l.startsWith("#EXTINF:", true)) { val lb = l.substringAfter(',', "").trim(); if (lb.isNotBlank()) meta = splitDash(lb) }
            else if (l.isNotBlank() && !l.startsWith("#")) {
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
        val nt = MornyeDuplicateFilter.normalizeKey(tr.title)
        val na = MornyeDuplicateFilter.normalizeKey(tr.artist)
        val nc = MornyeDuplicateFilter.normalizeKey("${tr.artist} ${tr.title}")
        val m = entries.firstOrNull { e ->
            val fn = MornyeDuplicateFilter.normalizeKey(e.displayName)
            val et = MornyeDuplicateFilter.normalizeKey(e.titleTag)
            val ea = MornyeDuplicateFilter.normalizeKey(e.artistTag)
            (nc.length >= 5 && fn == nc) || (nt.length >= 3 && et == nt && (na.isBlank() || ea.contains(na))) ||
                (nt.length >= 4 && fn.contains(nt) && (na.length < 3 || fn.contains(na)))
        }
        return if (m != null) tr.copy(matchedLocalUri = m.uri.toString(), matchedFileName = m.displayName) else tr
    }

    private fun queryName(ctx: Context, uri: Uri): String {
        var n = uri.lastPathSegment?.substringAfterLast('/') ?: "backup.json"
        runCatching { ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst() && !it.isNull(0)) n = it.getString(0) } }
        return n
    }

    private suspend fun saveStored(ctx: Context, pls: List<ImportedPixelPlaylist>) {
        val arr = JSONArray()
        pls.forEach { pl ->
            val ta = JSONArray()
            pl.tracks.forEach { t -> ta.put(JSONObject().put("id", t.id).put("title", t.title).put("artist", t.artist).put("album", t.album).put("u", t.matchedLocalUri ?: "").put("f", t.matchedFileName ?: "")) }
            arr.put(JSONObject().put("id", pl.id).put("name", pl.name).put("fmt", pl.sourceFormat).put("ts", pl.importedAtMs).put("tracks", ta))
        }
        ctx.dataStore.edit { it[DitchImportedPlaylistsJsonKey] = arr.toString() }
    }

    private fun parseStored(raw: String?): List<ImportedPixelPlaylist> = if (raw.isNullOrBlank()) emptyList() else runCatching {
        val arr = JSONArray(raw)
        List(arr.length()) { i ->
            val o = arr.getJSONObject(i); val ta = o.optJSONArray("tracks") ?: JSONArray()
            val trs = List(ta.length()) { j -> val t = ta.getJSONObject(j); ImportedPixelTrack(t.optString("id"), t.optString("title"), t.optString("artist"), t.optString("album"), t.optString("u").ifBlank { null }, t.optString("f").ifBlank { null }) }
            ImportedPixelPlaylist(o.optString("id"), o.optString("name"), o.optString("fmt"), o.optLong("ts"), trs)
        }
    }.getOrDefault(emptyList())
}
""".replace("__TX_CALL__", tx_call).replace("__LOCAL_ARG__", local_arg)


# ---------------------------------------------------------------------------
# 4. Native Multi-Band Equalizer + Preset Importer & Auto-Offline NetworkCallback
# ---------------------------------------------------------------------------

NETWORK_OBSERVER_KT = r"""package com.metrolist.music.ditch.storage

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import kotlinx.coroutines.channels.awaitClose

/**
 * Live `ConnectivityManager.NetworkCallback` observer controlled by
 * `DitchAutoOfflineOnNoNetworkKey`. Automatically switches `ditchOfflineMode`
 * ON when internet drops and OFF when connectivity returns.
 */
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
            val unregister: () -> Unit = {
                runCatching { cm.unregisterNetworkCallback(cb) }
            }
            unregister
        }.getOrDefault({})
    }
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
        // AutoEQ GraphicEQ or Parametric Filter text format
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
    val sub = if (isGlass) Color.White.copy(0.72f) else MaterialTheme.colorScheme.onSurfaceVariant

    Box(Modifier.fillMaxSize()) {
        Column(
            Modifier.fillMaxSize().windowInsetsPadding(LocalPlayerAwareWindowInsets.current.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom))
                .verticalScroll(rememberScrollState()).then(if (isGlass) Modifier.statusBarsPadding() else Modifier).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (isGlass) Spacer(Modifier.height(68.dp)) else Spacer(Modifier.windowInsetsPadding(LocalPlayerAwareWindowInsets.current.only(WindowInsetsSides.Top)))
            DitchAdaptiveCard(isGlass) {
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    Column { Text("10-Band Audio Equalizer", color = fg, fontWeight = FontWeight.SemiBold, fontSize = 16.sp); Text(if (sessionId > 0) "Attached to Audio Session #$sessionId" else "Start playback to attach audio session", color = sub, fontSize = 12.sp) }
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


def wire_equalizer_importer_and_network(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # 1. Pass LocalDatabase to PixelPlayerImporter.importFromUri in DitchPixelPlayerSettingsScreens.kt
    px_scr = base_kt / "ui/screens/ditch/DitchPixelPlayerSettingsScreens.kt"
    if px_scr.exists():
        s = px_scr.read_text(encoding="utf-8")
        if "PixelPlayerImporter.importFromUri(context, uri)" in s:
            s = ensure_imports(s, ("com.metrolist.music.LocalDatabase",), "DITCH_PX_DB_IMPORT")
            s = s.replace(
                "val playerConnection = LocalPlayerConnection.current",
                "val database = LocalDatabase.current\n    val playerConnection = LocalPlayerConnection.current",
                1,
            )
            s = s.replace(
                "PixelPlayerImporter.importFromUri(context, uri)",
                "PixelPlayerImporter.importFromUri(context, uri, database)",
            )
            write_idempotent(px_scr, s, dry_run, stats)

    # 2. Wire DitchEqualizerScreen in NavigationBuilder.kt & SettingsScreen.kt
    nav = base_kt / "ui/screens/NavigationBuilder.kt"
    if nav.exists():
        s = nav.read_text(encoding="utf-8")
        s = ensure_imports(s, ("com.metrolist.music.ui.screens.ditch.DitchEqualizerScreen",), "DITCH_EQ_NAV_IMP")
        if 'composable("settings/ditch/equalizer")' not in s:
            anchor = 'composable("settings/ditch/offline_player")'
            if anchor in s:
                s = s.replace(anchor, 'composable("settings/ditch/equalizer") { DitchEqualizerScreen(navController) }\n\n    ' + anchor, 1)
        write_idempotent(nav, s, dry_run, stats)

    st = base_kt / "ui/screens/settings/SettingsScreen.kt"
    if st.exists():
        s = st.read_text(encoding="utf-8")
        s = s.replace('onClick = { navController.navigate("equalizer") },', 'onClick = { navController.navigate("settings/ditch/equalizer") },')
        write_idempotent(st, s, dry_run, stats)

    # 3. Wire DitchNetworkObserver in MainActivity.kt (auto ON when disconnected, OFF when online)
    main_kt = base_kt / "MainActivity.kt"
    if main_kt.exists():
        s = main_kt.read_text(encoding="utf-8")
        s = ensure_imports(s, ("com.metrolist.music.ditch.storage.DitchNetworkObserver",), "DITCH_NET_OBS_IMP")
        b, e = "// >>> DITCH_AUTO_OFFLINE_NETWORK_CB", "// <<< DITCH_AUTO_OFFLINE_NETWORK_CB"
        blk = "\n".join([
            f"                {b}",
            "                DisposableEffect(autoOfflineOnNoNetwork) {",
            "                    val unregister = if (autoOfflineOnNoNetwork) {",
            "                        DitchNetworkObserver.register(this@MainActivity) { isOnline ->",
            "                            setDitchOfflineMode(!isOnline)",
            "                        }",
            "                    } else { {} }",
            "                    onDispose { unregister() }",
            "                }",
            f"                {e}",
        ])
        if b in s and e in s:
            s = re.sub(rf"[ \t]*{re.escape(b)}.*?{re.escape(e)}", blk, s, flags=re.DOTALL)
        elif "// <<< DITCH_OFFLINE_MODE_STATE" in s:
            s = s.replace("// <<< DITCH_OFFLINE_MODE_STATE", "// <<< DITCH_OFFLINE_MODE_STATE\n" + blk, 1)
        write_idempotent(main_kt, s, dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 6b: Offline Local Playback Fix, Mornye FLAC Hooks, PixelPlayer Room Import, 10-Band EQ & Auto-Offline.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    write_idempotent(base_kt / "ditch/playback/DitchLocalMediaSupport.kt", LOCAL_MEDIA_SUPPORT_KT, args.dry_run, stats)
    patch_music_service_local_playback(base_kt, args.dry_run, stats)

    write_idempotent(base_kt / "ditch/mornye/MornyeDownloadBridge.kt", MORNYE_BRIDGE_KT, args.dry_run, stats)
    hook_all_download_buttons_to_mornye(base_kt, args.dry_run, stats)

    write_idempotent(base_kt / "ditch/pixelplayer/PixelPlayerImporter.kt", build_pixelplayer_room_importer_kt(base_kt), args.dry_run, stats)
    write_idempotent(base_kt / "ditch/storage/DitchNetworkObserver.kt", NETWORK_OBSERVER_KT, args.dry_run, stats)
    write_idempotent(base_kt / "ui/screens/ditch/DitchEqualizerScreen.kt", EQUALIZER_SCREEN_KT, args.dry_run, stats)
    wire_equalizer_importer_and_network(base_kt, args.dry_run, stats)

    print(f"\nPart 6b Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
