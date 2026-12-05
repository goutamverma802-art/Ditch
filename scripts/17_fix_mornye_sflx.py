```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 17:
  1. Real-Time Finger-Tracked Upward & Downward Peeking Gestures for Glass Player:
     - Pull upward on Glass Miniplayer to continuously peek & open
       `MornyeGlassFullPlayerOverlay` with 120Hz spring physics
       (`spring(dampingRatio = 0.82f, stiffness = 380f)`).
     - Drag downward anywhere on the open Glass Player via live `Animatable(0f)`
       `dragOffsetY` bound to `graphicsLayer { translationY = ... }` to peek the
       screen underneath in real time, snapping back if < 140.dp or animating
       off-screen to collapse.
     - Preserves swipe-up gesture to open the Queue sheet when `dragOffsetY == 0f`.
  2. Real Mornye `registry.json` & `.sflx` Extension Loader + Working FLAC Downloader:
     - Strips all whitespace from pasted GitHub / repo URLs so `registry.json`
       resolves cleanly with HTTP 200 OK.
     - Parses `extensions` (`tidal-web.sflx`, `qobuz-web.sflx`, `amzn.sflx`,
       `spotify-web.sflx`, etc.) from `registry.json`, shows each extension card
       with an **Install & Enable** toggle in Mornye Extension Repositories.
     - Downloads & extracts `.sflx` ZIP bundles into `filesDir/mornye_extensions/<id>/`,
       extracts Hi-Fi lossless API URLs, resolves 1-step & 2-step + BTS manifest
       lossless `.flac` streams, and saves directly to `/Music/Ditch/` via MediaStore
       with detailed diagnostics in Mornye Diagnostic Log.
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


def find_matching_paren(src: str, open_idx: int) -> int:
    """Return the index immediately after the matching `)` for `src[open_idx] == '('`, or -1."""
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
# 1. Shared Real-Time Glass Player Gesture Bridge
# ---------------------------------------------------------------------------

GLASS_GESTURE_BRIDGE_KT = r"""package com.metrolist.music.ui.ditch.glass

import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

/**
 * Coordinates live finger-tracked upward peeking from the floating Glass
 * Miniplayer directly into `MornyeGlassFullPlayerOverlay` in `MainActivity.kt`
 * without altering existing composable signatures.
 */
@Stable
object MornyeGlassGestureBridge {
    var isMiniPlayerDragging by mutableStateOf(false)
        private set

    /** 0f = closed at bottom, 1f = fully pulled to top of screen. */
    var miniPlayerPeekFraction by mutableFloatStateOf(0f)
        private set

    fun beginMiniDrag() {
        isMiniPlayerDragging = true
    }

    fun updateMiniDrag(fraction: Float) {
        isMiniPlayerDragging = true
        miniPlayerPeekFraction = fraction.coerceIn(0f, 1f)
    }

    fun endMiniDrag() {
        isMiniPlayerDragging = false
        miniPlayerPeekFraction = 0f
    }
}
"""


# ---------------------------------------------------------------------------
# 2. Real Mornye `registry.json` & `.sflx` Extension Loader + FLAC Resolver
# ---------------------------------------------------------------------------

MORNYE_SFLX_REPO_KT = r"""package com.metrolist.music.ditch.mornye

import android.content.Context
import android.util.Base64
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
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
import java.io.File
import java.io.FileOutputStream
import java.net.URLEncoder
import java.nio.charset.StandardCharsets
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import java.util.concurrent.TimeUnit
import java.util.zip.ZipInputStream

val MornyeSflxExtensionsJsonKey = stringPreferencesKey("mornye_sflx_extensions_json")

data class MornyeExtensionRepo(
    val id: String,
    val name: String,
    val baseUrl: String,
    val manifestPath: String = "/registry.json",
    val resolvedApiBaseUrl: String = "",
    val customHeaders: String = "",
    val enabled: Boolean = true,
    val priority: Int = 0,
    val supportsHiRes24Bit: Boolean = true,
    val lastStatus: String = "Ready",
)

data class MornyeSflxExtension(
    val id: String,
    val name: String,
    val version: String = "1.0",
    val description: String = "",
    val downloadUrl: String,
    val repoId: String,
    val installed: Boolean = false,
    val enabled: Boolean = false,
    val extractedApiUrls: List<String> = emptyList(),
    val status: String = "Available",
)

data class MornyeRepoHealthResult(
    val reachable: Boolean,
    val latencyMs: Long,
    val httpCode: Int,
    val statusMessage: String,
    val resolvedApiUrl: String = "",
    val discoveredExtensions: List<MornyeSflxExtension> = emptyList(),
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
    private val logBuffer = ArrayDeque<String>(36)

    private val whitespaceRegex = Regex("\\s+")
    private val urlScanRegex = Regex("https://[a-zA-Z0-9._-]+(?::\\d+)?(?:/[a-zA-Z0-9._~:/?#\\[\\]@!$&'()*+,;=%-]*)?")

    private val ignoredHosts = setOf(
        "github.com", "raw.githubusercontent.com", "githubusercontent.com",
        "w3.org", "www.w3.org", "schema.org", "example.com", "mozilla.org",
        "developer.mozilla.org", "gstatic.com", "fonts.googleapis.com",
        "cdn.jsdelivr.net", "unpkg.com", "npmjs.org", "wikipedia.org",
        "opensource.org", "spdx.org", "json-schema.org", "creativecommons.org",
    )

    fun sanitizeUrl(raw: String): String =
        raw.replace(whitespaceRegex, "").trimEnd('/')

    fun appendDiagnostic(entry: String) {
        val ts = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
        synchronized(logBuffer) {
            if (logBuffer.size >= 30) logBuffer.removeFirst()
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
        ctx.dataStore.data.map { parseRepos(it[MornyeRepositoriesJsonKey]) }

    suspend fun getRepositories(ctx: Context): List<MornyeExtensionRepo> =
        parseRepos(ctx.dataStore.data.first()[MornyeRepositoriesJsonKey])

    fun observeSflxExtensions(ctx: Context): Flow<List<MornyeSflxExtension>> =
        ctx.dataStore.data.map { parseExtensions(it[MornyeSflxExtensionsJsonKey]) }

    suspend fun getSflxExtensions(ctx: Context): List<MornyeSflxExtension> =
        parseExtensions(ctx.dataStore.data.first()[MornyeSflxExtensionsJsonKey])

    suspend fun hasUsableRepository(ctx: Context): Boolean {
        val hasEnabledExt = getSflxExtensions(ctx).any { it.installed && it.enabled && it.extractedApiUrls.isNotEmpty() }
        if (hasEnabledExt) return true
        return getRepositories(ctx).any { isUsableRepo(it) }
    }

    fun isUsableRepo(repo: MornyeExtensionRepo): Boolean {
        val u = sanitizeUrl(repo.baseUrl).lowercase()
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
                    .put("baseUrl", sanitizeUrl(r.baseUrl))
                    .put("manifestPath", r.manifestPath.replace(whitespaceRegex, ""))
                    .put("resolvedApiBaseUrl", sanitizeUrl(r.resolvedApiBaseUrl))
                    .put("customHeaders", r.customHeaders)
                    .put("enabled", r.enabled)
                    .put("priority", i)
                    .put("supportsHiRes24Bit", r.supportsHiRes24Bit)
                    .put("lastStatus", r.lastStatus),
            )
        }
        ctx.dataStore.edit { it[MornyeRepositoriesJsonKey] = arr.toString() }
    }

    suspend fun saveSflxExtensions(ctx: Context, exts: List<MornyeSflxExtension>) {
        val arr = JSONArray()
        exts.forEach { ext ->
            val apiArr = JSONArray()
            ext.extractedApiUrls.forEach { apiArr.put(it) }
            arr.put(
                JSONObject()
                    .put("id", ext.id)
                    .put("name", ext.name)
                    .put("version", ext.version)
                    .put("description", ext.description)
                    .put("downloadUrl", sanitizeUrl(ext.downloadUrl))
                    .put("repoId", ext.repoId)
                    .put("installed", ext.installed)
                    .put("enabled", ext.enabled)
                    .put("extractedApiUrls", apiArr)
                    .put("status", ext.status),
            )
        }
        ctx.dataStore.edit { it[MornyeSflxExtensionsJsonKey] = arr.toString() }
    }

    suspend fun addRepository(
        ctx: Context,
        name: String,
        baseUrl: String,
        manifestPath: String = "/registry.json",
        supportsHiRes24Bit: Boolean = true,
        headers: String = "",
    ): MornyeExtensionRepo? {
        val clean = sanitizeUrl(baseUrl)
        if (!clean.startsWith("http://") && !clean.startsWith("https://")) return null
        val cur = getRepositories(ctx)
            .filterNot { it.baseUrl.contains("mornye.ditch.local", ignoreCase = true) }
            .toMutableList()
        val label = name.trim().ifBlank {
            clean.removePrefix("https://").removePrefix("http://").substringBefore('/')
        }
        val cleanManifest = manifestPath.replace(whitespaceRegex, "").ifBlank { "/registry.json" }
        val repo = MornyeExtensionRepo(
            id = "repo_${UUID.randomUUID().toString().take(8)}",
            name = label,
            baseUrl = clean,
            manifestPath = cleanManifest,
            resolvedApiBaseUrl = "",
            customHeaders = headers.trim(),
            enabled = true,
            priority = cur.size,
            supportsHiRes24Bit = supportsHiRes24Bit,
            lastStatus = "Syncing...",
        )
        cur.add(repo)
        saveRepositories(ctx, cur)
        val health = testAndSyncRepository(ctx, repo)
        return repo.copy(resolvedApiBaseUrl = health.resolvedApiUrl, lastStatus = health.statusMessage)
    }

    suspend fun toggleRepository(ctx: Context, id: String, enabled: Boolean) =
        saveRepositories(ctx, getRepositories(ctx).map { if (it.id == id) it.copy(enabled = enabled) else it })

    suspend fun removeRepository(ctx: Context, id: String) {
        saveRepositories(ctx, getRepositories(ctx).filterNot { it.id == id })
        saveSflxExtensions(ctx, getSflxExtensions(ctx).filterNot { it.repoId == id })
    }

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
        header("User-Agent", "Ditch-Mornye/1.7 (Android; OkHttp)")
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
        val low = sanitizeUrl(url).lowercase()
        return (low.startsWith("https://github.com/") || low.startsWith("http://github.com/")) &&
            !low.contains("raw.githubusercontent.com")
    }

    private fun buildGitHubRawCandidates(url: String, manifestPath: String): List<String> {
        val clean = sanitizeUrl(url)
        val path = clean
            .removePrefix("https://github.com/")
            .removePrefix("http://github.com/")
            .trim('/')
        val parts = path.split('/').filter { it.isNotBlank() }
        if (parts.size < 2) return emptyList()
        val owner = parts[0]
        val repo = parts[1].removeSuffix(".git")

        if (parts.size >= 5 && parts[2] == "blob") {
            val branch = parts[3]
            val filePath = parts.drop(4).joinToString("/")
            return listOf("https://raw.githubusercontent.com/$owner/$repo/$branch/$filePath")
        }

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

        val customFile = manifestPath.replace(whitespaceRegex, "").trimStart('/')
        val files = buildList {
            add("registry.json")
            if (customFile.isNotBlank()) add(customFile)
            add("manifest.json")
            add("index.json")
            add("repo.json")
            add("extensions.json")
        }.distinct()

        return buildList {
            for (b in branches) {
                for (f in files) {
                    add("https://raw.githubusercontent.com/$owner/$repo/$b/$subDir$f")
                }
            }
        }
    }

    private fun parseRegistryExtensions(
        rawJson: String,
        sourceUrl: String,
        repoId: String,
    ): List<MornyeSflxExtension> = runCatching {
        val trimmed = rawJson.trim()
        val baseDirUrl = sourceUrl.substringBeforeLast('/') + "/"
        val arr = when {
            trimmed.startsWith("[") -> JSONArray(trimmed)
            trimmed.startsWith("{") -> {
                val root = JSONObject(trimmed)
                root.optJSONArray("extensions")
                    ?: root.optJSONArray("plugins")
                    ?: root.optJSONArray("modules")
                    ?: root.optJSONArray("items")
                    ?: return@runCatching emptyList()
            }
            else -> return@runCatching emptyList()
        }

        val out = mutableListOf<MornyeSflxExtension>()
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val rawFileOrUrl = o.optString("downloadUrl")
                .ifBlank { o.optString("download_url") }
                .ifBlank { o.optString("url") }
                .ifBlank { o.optString("file") }
                .ifBlank { o.optString("filename") }
                .ifBlank { o.optString("path") }
                .ifBlank { o.optString("sflx") }
                .replace(whitespaceRegex, "")
            if (rawFileOrUrl.isBlank()) continue

            val resolvedUrl = when {
                rawFileOrUrl.startsWith("http://") || rawFileOrUrl.startsWith("https://") -> rawFileOrUrl
                else -> baseDirUrl + rawFileOrUrl.trimStart('/')
            }
            val rawId = o.optString("id")
                .ifBlank { rawFileOrUrl.substringAfterLast('/').substringBeforeLast('.') }
                .ifBlank { "ext_$i" }
            val name = o.optString("name")
                .ifBlank { o.optString("displayName") }
                .ifBlank { rawId }
            val version = o.optString("version", "1.0")
            val desc = o.optString("description", "")

            out.add(
                MornyeSflxExtension(
                    id = rawId,
                    name = name,
                    version = version,
                    description = desc,
                    downloadUrl = resolvedUrl,
                    repoId = repoId,
                    status = "Available (.sflx)",
                ),
            )
        }
        out
    }.getOrDefault(emptyList())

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
        for (arrayKey in listOf("sources", "servers", "apis", "repositories", "providers")) {
            val arr = root.optJSONArray(arrayKey) ?: continue
            for (i in 0 until arr.length()) {
                when (val elem = arr.opt(i)) {
                    is JSONObject -> extractApiFromObject(elem)?.let { return@runCatching it }
                    is String -> {
                        val u = sanitizeUrl(elem)
                        if ((u.startsWith("http://") || u.startsWith("https://")) && !isGitHubHtmlUrl(u) && !u.endsWith(".sflx", true)) {
                            return@runCatching u
                        }
                    }
                }
            }
        }
        null
    }.getOrNull()

    private fun extractApiFromObject(o: JSONObject): String? {
        for (k in listOf("apiBaseUrl", "apiUrl", "baseUrl", "serverUrl", "endpoint", "streamBaseUrl", "hifiApi", "url")) {
            val v = sanitizeUrl(o.optString(k))
            if ((v.startsWith("http://") || v.startsWith("https://")) &&
                !isGitHubHtmlUrl(v) &&
                !v.endsWith(".json", true) &&
                !v.endsWith(".sflx", true)
            ) {
                return v
            }
        }
        o.optJSONObject("endpoints")?.let { ep ->
            for (k in listOf("base", "api", "search", "resolve", "stream", "track")) {
                val v = sanitizeUrl(ep.optString(k))
                if ((v.startsWith("http://") || v.startsWith("https://")) && !isGitHubHtmlUrl(v)) {
                    return v
                }
            }
        }
        return null
    }

    suspend fun testAndSyncRepository(ctx: Context, repo: MornyeExtensionRepo): MornyeRepoHealthResult {
        val res = testRepositoryConnection(repo)
        updateRepositoryStatus(ctx, repo.id, res.statusMessage, res.resolvedApiUrl.ifBlank { null })
        if (res.discoveredExtensions.isNotEmpty()) {
            val existingById = getSflxExtensions(ctx).associateBy { it.id }.toMutableMap()
            res.discoveredExtensions.forEach { fresh ->
                val prev = existingById[fresh.id]
                existingById[fresh.id] = if (prev != null) {
                    prev.copy(
                        name = fresh.name,
                        version = fresh.version,
                        description = fresh.description.ifBlank { prev.description },
                        downloadUrl = fresh.downloadUrl,
                        repoId = repo.id,
                    )
                } else {
                    fresh
                }
            }
            saveSflxExtensions(ctx, existingById.values.toList())
        }
        return res
    }

    suspend fun testRepositoryConnection(repo: MornyeExtensionRepo): MornyeRepoHealthResult = withContext(Dispatchers.IO) {
        val t0 = System.currentTimeMillis()
        val cleanBase = sanitizeUrl(repo.baseUrl)
        val probeUrls = when {
            isGitHubHtmlUrl(cleanBase) -> buildGitHubRawCandidates(cleanBase, repo.manifestPath)
            cleanBase.endsWith(".json", true) -> listOf(cleanBase)
            else -> listOf(
                joinUrl(cleanBase, "/registry.json"),
                joinUrl(cleanBase, repo.manifestPath),
                cleanBase,
            ).distinct()
        }

        var lastCode = -1
        var lastSnippet = ""
        var lastUrl = probeUrls.firstOrNull() ?: cleanBase

        for (url in probeUrls) {
            lastUrl = url
            try {
                val req = Request.Builder().url(url).applyMornyeHeaders(repo.customHeaders).build()
                httpClient.newCall(req).execute().use { resp ->
                    val dt = System.currentTimeMillis() - t0
                    lastCode = resp.code
                    val body = resp.body?.string().orEmpty()
                    lastSnippet = body.take(220).replace("\n", " ")
                    if (resp.isSuccessful) {
                        val exts = parseRegistryExtensions(body, url, repo.id)
                        val extractedApi = extractApiBaseUrlFromManifest(body).orEmpty()
                        val effectiveApi = when {
                            extractedApi.isNotBlank() -> extractedApi
                            !isGitHubHtmlUrl(cleanBase) && !cleanBase.endsWith(".json", true) -> cleanBase
                            else -> ""
                        }
                        val note = when {
                            exts.isNotEmpty() ->
                                "Registry OK (HTTP ${resp.code} • ${dt}ms) • ${exts.size} .sflx extension(s) found"
                            effectiveApi.isNotBlank() ->
                                "Online (HTTP ${resp.code} • ${dt}ms)\nAPI: $effectiveApi"
                            else ->
                                "Online (HTTP ${resp.code} • ${dt}ms)"
                        }
                        appendDiagnostic(
                            "SYNC OK [${repo.name}] -> $url (HTTP ${resp.code}) | exts=${exts.map { it.id }} | API=${effectiveApi.ifBlank { "none" }}",
                        )
                        return@withContext MornyeRepoHealthResult(true, dt, resp.code, note, effectiveApi, exts)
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
        MornyeRepoHealthResult(false, dt, lastCode, msg)
    }

    /**
     * Downloads, unzips, and activates a `.sflx` extension bundle into
     * `context.filesDir/mornye_extensions/<id>/` and extracts its Hi-Fi lossless API URLs.
     */
    suspend fun installAndToggleSflxExtension(
        ctx: Context,
        extId: String,
        enable: Boolean,
    ): Result<MornyeSflxExtension> = withContext(Dispatchers.IO) {
        val all = getSflxExtensions(ctx).toMutableList()
        val idx = all.indexOfFirst { it.id == extId }
        if (idx < 0) return@withContext Result.failure(IllegalArgumentException("Extension $extId not found"))
        val current = all[idx]

        if (!enable) {
            val updated = current.copy(
                enabled = false,
                status = if (current.installed) "Installed (Disabled)" else "Available (.sflx)",
            )
            all[idx] = updated
            saveSflxExtensions(ctx, all)
            appendDiagnostic("SFLX DISABLED [${current.id}]")
            return@withContext Result.success(updated)
        }

        if (current.installed && current.extractedApiUrls.isNotEmpty()) {
            val updated = current.copy(
                enabled = true,
                status = "Active (${current.extractedApiUrls.size} Hi-Fi API endpoint(s))",
            )
            all[idx] = updated
            saveSflxExtensions(ctx, all)
            appendDiagnostic("SFLX ENABLED [${current.id}] -> ${current.extractedApiUrls}")
            return@withContext Result.success(updated)
        }

        val dlUrl = sanitizeUrl(current.downloadUrl)
        all[idx] = current.copy(status = "Downloading .sflx bundle...")
        saveSflxExtensions(ctx, all)

        runCatching {
            val req = Request.Builder().url(dlUrl).applyMornyeHeaders("").build()
            val bundleBytes = httpClient.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) error("HTTP ${resp.code} downloading $dlUrl")
                resp.body?.bytes() ?: error("Empty .sflx bundle")
            }

            val safeId = current.id.replace(Regex("[^a-zA-Z0-9._-]"), "_")
            val extDir = File(ctx.filesDir, "mornye_extensions/$safeId").apply {
                if (exists()) deleteRecursively()
                mkdirs()
            }
            val canonicalBase = extDir.canonicalPath

            val foundApis = LinkedHashSet<String>()
            var manifestName = current.name
            var manifestVer = current.version

            ZipInputStream(bundleBytes.inputStream()).use { zis ->
                var entry = zis.nextEntry
                while (entry != null) {
                    if (!entry.isDirectory) {
                        val outFile = File(extDir, entry.name)
                        if (outFile.canonicalPath.startsWith(canonicalBase)) {
                            outFile.parentFile?.mkdirs()
                            val bytes = zis.readBytes()
                            FileOutputStream(outFile).use { it.write(bytes) }

                            val lowerName = entry.name.lowercase()
                            if (lowerName.endsWith(".json") || lowerName.endsWith(".js") ||
                                lowerName.endsWith(".mjs") || lowerName.endsWith(".ts") ||
                                lowerName.endsWith(".txt") || lowerName.endsWith(".yaml")
                            ) {
                                val text = String(bytes, StandardCharsets.UTF_8)
                                if (lowerName.endsWith("manifest.json")) {
                                    runCatching {
                                        val mj = JSONObject(text)
                                        manifestName = mj.optString("name", manifestName).ifBlank { manifestName }
                                        manifestVer = mj.optString("version", manifestVer).ifBlank { manifestVer }
                                        extractApiBaseUrlFromManifest(text)?.let { foundApis.add(it) }
                                    }
                                }
                                extractHiFiApiUrlsFromText(text).forEach { foundApis.add(it) }
                            }
                        }
                    }
                    zis.closeEntry()
                    entry = zis.nextEntry
                }
            }

            val apiList = foundApis.toList()
            val statusStr = if (apiList.isNotEmpty()) {
                "Active (${apiList.size} Hi-Fi API endpoint(s))"
            } else {
                "Installed (no HTTP API URLs found in bundle)"
            }
            val installedExt = current.copy(
                name = manifestName,
                version = manifestVer,
                installed = true,
                enabled = true,
                extractedApiUrls = apiList,
                status = statusStr,
            )
            all[idx] = installedExt
            saveSflxExtensions(ctx, all)
            appendDiagnostic("SFLX INSTALLED [${installedExt.id}] from $dlUrl | APIs=$apiList")
            installedExt
        }.onFailure { err ->
            val msg = "Install failed: ${err.message?.take(80) ?: "Error"}"
            all[idx] = current.copy(enabled = false, status = msg)
            saveSflxExtensions(ctx, all)
            appendDiagnostic("SFLX INSTALL ERR [${current.id}] -> $dlUrl | ${err.message}")
        }
    }

    private fun extractHiFiApiUrlsFromText(text: String): List<String> {
        val out = LinkedHashSet<String>()
        urlScanRegex.findAll(text).forEach { m ->
            val raw = m.value.trimEnd('.', ',', ';', ')', ']', '"', '\'', '/')
            val low = raw.lowercase()
            val host = low.removePrefix("https://").substringBefore('/').substringBefore(':')
            if (host.isBlank() || host in ignoredHosts || ignoredHosts.any { host.endsWith(".$it") }) return@forEach
            if (low.endsWith(".png") || low.endsWith(".jpg") || low.endsWith(".jpeg") ||
                low.endsWith(".svg") || low.endsWith(".webp") || low.endsWith(".css") ||
                low.endsWith(".woff") || low.endsWith(".woff2") || low.endsWith(".ico") ||
                low.endsWith(".sflx")
            ) return@forEach
            // Strip template placeholders like ${id} or {query}
            val clean = raw.substringBefore("\${").substringBefore("{").trimEnd('/')
            if (clean.startsWith("https://") && clean.length > 10) {
                out.add(clean)
            }
        }
        return out.toList()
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
        val errors = mutableListOf<String>()

        // 1. Query enabled `.sflx` extensions first
        val activeExts = getSflxExtensions(ctx).filter { it.installed && it.enabled && it.extractedApiUrls.isNotEmpty() }
        for (ext in activeExts) {
            for (apiBase in ext.extractedApiUrls) {
                val res = queryApiBaseForFlac(
                    sourceName = ext.name,
                    apiBase = apiBase,
                    rawHeaders = "",
                    id = trackId,
                    title = title,
                    artist = artist,
                    fmt = fmt,
                    maxSr = maxSr,
                )
                if (res.isSuccess) return@withContext res
                errors.add("${ext.name}: ${res.exceptionOrNull()?.message ?: "no match"}")
            }
        }

        // 2. Fallback to enabled direct Mornye repositories
        val enabledRepos = getRepositories(ctx).filter(::isUsableRepo).sortedBy { it.priority }
        if (activeExts.isEmpty() && enabledRepos.isEmpty()) {
            return@withContext Result.failure(IllegalStateException("NO_MORNYE_REPO"))
        }

        val orderedRepos = if (fmt == MornyeDownloadFormat.FLAC_24_BIT) {
            enabledRepos.sortedByDescending { it.supportsHiRes24Bit }
        } else {
            enabledRepos
        }

        for (repo in orderedRepos) {
            var effectiveApi = sanitizeUrl(repo.resolvedApiBaseUrl)
            if (effectiveApi.isBlank() && (isGitHubHtmlUrl(repo.baseUrl) || repo.baseUrl.endsWith(".json", true))) {
                val synced = testAndSyncRepository(ctx, repo)
                effectiveApi = sanitizeUrl(synced.resolvedApiUrl)
                if (effectiveApi.isBlank() && synced.discoveredExtensions.isNotEmpty()) {
                    errors.add("${repo.name}: Enable one of the ${synced.discoveredExtensions.size} .sflx extensions in Settings")
                    continue
                }
            }
            if (effectiveApi.isBlank() && !isGitHubHtmlUrl(repo.baseUrl)) {
                effectiveApi = sanitizeUrl(repo.baseUrl)
            }
            if (effectiveApi.isBlank()) {
                errors.add("${repo.name}: No streaming API baseUrl")
                continue
            }
            val res = queryApiBaseForFlac(
                sourceName = repo.name,
                apiBase = effectiveApi,
                rawHeaders = repo.customHeaders,
                id = trackId,
                title = title,
                artist = artist,
                fmt = fmt,
                maxSr = maxSr,
            )
            if (res.isSuccess) return@withContext res
            errors.add("${repo.name}: ${res.exceptionOrNull()?.message ?: "no match"}")
        }

        Result.failure(IllegalStateException(errors.distinct().joinToString(" | ").ifBlank { "No lossless FLAC stream found." }))
    }

    private fun queryApiBaseForFlac(
        sourceName: String,
        apiBase: String,
        rawHeaders: String,
        id: String,
        title: String,
        artist: String,
        fmt: MornyeDownloadFormat,
        maxSr: Int,
    ): Result<MornyeResolvedStream> {
        val cleanBase = sanitizeUrl(apiBase)
        val enc = { s: String -> URLEncoder.encode(s, "UTF-8") }
        val qStr = if (artist.isNotBlank()) "$artist $title" else title
        val qualityParam = if (fmt == MornyeDownloadFormat.FLAC_16_BIT) "LOSSLESS" else "HI_RES_LOSSLESS"

        val endpoints = buildList {
            if (cleanBase.contains("?s=") || cleanBase.contains("?q=")) {
                add("$cleanBase${enc(qStr)}")
            } else {
                add(joinUrl(cleanBase, "/search/?s=${enc(qStr)}&quality=$qualityParam"))
                add(joinUrl(cleanBase, "/search?q=${enc(qStr)}&format=flac"))
                add(joinUrl(cleanBase, "/api/v1/resolve?id=${enc(id)}&title=${enc(title)}&artist=${enc(artist)}&format=${enc(fmt.wireFormatCode)}&maxSampleRate=$maxSr"))
                add(joinUrl(cleanBase, "/track/?id=${enc(id)}&quality=$qualityParam"))
                add(joinUrl(cleanBase, "/stream?id=${enc(id)}&title=${enc(title)}&artist=${enc(artist)}&format=flac"))
            }
        }

        var lastReason = "No matching endpoint"
        for (url in endpoints) {
            try {
                val req = Request.Builder().url(url).applyMornyeHeaders(rawHeaders).build()
                httpClient.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) {
                        val snip = resp.body?.string().orEmpty().take(180).replace("\n", " ")
                        lastReason = "HTTP ${resp.code}"
                        appendDiagnostic("FLAC PROBE FAIL [$sourceName] -> $url | HTTP ${resp.code} | $snip")
                        return@use
                    }
                    val contentType = resp.header("Content-Type").orEmpty().lowercase()
                    if (contentType.contains("audio/flac") || contentType.contains("audio/x-flac")) {
                        appendDiagnostic("FLAC OK [$sourceName] -> Direct stream $url")
                        return Result.success(
                            MornyeResolvedStream(url, sourceName, fmt, fmt.preferredBitDepth, 44100, "flac", safeFileName(artist, title)),
                        )
                    }
                    val raw = resp.body?.string().orEmpty()

                    // Step A: Direct stream URL or base64 BTS manifest inside response
                    val directUrl = extractStreamUrl(raw, title, artist)
                    if (!directUrl.isNullOrBlank()) {
                        val json = runCatching { JSONObject(raw) }.getOrNull()
                        val bd = json?.optInt("bitDepth", fmt.preferredBitDepth) ?: fmt.preferredBitDepth
                        val sr = json?.optInt("sampleRate", if (bd >= 24) 96000 else 44100) ?: 44100
                        appendDiagnostic("FLAC OK [$sourceName] -> $url -> $directUrl")
                        return Result.success(
                            MornyeResolvedStream(directUrl, sourceName, fmt, bd, sr, "flac", safeFileName(artist, title)),
                        )
                    }

                    // Step B: 2-step Hi-Fi lookup (search returned provider track ID -> fetch /track/?id=<providerId>)
                    val providerTrackId = extractBestTrackId(raw, title)
                    if (!providerTrackId.isNullOrBlank()) {
                        val followUps = listOf(
                            joinUrl(cleanBase, "/track/?id=${enc(providerTrackId)}&quality=$qualityParam"),
                            joinUrl(cleanBase, "/track/?id=${enc(providerTrackId)}&quality=LOSSLESS"),
                            joinUrl(cleanBase, "/download/?id=${enc(providerTrackId)}&quality=LOSSLESS"),
                        )
                        for (fUrl in followUps) {
                            val fReq = Request.Builder().url(fUrl).applyMornyeHeaders(rawHeaders).build()
                            httpClient.newCall(fReq).execute().use { fResp ->
                                if (!fResp.isSuccessful) return@use
                                val fCt = fResp.header("Content-Type").orEmpty().lowercase()
                                if (fCt.contains("audio/flac") || fCt.contains("audio/x-flac")) {
                                    appendDiagnostic("FLAC 2-STEP OK [$sourceName] -> $fUrl")
                                    return Result.success(
                                        MornyeResolvedStream(fUrl, sourceName, fmt, fmt.preferredBitDepth, 44100, "flac", safeFileName(artist, title)),
                                    )
                                }
                                val fRaw = fResp.body?.string().orEmpty()
                                val fStream = extractStreamUrl(fRaw, title, artist)
                                if (!fStream.isNullOrBlank()) {
                                    appendDiagnostic("FLAC 2-STEP OK [$sourceName] -> $fUrl -> $fStream")
                                    return Result.success(
                                        MornyeResolvedStream(fStream, sourceName, fmt, fmt.preferredBitDepth, 44100, "flac", safeFileName(artist, title)),
                                    )
                                }
                            }
                        }
                    }

                    lastReason = "No FLAC URL in JSON"
                    appendDiagnostic("FLAC EMPTY [$sourceName] -> $url | ${raw.take(200).replace("\n", " ")}")
                }
            } catch (e: Exception) {
                Timber.tag("MornyeRepo").w(e, "FLAC probe error: %s", url)
                lastReason = e.message?.take(60) ?: "Network error"
                appendDiagnostic("FLAC ERR [$sourceName] -> $url | $lastReason")
            }
        }
        return Result.failure(IllegalStateException(lastReason))
    }

    private fun extractBestTrackId(rawJson: String, title: String): String? = runCatching {
        val trimmed = rawJson.trim()
        val arr = when {
            trimmed.startsWith("[") -> JSONArray(trimmed)
            trimmed.startsWith("{") -> {
                val root = JSONObject(trimmed)
                root.optJSONObject("data")?.optJSONArray("items")
                    ?: root.optJSONObject("tracks")?.optJSONArray("items")
                    ?: root.optJSONArray("items")
                    ?: root.optJSONArray("tracks")
                    ?: root.optJSONArray("results")
                    ?: return@runCatching null
            }
            else -> return@runCatching null
        }
        val normTitle = title.lowercase().trim()
        var fallbackId: String? = null
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val tid = o.optString("id").ifBlank { o.optLong("id", 0L).takeIf { it > 0L }?.toString().orEmpty() }
            if (tid.isBlank()) continue
            if (fallbackId == null) fallbackId = tid
            val itemTitle = o.optString("title", o.optString("name")).lowercase()
            if (normTitle.isNotBlank() && itemTitle.contains(normTitle)) return@runCatching tid
        }
        fallbackId
    }.getOrNull()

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
            val v = sanitizeUrl(o.optString(k))
            if ((v.startsWith("http://") || v.startsWith("https://")) && !isGitHubHtmlUrl(v)) return v
        }
        // Decode Tidal / Hi-Fi base64 BTS manifest JSON (`{"urls":["https://..."]}`)
        val b64Manifest = o.optString("manifest").trim()
        if (b64Manifest.length > 24 && !b64Manifest.startsWith("http")) {
            runCatching {
                val decoded = String(Base64.decode(b64Manifest, Base64.DEFAULT), StandardCharsets.UTF_8).trim()
                if (decoded.startsWith("{")) {
                    val mj = JSONObject(decoded)
                    val urls = mj.optJSONArray("urls")
                    if (urls != null && urls.length() > 0) {
                        val first = sanitizeUrl(urls.optString(0))
                        if (first.startsWith("http://") || first.startsWith("https://")) return first
                    }
                }
            }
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
        if (path.startsWith("http")) path else "${sanitizeUrl(base)}/${path.trimStart('/')}"

    private fun parseRepos(raw: String?): List<MornyeExtensionRepo> = if (raw.isNullOrBlank()) emptyList() else runCatching {
        val arr = JSONArray(raw)
        List(arr.length()) { i ->
            val o = arr.getJSONObject(i)
            MornyeExtensionRepo(
                id = o.optString("id", "r$i"),
                name = o.optString("name", "Mornye Repo"),
                baseUrl = sanitizeUrl(o.optString("baseUrl")),
                manifestPath = o.optString("manifestPath", "/registry.json"),
                resolvedApiBaseUrl = sanitizeUrl(o.optString("resolvedApiBaseUrl", "")),
                customHeaders = o.optString("customHeaders", ""),
                enabled = o.optBoolean("enabled", true),
                priority = o.optInt("priority", i),
                supportsHiRes24Bit = o.optBoolean("supportsHiRes24Bit", true),
                lastStatus = o.optString("lastStatus", "Ready"),
            )
        }
    }.getOrDefault(emptyList())

    private fun parseExtensions(raw: String?): List<MornyeSflxExtension> = if (raw.isNullOrBlank()) emptyList() else runCatching {
        val arr = JSONArray(raw)
        List(arr.length()) { i ->
            val o = arr.getJSONObject(i)
            val apiArr = o.optJSONArray("extractedApiUrls") ?: JSONArray()
            val apis = List(apiArr.length()) { j -> sanitizeUrl(apiArr.optString(j)) }.filter { it.isNotBlank() }
            MornyeSflxExtension(
                id = o.optString("id", "ext_$i"),
                name = o.optString("name", "Extension"),
                version = o.optString("version", "1.0"),
                description = o.optString("description", ""),
                downloadUrl = sanitizeUrl(o.optString("downloadUrl")),
                repoId = o.optString("repoId", ""),
                installed = o.optBoolean("installed", false),
                enabled = o.optBoolean("enabled", false),
                extractedApiUrls = apis,
                status = o.optString("status", "Available"),
            )
        }
    }.getOrDefault(emptyList())
}
"""


# ---------------------------------------------------------------------------
# 3. Patch Floating Miniplayer (Pull-Up Peek), MainActivity (120Hz Animatable),
#    Glass Player (Live Downward Peek), and Mornye Repo Screen (.sflx UI)
# ---------------------------------------------------------------------------

def patch_miniplayer_pull_up_peek(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    nav_file = base_kt / "ui/ditch/glass/MornyeFloatingNavigation.kt"
    if not nav_file.exists():
        return
    s = nav_file.read_text(encoding="utf-8")
    if "MornyeGlassGestureBridge.updateMiniDrag" in s:
        return

    anchor = "MornyeLiquidGlassSurface(modifier = modifier.height(if (compact) 54.dp else 58.dp), shape = RoundedCornerShape(29.dp), tintColor = Color(0xFF161B22), onClick = onExpandPlayer)"
    replacement = (
        "val pullDensity = LocalDensity.current\n"
        "    val screenHeightPx = with(pullDensity) { LocalConfiguration.current.screenHeightDp.dp.toPx() }.coerceAtLeast(600f)\n"
        "    val expandThresholdPx = with(pullDensity) { 96.dp.toPx() }\n"
        "    MornyeLiquidGlassSurface(\n"
        "        modifier = modifier\n"
        "            .height(if (compact) 54.dp else 58.dp)\n"
        "            .pointerInput(screenHeightPx, onExpandPlayer) {\n"
        "                var pulledPx = 0f\n"
        "                detectVerticalDragGestures(\n"
        "                    onDragStart = {\n"
        "                        pulledPx = 0f\n"
        "                        MornyeGlassGestureBridge.beginMiniDrag()\n"
        "                    },\n"
        "                    onVerticalDrag = { change, dragAmount ->\n"
        "                        pulledPx = (pulledPx - dragAmount).coerceIn(0f, screenHeightPx)\n"
        "                        if (pulledPx > 0f) {\n"
        "                            change.consume()\n"
        "                            MornyeGlassGestureBridge.updateMiniDrag(pulledPx / screenHeightPx)\n"
        "                        }\n"
        "                    },\n"
        "                    onDragEnd = {\n"
        "                        val shouldOpen = pulledPx >= expandThresholdPx\n"
        "                        MornyeGlassGestureBridge.endMiniDrag()\n"
        "                        if (shouldOpen) onExpandPlayer()\n"
        "                    },\n"
        "                    onDragCancel = {\n"
        "                        MornyeGlassGestureBridge.endMiniDrag()\n"
        "                    },\n"
        "                )\n"
        "            },\n"
        "        shape = RoundedCornerShape(29.dp),\n"
        "        tintColor = Color(0xFF161B22),\n"
        "        onClick = onExpandPlayer,\n"
        "    )"
    )

    if anchor in s:
        s = s.replace(anchor, replacement, 1)
        write_text(
            nav_file,
            normalize_kt_header(
                s,
                (
                    "androidx.compose.foundation.gestures.detectVerticalDragGestures",
                    "androidx.compose.ui.platform.LocalConfiguration",
                    "androidx.compose.ui.platform.LocalDensity",
                ),
            ),
            dry_run,
            stats,
        )


def patch_main_activity_live_peek_host(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    main_kt = base_kt / "MainActivity.kt"
    if not main_kt.exists():
        return
    s = main_kt.read_text(encoding="utf-8")
    ov_b, ov_e = "// >>> DITCH_FULL_GLASS_PLAYER_OVERLAY", "// <<< DITCH_FULL_GLASS_PLAYER_OVERLAY"
    live_host = "\n".join([
        f"                    {ov_b}",
        "                    val showGlassPlayer = isFullGlassUi && activePlayerConnection != null &&",
        "                        (playerBottomSheetState.isExpanded || playerBottomSheetState.progress > 0.08f)",
        "                    val isMiniPeeking = isFullGlassUi && activePlayerConnection != null &&",
        "                        MornyeGlassGestureBridge.isMiniPlayerDragging",
        "                    val miniPeekFraction = MornyeGlassGestureBridge.miniPlayerPeekFraction",
        "                    val glassSlideAnim = remember { Animatable(1f) }",
        "                    LaunchedEffect(isMiniPeeking, miniPeekFraction, showGlassPlayer) {",
        "                        if (isMiniPeeking) {",
        "                            glassSlideAnim.snapTo((1f - miniPeekFraction).coerceIn(0f, 1f))",
        "                        } else {",
        "                            glassSlideAnim.animateTo(",
        "                                targetValue = if (showGlassPlayer) 0f else 1f,",
        "                                animationSpec = spring(dampingRatio = 0.82f, stiffness = 380f),",
        "                            )",
        "                        }",
        "                    }",
        "                    if (isFullGlassUi && activePlayerConnection != null && (showGlassPlayer || isMiniPeeking || glassSlideAnim.value < 0.995f)) {",
        "                        Box(",
        "                            modifier = Modifier",
        "                                .fillMaxSize()",
        "                                .graphicsLayer {",
        "                                    val frac = glassSlideAnim.value.coerceIn(0f, 1f)",
        "                                    translationY = size.height * frac",
        "                                    val sc = 1f - (frac * 0.04f)",
        "                                    scaleX = sc",
        "                                    scaleY = sc",
        "                                    alpha = (1f - frac * 0.35f).coerceIn(0f, 1f)",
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
        s = re.sub(rf"[ \t]*{re.escape(ov_b)}.*?{re.escape(ov_e)}", lambda _m: live_host, s, flags=re.DOTALL)
        write_text(
            main_kt,
            normalize_kt_header(
                s,
                (
                    "androidx.compose.animation.core.Animatable",
                    "androidx.compose.animation.core.spring",
                    "androidx.compose.ui.graphics.graphicsLayer",
                    "com.metrolist.music.ui.ditch.glass.MornyeGlassGestureBridge",
                ),
            ),
            dry_run,
            stats,
        )


def patch_glass_player_downward_peek(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    ui_file = base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt"
    if not ui_file.exists():
        return
    s = ui_file.read_text(encoding="utf-8")
    if "val dragOffsetY = remember { Animatable(0f) }" in s:
        return

    old_pattern = re.compile(
        r"BoxWithConstraints\(\s*modifier\s*=\s*Modifier\s*"
        r"\.fillMaxSize\(\)\s*"
        r"\.background\(Color\(0xFF000000\)\)\s*"
        r"\.pointerInput\(Unit\)\s*\{\s*"
        r"var dyAccum = 0f\s*"
        r"detectVerticalDragGestures\(\s*"
        r"onDragStart = \{ dyAccum = 0f \},\s*"
        r"onVerticalDrag = \{ _, dy -> dyAccum \+= dy \},\s*"
        r"onDragEnd = \{\s*"
        r"if \(dyAccum < -75f\) showQueueSheet = true\s*"
        r"else if \(dyAccum > 95f\) onCollapse\(\)\s*"
        r"\},\s*"
        r"\)\s*"
        r"\},\s*\)\s*\{",
        flags=re.DOTALL,
    )

    live_downward_block = (
        "val dragOffsetY = remember { Animatable(0f) }\n"
        "    val dragScope = rememberCoroutineScope()\n"
        "    val dragDensity = LocalDensity.current\n"
        "    val screenHeightPx = with(dragDensity) { config.screenHeightDp.dp.toPx() }.coerceAtLeast(600f)\n"
        "    val dismissThresholdPx = with(dragDensity) { 140.dp.toPx() }\n\n"
        "    BoxWithConstraints(\n"
        "        modifier = Modifier\n"
        "            .fillMaxSize()\n"
        "            .graphicsLayer {\n"
        "                val offset = dragOffsetY.value.coerceAtLeast(0f)\n"
        "                translationY = offset\n"
        "                val frac = (offset / size.height.coerceAtLeast(1f)).coerceIn(0f, 1f)\n"
        "                val sc = 1f - (frac * 0.04f)\n"
        "                scaleX = sc\n"
        "                scaleY = sc\n"
        "            }\n"
        "            .background(Color(0xFF000000))\n"
        "            .pointerInput(screenHeightPx, dismissThresholdPx) {\n"
        "                var upwardSwipeAccum = 0f\n"
        "                detectVerticalDragGestures(\n"
        "                    onDragStart = { upwardSwipeAccum = 0f },\n"
        "                    onVerticalDrag = { change, dragAmount ->\n"
        "                        if (dragOffsetY.value > 0f || dragAmount > 0f) {\n"
        "                            change.consume()\n"
        "                            val nextY = (dragOffsetY.value + dragAmount).coerceAtLeast(0f)\n"
        "                            dragScope.launch { dragOffsetY.snapTo(nextY) }\n"
        "                        } else {\n"
        "                            upwardSwipeAccum += dragAmount\n"
        "                        }\n"
        "                    },\n"
        "                    onDragEnd = {\n"
        "                        if (dragOffsetY.value > 0f) {\n"
        "                            if (dragOffsetY.value >= dismissThresholdPx) {\n"
        "                                dragScope.launch {\n"
        "                                    dragOffsetY.animateTo(screenHeightPx, spring(dampingRatio = 0.82f, stiffness = 380f))\n"
        "                                    onCollapse()\n"
        "                                    dragOffsetY.snapTo(0f)\n"
        "                                }\n"
        "                            } else {\n"
        "                                dragScope.launch {\n"
        "                                    dragOffsetY.animateTo(0f, spring(dampingRatio = 0.82f, stiffness = 380f))\n"
        "                                }\n"
        "                            }\n"
        "                        } else if (upwardSwipeAccum < -75f) {\n"
        "                            showQueueSheet = true\n"
        "                        }\n"
        "                    },\n"
        "                    onDragCancel = {\n"
        "                        if (dragOffsetY.value > 0f) {\n"
        "                            dragScope.launch {\n"
        "                                dragOffsetY.animateTo(0f, spring(dampingRatio = 0.82f, stiffness = 380f))\n"
        "                            }\n"
        "                        }\n"
        "                    },\n"
        "                )\n"
        "            },\n"
        "    ) {"
    )

    if old_pattern.search(s):
        s = old_pattern.sub(lambda _m: live_downward_block, s, count=1)
        write_text(
            ui_file,
            normalize_kt_header(
                s,
                (
                    "androidx.compose.animation.core.Animatable",
                    "androidx.compose.animation.core.spring",
                    "androidx.compose.ui.platform.LocalDensity",
                    "kotlinx.coroutines.launch",
                ),
            ),
            dry_run,
            stats,
        )


def patch_mornye_repo_screens_with_sflx_cards(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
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

        ctx_var = "ctx" if "val ctx = LocalContext.current" in s else "context"
        fg_var = "fg" if "val fg =" in s else "primaryText"
        sub_var = "sub" if "val sub =" in s else "secondaryText"

        # Default manifest path to /registry.json and sanitize pasted URLs
        s = s.replace('"/api/v1/manifest.json"', '"/registry.json"')

        # Self-heal if a previous run split `collectAsStateWithLifecycle(emptyList())`
        s = re.sub(
            r"(collectAsStateWithLifecycle\([^)\n]*emptyList\(\))\n[ \t]*val\s+sflxExtensions\b.*?\.collectAsStateWithLifecycle\(initialValue\s*=\s*emptyList\(\)\)\s*\)",
            r"\1)",
            s,
            flags=re.DOTALL,
        )

        if "observeSflxExtensions" not in s:
            ext_state = (
                f"\n    val sflxExtensions by remember({ctx_var}) {{\n"
                f"        MornyeRepositoryManager.observeSflxExtensions({ctx_var})\n"
                "    }.collectAsStateWithLifecycle(initialValue = emptyList())"
            )
            m = re.search(
                r"val\s+repos\s+by\s+remember\([^)]*\)\s*\{[^}]*\}\.collectAsStateWithLifecycle\(",
                s,
                flags=re.DOTALL,
            )
            if m:
                end_idx = find_matching_paren(s, m.end() - 1)
                if end_idx != -1:
                    s = s[:end_idx] + ext_state + s[end_idx:]

        if "Mornye .sflx Extensions" not in s:
            sflx_ui_block = (
                "\n            if (sflxExtensions.isNotEmpty()) {\n"
                "                DitchAdaptiveCard(isGlass = isGlass) {\n"
                f"                    Text(\"Mornye .sflx Extensions (${{sflxExtensions.size}})\", color = {fg_var}, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)\n"
                f"                    Text(\"Toggle Install & Enable to extract Hi-Fi lossless API endpoints\", color = {sub_var}, style = MaterialTheme.typography.bodySmall)\n"
                "                    Spacer(Modifier.height(8.dp))\n"
                "                    sflxExtensions.forEach { ext ->\n"
                "                        Row(\n"
                "                            modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp),\n"
                "                            verticalAlignment = Alignment.CenterVertically,\n"
                "                        ) {\n"
                "                            Column(Modifier.weight(1f).padding(end = 8.dp)) {\n"
                f"                                Text(\"${{ext.name}} v${{ext.version}}\", color = {fg_var}, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)\n"
                "                                if (ext.description.isNotBlank()) {\n"
                f"                                    Text(ext.description, color = {sub_var}, fontSize = 11.5.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)\n"
                "                                }\n"
                "                                Text(\n"
                "                                    text = ext.status,\n"
                "                                    color = if (ext.enabled) Color(0xFF66BB6A) else if (isGlass) MornyeAccentBlue else MaterialTheme.colorScheme.primary,\n"
                "                                    fontSize = 11.5.sp,\n"
                "                                )\n"
                "                            }\n"
                "                            Switch(\n"
                "                                checked = ext.enabled,\n"
                "                                onCheckedChange = { wantEnable ->\n"
                "                                    scope.launch {\n"
                f"                                        MornyeRepositoryManager.installAndToggleSflxExtension({ctx_var}, ext.id, wantEnable)\n"
                "                                    }\n"
                "                                },\n"
                "                            )\n"
                "                        }\n"
                "                    }\n"
                "                }\n"
                "            }\n"
            )

            anchor = "repos.forEach { repo ->"
            if anchor in s:
                s = s.replace(anchor, sflx_ui_block + "\n            " + anchor, 1)

        write_text(
            rp,
            normalize_kt_header(
                s,
                (
                    "androidx.compose.runtime.getValue",
                    "androidx.lifecycle.compose.collectAsStateWithLifecycle",
                ),
            ),
            dry_run,
            stats,
        )

    # Also strip whitespace in MornyeQuickRepoSetupDialog
    qd = base_kt / "ui/ditch/glass/MornyeQuickRepoSetupDialog.kt"
    if qd.exists():
        qs = qd.read_text(encoding="utf-8")
        qs = qs.replace("repoUrl.trim()", "MornyeRepositoryManager.sanitizeUrl(repoUrl)")
        qs = qs.replace(
            "MornyeRepositoryManager.addRepository(ctx, repoName, repoUrl)",
            "MornyeRepositoryManager.addRepository(ctx, repoName, MornyeRepositoryManager.sanitizeUrl(repoUrl))",
        )
        write_text(qd, normalize_kt_header(qs), dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 17: Real-Time Glass Player Peeking Gestures & Mornye registry.json/.sflx Loader.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    write_text(base_kt / "ui/ditch/glass/MornyeGlassGestureBridge.kt", GLASS_GESTURE_BRIDGE_KT, args.dry_run, stats)
    write_text(base_kt / "ditch/mornye/MornyeExtensionRepository.kt", MORNYE_SFLX_REPO_KT, args.dry_run, stats)

    patch_miniplayer_pull_up_peek(base_kt, args.dry_run, stats)
    patch_main_activity_live_peek_host(base_kt, args.dry_run, stats)
    patch_glass_player_downward_peek(base_kt, args.dry_run, stats)
    patch_mornye_repo_screens_with_sflx_cards(base_kt, args.dry_run, stats)

    print("\n" + "=" * 64)
    print(f"Ditch Part 17 Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}")
    print("Run: ./gradlew assembleFossRelease")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
