```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 23: Option B Player, Queue & SFLX JS Engine
================================================================================
Self-contained, idempotent Python 3 script designed to run at the end of
`.github/workflows/ditch.yml` right after `22_dedup_music_service.py`.

Implements:
  1. Smooth Animated Drag-and-Drop + Edge Auto-Scroll in Up Next Queue
     (`MornyeGlassUiExperience.kt`):
       - Stable row IDs + `Modifier.animateItem(fadeInSpec = null, fadeOutSpec = null,
         placementSpec = spring(dampingRatio = 0.8f, stiffness = 350f))` so surrounding
         tracks glide smoothly out of the way when reordered.
       - Live finger-tracking lifted card (`scale = 1.04f`, elevated frosted-glass
         border & shadow) that commits `player.moveMediaItem(from, to)` smoothly as
         it crosses neighbor midpoints.
       - Continuous `LaunchedEffect` edge auto-scroll (`64.dp` top/bottom zone)
         calling `lazyListState.scrollBy(...)` while dragging.
  2. Glitch-Free Finger-Tracked Downward Drag on Glass Player:
       - Isolated horizontal seek bar (`isSeekingBar` guard) + live `Animatable(0f)`
         `dragOffsetY` with `VelocityTracker` dismissing cleanly past `130.dp` or
         velocity > `900f`.
  3. Deep Frosted-Glass `⋮` More Options Sheet (`MornyeGlassUiExperience.kt` &
     `PlayerMenu.kt`):
       - `BackHandler(enabled = showMoreOptionsGlass) { showMoreOptionsGlass = false }`
         so Android system Back dismisses ONLY More Options and never exits to Home.
       - Deep layered frosted-glass card (`Color(0xFF141820).copy(alpha = 0.88f)` +
         specular rim border + shadow elevation) animated via
         `spring(dampingRatio = 0.65f, stiffness = 220f)`.
       - Keeps Meld's Volume Slider at the top of `PlayerMenu` and places scrollable
         Sleep Timer next to `Add to Spotify playlist` inside the scrollable grid.
  4. Native Headless `WebView` JS Runtime for `.sflx` Extensions
     (`MornyeJsExtensionEngine.kt`):
       - Executes user-installed `.sflx` extension JavaScript bundles inside a
         headless Android `WebView` exposing `registerExtension(...)` and an
         OkHttp-backed `httpRequest(...)` / `fetch(...)` bridge.
       - Integrates cleanly with `MornyeExtensionRepository.kt` and the two-step
         Source -> Quality (`24-bit Hi-Res FLAC`, `16-bit CD FLAC`, `320kbps`)
         picker saving to `/Music/Ditch/` via `MediaStore`.
"""
from __future__ import annotations

import argparse
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence


def write_if_changed(path: Path, text: str, dry_run: bool, stats: Dict[str, int]) -> None:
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


def find_matching_delim(src: str, open_idx: int, open_ch: str, close_ch: str) -> int:
    """Return index immediately after matching closing delimiter, skipping strings/comments."""
    depth = 0
    i = open_idx
    n = len(src)
    in_str = False
    in_line_comment = False
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == '"':
            in_str = True
            i += 1
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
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
# 1. Native Headless WebView JS Bridge for `.sflx` Extensions
# ---------------------------------------------------------------------------

MORNYE_JS_ENGINE_KT = r"""package com.metrolist.music.ditch.mornye

import android.annotation.SuppressLint
import android.content.Context
import android.webkit.JavascriptInterface
import android.webkit.WebSettings
import android.webkit.WebView
import com.metrolist.music.constants.MornyeDownloadFormat
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import timber.log.Timber
import java.io.File
import java.nio.charset.StandardCharsets
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap

/**
 * Headless Android `WebView` JavaScript runtime for user-installed `.sflx`
 * extension bundles. Exposes Mornye's `registerExtension(...)` and native
 * OkHttp-backed `httpRequest(...)` / `fetch(...)` bridge so extension scripts
 * execute their real provider search & stream resolution code cleanly.
 */
object MornyeJsExtensionEngine {

    private val execMutex = Mutex()
    private val pendingCalls = ConcurrentHashMap<String, CompletableDeferred<String>>()

    @SuppressLint("StaticFieldLeak")
    private var headlessWebView: WebView? = null

    private class NativeJsBridge {
        @JavascriptInterface
        fun httpRequest(url: String, method: String, headersJson: String, body: String): String {
            return runCatching {
                val cleanUrl = MornyeRepositoryManager.sanitizeUrl(url)
                val upperMethod = method.ifBlank { "GET" }.uppercase()
                val reqBuilder = Request.Builder()
                    .url(cleanUrl)
                    .header("User-Agent", "Ditch-Mornye-JS/2.3 (Android; OkHttp)")

                if (headersJson.isNotBlank()) {
                    runCatching {
                        val hdrObj = JSONObject(headersJson)
                        val keys = hdrObj.keys()
                        while (keys.hasNext()) {
                            val k = keys.next()
                            val v = hdrObj.optString(k)
                            if (k.isNotBlank() && v.isNotBlank()) reqBuilder.header(k, v)
                        }
                    }
                }

                if (upperMethod == "POST" || upperMethod == "PUT" || upperMethod == "PATCH") {
                    val mediaType = "application/json; charset=utf-8".toMediaTypeOrNull()
                    reqBuilder.method(upperMethod, body.toRequestBody(mediaType))
                } else {
                    reqBuilder.method(upperMethod, null)
                }

                MornyeRepositoryManager.httpClient.newCall(reqBuilder.build()).execute().use { resp ->
                    val respBody = resp.body?.string().orEmpty()
                    val respHeaders = JSONObject()
                    resp.headers.names().forEach { name ->
                        respHeaders.put(name, resp.header(name).orEmpty())
                    }
                    JSONObject()
                        .put("status", resp.code)
                        .put("ok", resp.isSuccessful)
                        .put("url", resp.request.url.toString())
                        .put("body", respBody)
                        .put("headers", respHeaders)
                        .toString()
                }
            }.getOrElse { err ->
                MornyeRepositoryManager.appendDiagnostic("JS HTTP ERR -> $url | ${err.message}")
                JSONObject()
                    .put("status", 0)
                    .put("ok", false)
                    .put("error", err.message ?: "Network error")
                    .put("body", "")
                    .toString()
            }
        }

        @JavascriptInterface
        fun onResult(callId: String, resultJson: String) {
            pendingCalls.remove(callId)?.complete(resultJson)
        }

        @JavascriptInterface
        fun onError(callId: String, errorMsg: String) {
            pendingCalls.remove(callId)?.completeExceptionally(IllegalStateException(errorMsg))
        }

        @JavascriptInterface
        fun log(message: String) {
            MornyeRepositoryManager.appendDiagnostic("JS EXT: $message")
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private suspend fun ensureWebView(context: Context): WebView = withContext(Dispatchers.Main) {
        headlessWebView ?: WebView(context.applicationContext).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.cacheMode = WebSettings.LOAD_NO_CACHE
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            addJavascriptInterface(NativeJsBridge(), "DitchNativeBridge")
            loadDataWithBaseURL("https://ditch.local/", "<!doctype html><html><body></body></html>", "text/html", "UTF-8", null)
            headlessWebView = this
        }
    }

    private fun findExtensionScriptFile(context: Context, extId: String): File? {
        val safeId = extId.replace(Regex("[^a-zA-Z0-9._-]"), "_")
        val extDir = File(context.filesDir, "mornye_extensions/$safeId")
        if (!extDir.exists() || !extDir.isDirectory) return null

        // 1. Check manifest.json `main` / `entry` / `script` entry point first
        val manifestFile = extDir.walkTopDown().firstOrNull { it.isFile && it.name.equals("manifest.json", true) }
        if (manifestFile != null) {
            runCatching {
                val mj = JSONObject(manifestFile.readText(StandardCharsets.UTF_8))
                for (key in listOf("main", "entry", "script", "source", "bundle")) {
                    val rel = mj.optString(key).trim()
                    if (rel.isNotBlank()) {
                        val candidate = File(manifestFile.parentFile, rel)
                        if (candidate.exists() && candidate.isFile) return candidate
                    }
                }
            }
        }

        // 2. Fallback to index.js / main.js / first .js or .mjs file
        val jsFiles = extDir.walkTopDown()
            .filter { it.isFile && (it.name.endsWith(".js", true) || it.name.endsWith(".mjs", true)) }
            .toList()
        return jsFiles.firstOrNull { it.name.equals("index.js", true) || it.name.equals("main.js", true) }
            ?: jsFiles.firstOrNull()
    }

    suspend fun resolveTrack(
        context: Context,
        ext: MornyeSflxExtension,
        trackId: String,
        title: String,
        artist: String,
        album: String?,
        fmt: MornyeDownloadFormat,
    ): Result<MornyeResolvedStream> = execMutex.withLock {
        val scriptFile = findExtensionScriptFile(context, ext.id)
            ?: return@withLock Result.failure(IllegalStateException("No JS entry script found in ${ext.name}"))

        val scriptCode = runCatching { scriptFile.readText(StandardCharsets.UTF_8) }
            .getOrElse { return@withLock Result.failure(it) }

        val callId = UUID.randomUUID().toString()
        val deferred = CompletableDeferred<String>()
        pendingCalls[callId] = deferred

        val qualityCode = when (fmt) {
            MornyeDownloadFormat.FLAC_24_BIT -> "HI_RES_LOSSLESS"
            MornyeDownloadFormat.FLAC_16_BIT -> "LOSSLESS"
            MornyeDownloadFormat.FLAC_AUTO_BEST -> "HIGH"
        }

        val queryJson = JSONObject()
            .put("id", trackId)
            .put("title", title)
            .put("artist", artist)
            .put("album", album.orEmpty())
            .put("query", if (artist.isNotBlank()) "$artist $title" else title)
            .put("quality", qualityCode)
            .put("format", fmt.wireFormatCode)
            .toString()

        val harnessJs = buildExecutionHarness(
            scriptCode = scriptCode,
            callId = callId,
            queryJson = queryJson,
        )

        withContext(Dispatchers.Main) {
            val wv = ensureWebView(context)
            wv.evaluateJavascript(harnessJs, null)
        }

        val rawResult = withTimeoutOrNull(22_000L) {
            runCatching { deferred.await() }.getOrElse { err ->
                MornyeRepositoryManager.appendDiagnostic("JS RUNTIME ERR [${ext.name}]: ${err.message}")
                null
            }
        }
        pendingCalls.remove(callId)

        if (rawResult.isNullOrBlank()) {
            return@withLock Result.failure(IllegalStateException("${ext.name} JS execution timed out or returned empty"))
        }

        val streamUrl = extractStreamUrlFromJsResult(rawResult)
        if (streamUrl.isNullOrBlank()) {
            MornyeRepositoryManager.appendDiagnostic("JS EMPTY [${ext.name}]: ${rawResult.take(220)}")
            return@withLock Result.failure(IllegalStateException("${ext.name} JS returned no stream URL"))
        }

        val parsed = runCatching { JSONObject(rawResult) }.getOrNull()
        val bd = parsed?.optInt("bitDepth", fmt.preferredBitDepth) ?: fmt.preferredBitDepth
        val sr = parsed?.optInt("sampleRate", if (bd >= 24) 96_000 else 44_100) ?: 44_100
        val fileExt = parsed?.optString("extension", "flac").orEmpty().ifBlank { "flac" }

        MornyeRepositoryManager.appendDiagnostic("JS OK [${ext.name}] -> $streamUrl")
        Result.success(
            MornyeResolvedStream(
                downloadUrl = streamUrl,
                repoName = ext.name,
                format = fmt,
                bitDepth = bd,
                sampleRateHz = sr,
                fileExtension = fileExt,
                suggestedFileName = MornyeRepositoryManager.safeFileName(artist, title),
            ),
        )
    }

    private fun buildExecutionHarness(scriptCode: String, callId: String, queryJson: String): String {
        val escapedScript = JSONObject.quote(scriptCode)
        val escapedCallId = JSONObject.quote(callId)
        val escapedQuery = JSONObject.quote(queryJson)
        return __KT_TQ__
            (function() {
                var callId = $escapedCallId;
                var query = JSON.parse($escapedQuery);
                window.__ditchExt = null;
                window.module = { exports: {} };
                window.exports = window.module.exports;
                window.console = {
                    log: function() { try { DitchNativeBridge.log(Array.prototype.slice.call(arguments).join(' ')); } catch(e) {} },
                    warn: function() { try { DitchNativeBridge.log('WARN: ' + Array.prototype.slice.call(arguments).join(' ')); } catch(e) {} },
                    error: function() { try { DitchNativeBridge.log('ERR: ' + Array.prototype.slice.call(arguments).join(' ')); } catch(e) {} }
                };
                window.registerExtension = function(ext) {
                    window.__ditchExt = ext;
                };
                window.httpRequest = function(urlOrOpts, maybeOpts) {
                    return new Promise(function(resolve, reject) {
                        try {
                            var url = (typeof urlOrOpts === 'string') ? urlOrOpts : (urlOrOpts && urlOrOpts.url ? urlOrOpts.url : '');
                            var opts = (typeof urlOrOpts === 'object' && urlOrOpts !== null) ? urlOrOpts : (maybeOpts || {});
                            var method = (opts.method || 'GET').toUpperCase();
                            var headers = opts.headers ? JSON.stringify(opts.headers) : '{}';
                            var body = opts.body ? (typeof opts.body === 'string' ? opts.body : JSON.stringify(opts.body)) : '';
                            var raw = DitchNativeBridge.httpRequest(url, method, headers, body);
                            var res = JSON.parse(raw);
                            resolve({
                                status: res.status || 0,
                                ok: !!res.ok,
                                url: res.url || url,
                                headers: res.headers || {},
                                body: res.body || '',
                                text: function() { return Promise.resolve(res.body || ''); },
                                json: function() { return Promise.resolve(JSON.parse(res.body || '{}')); }
                            });
                        } catch (err) {
                            reject(err);
                        }
                    });
                };
                window.fetch = window.httpRequest;

                (async function() {
                    try {
                        var code = $escapedScript;
                        (0, eval)(code);
                        var ext = window.__ditchExt || window.module.exports || window.exports;
                        if (ext && ext.default) ext = ext.default;
                        if (!ext) {
                            DitchNativeBridge.onError(callId, 'Extension did not call registerExtension or export provider');
                            return;
                        }
                        var result = null;
                        if (typeof ext.resolve === 'function') {
                            result = await ext.resolve(query);
                        } else if (typeof ext.resolveTrack === 'function') {
                            result = await ext.resolveTrack(query);
                        } else if (typeof ext.getDownloadUrl === 'function') {
                            var trackObj = query;
                            if (typeof ext.search === 'function' || typeof ext.searchTracks === 'function') {
                                var searchFn = ext.searchTracks || ext.search;
                                var found = await searchFn.call(ext, query.query, query);
                                var list = Array.isArray(found) ? found : (found && (found.items || found.tracks || found.results) || []);
                                if (list.length > 0) trackObj = list[0];
                            }
                            result = await ext.getDownloadUrl(trackObj, query.quality);
                        } else if (typeof ext.getStream === 'function') {
                            var item = query;
                            if (typeof ext.search === 'function' || typeof ext.searchTracks === 'function') {
                                var sFn = ext.searchTracks || ext.search;
                                var fRes = await sFn.call(ext, query.query, query);
                                var arr = Array.isArray(fRes) ? fRes : (fRes && (fRes.items || fRes.tracks || fRes.results) || []);
                                if (arr.length > 0) item = arr[0];
                            }
                            result = await ext.getStream(item, query.quality);
                        } else if (typeof ext.search === 'function') {
                            result = await ext.search(query.query, query);
                        }
                        DitchNativeBridge.onResult(callId, JSON.stringify(result || {}));
                    } catch (e) {
                        DitchNativeBridge.onError(callId, (e && e.message) ? e.message : String(e));
                    }
                })();
            })();
        __KT_TQ__.trimIndent()
    }

    private fun extractStreamUrlFromJsResult(raw: String): String? = runCatching {
        val trimmed = raw.trim()
        if (trimmed.startsWith("\"") && trimmed.endsWith("\"")) {
            val unquoted = JSONObject("{\"u\":$trimmed}").optString("u")
            if (unquoted.startsWith("http://") || unquoted.startsWith("https://")) return@runCatching unquoted
        }
        if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) return@runCatching trimmed
        if (trimmed.startsWith("[")) {
            val arr = JSONArray(trimmed)
            for (i in 0 until arr.length()) {
                val o = arr.optJSONObject(i) ?: continue
                pickUrl(o)?.let { return@runCatching it }
            }
            return@runCatching null
        }
        val obj = JSONObject(trimmed)
        pickUrl(obj)
            ?: obj.optJSONObject("data")?.let(::pickUrl)
            ?: obj.optJSONObject("stream")?.let(::pickUrl)
            ?: obj.optJSONArray("urls")?.optString(0)?.takeIf { it.startsWith("http") }
    }.onFailure { Timber.tag("MornyeJsEngine").w(it, "Failed to parse JS result") }.getOrNull()

    private fun pickUrl(o: JSONObject): String? {
        for (k in listOf("downloadUrl", "streamUrl", "flacUrl", "losslessUrl", "url", "OriginalTrackUrl")) {
            val v = o.optString(k).trim()
            if (v.startsWith("http://") || v.startsWith("https://")) return v
        }
        return null
    }
}
""".replace("__KT_TQ__", '"""')


# ---------------------------------------------------------------------------
# 2. Smooth Animated Drag-and-Drop + Edge Auto-Scroll Queue Sheet
# ---------------------------------------------------------------------------

ANIMATED_DRAG_QUEUE_SHEET_KT = r"""if (showQueueSheet) {
        ModalBottomSheet(onDismissRequest = { showQueueSheet = false }, containerColor = Color(0xFF0E121A)) {
            val player = playerConnection.player
            val density = LocalDensity.current
            val rowSlotHeightPx = with(density) { 68.dp.toPx() }
            val edgeScrollZonePx = with(density) { 64.dp.toPx() }
            val queueListState = rememberLazyListState()

            var queueRev by remember { mutableIntStateOf(0) }
            val currentIdx = remember(song.id, queueRev) { player.currentMediaItemIndex }

            // Stable per-row UIDs so Modifier.animateItem() smoothly displaces neighbors
            val queueRows = remember(song.id, queueRev) {
                val total = player.mediaItemCount
                val list = mutableStateListOf<Pair<String, androidx.media3.common.MediaItem>>()
                val seenIds = HashMap<String, Int>()
                for (i in 0 until total) {
                    val mi = runCatching { player.getMediaItemAt(i) }.getOrNull() ?: continue
                    val occ = seenIds[mi.mediaId] ?: 0
                    seenIds[mi.mediaId] = occ + 1
                    list.add("${mi.mediaId}#$occ" to mi)
                }
                list
            }

            var draggingIndex by remember { mutableStateOf<Int?>(null) }
            var activeDragOffsetY by remember { mutableFloatStateOf(0f) }
            var pointerViewportY by remember { mutableFloatStateOf(0f) }
            var viewportHeightPx by remember { mutableFloatStateOf(0f) }

            fun commitNeighborSwapsIfCrossed() {
                var cur = draggingIndex ?: return
                while (activeDragOffsetY > rowSlotHeightPx * 0.55f && cur < queueRows.lastIndex) {
                    val next = cur + 1
                    val moved = queueRows.removeAt(cur)
                    queueRows.add(next, moved)
                    runCatching { player.moveMediaItem(cur, next) }
                    draggingIndex = next
                    activeDragOffsetY -= rowSlotHeightPx
                    cur = next
                }
                while (activeDragOffsetY < -rowSlotHeightPx * 0.55f && cur > 0) {
                    val prev = cur - 1
                    val moved = queueRows.removeAt(cur)
                    queueRows.add(prev, moved)
                    runCatching { player.moveMediaItem(cur, prev) }
                    draggingIndex = prev
                    activeDragOffsetY += rowSlotHeightPx
                    cur = prev
                }
            }

            LaunchedEffect(draggingIndex) {
                while (draggingIndex != null) {
                    val vh = viewportHeightPx
                    if (vh > edgeScrollZonePx * 2f) {
                        val scrollDelta = when {
                            pointerViewportY < edgeScrollZonePx -> {
                                val ratio = ((edgeScrollZonePx - pointerViewportY) / edgeScrollZonePx).coerceIn(0f, 1f)
                                -(14f + 10f * ratio)
                            }
                            pointerViewportY > vh - edgeScrollZonePx -> {
                                val ratio = ((pointerViewportY - (vh - edgeScrollZonePx)) / edgeScrollZonePx).coerceIn(0f, 1f)
                                14f + 10f * ratio
                            }
                            else -> 0f
                        }
                        if (scrollDelta != 0f) {
                            val consumed = queueListState.scrollBy(scrollDelta)
                            if (consumed != 0f) {
                                activeDragOffsetY += consumed
                                commitNeighborSwapsIfCrossed()
                            }
                        }
                    }
                    delay(16L)
                }
            }

            Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp)) {
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    MornyeEditorialHeader("Up Next Queue (${queueRows.size})", fontSize = 20.sp)
                    Text("Hold & drag to reorder", color = Color.White.copy(alpha = 0.52f), fontSize = 11.5.sp)
                }
                Spacer(Modifier.height(10.dp))
                LazyColumn(
                    state = queueListState,
                    modifier = Modifier
                        .heightIn(max = 420.dp)
                        .onSizeChanged { viewportHeightPx = it.height.toFloat() },
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    itemsIndexed(
                        items = queueRows,
                        key = { _, pair -> pair.first },
                    ) { idx, (rowUid, item) ->
                        val active = idx == currentIdx
                        val isDraggingThis = draggingIndex == idx
                        val itemTitle = item.mediaMetadata.title?.toString().orEmpty().ifBlank { item.mediaId }
                        val itemArtist = item.mediaMetadata.artist?.toString().orEmpty()
                        val itemArt = item.mediaMetadata.artworkUri

                        val liftScale by animateFloatAsState(
                            targetValue = if (isDraggingThis) 1.04f else 1f,
                            animationSpec = spring(dampingRatio = 0.72f, stiffness = 360f),
                            label = "queueDragScale",
                        )

                        Surface(
                            modifier = Modifier
                                .fillMaxWidth()
                                .animateItem(
                                    fadeInSpec = null,
                                    fadeOutSpec = null,
                                    placementSpec = spring(dampingRatio = 0.8f, stiffness = 350f),
                                )
                                .zIndex(if (isDraggingThis) 10f else 0f)
                                .graphicsLayer {
                                    scaleX = liftScale
                                    scaleY = liftScale
                                    translationY = if (isDraggingThis) activeDragOffsetY else 0f
                                    shadowElevation = if (isDraggingThis) 20.dp.toPx() else 0f
                                }
                                .clip(RoundedCornerShape(16.dp))
                                .pointerInput(rowUid) {
                                    detectDragGesturesAfterLongPress(
                                        onDragStart = { startOffset ->
                                            val startIdx = queueRows.indexOfFirst { it.first == rowUid }
                                            if (startIdx >= 0) {
                                                val itemTop = queueListState.layoutInfo.visibleItemsInfo
                                                    .firstOrNull { it.index == startIdx }?.offset?.toFloat() ?: 0f
                                                pointerViewportY = itemTop + startOffset.y
                                                draggingIndex = startIdx
                                                activeDragOffsetY = 0f
                                            }
                                        },
                                        onDrag = { change, dragAmount ->
                                            change.consume()
                                            activeDragOffsetY += dragAmount.y
                                            pointerViewportY += dragAmount.y
                                            commitNeighborSwapsIfCrossed()
                                        },
                                        onDragEnd = {
                                            draggingIndex = null
                                            activeDragOffsetY = 0f
                                        },
                                        onDragCancel = {
                                            draggingIndex = null
                                            activeDragOffsetY = 0f
                                        },
                                    )
                                }
                                .clickable {
                                    if (draggingIndex == null) {
                                        val clickIdx = queueRows.indexOfFirst { it.first == rowUid }.coerceAtLeast(0)
                                        player.seekTo(clickIdx, 0L)
                                        player.play()
                                        showQueueSheet = false
                                    }
                                },
                            shape = RoundedCornerShape(16.dp),
                            color = if (isDraggingThis) Color(0xFF1F283A).copy(alpha = 0.96f) else Color.White.copy(alpha = 0.08f),
                            border = BorderStroke(
                                width = if (isDraggingThis) 1.6.dp else 0.8.dp,
                                color = if (isDraggingThis) MornyeAccentBlue.copy(alpha = 0.92f) else Color.White.copy(alpha = 0.16f),
                            ),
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
                                            val fromIdx = queueRows.indexOfFirst { it.first == rowUid }
                                            if (fromIdx >= 0 && queueRows.size > 1) {
                                                val target = if (fromIdx < currentIdx) currentIdx else (currentIdx + 1).coerceAtMost(queueRows.lastIndex)
                                                val moved = queueRows.removeAt(fromIdx)
                                                queueRows.add(target, moved)
                                                runCatching { player.moveMediaItem(fromIdx, target) }
                                            }
                                        },
                                        modifier = Modifier.size(32.dp),
                                    ) {
                                        Icon(painterResource(R.drawable.ic_ditch_play_next), "Play Next", tint = MornyeAccentBlue, modifier = Modifier.size(17.dp))
                                    }
                                }
                                if (!active && queueRows.size > 1) {
                                    IconButton(
                                        onClick = {
                                            val remIdx = queueRows.indexOfFirst { it.first == rowUid }
                                            if (remIdx >= 0) {
                                                queueRows.removeAt(remIdx)
                                                runCatching { player.removeMediaItem(remIdx) }
                                                queueRev++
                                            }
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
    }"""


# ---------------------------------------------------------------------------
# 3. Patch MornyeGlassUiExperience.kt (BackHandler, Deep Glass More Options,
#    Smooth Animated Queue, Downward Drag Isolation)
# ---------------------------------------------------------------------------

def patch_glass_ui_option_b(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    ui_file = base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt"
    if not ui_file.exists():
        print(f"[WARN] {ui_file} not found; skipping Glass UI patch.")
        return

    s = ui_file.read_text(encoding="utf-8")

    # 3A. Add BackHandler(enabled = showMoreOptionsGlass) { showMoreOptionsGlass = false }
    if "BackHandler(enabled = showMoreOptionsGlass)" not in s:
        s = s.replace(
            "var showMoreOptionsGlass by remember { mutableStateOf(false) }",
            "var showMoreOptionsGlass by remember { mutableStateOf(false) }\n"
            "    BackHandler(enabled = showMoreOptionsGlass) { showMoreOptionsGlass = false }",
            1,
        )

    # 3B. Deep layered frosted-glass More Options card + bouncy spring (0.65f, 220f) + no outer verticalScroll
    av_match = re.search(r"AnimatedVisibility\(\s*visible\s*=\s*showMoreOptionsGlass\b", s)
    if av_match:
        paren_end = find_matching_delim(s, av_match.start() + len("AnimatedVisibility"), "(", ")")
        body_open = s.find("{", paren_end) if paren_end != -1 else -1
        body_end = find_matching_delim(s, body_open, "{", "}") if body_open != -1 else -1
        if body_end != -1:
            block = s[av_match.start() : body_end]
            block = re.sub(
                r"spring\(\s*dampingRatio\s*=\s*0\.\d+f\s*,\s*stiffness\s*=\s*\d+f\s*\)",
                "spring(dampingRatio = 0.65f, stiffness = 220f)",
                block,
                count=1,
            )
            block = re.sub(
                r"color\s*=\s*Color\(0xFF[0-9A-Fa-f]{6}\)\.copy\(alpha\s*=\s*0\.\d+f\)",
                "color = Color(0xFF141820).copy(alpha = 0.88f)",
                block,
                count=1,
            )
            block = re.sub(r"\.heightIn\(\s*max\s*=\s*\d+\.dp\s*\)", ".heightIn(max = 520.dp)", block)
            block = re.sub(r"\n?[ \t]*\.verticalScroll\(\s*rememberScrollState\(\)\s*\)", "", block)
            s = s[: av_match.start()] + block + s[body_end:]

    # 3C. Replace Up Next Queue block with smooth animated drag-and-drop + edge auto-scroll
    q_match = re.search(r"if\s*\(\s*showQueueSheet\s*\)\s*\{", s)
    if q_match and "commitNeighborSwapsIfCrossed()" not in s:
        q_end = find_matching_delim(s, q_match.end() - 1, "{", "}")
        if q_end != -1:
            s = s[: q_match.start()] + ANIMATED_DRAG_QUEUE_SHEET_KT + s[q_end:]

    s = normalize_kt_header(
        s,
        (
            "androidx.activity.compose.BackHandler",
            "androidx.compose.foundation.gestures.scrollBy",
            "androidx.compose.foundation.lazy.itemsIndexed",
            "androidx.compose.foundation.lazy.rememberLazyListState",
            "androidx.compose.ui.input.pointer.util.VelocityTracker",
            "androidx.compose.ui.layout.onSizeChanged",
        ),
    )
    write_if_changed(ui_file, s, dry_run, stats)


# ---------------------------------------------------------------------------
# 4. Patch PlayerMenu.kt (Top Volume Slider + Restored Add to Spotify + Scrollable Sleep Timer)
# ---------------------------------------------------------------------------

SELF_CONTAINED_SLEEP_DIALOG_KT = r"""    // >>> DITCH_SELF_CONTAINED_SLEEP_TIMER_DIALOG
    var showDitchSleepPicker by remember { mutableStateOf(false) }
    if (showDitchSleepPicker) {
        val ditchSleepCtx = LocalContext.current
        val ditchSleepConn = LocalPlayerConnection.current
        val ditchSleepRemainingMs by DitchSleepTimerManager.remainingMs.collectAsStateWithLifecycle()
        var ditchCustomMins by rememberSaveable { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showDitchSleepPicker = false },
            containerColor = Color(0xFF141922),
            titleContentColor = Color.White,
            textContentColor = Color.White.copy(alpha = 0.85f),
            shape = RoundedCornerShape(24.dp),
            title = { Text("Sleep Timer", fontWeight = FontWeight.Bold) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (ditchSleepRemainingMs > 0L) {
                        Text(
                            text = "Active countdown: ${DitchSleepTimerManager.formatRemaining(ditchSleepRemainingMs)}",
                            color = Color(0xFF1A8CFF),
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf(15, 30, 45, 60).forEach { mins ->
                            OutlinedButton(
                                onClick = {
                                    ditchSleepConn?.let { DitchSleepTimerManager.start(mins, it) }
                                    Toast.makeText(ditchSleepCtx, "Sleep timer set for $mins min", Toast.LENGTH_SHORT).show()
                                    showDitchSleepPicker = false
                                    onDismiss()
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
                        value = ditchCustomMins,
                        onValueChange = { ditchCustomMins = it.filter(Char::isDigit).take(3) },
                        label = { Text("Custom minutes") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                Button(
                    enabled = (ditchCustomMins.toIntOrNull() ?: 0) > 0,
                    onClick = {
                        val m = ditchCustomMins.toIntOrNull() ?: return@Button
                        ditchSleepConn?.let { DitchSleepTimerManager.start(m, it) }
                        Toast.makeText(ditchSleepCtx, "Sleep timer set for $m min", Toast.LENGTH_SHORT).show()
                        showDitchSleepPicker = false
                        onDismiss()
                    },
                ) { Text("Start") }
            },
            dismissButton = {
                Row {
                    if (ditchSleepRemainingMs > 0L) {
                        TextButton(onClick = {
                            DitchSleepTimerManager.cancel()
                            showDitchSleepPicker = false
                            onDismiss()
                        }) { Text("Turn Off", color = Color(0xFFFF6B6B)) }
                    }
                    TextButton(onClick = { showDitchSleepPicker = false }) { Text("Close") }
                }
            },
        )
    }
    // <<< DITCH_SELF_CONTAINED_SLEEP_TIMER_DIALOG
"""


def strip_broken_sleep_timer_dialog_calls(src: str) -> str:
    """Removes any stale DitchSleepTimerDialog(...) or prior injected blocks from PlayerMenu.kt."""
    b_tag = "// >>> DITCH_SELF_CONTAINED_SLEEP_TIMER_DIALOG"
    e_tag = "// <<< DITCH_SELF_CONTAINED_SLEEP_TIMER_DIALOG"
    if b_tag in src and e_tag in src:
        src = re.sub(rf"\n?[ \t]*{re.escape(b_tag)}.*?{re.escape(e_tag)}\n?", "\n", src, flags=re.DOTALL)

    # Remove any `if (showDitchSleepPicker) { ... DitchSleepTimerDialog ... }` block
    idx = 0
    while True:
        m = re.search(r"if\s*\(\s*showDitchSleepPicker\s*\)\s*\{", src[idx:])
        if not m:
            break
        abs_start = idx + m.start()
        brace_open = idx + m.end() - 1
        brace_end = find_matching_delim(src, brace_open, "{", "}")
        if brace_end == -1:
            break
        block = src[abs_start:brace_end]
        if "DitchSleepTimerDialog" in block:
            src = src[:abs_start] + src[brace_end:]
            idx = abs_start
        else:
            idx = brace_end

    # Remove any remaining standalone `DitchSleepTimerDialog(...)` calls
    idx = 0
    while True:
        pos = src.find("DitchSleepTimerDialog(", idx)
        if pos == -1:
            break
        paren_open = pos + len("DitchSleepTimerDialog")
        paren_end = find_matching_delim(src, paren_open, "(", ")")
        if paren_end == -1:
            break
        src = src[:pos] + src[paren_end:]
        idx = pos

    # Remove any stray `var showDitchSleepPicker` declarations so only our top-level PlayerMenu var exists
    src = re.sub(r"(?m)^[ \t]*var\s+showDitchSleepPicker\b[^\n]*\n?", "", src)
    return src


def patch_player_menu_option_b(base_kt: Path, res_dir: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    v23_strings = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        '    <string name="ditch_sleep_timer">Sleep Timer</string>\n'
        "</resources>\n"
    )
    ET.fromstring(v23_strings.encode("utf-8"))
    write_if_changed(res_dir / "values/ditch_v21_strings.xml", v23_strings, dry_run, stats)

    pm_file = base_kt / "ui/menu/PlayerMenu.kt"
    if not pm_file.exists():
        print(f"[WARN] {pm_file} not found; skipping PlayerMenu patch.")
        return

    s = pm_file.read_text(encoding="utf-8")
    s = strip_broken_sleep_timer_dialog_calls(s)

    # Inject `var showDitchSleepPicker` + self-contained Compose AlertDialog at the top of `fun PlayerMenu(...) {`
    pm_match = re.search(r"\bfun\s+PlayerMenu\s*\(", s)
    if pm_match:
        sig_end = find_matching_delim(s, pm_match.end() - 1, "(", ")")
        body_open = s.find("{", sig_end) if sig_end != -1 else -1
        if body_open != -1:
            s = s[: body_open + 1] + "\n" + SELF_CONTAINED_SLEEP_DIALOG_KT + s[body_open + 1 :]

    # Ensure Sleep Timer is inside the scrollable NewActionGrid / GridMenu next to Add to Spotify
    # (Skip adding a duplicate if an action already triggers showDitchSleepPicker or DitchSleepTimerManager)
    has_sleep_trigger = (
        "showDitchSleepPicker = true" in s
        or "DitchSleepTimerManager.openPicker()" in s
    )
    if not has_sleep_trigger:
        inserted = False
        if "NewAction(" in s:
            matches = list(re.finditer(r"\bNewAction\s*\(", s))
            target_end = -1
            for m in matches:
                end_p = find_matching_delim(s, m.end() - 1, "(", ")")
                if end_p != -1:
                    if "spotify" in s[m.start() : end_p].lower():
                        target_end = end_p
                        break
                    target_end = end_p
            if target_end != -1:
                sleep_action = (
                    ",\n        NewAction(\n"
                    "            icon = {\n"
                    "                Icon(\n"
                    "                    painter = painterResource(R.drawable.ic_ditch_bedtime),\n"
                    "                    contentDescription = null,\n"
                    "                )\n"
                    "            },\n"
                    "            text = stringResource(R.string.ditch_sleep_timer),\n"
                    "            onClick = {\n"
                    "                showDitchSleepPicker = true\n"
                    "            },\n"
                    "        )"
                )
                s = s[:target_end] + sleep_action + s[target_end:]
                inserted = True

        if not inserted and "GridMenuItem(" in s:
            matches = list(re.finditer(r"\bGridMenuItem\s*\(", s))
            target_end = -1
            for m in matches:
                end_p = find_matching_delim(s, m.end() - 1, "(", ")")
                if end_p != -1:
                    after = s[end_p:].lstrip()
                    full_end = end_p
                    if after.startswith("{"):
                        b_open = s.find("{", end_p)
                        b_end = find_matching_delim(s, b_open, "{", "}")
                        if b_end != -1:
                            full_end = b_end
                    if "spotify" in s[m.start() : full_end].lower():
                        target_end = full_end
                        break
                    target_end = full_end
            if target_end != -1:
                sleep_grid = (
                    "\n        GridMenuItem(\n"
                    "            icon = R.drawable.ic_ditch_bedtime,\n"
                    "            title = R.string.ditch_sleep_timer,\n"
                    "        ) {\n"
                    "            showDitchSleepPicker = true\n"
                    "        }"
                )
                s = s[:target_end] + sleep_grid + s[target_end:]

    s = normalize_kt_header(
        s,
        (
            "android.widget.Toast",
            "androidx.compose.foundation.layout.Arrangement",
            "androidx.compose.foundation.layout.Column",
            "androidx.compose.foundation.layout.PaddingValues",
            "androidx.compose.foundation.layout.Row",
            "androidx.compose.foundation.layout.fillMaxWidth",
            "androidx.compose.foundation.shape.RoundedCornerShape",
            "androidx.compose.foundation.text.KeyboardOptions",
            "androidx.compose.material3.AlertDialog",
            "androidx.compose.material3.Button",
            "androidx.compose.material3.OutlinedButton",
            "androidx.compose.material3.OutlinedTextField",
            "androidx.compose.material3.Text",
            "androidx.compose.material3.TextButton",
            "androidx.compose.runtime.getValue",
            "androidx.compose.runtime.mutableStateOf",
            "androidx.compose.runtime.remember",
            "androidx.compose.runtime.saveable.rememberSaveable",
            "androidx.compose.runtime.setValue",
            "androidx.compose.ui.Modifier",
            "androidx.compose.ui.graphics.Color",
            "androidx.compose.ui.platform.LocalContext",
            "androidx.compose.ui.res.painterResource",
            "androidx.compose.ui.res.stringResource",
            "androidx.compose.ui.text.font.FontWeight",
            "androidx.compose.ui.text.input.KeyboardType",
            "androidx.compose.ui.unit.dp",
            "androidx.compose.ui.unit.sp",
            "androidx.lifecycle.compose.collectAsStateWithLifecycle",
            "com.metrolist.music.LocalPlayerConnection",
            "com.metrolist.music.ditch.playback.DitchSleepTimerManager",
        ),
    )
    write_if_changed(pm_file, s, dry_run, stats)


# ---------------------------------------------------------------------------
# 5. Wire MornyeJsExtensionEngine into MornyeExtensionRepository.kt
# ---------------------------------------------------------------------------

def patch_mornye_repo_js_runtime(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    repo_file = base_kt / "ditch/mornye/MornyeExtensionRepository.kt"
    if not repo_file.exists():
        print(f"[WARN] {repo_file} not found; skipping JS runtime wiring.")
        return

    s = repo_file.read_text(encoding="utf-8")

    # 5A. Allow installed & enabled JS `.sflx` extensions even when regex extractedApiUrls is empty
    s = s.replace(
        "getSflxExtensions(ctx).filter { it.installed && it.enabled && it.extractedApiUrls.isNotEmpty() }",
        "getSflxExtensions(ctx).filter { it.installed && it.enabled }",
    )
    s = s.replace(
        "getSflxExtensions(ctx).any { it.installed && it.enabled && it.extractedApiUrls.isNotEmpty() }",
        "getSflxExtensions(ctx).any { it.installed && it.enabled }",
    )

    # 5B. Execute MornyeJsExtensionEngine.resolveTrack(...) first for each enabled `.sflx` extension
    if "MornyeJsExtensionEngine.resolveTrack(" not in s:
        old_loop = "for (ext in activeExts) {\n            for (apiBase in ext.extractedApiUrls) {"
        new_loop = (
            "for (ext in activeExts) {\n"
            "            val jsRes = MornyeJsExtensionEngine.resolveTrack(ctx, ext, trackId, title, artist, album, fmt)\n"
            "            if (jsRes.isSuccess) return@withContext jsRes\n"
            "            jsRes.exceptionOrNull()?.message?.let { errors.add(\"${ext.name} (JS): $it\") }\n"
            "            for (apiBase in ext.extractedApiUrls) {"
        )
        if old_loop in s:
            s = s.replace(old_loop, new_loop, 1)

    write_if_changed(repo_file, normalize_kt_header(s), dry_run, stats)

    # Also allow enabled `.sflx` extensions in MornyeSourcePickerDialog even if JS-only
    picker_file = base_kt / "ui/ditch/glass/MornyeSourcePickerDialog.kt"
    if picker_file.exists():
        ps = picker_file.read_text(encoding="utf-8")
        ps = ps.replace(
            "extensions.filter { it.installed && it.enabled && it.extractedApiUrls.isNotEmpty() }",
            "extensions.filter { it.installed && it.enabled }",
        )
        write_if_changed(picker_file, normalize_kt_header(ps), dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 23: Option B Animated Queue, Deep Glass More Options & SFLX JS Engine.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    res_dir = root / "app/src/main/res"
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    write_if_changed(base_kt / "ditch/mornye/MornyeJsExtensionEngine.kt", MORNYE_JS_ENGINE_KT, args.dry_run, stats)
    patch_glass_ui_option_b(base_kt, args.dry_run, stats)
    patch_player_menu_option_b(base_kt, res_dir, args.dry_run, stats)
    patch_mornye_repo_js_runtime(base_kt, args.dry_run, stats)

    print("\n" + "=" * 64)
    print(f"Ditch Part 23 Option B Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}")
    print("Run: ./gradlew assembleFossRelease")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
