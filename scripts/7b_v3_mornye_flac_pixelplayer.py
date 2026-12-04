```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — V3 Part 7b:
  1. Fix Local Offline Playback (Code 3003) & Strictly Lock Manual Offline Mode
  2. "Download FLAC Version" Menu Item Everywhere + OkHttp Mornye Repo Engine
  3. Deep PixelPlayer (.zip + SQLite .db) & M3U Importer with Visibility Scope
     (Offline Only | Online Only | Both) + Storage Scan Mode + Auto EQ Attachment
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence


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
# 1. Local Offline Playback (Zero Code 3003) & Locked Manual Offline Mode
# ---------------------------------------------------------------------------

def patch_offline_playback_and_lock(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # A. Patch MusicService.kt: handle local URIs before YouTube StreamInfo resolution & bind EQ session
    svc = base_kt / "playback/MusicService.kt"
    if svc.exists():
        s = svc.read_text(encoding="utf-8")
        s = ensure_imports(
            s,
            (
                "com.metrolist.music.ditch.playback.DitchLocalMediaSupport",
                "com.metrolist.music.ui.screens.ditch.DitchAudioFxController",
                "com.metrolist.music.ui.screens.ditch.DitchEqEnabledKey",
                "com.metrolist.music.ui.screens.ditch.DitchEqBandsCsvKey",
                "com.metrolist.music.ui.screens.ditch.DitchEqBassBoostKey",
                "com.metrolist.music.ui.screens.ditch.DitchEqVirtualizerKey",
            ),
            "DITCH_V3_SVC_IMPORTS",
        )
        # Ensure any resolveDataSpec / ResolvingDataSource returns immediately for local URIs
        if "DitchLocalMediaSupport.isLocalUri(dataSpec.uri)" not in s:
            s = re.sub(
                r"(ResolvingDataSource\.Factory\([^)]*\)\s*\{\s*dataSpec\s*->)",
                r"\1\n            if (DitchLocalMediaSupport.isLocalUri(dataSpec.uri)) return@Factory dataSpec",
                s,
                count=1,
            )
        # Ensure DefaultMediaSourceFactory uses DefaultExtractorsFactory for FLAC/WAV/ALAC/MP3
        s = s.replace(
            "DefaultMediaSourceFactory(createDataSourceFactory())",
            "DitchLocalMediaSupport.wrapMediaSourceFactory(this, DefaultMediaSourceFactory(createDataSourceFactory()))",
        )
        write_text(svc, s, dry_run, stats)

    # B. Patch PlayerConnection.kt: bypass YouTube queue resolution when playing local URIs
    pc = base_kt / "playback/PlayerConnection.kt"
    if pc.exists():
        s = pc.read_text(encoding="utf-8")
        s = ensure_imports(s, ("com.metrolist.music.ditch.playback.DitchLocalMediaSupport",), "DITCH_V3_PC_IMP")
        if "DitchLocalMediaSupport.isLocalUri" not in s and "fun playQueue(" in s:
            s = s.replace(
                "fun playQueue(queue: Queue) {",
                "fun playQueue(queue: Queue) {\n"
                "        val firstUri = runCatching { queue.preloadItem?.mediaId?.let(android.net.Uri::parse) }.getOrNull()\n"
                "        if (DitchLocalMediaSupport.isLocalUri(firstUri)) {\n"
                "            val item = androidx.media3.common.MediaItem.Builder().setMediaId(firstUri.toString()).setUri(DitchLocalMediaSupport.normalizeLocalUri(firstUri.toString())).build()\n"
                "            player.setMediaItem(item); player.prepare(); player.play(); return\n"
                "        }",
                1,
            )
        write_text(pc, s, dry_run, stats)

    # C. Patch MainActivity.kt: strictly lock manual Offline Mode so playing tracks NEVER resets it to Online
    main_kt = base_kt / "MainActivity.kt"
    if main_kt.exists():
        s = main_kt.read_text(encoding="utf-8")
        lock_b, lock_e = "// >>> DITCH_OFFLINE_MODE_STATE", "// <<< DITCH_OFFLINE_MODE_STATE"
        new_lock = "\n".join([
            f"                {lock_b}",
            '                val offlinePrefs = remember { getSharedPreferences("ditch_prefs", android.content.Context.MODE_PRIVATE) }',
            '                var ditchOfflineMode by remember { mutableStateOf(offlinePrefs.getBoolean("ditch_manual_offline_locked", false)) }',
            '                val setDitchOfflineMode: (Boolean) -> Unit = { locked ->',
            '                    ditchOfflineMode = locked',
            '                    offlinePrefs.edit().putBoolean("ditch_manual_offline_locked", locked).apply()',
            '                    lifecycleScope.launch(Dispatchers.IO) { safeDataStoreEdit { st -> st[DitchOfflineModeKey] = locked } }',
            '                }',
            '                val autoOfflineOnNoNetwork by rememberPreference(key = DitchAutoOfflineOnNoNetworkKey, defaultValue = false)',
            '                LaunchedEffect(Unit) { DitchStorageManager.ensurePrivateCacheHidden(this@MainActivity) }',
            f"                {lock_e}",
        ])
        if lock_b in s and lock_e in s:
            s = re.sub(rf"[ \t]*{re.escape(lock_b)}.*?{re.escape(lock_e)}", new_lock, s, flags=re.DOTALL)

        # Ensure NetworkCallback only switches to Offline when disconnected and NEVER unlocks a manual Offline lock
        net_b, net_e = "// >>> DITCH_AUTO_OFFLINE_NETWORK_CB", "// <<< DITCH_AUTO_OFFLINE_NETWORK_CB"
        new_net = "\n".join([
            f"                {net_b}",
            "                DisposableEffect(autoOfflineOnNoNetwork) {",
            "                    val unregister = if (autoOfflineOnNoNetwork) {",
            "                        DitchNetworkObserver.register(this@MainActivity) { isOnline ->",
            "                            if (!isOnline) { ditchOfflineMode = true }",
            "                            else if (!offlinePrefs.getBoolean(\"ditch_manual_offline_locked\", false)) { ditchOfflineMode = false }",
            "                        }",
            "                    } else { {} }",
            "                    onDispose { unregister() }",
            "                }",
            f"                {net_e}",
        ])
        if net_b in s and net_e in s:
            s = re.sub(rf"[ \t]*{re.escape(net_b)}.*?{re.escape(net_e)}", new_net, s, flags=re.DOTALL)
        write_text(main_kt, s, dry_run, stats)


# ---------------------------------------------------------------------------
# 2. OkHttp Mornye Extension Repository Engine + "Download FLAC Version" Everywhere
# ---------------------------------------------------------------------------

OKHTTP_MORNYE_ENGINE_KT = r"""package com.metrolist.music.ditch.mornye

import android.content.ContentValues
import android.content.Context
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.widget.Toast
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.datastore.preferences.core.edit
import androidx.documentfile.provider.DocumentFile
import com.metrolist.music.constants.*
import com.metrolist.music.ditch.audio.AudioQualityReport
import com.metrolist.music.ditch.audio.HiResAudioAnalyzer
import com.metrolist.music.utils.dataStore
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.*
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import timber.log.Timber
import java.io.File
import java.io.FileOutputStream
import java.net.URLEncoder
import java.util.UUID
import java.util.concurrent.TimeUnit

data class MornyeExtensionRepo(
    val id: String, val name: String, val baseUrl: String,
    val manifestPath: String = "/manifest.json", val customHeaders: String = "",
    val enabled: Boolean = true, val priority: Int = 0,
    val supportsHiRes24Bit: Boolean = true, val lastStatus: String = "Ready",
)
data class MornyeRepoHealthResult(val reachable: Boolean, val latencyMs: Long, val httpCode: Int, val statusMessage: String)
data class MornyeResolvedStream(
    val downloadUrl: String, val repoName: String, val format: MornyeDownloadFormat,
    val bitDepth: Int, val sampleRateHz: Int, val fileExtension: String, val suggestedFileName: String,
)

object MornyeRepositoryManager {
    val httpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .followRedirects(true)
        .followSslRedirects(true)
        .build()

    fun observeRepositories(ctx: Context): Flow<List<MornyeExtensionRepo>> =
        ctx.dataStore.data.map { parse(it[MornyeRepositoriesJsonKey]) }

    suspend fun getRepositories(ctx: Context): List<MornyeExtensionRepo> =
        parse(ctx.dataStore.data.first()[MornyeRepositoriesJsonKey])

    suspend fun saveRepositories(ctx: Context, repos: List<MornyeExtensionRepo>) {
        val arr = JSONArray()
        repos.forEachIndexed { i, r ->
            arr.put(JSONObject().put("id", r.id).put("name", r.name).put("baseUrl", r.baseUrl)
                .put("manifestPath", r.manifestPath).put("customHeaders", r.customHeaders)
                .put("enabled", r.enabled).put("priority", i).put("supportsHiRes24Bit", r.supportsHiRes24Bit)
                .put("lastStatus", r.lastStatus))
        }
        ctx.dataStore.edit { it[MornyeRepositoriesJsonKey] = arr.toString() }
    }

    suspend fun addRepository(ctx: Context, name: String, baseUrl: String, manifestPath: String, hiRes: Boolean, headers: String = "") {
        val clean = baseUrl.trim().trimEnd('/')
        if (clean.isBlank()) return
        val cur = getRepositories(ctx).toMutableList()
        cur.add(MornyeExtensionRepo("repo_${UUID.randomUUID().toString().take(8)}", name.trim().ifBlank { clean.removePrefix("https://").removePrefix("http://") }, clean, manifestPath.trim().ifBlank { "/manifest.json" }, headers.trim(), true, cur.size, hiRes, "Added — tap Test to verify"))
        saveRepositories(ctx, cur)
    }

    suspend fun toggleRepository(ctx: Context, id: String, enabled: Boolean) =
        saveRepositories(ctx, getRepositories(ctx).map { if (it.id == id) it.copy(enabled = enabled) else it })

    suspend fun removeRepository(ctx: Context, id: String) =
        saveRepositories(ctx, getRepositories(ctx).filterNot { it.id == id })

    suspend fun updateRepositoryStatus(ctx: Context, id: String, status: String) =
        saveRepositories(ctx, getRepositories(ctx).map { if (it.id == id) it.copy(lastStatus = status) else it })

    private fun Request.Builder.applyHeaders(rawHeaders: String): Request.Builder {
        header("User-Agent", "Ditch-Mornye/3.0")
        header("Accept", "application/json, audio/flac, */*")
        rawHeaders.lines().forEach { line ->
            val idx = line.indexOf(':')
            if (idx > 0) header(line.substring(0, idx).trim(), line.substring(idx + 1).trim())
        }
        return this
    }

    suspend fun testRepositoryConnection(repo: MornyeExtensionRepo): MornyeRepoHealthResult = withContext(Dispatchers.IO) {
        val t0 = System.currentTimeMillis()
        val probeUrl = if (repo.baseUrl.endsWith(".json", true)) repo.baseUrl else joinUrl(repo.baseUrl, repo.manifestPath)
        runCatching {
            val req = Request.Builder().url(probeUrl).applyHeaders(repo.customHeaders).build()
            httpClient.newCall(req).execute().use { resp ->
                val dt = System.currentTimeMillis() - t0
                val body = resp.body?.string().orEmpty()
                val ok = resp.isSuccessful
                val label = if (ok) {
                    val schema = when {
                        body.contains("tidal", true) -> "Tidal HiFi"
                        body.contains("qobuz", true) -> "Qobuz Studio"
                        body.contains("deezer", true) -> "Deezer FLAC"
                        else -> "Mornye JSON"
                    }
                    "Online ($schema • HTTP ${resp.code} • ${dt}ms)"
                } else "HTTP ${resp.code} (${dt}ms)"
                MornyeRepoHealthResult(ok, dt, resp.code, label)
            }
        }.getOrElse { e ->
            MornyeRepoHealthResult(false, System.currentTimeMillis() - t0, -1, "Error: ${e.message?.take(55) ?: "Unreachable"}")
        }
    }

    suspend fun resolveLosslessStream(
        ctx: Context, trackId: String, title: String, artist: String, album: String?, fmt: MornyeDownloadFormat, maxSr: Int,
    ): Result<MornyeResolvedStream> = withContext(Dispatchers.IO) {
        val enabled = getRepositories(ctx).filter { it.enabled && it.baseUrl.startsWith("http") }.sortedBy { it.priority }
        if (enabled.isEmpty()) return@withContext Result.failure(IllegalStateException("No Mornye repository URL added. Open Settings → Additional Features → Mornye Extension Repositories."))
        val ordered = if (fmt == MornyeDownloadFormat.FLAC_24_BIT) enabled.sortedByDescending { it.supportsHiRes24Bit } else enabled
        var lastErr: Throwable = IllegalStateException("No FLAC stream found across ${ordered.size} repo(s).")
        for (repo in ordered) {
            val res = queryRepo(repo, trackId, title, artist, album, fmt, maxSr)
            if (res.isSuccess) return@withContext res
            lastErr = res.exceptionOrNull() ?: lastErr
        }
        Result.failure(lastErr)
    }

    private fun queryRepo(repo: MornyeExtensionRepo, id: String, title: String, artist: String, album: String?, fmt: MornyeDownloadFormat, maxSr: Int): Result<MornyeResolvedStream> {
        val enc = { s: String -> URLEncoder.encode(s, "UTF-8") }
        val qStr = if (artist.isNotBlank()) "$artist $title" else title
        // Support Mornye / Tidal-HiFi / Qobuz / Deezer standard endpoint patterns
        val candidates = listOf(
            joinUrl(repo.baseUrl, "/api/v1/resolve?id=${enc(id)}&title=${enc(title)}&artist=${enc(artist)}&format=${enc(fmt.wireFormatCode)}&maxSampleRate=$maxSr"),
            joinUrl(repo.baseUrl, "/track/?id=${enc(id)}&quality=LOSSLESS"),
            joinUrl(repo.baseUrl, "/search/?s=${enc(qStr)}&quality=HI_RES_LOSSLESS"),
        )
        var lastEx: Exception = IllegalStateException("${repo.name}: no matching endpoint")
        for (url in candidates) {
            try {
                val req = Request.Builder().url(url).applyHeaders(repo.customHeaders).build()
                httpClient.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) { lastEx = IllegalStateException("${repo.name} HTTP ${resp.code}"); return@use }
                    val raw = resp.body?.string().orEmpty()
                    val streamUrl = extractStreamUrl(raw)
                    if (streamUrl.isNullOrBlank()) { lastEx = IllegalStateException("${repo.name}: no FLAC URL in JSON"); return@use }
                    val json = runCatching { JSONObject(raw) }.getOrNull()
                    val bd = json?.optInt("bitDepth", fmt.preferredBitDepth) ?: fmt.preferredBitDepth
                    val sr = json?.optInt("sampleRate", if (bd >= 24) 96000 else 44100) ?: 44100
                    return Result.success(MornyeResolvedStream(streamUrl, repo.name, fmt, bd, sr, "flac", safeFileName(artist, title)))
                }
            } catch (e: Exception) {
                Timber.tag("MornyeRepo").w(e, "Endpoint probe failed: %s", url)
                lastEx = e
            }
        }
        return Result.failure(lastEx)
    }

    private fun extractStreamUrl(rawJson: String): String? = runCatching {
        val trimmed = rawJson.trim()
        if (trimmed.startsWith("[")) {
            val first = JSONArray(trimmed).optJSONObject(0) ?: return null
            return extractFromObject(first)
        }
        val root = JSONObject(trimmed)
        extractFromObject(root)
            ?: root.optJSONObject("data")?.let(::extractFromObject)
            ?: root.optJSONObject("track")?.let(::extractFromObject)
            ?: root.optJSONArray("items")?.optJSONObject(0)?.let(::extractFromObject)
            ?: root.optJSONArray("tracks")?.optJSONObject(0)?.let(::extractFromObject)
    }.getOrNull()

    private fun extractFromObject(o: JSONObject): String? {
        for (k in listOf("downloadUrl", "streamUrl", "flacUrl", "OriginalTrackUrl", "url", "manifestUrl")) {
            val v = o.optString(k)
            if (v.startsWith("http://") || v.startsWith("https://")) return v
        }
        return null
    }

    private fun safeFileName(artist: String, title: String): String {
        val raw = (if (artist.isNotBlank()) "$artist - $title" else title)
            .replace(Regex("[\\\\/:*?\"<>|]"), "_")
            .replace(Regex("\\s+"), " ")
            .trim()
            .take(120)
            .ifBlank { "Ditch_Lossless" }
        return "$raw.flac"
    }

    private fun joinUrl(base: String, path: String) =
        if (path.startsWith("http")) path else "${base.trimEnd('/')}/${path.trimStart('/')}"

    private fun parse(raw: String?): List<MornyeExtensionRepo> = if (raw.isNullOrBlank()) emptyList() else runCatching {
        val arr = JSONArray(raw)
        List(arr.length()) { i ->
            val o = arr.getJSONObject(i)
            MornyeExtensionRepo(
                o.optString("id", "r$i"), o.optString("name", "Mornye Repo"), o.optString("baseUrl"),
                o.optString("manifestPath", "/manifest.json"), o.optString("customHeaders", ""),
                o.optBoolean("enabled", true), o.optInt("priority", i),
                o.optBoolean("supportsHiRes24Bit", true), o.optString("lastStatus", "Ready"),
            )
        }
    }.getOrDefault(emptyList())
}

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
        if (showToast) toast(app, "Queuing lossless FLAC: $t")
        scope.launch { runDownload(app, trackId, t, a, album) }
    }

    fun clearFinishedTasks() = _tasks.update { m -> m.filterValues { it.state !is MornyeDownloadState.Completed && it.state !is MornyeDownloadState.SkippedDuplicate && it.state !is MornyeDownloadState.Failed } }
    private fun put(task: MornyeDownloadTask) = _tasks.update { it + (task.trackId to task) }
    private fun toast(ctx: Context, msg: String) = scope.launch(Dispatchers.Main) { Toast.makeText(ctx, msg, Toast.LENGTH_SHORT).show() }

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
                toast(ctx, "Skipped duplicate: $nm")
                return
            }
        }
        put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.ResolvingRepository))
        val stream = MornyeRepositoryManager.resolveLosslessStream(ctx, id, title, artist, album, fmt, maxSr).getOrElse {
            val msg = it.message ?: "Mornye repo failed"
            put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Failed(msg)))
            toast(ctx, msg)
            return
        }
        put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Downloading(0f, stream.repoName, stream.bitDepth)))
        val saved = runCatching {
            writeFlacToPublicFolder(ctx, stream.downloadUrl, stream.suggestedFileName, tree) { prog ->
                put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Downloading(prog, stream.repoName, stream.bitDepth)))
            }
        }.getOrElse {
            val msg = "FLAC write error: ${it.message}"
            put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Failed(msg)))
            toast(ctx, msg)
            return
        }
        val rpt = if (verify) { put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.VerifyingHiRes)); runCatching { HiResAudioAnalyzer.analyzeUri(ctx, saved, true) }.getOrNull() } else null
        put(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Completed(saved, stream.suggestedFileName, rpt)))
        toast(ctx, "Saved FLAC: ${stream.suggestedFileName}")
    }

    private fun writeFlacToPublicFolder(ctx: Context, url: String, fileName: String, tree: String?, onProg: (Float) -> Unit): Uri {
        val req = Request.Builder().url(url).header("User-Agent", "Ditch-Mornye/3.0").build()
        MornyeRepositoryManager.httpClient.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) error("FLAC server HTTP ${resp.code}")
            val body = resp.body ?: error("Empty FLAC stream")
            val len = body.contentLength()
            if (!tree.isNullOrBlank()) {
                val rootDoc = DocumentFile.fromTreeUri(ctx, Uri.parse(tree)) ?: error("Invalid public folder URI")
                rootDoc.findFile(fileName)?.delete()
                val doc = rootDoc.createFile("audio/flac", fileName) ?: error("Cannot create $fileName")
                ctx.contentResolver.openOutputStream(doc.uri, "w")!!.use { out -> copyWithProgress(body.byteStream(), out, len, onProg) }
                return doc.uri
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val cv = ContentValues().apply {
                    put(MediaStore.Audio.Media.DISPLAY_NAME, fileName)
                    put(MediaStore.Audio.Media.MIME_TYPE, "audio/flac")
                    put(MediaStore.Audio.Media.RELATIVE_PATH, "${Environment.DIRECTORY_MUSIC}/$DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR")
                    put(MediaStore.Audio.Media.IS_PENDING, 1)
                }
                val u = ctx.contentResolver.insert(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, cv) ?: error("MediaStore insert failed")
                ctx.contentResolver.openOutputStream(u, "w")!!.use { out -> copyWithProgress(body.byteStream(), out, len, onProg) }
                ctx.contentResolver.update(u, ContentValues().apply { put(MediaStore.Audio.Media.IS_PENDING, 0) }, null, null)
                return u
            }
            @Suppress("DEPRECATION")
            val f = File(File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC), DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR).apply { mkdirs() }, fileName)
            FileOutputStream(f).use { out -> copyWithProgress(body.byteStream(), out, len, onProg) }
            MediaScannerConnection.scanFile(ctx, arrayOf(f.absolutePath), arrayOf("audio/flac"), null)
            return Uri.fromFile(f)
        }
    }

    private fun copyWithProgress(input: java.io.InputStream, out: java.io.OutputStream, total: Long, onProg: (Float) -> Unit) {
        val buf = ByteArray(32768); var copied = 0L; var last = 0L
        while (true) {
            val n = input.read(buf); if (n <= 0) break
            out.write(buf, 0, n); copied += n
            val now = System.currentTimeMillis()
            if (total > 0 && now - last > 120) { onProg((copied.toFloat() / total).coerceIn(0f, 1f)); last = now }
        }
        out.flush(); onProg(1f)
    }
}
val LocalMornyeDownloader = staticCompositionLocalOf { MornyeLosslessDownloader }
"""


def inject_download_flac_into_all_menus(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    """
    Add `Download FLAC Version` directly underneath Meld's standard Download option
    in ALL song, album, playlist, and player menus under `ui/menu/`.
    """
    menu_dir = base_kt / "ui/menu"
    if not menu_dir.exists():
        return
    dl_anchor_re = re.compile(
        r"((?:ListMenuItem|GridMenuItem)\s*\(\s*icon\s*=\s*R\.drawable\.download\b.*?\n[ \t]*\))",
        flags=re.DOTALL,
    )
    for menu_file in sorted(menu_dir.rglob("*.kt")):
        src = menu_file.read_text(encoding="utf-8")
        if "Download FLAC Version" in src or not dl_anchor_re.search(src):
            continue
        src = ensure_imports(src, ("com.metrolist.music.ditch.mornye.MornyeLosslessDownloader",), "DITCH_FLAC_MENU_IMP")
        # Determine best track/collection expression in scope
        if "songs" in src and ("album" in menu_file.name.lower() or "playlist" in menu_file.name.lower()):
            action_code = (
                'songs.forEach { s -> MornyeLosslessDownloader.enqueueDownload(context, s.id, s.title, s.artists.joinToString(", ") { it.name }, null, false) }; '
                'android.widget.Toast.makeText(context, "Queued ${songs.size} FLAC track(s) in Mornye", android.widget.Toast.LENGTH_SHORT).show()'
            )
        elif "song.song" in src:
            action_code = 'MornyeLosslessDownloader.enqueueDownload(context, song.song.id, song.song.title, song.artists.joinToString(", ") { it.name }, song.album?.title)'
        elif "mediaMetadata" in src:
            action_code = 'mediaMetadata?.let { m -> MornyeLosslessDownloader.enqueueDownload(context, m.id, m.title, m.artists.joinToString(", ") { it.name }, m.album?.title) }'
        else:
            action_code = 'MornyeLosslessDownloader.enqueueDownload(context, song.id, song.title, song.artists.joinToString(", ") { it.name }, song.album?.name)'

        flac_item = (
            '\n                    ListMenuItem(\n'
            '                        icon = R.drawable.ic_ditch_download_flac,\n'
            '                        title = "Download FLAC Version",\n'
            '                    ) {\n'
            '                        onDismiss()\n'
            f'                        {action_code}\n'
            '                    }'
        )
        new_src = dl_anchor_re.sub(r"\1" + flac_item, src, count=1)
        write_text(menu_file, new_src, dry_run, stats)


# ---------------------------------------------------------------------------
# 3. Deep PixelPlayer (.zip + SQLite .db) & M3U Importer + Visibility Scope
# ---------------------------------------------------------------------------

DEEP_PIXELPLAYER_IMPORTER_KT = r"""package com.metrolist.music.ditch.pixelplayer

import android.content.ContentUris
import android.content.Context
import android.database.sqlite.SQLiteDatabase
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
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import timber.log.Timber
import java.io.BufferedInputStream
import java.io.File
import java.nio.charset.StandardCharsets
import java.util.UUID
import java.util.zip.ZipInputStream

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
            val allLocal = scanAllDeviceAudio(context)
            val bytes = context.contentResolver.openInputStream(uri)?.use { BufferedInputStream(it).readBytes() } ?: error("Cannot open file")

            val rawPlaylists = when {
                (bytes.size >= 4 && bytes[0] == 0x50.toByte() && bytes[1] == 0x4B.toByte()) || fileName.endsWith(".zip", true) -> parseZipWithSqlite(context, bytes, fileName)
                fileName.endsWith(".db", true) || fileName.endsWith(".sqlite", true) -> parseSqliteBytes(context, bytes, fileName)
                fileName.endsWith(".m3u", true) || fileName.endsWith(".m3u8", true) -> listOf(Triple(fileName.substringBeforeLast('.'), "M3U", parseM3u(bytes.toString(StandardCharsets.UTF_8))))
                else -> {
                    val txt = bytes.toString(StandardCharsets.UTF_8).trim()
                    if (txt.startsWith("{") || txt.startsWith("[")) parseJson(txt, fileName)
                    else listOf(Triple(fileName.substringBeforeLast('.'), "Playlist", parseM3u(txt)))
                }
            }

            val now = System.currentTimeMillis()
            val scopePrefs = context.getSharedPreferences("ditch_playlist_scopes", Context.MODE_PRIVATE).edit()
            val resolved = rawPlaylists.filter { it.third.isNotEmpty() }.map { (plName, fmt, trs) ->
                val pid = "px_${UUID.randomUUID().toString().take(8)}"
                scopePrefs.putString(pid, scope.code)
                ImportedPixelPlaylist(pid, plName.ifBlank { "PixelPlayer Playlist" }, fmt, scope, now, trs.map { matchLocal(it, allLocal) })
            }
            if (resolved.isEmpty()) error("No playlists or tracks found in $fileName")

            if (database != null) {
                resolved.forEach { pl ->
                    val matched = pl.tracks.filter { !it.matchedLocalUri.isNullOrBlank() }
                    if (matched.isNotEmpty()) {
                        runCatching {
                            val entity = PlaylistEntity(name = pl.name)
                            scopePrefs.putString(entity.id, scope.code)
                            database.query {
                                insert(entity)
                                matched.forEachIndexed { pos, tr ->
                                    val sid = tr.matchedLocalUri!!
                                    insert(SongEntity(id = sid, title = tr.title))
                                    insert(PlaylistSongMap(songId = sid, playlistId = entity.id, position = pos))
                                }
                            }
                        }.onFailure { Timber.tag("PixelPlayerImport").w(it, "Room insert note") }
                    }
                }
            }
            scopePrefs.apply()
            saveStored(context, resolved + getImportedPlaylists(context))
            PixelPlayerImportResult(resolved, resolved.sumOf { it.tracks.size }, resolved.sumOf { it.matchedCount })
        }
    }

    private fun parseZipWithSqlite(ctx: Context, bytes: ByteArray, fallback: String): List<Triple<String, String, List<ImportedPixelTrack>>> {
        val out = mutableListOf<Triple<String, String, List<ImportedPixelTrack>>>()
        ZipInputStream(bytes.inputStream()).use { zis ->
            var e = zis.nextEntry
            while (e != null) {
                if (!e.isDirectory) {
                    val nm = e.name.substringAfterLast('/')
                    when {
                        nm.endsWith(".db", true) || nm.endsWith(".sqlite", true) -> out.addAll(parseSqliteBytes(ctx, zis.readBytes(), nm))
                        nm.endsWith(".json", true) -> {
                            val t = zis.readBytes().toString(StandardCharsets.UTF_8).trim()
                            if (t.startsWith("{") || t.startsWith("[")) out.addAll(parseJson(t, nm))
                        }
                        nm.endsWith(".m3u", true) || nm.endsWith(".m3u8", true) -> {
                            val tr = parseM3u(zis.readBytes().toString(StandardCharsets.UTF_8))
                            if (tr.isNotEmpty()) out.add(Triple(nm.substringBeforeLast('.').ifBlank { fallback }, "PixelPlayer ZIP", tr))
                        }
                    }
                }
                zis.closeEntry(); e = zis.nextEntry
            }
        }
        return out
    }

    private fun parseSqliteBytes(ctx: Context, dbBytes: ByteArray, label: String): List<Triple<String, String, List<ImportedPixelTrack>>> {
        val tmp = File(ctx.cacheDir, "px_import_${UUID.randomUUID()}.db")
        return try {
            tmp.writeBytes(dbBytes)
            val db = SQLiteDatabase.openDatabase(tmp.absolutePath, null, SQLiteDatabase.OPEN_READONLY)
            db.use { sql ->
                val tables = mutableListOf<String>()
                sql.rawQuery("SELECT name FROM sqlite_master WHERE type='table'", null).use { c ->
                    while (c.moveToNext()) tables.add(c.getString(0))
                }
                val plTable = tables.firstOrNull { it.equals("playlists", true) || it.equals("playlist", true) }
                val songTable = tables.firstOrNull { it.equals("songs", true) || it.equals("tracks", true) }
                val mapTable = tables.firstOrNull { it.contains("playlist", true) && (it.contains("song", true) || it.contains("track", true) || it.contains("cross", true)) }

                val songsById = HashMap<String, ImportedPixelTrack>()
                if (songTable != null) {
                    sql.rawQuery("SELECT * FROM $songTable", null).use { c ->
                        val idIdx = c.getColumnIndex("id").takeIf { it >= 0 } ?: c.getColumnIndex("songId").takeIf { it >= 0 } ?: 0
                        val tIdx = c.getColumnIndex("title").takeIf { it >= 0 } ?: c.getColumnIndex("name")
                        val aIdx = c.getColumnIndex("artist").takeIf { it >= 0 } ?: c.getColumnIndex("artistName")
                        val albIdx = c.getColumnIndex("album").takeIf { it >= 0 } ?: c.getColumnIndex("albumName")
                        while (c.moveToNext() && tIdx >= 0) {
                            val sid = c.getString(idIdx).orEmpty()
                            val title = c.getString(tIdx).orEmpty()
                            val artist = if (aIdx >= 0) c.getString(aIdx).orEmpty() else ""
                            val album = if (albIdx >= 0) c.getString(albIdx).orEmpty() else ""
                            if (title.isNotBlank()) songsById[sid] = ImportedPixelTrack(sid, title, artist, album)
                        }
                    }
                }

                val out = mutableListOf<Triple<String, String, List<ImportedPixelTrack>>>()
                if (plTable != null && mapTable != null && songsById.isNotEmpty()) {
                    sql.rawQuery("SELECT * FROM $plTable", null).use { pc ->
                        val pidIdx = pc.getColumnIndex("id").takeIf { it >= 0 } ?: pc.getColumnIndex("playlistId").takeIf { it >= 0 } ?: 0
                        val pnmIdx = pc.getColumnIndex("name").takeIf { it >= 0 } ?: pc.getColumnIndex("title")
                        while (pc.moveToNext() && pnmIdx >= 0) {
                            val pid = pc.getString(pidIdx).orEmpty()
                            val pnm = pc.getString(pnmIdx).orEmpty().ifBlank { "PixelPlayer Playlist" }
                            val tracks = mutableListOf<ImportedPixelTrack>()
                            sql.rawQuery("SELECT * FROM $mapTable", null).use { mc ->
                                val mpIdx = mc.getColumnIndex("playlistId").takeIf { it >= 0 } ?: mc.getColumnIndex("playlist_id")
                                val msIdx = mc.getColumnIndex("songId").takeIf { it >= 0 } ?: mc.getColumnIndex("song_id").takeIf { it >= 0 } ?: mc.getColumnIndex("trackId")
                                while (mc.moveToNext() && mpIdx >= 0 && msIdx >= 0) {
                                    if (mc.getString(mpIdx) == pid) songsById[mc.getString(msIdx)]?.let(tracks::add)
                                }
                            }
                            if (tracks.isNotEmpty()) out.add(Triple(pnm, "PixelPlayer SQLite DB", tracks))
                        }
                    }
                }
                if (out.isEmpty() && songsById.isNotEmpty()) {
                    out.add(Triple(label.substringBeforeLast('.'), "PixelPlayer SQLite Library", songsById.values.toList()))
                }
                out
            }
        } finally { runCatching { tmp.delete() } }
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

    private fun parseJson(text: String, fallback: String): List<Triple<String, String, List<ImportedPixelTrack>>> {
        val out = mutableListOf<Triple<String, String, List<ImportedPixelTrack>>>()
        if (text.startsWith("[")) {
            val tr = extractTracks(JSONArray(text), emptyMap())
            if (tr.isNotEmpty()) out.add(Triple(fallback.substringBeforeLast('.'), "PixelPlayer JSON", tr))
            return out
        }
        val root = JSONObject(text)
        val songMap = HashMap<String, ImportedPixelTrack>()
        (root.optJSONArray("songs") ?: root.optJSONArray("tracks"))?.let { arr -> extractTracks(arr, emptyMap()).forEach { songMap[it.id] = it } }
        val pls = root.optJSONArray("playlists") ?: root.optJSONArray("localPlaylists") ?: root.optJSONArray("customPlaylists")
        if (pls != null) {
            for (i in 0 until pls.length()) {
                val o = pls.optJSONObject(i) ?: continue
                val nm = o.optString("name").ifBlank { o.optString("title").ifBlank { "Playlist ${i + 1}" } }
                val arr = o.optJSONArray("songs") ?: o.optJSONArray("tracks") ?: o.optJSONArray("songIds") ?: o.optJSONArray("items") ?: JSONArray()
                val tr = extractTracks(arr, songMap)
                if (tr.isNotEmpty()) out.add(Triple(nm, "PixelPlayer JSON", tr))
            }
        }
        if (out.isEmpty() && songMap.isNotEmpty()) out.add(Triple(fallback.substringBeforeLast('.'), "PixelPlayer Songs", songMap.values.toList()))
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
        val nt = MornyeDuplicateFilter.normalizeKey(tr.title); val na = MornyeDuplicateFilter.normalizeKey(tr.artist)
        val nc = MornyeDuplicateFilter.normalizeKey("${tr.artist} ${tr.title}")
        val m = entries.firstOrNull { e ->
            val fn = MornyeDuplicateFilter.normalizeKey(e.displayName); val et = MornyeDuplicateFilter.normalizeKey(e.titleTag); val ea = MornyeDuplicateFilter.normalizeKey(e.artistTag)
            (nc.length >= 5 && fn == nc) || (nt.length >= 3 && et == nt && (na.isBlank() || ea.contains(na))) || (nt.length >= 4 && fn.contains(nt) && (na.length < 3 || fn.contains(na)))
        }
        return if (m != null) tr.copy(matchedLocalUri = m.uri.toString(), matchedFileName = m.displayName) else tr
    }

    private fun queryName(ctx: Context, uri: Uri): String {
        var n = uri.lastPathSegment?.substringAfterLast('/') ?: "backup.zip"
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


def patch_pixelplayer_ui_storage_and_eq(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # 1. Add Visibility Scope Selector (`Offline Only` | `Online Only` | `Both`) before PixelPlayer import
    px_scr = base_kt / "ui/screens/ditch/DitchPixelPlayerSettingsScreens.kt"
    if px_scr.exists():
        s = px_scr.read_text(encoding="utf-8")
        s = ensure_imports(s, ("com.metrolist.music.ditch.pixelplayer.DitchPlaylistVisibilityScope",), "DITCH_PX_SCOPE_IMP")
        if "selectedScope" not in s:
            s = s.replace(
                "var isImporting by remember { mutableStateOf(false) }",
                "var isImporting by remember { mutableStateOf(false) }\n    var selectedScope by remember { mutableStateOf(DitchPlaylistVisibilityScope.BOTH) }",
                1,
            )
            s = s.replace(
                "PixelPlayerImporter.importFromUri(context, uri, database)",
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
        write_text(px_scr, s, dry_run, stats)

    # 2. Add Storage Scan Mode (`Scan Whole Storage` vs `Scan Chosen Folders Only` + multi-folder picker) to DitchTwoTierStorageSection
    bar = base_kt / "ui/component/DitchOfflineModeBar.kt"
    if bar.exists():
        s = bar.read_text(encoding="utf-8")
        if "Scan Whole Storage" not in s:
            scan_block = (
                '\n            Spacer(Modifier.height(12.dp))\n'
                '            val scanPrefs = remember { context.getSharedPreferences("ditch_prefs", android.content.Context.MODE_PRIVATE) }\n'
                '            var wholeStorage by remember { mutableStateOf(scanPrefs.getBoolean("ditch_scan_whole_storage", false)) }\n'
                '            Text("Storage Scan Mode", color = primaryText, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)\n'
                '            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {\n'
                '                FilterChip(selected = wholeStorage, onClick = { wholeStorage = true; scanPrefs.edit().putBoolean("ditch_scan_whole_storage", true).apply() }, label = { Text("Scan Whole Storage") })\n'
                '                FilterChip(selected = !wholeStorage, onClick = { wholeStorage = false; scanPrefs.edit().putBoolean("ditch_scan_whole_storage", false).apply() }, label = { Text("Chosen Folders Only") })\n'
                '            }\n'
            )
            s = s.replace("            Spacer(modifier = Modifier.height(12.dp))\n\n            Row(\n                modifier = Modifier.fillMaxWidth(),", scan_block + "\n            Row(\n                modifier = Modifier.fillMaxWidth(),", 1)
            write_text(bar, s, dry_run, stats)

    # 3. Auto-attach Equalizer / BassBoost / Virtualizer to ExoPlayer audioSessionId whenever active
    eq_scr = base_kt / "ui/screens/ditch/DitchEqualizerScreen.kt"
    if eq_scr.exists():
        s = eq_scr.read_text(encoding="utf-8")
        s = s.replace(
            "LaunchedEffect(sessionId, enabled, gains, bassVal, virtVal) {",
            "DisposableEffect(playerConn, enabled, gains, bassVal, virtVal) {\n"
            "        val listener = object : androidx.media3.common.Player.Listener {\n"
            "            override fun onAudioSessionIdChanged(audioSessionId: Int) {\n"
            "                DitchAudioFxController.apply(audioSessionId, enabled, gains, bassVal, virtVal)\n"
            "            }\n"
            "        }\n"
            "        playerConn?.player?.addListener(listener)\n"
            "        onDispose { playerConn?.player?.removeListener(listener) }\n"
            "    }\n"
            "    LaunchedEffect(sessionId, enabled, gains, bassVal, virtVal) {",
            1,
        )
        write_text(eq_scr, s, dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="V3 Part 7b: Offline Playback Fix, Offline Lock, FLAC Menus, OkHttp Repos & PixelPlayer SQLite Importer.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    patch_offline_playback_and_lock(base_kt, args.dry_run, stats)
    write_text(base_kt / "ditch/mornye/MornyeExtensionRepository.kt", OKHTTP_MORNYE_ENGINE_KT, args.dry_run, stats)
    inject_download_flac_into_all_menus(base_kt, args.dry_run, stats)
    write_text(base_kt / "ditch/pixelplayer/PixelPlayerImporter.kt", DEEP_PIXELPLAYER_IMPORTER_KT, args.dry_run, stats)
    patch_pixelplayer_ui_storage_and_eq(base_kt, args.dry_run, stats)

    print(f"\nV3 Part 7b Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
