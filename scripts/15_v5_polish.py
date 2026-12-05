```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 15: V5 Polish
==================================================
Self-contained, idempotent Python 3 script designed to run right after
`14_fix_nav_ref.py` at the end of `.github/workflows/ditch.yml`.

Fixes & upgrades:
  1. Mornye GitHub Repo Resolution & Activation (Fixes `HTTP 404`):
     - Detects `https://github.com/<owner>/<repo>` URLs and automatically resolves
       raw manifests (`raw.githubusercontent.com/.../main|master/(manifest|index|repo).json`),
       extracting the real streaming API `baseUrl` / endpoints.
     - Supports direct API base URLs (Tidal / Qobuz / Subsonic / Mornye JSON).
     - Adds explicit Active/Enable switch, **Test & Sync**, and **Copy Error Log**
       (recording exact resolved request URL, HTTP status, and response snippet).
  2. Smooth 120Hz Mornye Expand/Collapse Transition for Glass Player:
     - GPU-accelerated `graphicsLayer` vertical slide + spring physics
       (`spring(dampingRatio = 0.82f, stiffness = 380f)`).
  3. Frosted Glass Spring Animation on `⋮` More Options Sheet + Sleep Timer:
     - Translucent glass card (`Color(0xFF1A1E26).copy(alpha = 0.84f)`) with
       luminous rim border & spring scale/fade expansion wrapping Meld's existing
       `PlayerMenu` items + a **Sleep Timer** crescent moon tile with duration
       picker (`15m`, `30m`, `45m`, `60m`, or custom minutes) & live countdown.
  4. Interactive Queue Sheet With Album Art, "Play Next" & Reordering:
     - Displays album artwork thumbnails (`AsyncImage`), title, artist, "Play Next",
       Move Up / Move Down (`player.moveMediaItem`), and Remove item controls.
  5. Landscape & Compact Floating Window Artwork Size Fix:
     - Constrains artwork to `minOf(maxHeight * 0.62f, 150.dp)` when in landscape
       or compact floating window (`maxHeight < 420.dp`).
"""
from __future__ import annotations

import argparse
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence

V5_VECTORS: Dict[str, str] = {
    "ic_ditch_bedtime": "M12.34,2.02C6.59,1.82 2,6.42 2,12c0,5.52 4.48,10 10,10 3.71,0 6.93,-2.02 8.66,-5.02 -7.51,-0.25 -12.09,-8.43 -8.32,-14.96z",
    "ic_ditch_arrow_up": "M7.41,15.41L12,10.83l4.59,4.58L18,14l-6,-6 -6,6z",
    "ic_ditch_arrow_down": "M7.41,8.59L12,13.17l4.59,-4.58L18,10l-6,6 -6,-6z",
    "ic_ditch_play_next": "M4,18l8.5,-6L4,6v12zM13,6v12l8.5,-6L13,6z",
    "ic_ditch_close": "M19,6.41L17.59,5 12,10.59 6.41,5 5,6.41 10.59,12 5,17.59 6.41,19 12,13.41 17.59,19 19,17.59 13.41,12z",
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


def find_matching_paren(src: str, open_idx: int) -> int:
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
    """Hoists `@file:` annotations above `package` and deduplicates all `import` lines."""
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


# ---------------------------------------------------------------------------
# 1. Mornye GitHub Repo Resolver + Diagnostic Error Log
# ---------------------------------------------------------------------------

MORNYE_REPO_V15_KT = r"""package com.metrolist.music.ditch.mornye

import android.content.Context
import androidx.datastore.preferences.core.edit
import com.metrolist.music.constants.MornyeDownloadFormat
import com.metrolist.music.constants.MornyeRepositoriesJsonKey
import com.metrolist.music.utils.dataStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import timber.log.Timber
import java.net.URLEncoder
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import java.util.concurrent.TimeUnit

data class MornyeExtensionRepo(
    val id: String,
    val name: String,
    val baseUrl: String,
    val manifestPath: String = "/manifest.json",
    val resolvedApiBaseUrl: String = "",
    val customHeaders: String = "",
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
    val resolvedApiUrl: String = "",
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

object MornyeRepositoryManager {

    val httpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(25, TimeUnit.SECONDS)
        .readTimeout(25, TimeUnit.SECONDS)
        .writeTimeout(25, TimeUnit.SECONDS)
        .followRedirects(true)
        .followSslRedirects(true)
        .build()

    private val _diagnosticLog = MutableStateFlow("")
    val diagnosticLog: StateFlow<String> = _diagnosticLog.asStateFlow()

    private val logBuffer = ArrayDeque<String>(24)

    fun appendDiagnostic(entry: String) {
        val ts = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
        synchronized(logBuffer) {
            if (logBuffer.size >= 20) logBuffer.removeFirst()
            logBuffer.addLast("[$ts] $entry")
            _diagnosticLog.value = logBuffer.joinToString("\n\n")
        }
    }

    fun clearDiagnosticLog() {
        synchronized(logBuffer) {
            logBuffer.clear()
            _diagnosticLog.value = ""
        }
    }

    fun observeRepositories(ctx: Context): Flow<List<MornyeExtensionRepo>> =
        ctx.dataStore.data.map { parse(it[MornyeRepositoriesJsonKey]) }

    suspend fun getRepositories(ctx: Context): List<MornyeExtensionRepo> =
        parse(ctx.dataStore.data.first()[MornyeRepositoriesJsonKey])

    suspend fun hasUsableRepository(ctx: Context): Boolean =
        getRepositories(ctx).any { isUsableRepo(it) }

    fun isUsableRepo(repo: MornyeExtensionRepo): Boolean {
        val u = repo.baseUrl.trim().lowercase()
        return repo.enabled &&
            (u.startsWith("http://") || u.startsWith("https://")) &&
            !u.contains("mornye.ditch.local")
    }

    suspend fun saveRepositories(ctx: Context, repos: List<MornyeExtensionRepo>) {
        val arr = JSONArray()
        repos.forEachIndexed { i, r ->
            arr.put(
                JSONObject()
                    .put("id", r.id)
                    .put("name", r.name)
                    .put("baseUrl", r.baseUrl)
                    .put("manifestPath", r.manifestPath)
                    .put("resolvedApiBaseUrl", r.resolvedApiBaseUrl)
                    .put("customHeaders", r.customHeaders)
                    .put("enabled", r.enabled)
                    .put("priority", i)
                    .put("supportsHiRes24Bit", r.supportsHiRes24Bit)
                    .put("lastStatus", r.lastStatus),
            )
        }
        ctx.dataStore.edit { it[MornyeRepositoriesJsonKey] = arr.toString() }
    }

    suspend fun addRepository(
        ctx: Context,
        name: String,
        baseUrl: String,
        manifestPath: String = "/manifest.json",
        hiRes: Boolean = true,
        headers: String = "",
    ): MornyeExtensionRepo? {
        val clean = baseUrl.trim().trimEnd('/')
        if (!clean.startsWith("http://") && !clean.startsWith("https://")) return null
        val cur = getRepositories(ctx)
            .filterNot { it.baseUrl.contains("mornye.ditch.local", ignoreCase = true) }
            .toMutableList()
        val label = name.trim().ifBlank {
            clean.removePrefix("https://").removePrefix("http://").substringBefore('/')
        }
        val repo = MornyeExtensionRepo(
            id = "repo_${UUID.randomUUID().toString().take(8)}",
            name = label,
            baseUrl = clean,
            manifestPath = manifestPath.trim().ifBlank { "/manifest.json" },
            resolvedApiBaseUrl = "",
            customHeaders = headers.trim(),
            enabled = true,
            priority = cur.size,
            supportsHiRes24Bit = hiRes,
            lastStatus = "Syncing...",
        )
        cur.add(repo)
        saveRepositories(ctx, cur)
        val health = testAndSyncRepository(ctx, repo)
        return repo.copy(
            resolvedApiBaseUrl = health.resolvedApiUrl,
            lastStatus = health.statusMessage,
        )
    }

    suspend fun toggleRepository(ctx: Context, id: String, enabled: Boolean) =
        saveRepositories(ctx, getRepositories(ctx).map { if (it.id == id) it.copy(enabled = enabled) else it })

    suspend fun removeRepository(ctx: Context, id: String) =
        saveRepositories(ctx, getRepositories(ctx).filterNot { it.id == id })

    suspend fun updateRepositoryStatus(ctx: Context, id: String, status: String, resolvedApiUrl: String? = null) =
        saveRepositories(
            ctx,
            getRepositories(ctx).map {
                if (it.id == id) {
                    it.copy(
                        lastStatus = status,
                        resolvedApiBaseUrl = resolvedApiUrl ?: it.resolvedApiBaseUrl,
                    )
                } else it
            },
        )

    private fun Request.Builder.applyMornyeHeaders(rawHeaders: String): Request.Builder {
        header("User-Agent", "Ditch-Mornye/1.5 (Android; OkHttp)")
        header("Accept", "application/json, audio/flac, */*")
        rawHeaders.lines().forEach { line ->
            val idx = line.indexOf(':')
            if (idx > 0) {
                val k = line.substring(0, idx).trim()
                val v = line.substring(idx + 1).trim()
                if (k.isNotBlank() && v.isNotBlank()) header(k, v)
            }
        }
        return this
    }

    private fun isGitHubHtmlUrl(url: String): Boolean {
        val low = url.lowercase()
        return (low.startsWith("https://github.com/") || low.startsWith("http://github.com/")) &&
            !low.contains("raw.githubusercontent.com")
    }

    private fun buildGitHubRawManifestCandidates(url: String, manifestPath: String): List<String> {
        val clean = url.trim().trimEnd('/')
        val path = clean
            .removePrefix("https://github.com/")
            .removePrefix("http://github.com/")
            .trim('/')
        val parts = path.split('/').filter { it.isNotBlank() }
        if (parts.size < 2) return emptyList()
        val owner = parts[0]
        val repo = parts[1].removeSuffix(".git")

        // Handle direct blob URL: github.com/owner/repo/blob/branch/path/to/file.json
        if (parts.size >= 5 && parts[2] == "blob") {
            val branch = parts[3]
            val filePath = parts.drop(4).joinToString("/")
            return listOf("https://raw.githubusercontent.com/$owner/$repo/$branch/$filePath")
        }

        // Handle tree URL: github.com/owner/repo/tree/branch/subdir
        val branches = if (parts.size >= 4 && parts[2] == "tree") {
            listOf(parts[3], "main", "master").distinct()
        } else {
            listOf("main", "master")
        }
        val subDir = if (parts.size >= 5 && parts[2] == "tree") {
            parts.drop(4).joinToString("/") + "/"
        } else {
            ""
        }

        val customFile = manifestPath.trim().trimStart('/')
        val fileNames = buildList {
            if (customFile.isNotBlank()) add(customFile)
            add("manifest.json")
            add("index.json")
            add("repo.json")
            add("extensions.json")
        }.distinct()

        return buildList {
            for (b in branches) {
                for (f in fileNames) {
                    add("https://raw.githubusercontent.com/$owner/$repo/$b/$subDir$f")
                }
            }
        }
    }

    private fun extractApiBaseUrlFromManifest(rawJson: String): String? = runCatching {
        val trimmed = rawJson.trim()
        if (trimmed.startsWith("[")) {
            val arr = JSONArray(trimmed)
            for (i in 0 until arr.length()) {
                arr.optJSONObject(i)?.let { extractApiFromObject(it) }?.let { return@runCatching it }
            }
            return@runCatching null
        }
        val root = JSONObject(trimmed)
        extractApiFromObject(root)?.let { return@runCatching it }
        for (arrayKey in listOf("extensions", "sources", "servers", "apis", "repositories", "items", "providers")) {
            val arr = root.optJSONArray(arrayKey) ?: continue
            for (i in 0 until arr.length()) {
                val elem = arr.opt(i)
                when (elem) {
                    is JSONObject -> extractApiFromObject(elem)?.let { return@runCatching it }
                    is String -> if (elem.startsWith("http://") || elem.startsWith("https://")) {
                        if (!isGitHubHtmlUrl(elem)) return@runCatching elem.trimEnd('/')
                    }
                }
            }
        }
        null
    }.getOrNull()

    private fun extractApiFromObject(o: JSONObject): String? {
        for (k in listOf("apiBaseUrl", "apiUrl", "baseUrl", "serverUrl", "endpoint", "streamBaseUrl", "hifiApi", "url")) {
            val v = o.optString(k).trim()
            if ((v.startsWith("http://") || v.startsWith("https://")) && !isGitHubHtmlUrl(v) && !v.endsWith(".json", true)) {
                return v.trimEnd('/')
            }
        }
        o.optJSONObject("endpoints")?.let { ep ->
            for (k in listOf("base", "api", "search", "resolve", "stream", "track")) {
                val v = ep.optString(k).trim()
                if ((v.startsWith("http://") || v.startsWith("https://")) && !isGitHubHtmlUrl(v)) {
                    return v.trimEnd('/')
                }
            }
        }
        return null
    }

    suspend fun testAndSyncRepository(ctx: Context, repo: MornyeExtensionRepo): MornyeRepoHealthResult {
        val res = testRepositoryConnection(repo)
        updateRepositoryStatus(ctx, repo.id, res.statusMessage, res.resolvedApiUrl.ifBlank { null })
        return res
    }

    suspend fun testRepositoryConnection(repo: MornyeExtensionRepo): MornyeRepoHealthResult = withContext(Dispatchers.IO) {
        val t0 = System.currentTimeMillis()
        val probeUrls = when {
            isGitHubHtmlUrl(repo.baseUrl) -> buildGitHubRawManifestCandidates(repo.baseUrl, repo.manifestPath)
            repo.baseUrl.endsWith(".json", true) -> listOf(repo.baseUrl)
            else -> listOf(joinUrl(repo.baseUrl, repo.manifestPath), repo.baseUrl).distinct()
        }

        var lastCode = -1
        var lastSnippet = ""
        var lastUrl = probeUrls.firstOrNull() ?: repo.baseUrl

        for (url in probeUrls) {
            lastUrl = url
            try {
                val req = Request.Builder().url(url).applyMornyeHeaders(repo.customHeaders).build()
                httpClient.newCall(req).execute().use { resp ->
                    val dt = System.currentTimeMillis() - t0
                    lastCode = resp.code
                    val body = resp.body?.string().orEmpty()
                    lastSnippet = body.take(260).replace("\n", " ")
                    if (resp.isSuccessful) {
                        val extractedApi = extractApiBaseUrlFromManifest(body).orEmpty()
                        val effectiveApi = when {
                            extractedApi.isNotBlank() -> extractedApi
                            !isGitHubHtmlUrl(repo.baseUrl) && !repo.baseUrl.endsWith(".json", true) -> repo.baseUrl.trimEnd('/')
                            else -> ""
                        }
                        val schema = when {
                            body.contains("tidal", true) -> "Tidal HiFi"
                            body.contains("qobuz", true) -> "Qobuz Studio"
                            body.contains("subsonic", true) -> "Subsonic FLAC"
                            body.contains("deezer", true) -> "Deezer FLAC"
                            else -> "Mornye JSON"
                        }
                        val note = if (effectiveApi.isNotBlank()) {
                            "Online ($schema • HTTP ${resp.code} • ${dt}ms)\nAPI: $effectiveApi"
                        } else if (isGitHubHtmlUrl(repo.baseUrl)) {
                            "Manifest OK (HTTP ${resp.code}), no streaming API baseUrl found in JSON"
                        } else {
                            "Online ($schema • HTTP ${resp.code} • ${dt}ms)"
                        }
                        appendDiagnostic("SYNC OK [${repo.name}] -> $url (HTTP ${resp.code}) | API=${effectiveApi.ifBlank { "none" }}")
                        return@withContext MornyeRepoHealthResult(true, dt, resp.code, note, effectiveApi)
                    } else {
                        appendDiagnostic("SYNC FAIL [${repo.name}] -> $url | HTTP ${resp.code} | $lastSnippet")
                    }
                }
            } catch (e: Exception) {
                lastSnippet = e.message?.take(120) ?: "Network error"
                appendDiagnostic("SYNC ERR [${repo.name}] -> $url | $lastSnippet")
            }
        }

        val dt = System.currentTimeMillis() - t0
        val msg = if (lastCode > 0) "HTTP $lastCode on $lastUrl" else "Unreachable: $lastSnippet"
        MornyeRepoHealthResult(false, dt, lastCode, msg, "")
    }

    suspend fun resolveLosslessStream(
        ctx: Context,
        trackId: String,
        title: String,
        artist: String,
        album: String?,
        fmt: MornyeDownloadFormat,
        maxSr: Int,
    ): Result<MornyeResolvedStream> = withContext(Dispatchers.IO) {
        val enabled = getRepositories(ctx).filter(::isUsableRepo).sortedBy { it.priority }
        if (enabled.isEmpty()) {
            return@withContext Result.failure(IllegalStateException("NO_MORNYE_REPO"))
        }
        val ordered = if (fmt == MornyeDownloadFormat.FLAC_24_BIT) {
            enabled.sortedByDescending { it.supportsHiRes24Bit }
        } else {
            enabled
        }

        val errors = mutableListOf<String>()
        for (repo in ordered) {
            var effectiveRepo = repo
            // Auto-sync GitHub / manifest JSON repos if API base URL hasn't been extracted yet
            if ((isGitHubHtmlUrl(repo.baseUrl) || repo.baseUrl.endsWith(".json", true)) && repo.resolvedApiBaseUrl.isBlank()) {
                val synced = testAndSyncRepository(ctx, repo)
                effectiveRepo = repo.copy(resolvedApiBaseUrl = synced.resolvedApiUrl)
            }
            val res = querySingleRepository(effectiveRepo, trackId, title, artist, album, fmt, maxSr)
            if (res.isSuccess) return@withContext res
            errors.add("${repo.name}: ${res.exceptionOrNull()?.message ?: "no match"}")
        }
        Result.failure(IllegalStateException(errors.joinToString(" | ").ifBlank { "No lossless FLAC match found." }))
    }

    private fun querySingleRepository(
        repo: MornyeExtensionRepo,
        id: String,
        title: String,
        artist: String,
        album: String?,
        fmt: MornyeDownloadFormat,
        maxSr: Int,
    ): Result<MornyeResolvedStream> {
        val apiBase = repo.resolvedApiBaseUrl.trim().trimEnd('/').ifBlank {
            if (isGitHubHtmlUrl(repo.baseUrl)) {
                appendDiagnostic("RESOLVE SKIP [${repo.name}] -> GitHub HTML URL has no resolved API baseUrl in manifest.json/index.json")
                return Result.failure(IllegalStateException("GitHub repo manifest has no streaming API baseUrl"))
            }
            repo.baseUrl.trim().trimEnd('/')
        }

        val enc = { s: String -> URLEncoder.encode(s, "UTF-8") }
        val qStr = if (artist.isNotBlank()) "$artist $title" else title

        val endpoints = buildList {
            if (apiBase.contains("?s=") || apiBase.contains("?q=")) {
                add("$apiBase${enc(qStr)}")
            } else if (apiBase.endsWith(".json", true)) {
                add(apiBase)
            } else {
                add(joinUrl(apiBase, "/api/v1/resolve?id=${enc(id)}&title=${enc(title)}&artist=${enc(artist)}&format=${enc(fmt.wireFormatCode)}&maxSampleRate=$maxSr"))
                add(joinUrl(apiBase, "/search/?s=${enc(qStr)}&quality=HI_RES_LOSSLESS"))
                add(joinUrl(apiBase, "/search?q=${enc(qStr)}&format=flac"))
                add(joinUrl(apiBase, "/track/?id=${enc(id)}&quality=LOSSLESS"))
                add(joinUrl(apiBase, "/stream?id=${enc(id)}&title=${enc(title)}&artist=${enc(artist)}&format=flac"))
                add(joinUrl(apiBase, "/rest/search3.view?query=${enc(qStr)}&f=json"))
            }
        }

        var lastReason = "No matching endpoint"
        for (url in endpoints) {
            try {
                val req = Request.Builder().url(url).applyMornyeHeaders(repo.customHeaders).build()
                httpClient.newCall(req).execute().use { resp ->
                    val snippet = if (!resp.isSuccessful) resp.body?.string().orEmpty().take(240).replace("\n", " ") else ""
                    if (!resp.isSuccessful) {
                        lastReason = "HTTP ${resp.code}"
                        appendDiagnostic("RESOLVE FAIL [${repo.name}] -> $url | HTTP ${resp.code} | $snippet")
                        return@use
                    }
                    val contentType = resp.header("Content-Type").orEmpty().lowercase()
                    if (contentType.contains("audio/flac") || contentType.contains("audio/x-flac")) {
                        appendDiagnostic("RESOLVE OK [${repo.name}] -> Direct FLAC $url")
                        return Result.success(
                            MornyeResolvedStream(url, repo.name, fmt, fmt.preferredBitDepth, 44100, "flac", safeFileName(artist, title)),
                        )
                    }
                    val raw = resp.body?.string().orEmpty()
                    val streamUrl = extractStreamUrl(raw, title, artist)
                    if (streamUrl.isNullOrBlank()) {
                        lastReason = "No FLAC URL in JSON"
                        appendDiagnostic("RESOLVE EMPTY [${repo.name}] -> $url | HTTP ${resp.code} | ${raw.take(220).replace("\n", " ")}")
                        return@use
                    }
                    val json = runCatching { JSONObject(raw) }.getOrNull()
                    val bd = json?.optInt("bitDepth", fmt.preferredBitDepth) ?: fmt.preferredBitDepth
                    val sr = json?.optInt("sampleRate", if (bd >= 24) 96000 else 44100) ?: 44100
                    appendDiagnostic("RESOLVE OK [${repo.name}] -> $url -> FLAC=$streamUrl")
                    return Result.success(
                        MornyeResolvedStream(streamUrl, repo.name, fmt, bd, sr, "flac", safeFileName(artist, title)),
                    )
                }
            } catch (e: Exception) {
                Timber.tag("MornyeRepo").w(e, "Endpoint failed: %s", url)
                lastReason = e.message?.take(60) ?: "Network error"
                appendDiagnostic("RESOLVE ERR [${repo.name}] -> $url | $lastReason")
            }
        }
        return Result.failure(IllegalStateException(lastReason))
    }

    private fun extractStreamUrl(rawJson: String, title: String, artist: String): String? = runCatching {
        val trimmed = rawJson.trim()
        if (trimmed.startsWith("[")) {
            return bestMatchFromArray(JSONArray(trimmed), title, artist)
        }
        val root = JSONObject(trimmed)
        extractDirectUrl(root)
            ?: root.optJSONObject("data")?.let(::extractDirectUrl)
            ?: root.optJSONObject("track")?.let(::extractDirectUrl)
            ?: root.optJSONObject("subsonic-response")?.optJSONObject("searchResult3")?.optJSONArray("song")?.let { bestMatchFromArray(it, title, artist) }
            ?: root.optJSONArray("items")?.let { bestMatchFromArray(it, title, artist) }
            ?: root.optJSONArray("tracks")?.let { bestMatchFromArray(it, title, artist) }
            ?: root.optJSONArray("results")?.let { bestMatchFromArray(it, title, artist) }
    }.getOrNull()

    private fun bestMatchFromArray(arr: JSONArray, title: String, artist: String): String? {
        val normTitle = title.lowercase().trim()
        var fallback: String? = null
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val u = extractDirectUrl(o) ?: continue
            if (fallback == null) fallback = u
            val itemTitle = o.optString("title", o.optString("name")).lowercase()
            if (normTitle.isNotBlank() && itemTitle.contains(normTitle)) return u
        }
        return fallback
    }

    private fun extractDirectUrl(o: JSONObject): String? {
        for (k in listOf("flacUrl", "downloadUrl", "streamUrl", "OriginalTrackUrl", "losslessUrl", "url", "manifestUrl")) {
            val v = o.optString(k)
            if ((v.startsWith("http://") || v.startsWith("https://")) && !isGitHubHtmlUrl(v)) return v
        }
        return null
    }

    fun safeFileName(artist: String, title: String): String {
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
                id = o.optString("id", "r$i"),
                name = o.optString("name", "Mornye Repo"),
                baseUrl = o.optString("baseUrl"),
                manifestPath = o.optString("manifestPath", "/manifest.json"),
                resolvedApiBaseUrl = o.optString("resolvedApiBaseUrl", ""),
                customHeaders = o.optString("customHeaders", ""),
                enabled = o.optBoolean("enabled", true),
                priority = o.optInt("priority", i),
                supportsHiRes24Bit = o.optBoolean("supportsHiRes24Bit", true),
                lastStatus = o.optString("lastStatus", "Ready"),
            )
        }
    }.getOrDefault(emptyList())
}
"""


# ---------------------------------------------------------------------------
# 2. Ditch Sleep Timer Manager (Paused cleanly via ExoPlayer on completion)
# ---------------------------------------------------------------------------

SLEEP_TIMER_KT = r"""package com.metrolist.music.ditch.playback

import com.metrolist.music.playback.PlayerConnection
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

object DitchSleepTimerManager {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var timerJob: Job? = null

    private val _remainingMs = MutableStateFlow(0L)
    val remainingMs: StateFlow<Long> = _remainingMs.asStateFlow()

    val isActive: Boolean get() = _remainingMs.value > 0L

    fun start(minutes: Int, playerConnection: PlayerConnection) {
        val totalMs = minutes.coerceIn(1, 360) * 60_000L
        timerJob?.cancel()
        _remainingMs.value = totalMs
        timerJob = scope.launch {
            var left = totalMs
            while (left > 0L) {
                delay(1_000L)
                left = (left - 1_000L).coerceAtLeast(0L)
                _remainingMs.value = left
            }
            runCatching { playerConnection.player.pause() }
            _remainingMs.value = 0L
        }
    }

    fun cancel() {
        timerJob?.cancel()
        timerJob = null
        _remainingMs.value = 0L
    }

    fun formatRemaining(ms: Long): String {
        val totalSec = (ms / 1000L).coerceAtLeast(0L)
        val mins = totalSec / 60L
        val secs = totalSec % 60L
        return "%d:%02d".format(mins, secs)
    }
}
"""


# ---------------------------------------------------------------------------
# 3. Upgraded Glass UI Experience:
#    - Frosted Glass Spring More Options Sheet (Meld PlayerMenu + Sleep Timer)
#    - Interactive Queue Sheet (Artwork, Play Next, Move Up/Down, Remove)
#    - Landscape & Compact Floating Window Artwork Size (`minOf(maxHeight * 0.62f, 150.dp)`)
# ---------------------------------------------------------------------------

def build_glass_ui_v15_kt(repo_root: Path) -> str:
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
            args_lines.append("navController = navController ?: return@Column,")
        if "playerBottomSheetState" in pm_sig:
            args_lines.append("playerBottomSheetState = playerBottomSheetState,")
        if "onShowDetailsDialog" in pm_sig:
            args_lines.append("onShowDetailsDialog = { showMoreOptionsGlass = false; showSignalSheet = true },")
        args_lines.append("onDismiss = { showMoreOptionsGlass = false },")
        embedded_player_menu = "PlayerMenu(\n                            " + "\n                            ".join(args_lines) + "\n                        )"
    else:
        embedded_player_menu = (
            'Text("Options", color = Color.White, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(8.dp))'
        )

    pc_file = repo_root / "app/src/main/kotlin/com/metrolist/music/playback/PlayerConnection.kt"
    pc_src = pc_file.read_text(encoding="utf-8", errors="ignore") if pc_file.exists() else ""
    like_action = "playerConnection.toggleLike()" if "fun toggleLike(" in pc_src else "db.query { dbSong?.song?.let { update(it.toggleLike()) } }"

    return r"""@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.metrolist.music.ui.ditch.glass

import android.content.Context
import android.content.res.Configuration
import android.widget.Toast
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.*
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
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
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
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
import androidx.compose.ui.text.input.KeyboardType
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
import com.metrolist.music.ditch.audio.DitchLiveAudioInspector
import com.metrolist.music.ditch.audio.LiveAudioQualityInfo
import com.metrolist.music.ditch.mornye.MornyeLosslessDownloader
import com.metrolist.music.ditch.pixelplayer.PixelPlayerImporter
import com.metrolist.music.ditch.playback.DitchSleepTimerManager
import com.metrolist.music.extensions.togglePlayPause
import com.metrolist.music.playback.PlayerConnection
import com.metrolist.music.ui.component.BottomSheetState
import com.metrolist.music.ui.component.LocalDitchOfflineMode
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
                            subtitle = "${pl.matchedCount}/${pl.tracks.size} matched",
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
    val config = LocalConfiguration.current
    val meta by playerConnection.mediaMetadata.collectAsStateWithLifecycle()
    val isPlaying by playerConnection.isEffectivelyPlaying.collectAsStateWithLifecycle()
    val shuffleEnabled by playerConnection.shuffleModeEnabled.collectAsStateWithLifecycle()
    val sleepRemainingMs by DitchSleepTimerManager.remainingMs.collectAsStateWithLifecycle()
    val song = meta ?: return

    val dbSong by remember(song.id) { db.song(song.id) }.collectAsStateWithLifecycle(null)
    val isLiked = dbSong?.song?.liked == true

    val (progressStyleRaw, setProgressStyleRaw) = rememberPreference(MornyeGlassProgressStyleKey, MornyeGlassProgressStyle.WAVY.name)
    val progressStyle = remember(progressStyleRaw) { MornyeGlassProgressStyle.fromStored(progressStyleRaw) }

    var showQueueSheet by remember { mutableStateOf(false) }
    var showLyricsSheet by remember { mutableStateOf(false) }
    var showSignalSheet by remember { mutableStateOf(false) }
    var showMoreOptionsGlass by remember { mutableStateOf(false) }
    var showSleepTimerPicker by remember { mutableStateOf(false) }
    var liveQuality by remember(song.id) { mutableStateOf<LiveAudioQualityInfo?>(null) }

    var posMs by remember(song.id) { mutableLongStateOf(0L) }
    var durMs by remember(song.id) { mutableLongStateOf(song.duration * 1000L) }

    LaunchedEffect(song.id, isPlaying) {
        liveQuality = DitchLiveAudioInspector.inspectCurrentTrack(ctx, playerConnection.player, song.id)
        while (true) {
            runCatching {
                posMs = playerConnection.player.currentPosition.coerceAtLeast(0L)
                val d = playerConnection.player.duration
                if (d > 0L) durMs = d
            }
            if (liveQuality == null || (liveQuality?.bitrateKbps == 0 && posMs > 1000L)) {
                liveQuality = DitchLiveAudioInspector.inspectCurrentTrack(ctx, playerConnection.player, song.id)
            }
            delay(300L)
        }
    }

    val artistStr = remember(song.artists) { song.artists.joinToString(", ") { it.name } }
    val progress = if (durMs > 0L) (posMs.toFloat() / durMs.toFloat()).coerceIn(0f, 1f) else 0f

    val qualityPillAccent = when {
        liveQuality?.isHiRes24 == true -> Color(0xFFFFD54F)
        liveQuality?.isLossless == true -> MornyeAccentBlue
        else -> Color(0xFFB0BEC5)
    }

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

        val isLandscape = config.orientation == Configuration.ORIENTATION_LANDSCAPE ||
            maxWidth > maxHeight ||
            maxHeight < 420.dp
        val compactArtSize = minOf(maxHeight * 0.62f, 150.dp).coerceAtLeast(88.dp)

        val topBarContent: @Composable () -> Unit = {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                MornyeGlassCirclePill(onClick = onCollapse, size = 40.dp) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_back), "Collapse", tint = Color.White, modifier = Modifier.size(20.dp))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = qualityPillAccent.copy(alpha = 0.18f),
                        border = BorderStroke(0.9.dp, qualityPillAccent.copy(alpha = 0.55f)),
                        modifier = Modifier.clip(RoundedCornerShape(12.dp)).clickable { showSignalSheet = true },
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Icon(painterResource(R.drawable.ic_ditch_waveform), null, tint = qualityPillAccent, modifier = Modifier.size(13.dp))
                            Text(
                                text = liveQuality?.pillLabel ?: "OPUS • 160k",
                                color = Color.White,
                                fontSize = 11.sp,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                    }

                    if (sleepRemainingMs > 0L) {
                        Surface(
                            shape = RoundedCornerShape(10.dp),
                            color = MornyeAccentBlue.copy(alpha = 0.24f),
                            modifier = Modifier.clickable { showSleepTimerPicker = true },
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 7.dp, vertical = 4.dp),
                                horizontalArrangement = Arrangement.spacedBy(4.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Icon(painterResource(R.drawable.ic_ditch_bedtime), null, tint = MornyeAccentBlue, modifier = Modifier.size(12.dp))
                                Text(DitchSleepTimerManager.formatRemaining(sleepRemainingMs), color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                            }
                        }
                    }

                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = Color.White.copy(alpha = 0.12f),
                        modifier = Modifier.clickable {
                            val next = MornyeGlassProgressStyle.entries[(progressStyle.ordinal + 1) % MornyeGlassProgressStyle.entries.size]
                            setProgressStyleRaw(next.name)
                        },
                    ) {
                        Text(progressStyle.label, color = Color.White, fontSize = 11.sp, modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp))
                    }
                }
                MornyeGlassCirclePill(
                    onClick = { showMoreOptionsGlass = true },
                    size = 40.dp,
                ) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_more_vert), "Options", tint = Color.White, modifier = Modifier.size(20.dp))
                }
            }
        }

        val titleAndHeartRow: @Composable (titleSize: TextUnit) -> Unit = { titleSize ->
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column(modifier = Modifier.weight(1f).padding(end = 12.dp)) {
                    MornyeEditorialHeader(text = song.title, fontSize = titleSize, maxLines = 1)
                    Spacer(Modifier.height(3.dp))
                    Text(
                        text = artistStr.ifBlank { "Ditch Lossless" },
                        color = Color.White.copy(alpha = 0.74f),
                        fontFamily = FontFamily.Serif,
                        fontSize = if (titleSize > 22.sp) 15.5.sp else 14.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                MornyeGlassCirclePill(
                    onClick = { __LIKE_ACTION__ },
                    size = 42.dp,
                ) {
                    Icon(
                        painter = painterResource(if (isLiked) R.drawable.ic_ditch_heart_filled else R.drawable.ic_ditch_heart_outline),
                        contentDescription = if (isLiked) "Unlike" else "Like",
                        tint = if (isLiked) Color(0xFFFF4D6D) else Color.White.copy(alpha = 0.88f),
                        modifier = Modifier.size(21.dp),
                    )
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
                Box(Modifier.weight(0.38f), contentAlignment = Alignment.Center) {
                    MornyeLiquidGlassSurface(
                        modifier = Modifier.size(compactArtSize).mornyeAlbumCoverMotion(isPlaying = isPlaying),
                        shape = RoundedCornerShape(20.dp),
                    ) {
                        AsyncImage(model = song.thumbnailUrl, contentDescription = song.title, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                    }
                }
                Column(Modifier.weight(0.62f).fillMaxHeight(), verticalArrangement = Arrangement.SpaceBetween) {
                    topBarContent()
                    Column {
                        titleAndHeartRow(20.sp)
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
                    titleAndHeartRow(25.sp)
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

        // Frosted Glass Spring-Animated More Options Sheet (Meld PlayerMenu + Sleep Timer)
        AnimatedVisibility(
            visible = showMoreOptionsGlass,
            enter = fadeIn(tween(180)) + scaleIn(
                initialScale = 0.92f,
                animationSpec = spring(dampingRatio = 0.78f, stiffness = 380f),
            ),
            exit = fadeOut(tween(140)) + scaleOut(targetScale = 0.94f),
            modifier = Modifier.fillMaxSize(),
        ) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color.Black.copy(alpha = 0.56f))
                    .clickable(onClick = { showMoreOptionsGlass = false }),
                contentAlignment = Alignment.BottomCenter,
            ) {
                Surface(
                    modifier = Modifier
                        .fillMaxWidth()
                        .navigationBarsPadding()
                        .padding(horizontal = 14.dp, vertical = 12.dp)
                        .heightIn(max = 520.dp)
                        .clickable(enabled = false) {},
                    shape = RoundedCornerShape(28.dp),
                    color = Color(0xFF1A1E26).copy(alpha = 0.84f),
                    border = BorderStroke(
                        width = 1.dp,
                        brush = Brush.linearGradient(
                            listOf(Color.White.copy(alpha = 0.36f), Color.White.copy(alpha = 0.08f)),
                        ),
                    ),
                ) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .verticalScroll(rememberScrollState())
                            .padding(vertical = 12.dp, horizontal = 10.dp),
                    ) {
                        // Sleep Timer Tile (Crescent Moon icon + live countdown)
                        Surface(
                            shape = RoundedCornerShape(18.dp),
                            color = if (sleepRemainingMs > 0L) MornyeAccentBlue.copy(alpha = 0.20f) else Color.White.copy(alpha = 0.08f),
                            border = BorderStroke(0.8.dp, Color.White.copy(alpha = 0.18f)),
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 6.dp, vertical = 4.dp)
                                .clip(RoundedCornerShape(18.dp))
                                .clickable {
                                    showMoreOptionsGlass = false
                                    showSleepTimerPicker = true
                                },
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                    Icon(painterResource(R.drawable.ic_ditch_bedtime), "Sleep Timer", tint = MornyeAccentBlue, modifier = Modifier.size(22.dp))
                                    Column {
                                        Text("Sleep Timer", color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
                                        Text(
                                            text = if (sleepRemainingMs > 0L) "Pausing in ${DitchSleepTimerManager.formatRemaining(sleepRemainingMs)}" else "Set automatic playback pause timer",
                                            color = Color.White.copy(alpha = 0.70f),
                                            fontSize = 12.sp,
                                        )
                                    }
                                }
                                if (sleepRemainingMs > 0L) {
                                    TextButton(onClick = { DitchSleepTimerManager.cancel() }) {
                                        Text("Cancel", color = Color(0xFFFF6B6B), fontSize = 12.sp)
                                    }
                                }
                            }
                        }

                        Spacer(Modifier.height(6.dp))
                        // Meld's exact native PlayerMenu items (zero invented fake items)
                        __EMBEDDED_PLAYER_MENU__
                    }
                }
            }
        }
    }

    // Frosted Glass Sleep Timer Duration Picker
    if (showSleepTimerPicker) {
        var customMinutesText by rememberSaveable { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showSleepTimerPicker = false },
            containerColor = Color(0xFF141922),
            titleContentColor = Color.White,
            textContentColor = Color.White.copy(alpha = 0.85f),
            title = {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Icon(painterResource(R.drawable.ic_ditch_bedtime), null, tint = MornyeAccentBlue, modifier = Modifier.size(22.dp))
                    Text("Sleep Timer", fontWeight = FontWeight.Bold)
                }
            },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (sleepRemainingMs > 0L) {
                        Text(
                            text = "Active countdown: ${DitchSleepTimerManager.formatRemaining(sleepRemainingMs)}",
                            color = MornyeAccentBlue,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf(15, 30, 45, 60).forEach { mins ->
                            OutlinedButton(
                                onClick = {
                                    DitchSleepTimerManager.start(mins, playerConnection)
                                    Toast.makeText(ctx, "Sleep timer set for $mins min", Toast.LENGTH_SHORT).show()
                                    showSleepTimerPicker = false
                                },
                                contentPadding = PaddingValues(horizontal = 6.dp, vertical = 8.dp),
                                shape = RoundedCornerShape(14.dp),
                                modifier = Modifier.weight(1f),
                            ) {
                                Text("${mins}m", color = Color.White, fontSize = 13.sp)
                            }
                        }
                    }
                    OutlinedTextField(
                        value = customMinutesText,
                        onValueChange = { customMinutesText = it.filter(Char::isDigit).take(3) },
                        label = { Text("Custom minutes") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                Button(
                    enabled = (customMinutesText.toIntOrNull() ?: 0) > 0,
                    onClick = {
                        val m = customMinutesText.toIntOrNull() ?: return@Button
                        DitchSleepTimerManager.start(m, playerConnection)
                        Toast.makeText(ctx, "Sleep timer set for $m min", Toast.LENGTH_SHORT).show()
                        showSleepTimerPicker = false
                    },
                ) { Text("Start") }
            },
            dismissButton = {
                Row {
                    if (sleepRemainingMs > 0L) {
                        TextButton(onClick = {
                            DitchSleepTimerManager.cancel()
                            showSleepTimerPicker = false
                        }) { Text("Turn Off", color = Color(0xFFFF6B6B)) }
                    }
                    TextButton(onClick = { showSleepTimerPicker = false }) { Text("Close") }
                }
            },
        )
    }

    if (showSignalSheet) {
        val info = liveQuality
        ModalBottomSheet(onDismissRequest = { showSignalSheet = false }, containerColor = Color(0xFF0D121B)) {
            Column(Modifier.fillMaxWidth().padding(horizontal = 22.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                MornyeEditorialHeader("Audio Signal & Codec Inspector", fontSize = 20.sp)
                Text(
                    text = if (info?.isHiRes24 == true) "Authentic 24-bit Lossless Hi-Res"
                    else if (info?.isLossless == true) "Authentic 16-bit Lossless Audio"
                    else "Lossy Compressed Stream (YouTube / Web)",
                    color = qualityPillAccent,
                    fontWeight = FontWeight.Bold,
                    fontSize = 14.sp,
                )
                SignalRow("Codec", info?.codecName ?: "OPUS")
                SignalRow("Container / MIME", info?.mimeType ?: "audio/opus")
                SignalRow("Bitrate", if ((info?.bitrateKbps ?: 0) > 0) "${info!!.bitrateKbps} kbps" else "Variable")
                SignalRow("Sample Rate", if ((info?.sampleRateHz ?: 0) > 0) String.format("%.1f kHz", info!!.sampleRateHz / 1000.0) else "48.0 kHz")
                SignalRow("Bit Depth", if ((info?.bitDepth ?: 0) > 0) "${info!!.bitDepth}-bit" else "N/A (Lossy)")
                SignalRow("Channels", "${info?.channels ?: 2} ch")
                Spacer(Modifier.height(16.dp))
            }
        }
    }

    // Interactive Queue Sheet: Album Art, Play Next, Move Up/Down, Remove
    if (showQueueSheet) {
        ModalBottomSheet(onDismissRequest = { showQueueSheet = false }, containerColor = Color(0xFF0E121A)) {
            val player = playerConnection.player
            var queueRev by remember { mutableIntStateOf(0) }
            val count = remember(song.id, queueRev) { player.mediaItemCount }
            val currentIdx = remember(song.id, queueRev) { player.currentMediaItemIndex }
            Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp)) {
                MornyeEditorialHeader("Up Next Queue ($count)", fontSize = 20.sp)
                Spacer(Modifier.height(10.dp))
                LazyColumn(Modifier.heightIn(max = 420.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(count, key = { i -> "${queueRev}_${i}_${runCatching { player.getMediaItemAt(i).mediaId }.getOrDefault("")}" }) { idx ->
                        val item = remember(idx, count, queueRev) {
                            runCatching { player.getMediaItemAt(idx) }.getOrNull()
                        } ?: return@items
                        val active = idx == currentIdx
                        val itemTitle = item.mediaMetadata.title?.toString().orEmpty().ifBlank { item.mediaId }
                        val itemArtist = item.mediaMetadata.artist?.toString().orEmpty()
                        val itemArt = item.mediaMetadata.artworkUri

                        MornyeLiquidGlassSurface(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(16.dp),
                            onClick = { player.seekTo(idx, 0L); player.play(); showQueueSheet = false },
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Box(
                                    modifier = Modifier
                                        .size(44.dp)
                                        .clip(RoundedCornerShape(10.dp))
                                        .background(Color.White.copy(alpha = 0.08f)),
                                    contentAlignment = Alignment.Center,
                                ) {
                                    if (itemArt != null) {
                                        AsyncImage(model = itemArt, contentDescription = itemTitle, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                                    } else {
                                        Icon(painterResource(R.drawable.ic_ditch_glass_library), null, tint = if (active) MornyeAccentBlue else Color.White.copy(alpha = 0.6f), modifier = Modifier.size(20.dp))
                                    }
                                }
                                Spacer(Modifier.width(10.dp))
                                Column(Modifier.weight(1f)) {
                                    Text(
                                        text = itemTitle,
                                        color = if (active) MornyeAccentBlue else Color.White,
                                        fontWeight = if (active) FontWeight.Bold else FontWeight.Medium,
                                        fontSize = 13.5.sp,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                    if (itemArtist.isNotBlank()) {
                                        Text(
                                            text = itemArtist,
                                            color = Color.White.copy(alpha = 0.65f),
                                            fontSize = 11.5.sp,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                    }
                                }
                                if (!active && idx != currentIdx + 1) {
                                    IconButton(
                                        onClick = {
                                            val target = if (idx < currentIdx) currentIdx else (currentIdx + 1).coerceAtMost(count - 1)
                                            runCatching { player.moveMediaItem(idx, target) }
                                            queueRev++
                                        },
                                        modifier = Modifier.size(32.dp),
                                    ) {
                                        Icon(painterResource(R.drawable.ic_ditch_play_next), "Play Next", tint = MornyeAccentBlue, modifier = Modifier.size(17.dp))
                                    }
                                }
                                if (idx > 0) {
                                    IconButton(
                                        onClick = {
                                            runCatching { player.moveMediaItem(idx, idx - 1) }
                                            queueRev++
                                        },
                                        modifier = Modifier.size(30.dp),
                                    ) {
                                        Icon(painterResource(R.drawable.ic_ditch_arrow_up), "Move Up", tint = Color.White.copy(alpha = 0.8f), modifier = Modifier.size(18.dp))
                                    }
                                }
                                if (idx < count - 1) {
                                    IconButton(
                                        onClick = {
                                            runCatching { player.moveMediaItem(idx, idx + 1) }
                                            queueRev++
                                        },
                                        modifier = Modifier.size(30.dp),
                                    ) {
                                        Icon(painterResource(R.drawable.ic_ditch_arrow_down), "Move Down", tint = Color.White.copy(alpha = 0.8f), modifier = Modifier.size(18.dp))
                                    }
                                }
                                if (!active && count > 1) {
                                    IconButton(
                                        onClick = {
                                            runCatching { player.removeMediaItem(idx) }
                                            queueRev++
                                        },
                                        modifier = Modifier.size(30.dp),
                                    ) {
                                        Icon(painterResource(R.drawable.ic_ditch_close), "Remove", tint = Color.White.copy(alpha = 0.55f), modifier = Modifier.size(16.dp))
                                    }
                                }
                            }
                        }
                    }
                }
                Spacer(Modifier.height(12.dp))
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

@Composable
private fun SignalRow(label: String, value: String) {
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
        Text(label, color = Color.White.copy(alpha = 0.65f), fontSize = 13.5.sp)
        Text(value, color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp)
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
""".replace("__MENU_IMPORT__", menu_import).replace("__EMBEDDED_PLAYER_MENU__", embedded_player_menu).replace("__LIKE_ACTION__", like_action)


# ---------------------------------------------------------------------------
# 4. Patch MainActivity (120Hz Spring Glass Player Transition) & Repo Screen
#    (Active Switch + Test & Sync + Copy Error Log)
# ---------------------------------------------------------------------------

def patch_main_and_repo_screens(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # A. MainActivity.kt: Smooth 120Hz GPU-accelerated spring vertical slide for Glass Player
    main_kt = base_kt / "MainActivity.kt"
    if main_kt.exists():
        s = main_kt.read_text(encoding="utf-8")
        ov_b, ov_e = "// >>> DITCH_FULL_GLASS_PLAYER_OVERLAY", "// <<< DITCH_FULL_GLASS_PLAYER_OVERLAY"
        smooth_overlay = "\n".join([
            f"                    {ov_b}",
            "                    val showGlassPlayer = isFullGlassUi && activePlayerConnection != null &&",
            "                        (playerBottomSheetState.isExpanded || playerBottomSheetState.progress > 0.08f)",
            "                    val glassSlideFraction by animateFloatAsState(",
            "                        targetValue = if (showGlassPlayer) 0f else 1f,",
            "                        animationSpec = spring(dampingRatio = 0.82f, stiffness = 380f),",
            '                        label = "mornyeGlassPlayerSlide",',
            "                    )",
            "                    if (isFullGlassUi && activePlayerConnection != null && (showGlassPlayer || glassSlideFraction < 0.995f)) {",
            "                        Box(",
            "                            modifier = Modifier",
            "                                .fillMaxSize()",
            "                                .graphicsLayer {",
            "                                    translationY = size.height * glassSlideFraction",
            "                                    val sc = 1f - (glassSlideFraction * 0.04f)",
            "                                    scaleX = sc",
            "                                    scaleY = sc",
            "                                    alpha = (1f - glassSlideFraction * 0.65f).coerceIn(0f, 1f)",
            "                                },",
            "                        ) {",
            "                            MornyeGlassFullPlayerOverlay(",
            "                                playerConnection = activePlayerConnection,",
            "                                navController = navController,",
            "                                playerBottomSheetState = playerBottomSheetState,",
            "                                onCollapse = { playerBottomSheetState.collapseSoft() },",
            "                            )",
            "                        }",
            "                    }",
            f"                    {ov_e}",
        ])
        if ov_b in s and ov_e in s:
            s = re.sub(rf"[ \t]*{re.escape(ov_b)}.*?{re.escape(ov_e)}", lambda _m: smooth_overlay, s, flags=re.DOTALL)
        write_text(
            main_kt,
            normalize_kt_header(
                s,
                (
                    "androidx.compose.animation.core.animateFloatAsState",
                    "androidx.compose.animation.core.spring",
                    "androidx.compose.ui.graphics.graphicsLayer",
                ),
            ),
            dry_run,
            stats,
        )

    # B. MornyeRepositoriesScreen.kt / MornyeDownloaderScreens.kt: Add Test & Sync + Copy Error Log
    for rel_p in (
        "ui/screens/ditch/MornyeRepositoriesScreen.kt",
        "ui/screens/ditch/MornyeDownloaderScreens.kt",
    ):
        rp = base_kt / rel_p
        if not rp.exists():
            continue
        s = rp.read_text(encoding="utf-8")
        if "fun MornyeRepositoriesScreen(" not in s:
            continue

        # Upgrade Test button -> Test & Sync using testAndSyncRepository
        s = s.replace(
            "val res = MornyeRepositoryManager.testRepositoryConnection(repo)\n                            MornyeRepositoryManager.updateRepositoryStatus(context, repo.id, res.statusMessage)",
            "MornyeRepositoryManager.testAndSyncRepository(context, repo)",
        )
        s = s.replace(
            "val r = MornyeRepositoryManager.testRepositoryConnection(repo); MornyeRepositoryManager.updateRepositoryStatus(ctx, repo.id, r.statusMessage)",
            "MornyeRepositoryManager.testAndSyncRepository(ctx, repo)",
        )
        s = s.replace('Text(stringResource(R.string.ditch_repo_test_button))', 'Text("Test & Sync")')
        s = s.replace('Text("Test")', 'Text("Test & Sync")')

        # Add Copy Error Log card right below Add Repository button if not already present
        if "Copy Error Log" not in s:
            diag_card = (
                '\n            val diagLog by MornyeRepositoryManager.diagnosticLog.collectAsStateWithLifecycle()\n'
                '            if (diagLog.isNotBlank()) {\n'
                '                DitchAdaptiveCard(isGlass = isGlass) {\n'
                '                    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {\n'
                '                        Text("Mornye Diagnostic Log", color = if (isGlass) Color.White else MaterialTheme.colorScheme.onSurface, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)\n'
                '                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {\n'
                '                            OutlinedButton(onClick = {\n'
                '                                val cm = (LocalContext.current.getSystemService(android.content.Context.CLIPBOARD_SERVICE) as? android.content.ClipboardManager)\n'
                '                                cm?.setPrimaryClip(android.content.ClipData.newPlainText("Ditch Mornye Error Log", diagLog))\n'
                '                                android.widget.Toast.makeText(LocalContext.current, "Error log copied to clipboard", android.widget.Toast.LENGTH_SHORT).show()\n'
                '                            }, shape = RoundedCornerShape(12.dp)) { Text("Copy Error Log", fontSize = 12.sp) }\n'
                '                            TextButton(onClick = { MornyeRepositoryManager.clearDiagnosticLog() }) { Text("Clear", fontSize = 12.sp) }\n'
                '                        }\n'
                '                    }\n'
                '                    Spacer(Modifier.height(6.dp))\n'
                '                    Text(diagLog.takeLast(500), color = if (isGlass) Color.White.copy(alpha = 0.72f) else MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 11.sp, maxLines = 8, overflow = TextOverflow.Ellipsis)\n'
                '                }\n'
                '            }\n'
            )
            # Replace LocalContext.current inside onClick lambda with ctx/context variable already in scope
            ctx_var = "ctx" if "val ctx = LocalContext.current" in s else "context"
            diag_card = diag_card.replace("LocalContext.current", ctx_var)
            anchor = "repos.forEach { repo ->"
            if anchor in s:
                s = s.replace(anchor, diag_card + "\n            " + anchor, 1)

        write_text(rp, normalize_kt_header(s), dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 15: Ditch V5 Polish.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    res_dir = root / "app/src/main/res"
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    for name, path_data in V5_VECTORS.items():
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
        write_text(res_dir / "drawable" / f"{name}.xml", vx, args.dry_run, stats)

    write_text(base_kt / "ditch/mornye/MornyeExtensionRepository.kt", MORNYE_REPO_V15_KT, args.dry_run, stats)
    write_text(base_kt / "ditch/playback/DitchSleepTimerManager.kt", SLEEP_TIMER_KT, args.dry_run, stats)
    write_text(base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt", build_glass_ui_v15_kt(root), args.dry_run, stats)
    patch_main_and_repo_screens(base_kt, args.dry_run, stats)

    print("\n" + "=" * 64)
    print(f"Ditch Part 15 V5 Polish Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}")
    print("Run: ./gradlew assembleFossRelease")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
