```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 13: Final Production Polish
================================================================
Self-contained, idempotent script designed to run right after `ditch_v4_master.py`
at the end of `.github/workflows/ditch.yml`.

Implements & verifies:
  1. Bulletproof Mornye FLAC Downloader & Repo Engine:
     - Prominent "Additional Features (Mornye FLAC Repos, Offline & EQ)" card pinned
       at the top of `SettingsScreen.kt` across ALL 3 UI modes.
     - Direct Repo Setup Fallback Dialog (`MornyeQuickRepoSetupDialog`) triggered
       immediately whenever "Download FLAC" is tapped with no repo configured yet.
     - Resilient OkHttp multi-schema FLAC resolver (Mornye / Tidal / Qobuz /
       Subsonic / custom JSON, 25s timeout, redirects, automatic repo fallback),
       public `/Music/Ditch/` MediaStore / SAF writer, `MediaScannerConnection`,
       and live notification-shade progress + exact error toasts.
  2. App Name "Ditch" (`values*/app_name.xml` & `strings.xml` + `AndroidManifest.xml`
     with `tools:replace="android:label"`), `versionName = "1.0.0-ditch"`, and
     6-slot Icon Switcher (5 PNGs from root `ditch_icons/` + 1 `+ Custom`).
  3. Glass UI Library Tab & Draggable Refractive Nav Pill:
     - Fixes tapping/sliding to Library in `MornyeDraggableNavPill` (`Glass UI`).
     - Shows Online + Offline playlists when online; filters to Offline/Both offline.
     - Keeps Meld Theme / AMOLED Black / Player settings accessible in all 3 modes.
  4. Glass Player Synced Heart (Like) Icon & Accurate Tappable Audio Quality Pill:
     - Frosted-glass Heart toggle synced via `playerConnection.toggleLike()`.
     - Real source-format inspection (`OPUS • 160k` / `AAC` / `MP3` / `16-bit FLAC` /
       `24-bit Hi-Res` ONLY for genuine lossless >= 24-bit) + tappable frosted-glass
       Audio Signal & Codec Inspector sheet.
  5. Offline Playback Lock, Folder-Only Scanner & Upgraded M3U Importer matching
     BOTH Meld's Room `SongEntity` database AND Android `MediaStore.Audio`.
  6. Safe Navigation Graph Registration & Safe Navigation Helper across
     `NavigationBuilder.kt`, `ThemeScreen.kt`, and `SettingsScreen.kt`.
"""
from __future__ import annotations

import argparse
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence

ANDROID_NS = "http://schemas.android.com/apk/res/android"
TOOLS_NS = "http://schemas.android.com/tools"

EXTRA_VECTORS: Dict[str, str] = {
    "ic_ditch_heart_filled": "M12,21.35l-1.45,-1.32C5.4,15.36 2,12.28 2,8.5 2,5.42 4.42,3 7.5,3c1.74,0 3.41,0.81 4.5,2.09C13.09,3.81 14.76,3 16.5,3 19.58,3 22,5.42 22,8.5c0,3.78 -3.4,6.86 -8.55,11.54L12,21.35z",
    "ic_ditch_heart_outline": "M16.5,3c-1.74,0 -3.41,0.81 -4.5,2.09C10.91,3.81 9.24,3 7.5,3 4.42,3 2,5.42 2,8.5c0,3.78 3.4,6.86 8.55,11.54L12,21.35l1.45,-1.32C18.6,15.36 22,12.28 22,8.5 22,5.42 19.58,3 16.5,3zM12.1,18.55l-0.1,0.1 -0.1,-0.1C7.14,14.24 4,11.39 4,8.5 4,6.5 5.5,5 7.5,5c1.54,0 3.04,0.99 3.57,2.36h1.87C13.46,5.99 14.96,5 16.5,5c2,0 3.5,1.5 3.5,3.5 0,2.89 -3.14,5.74 -7.9,10.05z",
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
# 1. Branding ("Ditch"), Version ("1.0.0-ditch"), Heart Vectors & Workflow
# ---------------------------------------------------------------------------

def patch_branding_version_and_vectors(repo_root: Path, res_dir: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    for name, path_data in EXTRA_VECTORS.items():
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
        write_text(res_dir / "drawable" / f"{name}.xml", vx, dry_run, stats)

    gradle = repo_root / "app/build.gradle.kts"
    if gradle.exists():
        g = gradle.read_text(encoding="utf-8")
        g = re.sub(r'(\bapplicationId\s*=\s*")[^"]+(")', r'\g<1>com.ditch.music\2', g)
        g = re.sub(r'(\bversionName\s*=\s*")[^"]+(")', r'\g<1>1.0.0-ditch\2', g)
        write_text(gradle, g, dry_run, stats)

    app_name_re = re.compile(r'(<string\s+name="app_name"[^>]*>)(.*?)(</string>)', flags=re.DOTALL)
    dup_line_re = re.compile(r'(?m)^[ \t]*<string\s+name="app_name"[^>]*>.*?</string>\s*\n?', flags=re.DOTALL)
    app_name_files = sorted(res_dir.rglob("values*/app_name.xml")) if res_dir.exists() else []
    has_dedicated = bool(app_name_files)

    for ap_f in app_name_files:
        txt = ap_f.read_text(encoding="utf-8")
        new_txt = app_name_re.sub(r"\g<1>Ditch\3", txt) if app_name_re.search(txt) else re.sub(
            r"(<resources[^>]*>)", r'\1\n    <string name="app_name">Ditch</string>', txt, count=1
        )
        ET.fromstring(new_txt.encode("utf-8"))
        write_text(ap_f, new_txt, dry_run, stats)

    if res_dir.exists():
        for sp in sorted(res_dir.rglob("values*/strings.xml")):
            txt = sp.read_text(encoding="utf-8")
            if 'name="app_name"' not in txt:
                continue
            new_txt = dup_line_re.sub("", txt) if has_dedicated else app_name_re.sub(r"\g<1>Ditch\3", txt)
            ET.fromstring(new_txt.encode("utf-8"))
            write_text(sp, new_txt, dry_run, stats)

    manifest = repo_root / "app/src/main/AndroidManifest.xml"
    if manifest.exists():
        raw = manifest.read_text(encoding="utf-8")
        ET.register_namespace("android", ANDROID_NS)
        ET.register_namespace("tools", TOOLS_NS)
        for pfx, uri in re.findall(r'xmlns:([A-Za-z0-9_]+)="([^"]+)"', raw):
            if pfx not in ("android", "tools"):
                ET.register_namespace(pfx, uri)

        root = ET.fromstring(raw.encode("utf-8"))
        app = root.find("application")
        if app is not None:
            lbl = f"{{{ANDROID_NS}}}label"
            rep = f"{{{TOOLS_NS}}}replace"
            app.set(lbl, "Ditch")
            reps = [x.strip() for x in app.get(rep, "").split(",") if x.strip()]
            if "android:label" not in reps:
                reps.append("android:label")
            app.set(rep, ",".join(reps))
            for tag in ("activity", "activity-alias"):
                for elem in app.findall(tag):
                    elem.set(lbl, "Ditch")

        if hasattr(ET, "indent"):
            ET.indent(root, space="    ", level=0)
        out_xml = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8") + "\n"
        ET.fromstring(out_xml.encode("utf-8"))
        write_text(manifest, out_xml, dry_run, stats)


# ---------------------------------------------------------------------------
# 2. Bulletproof OkHttp Mornye Repo Engine + Direct Repo Setup Fallback +
#    Notification-Shade Progress & Public Storage FLAC Writer
# ---------------------------------------------------------------------------

MORNYE_REPO_V13_KT = r"""package com.metrolist.music.ditch.mornye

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
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import timber.log.Timber
import java.net.URLEncoder
import java.util.UUID
import java.util.concurrent.TimeUnit

data class MornyeExtensionRepo(
    val id: String,
    val name: String,
    val baseUrl: String,
    val manifestPath: String = "/manifest.json",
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
    ) {
        val clean = baseUrl.trim().trimEnd('/')
        if (!clean.startsWith("http://") && !clean.startsWith("https://")) return
        val cur = getRepositories(ctx)
            .filterNot { it.baseUrl.contains("mornye.ditch.local", ignoreCase = true) }
            .toMutableList()
        val label = name.trim().ifBlank {
            clean.removePrefix("https://").removePrefix("http://").substringBefore('/')
        }
        cur.add(
            MornyeExtensionRepo(
                id = "repo_${UUID.randomUUID().toString().take(8)}",
                name = label,
                baseUrl = clean,
                manifestPath = manifestPath.trim().ifBlank { "/manifest.json" },
                customHeaders = headers.trim(),
                enabled = true,
                priority = cur.size,
                supportsHiRes24Bit = hiRes,
                lastStatus = "Configured",
            ),
        )
        saveRepositories(ctx, cur)
    }

    suspend fun toggleRepository(ctx: Context, id: String, enabled: Boolean) =
        saveRepositories(ctx, getRepositories(ctx).map { if (it.id == id) it.copy(enabled = enabled) else it })

    suspend fun removeRepository(ctx: Context, id: String) =
        saveRepositories(ctx, getRepositories(ctx).filterNot { it.id == id })

    suspend fun updateRepositoryStatus(ctx: Context, id: String, status: String) =
        saveRepositories(ctx, getRepositories(ctx).map { if (it.id == id) it.copy(lastStatus = status) else it })

    private fun Request.Builder.applyMornyeHeaders(rawHeaders: String): Request.Builder {
        header("User-Agent", "Ditch-Mornye/1.0 (Android; OkHttp)")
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

    suspend fun testRepositoryConnection(repo: MornyeExtensionRepo): MornyeRepoHealthResult = withContext(Dispatchers.IO) {
        val t0 = System.currentTimeMillis()
        val probeUrl = if (repo.baseUrl.endsWith(".json", true)) repo.baseUrl else joinUrl(repo.baseUrl, repo.manifestPath)
        runCatching {
            val req = Request.Builder().url(probeUrl).applyMornyeHeaders(repo.customHeaders).build()
            httpClient.newCall(req).execute().use { resp ->
                val dt = System.currentTimeMillis() - t0
                val body = resp.body?.string().orEmpty()
                val ok = resp.isSuccessful
                val msg = if (ok) {
                    val schema = when {
                        body.contains("tidal", true) -> "Tidal HiFi"
                        body.contains("qobuz", true) -> "Qobuz Studio"
                        body.contains("subsonic", true) -> "Subsonic FLAC"
                        body.contains("deezer", true) -> "Deezer FLAC"
                        else -> "Mornye JSON"
                    }
                    "Online ($schema • HTTP ${resp.code} • ${dt}ms)"
                } else {
                    "HTTP ${resp.code} (${dt}ms)"
                }
                MornyeRepoHealthResult(ok, dt, resp.code, msg)
            }
        }.getOrElse { e ->
            MornyeRepoHealthResult(false, System.currentTimeMillis() - t0, -1, "Network error: ${e.message?.take(60) ?: "Unreachable"}")
        }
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
            val res = querySingleRepository(repo, trackId, title, artist, album, fmt, maxSr)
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
        val enc = { s: String -> URLEncoder.encode(s, "UTF-8") }
        val qStr = if (artist.isNotBlank()) "$artist $title" else title
        val base = repo.baseUrl.trimEnd('/')

        val endpoints = buildList {
            if (base.endsWith(".json", true)) {
                add(base)
            } else {
                add(joinUrl(base, "/api/v1/resolve?id=${enc(id)}&title=${enc(title)}&artist=${enc(artist)}&format=${enc(fmt.wireFormatCode)}&maxSampleRate=$maxSr"))
                add(joinUrl(base, "/search/?s=${enc(qStr)}&quality=HI_RES_LOSSLESS"))
                add(joinUrl(base, "/search?q=${enc(qStr)}&format=flac"))
                add(joinUrl(base, "/track/?id=${enc(id)}&quality=LOSSLESS"))
                add(joinUrl(base, "/stream?id=${enc(id)}&title=${enc(title)}&artist=${enc(artist)}&format=flac"))
                add(joinUrl(base, "/rest/search3.view?query=${enc(qStr)}&f=json"))
            }
        }

        var lastReason = "No matching endpoint"
        for (url in endpoints) {
            try {
                val req = Request.Builder().url(url).applyMornyeHeaders(repo.customHeaders).build()
                httpClient.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) {
                        lastReason = "HTTP ${resp.code}"
                        return@use
                    }
                    val contentType = resp.header("Content-Type").orEmpty().lowercase()
                    if (contentType.contains("audio/flac") || contentType.contains("audio/x-flac")) {
                        return Result.success(
                            MornyeResolvedStream(url, repo.name, fmt, fmt.preferredBitDepth, 44100, "flac", safeFileName(artist, title)),
                        )
                    }
                    val raw = resp.body?.string().orEmpty()
                    val streamUrl = extractStreamUrl(raw, title, artist)
                    if (streamUrl.isNullOrBlank()) {
                        lastReason = "No FLAC URL in response"
                        return@use
                    }
                    val json = runCatching { JSONObject(raw) }.getOrNull()
                    val bd = json?.optInt("bitDepth", fmt.preferredBitDepth) ?: fmt.preferredBitDepth
                    val sr = json?.optInt("sampleRate", if (bd >= 24) 96000 else 44100) ?: 44100
                    return Result.success(
                        MornyeResolvedStream(streamUrl, repo.name, fmt, bd, sr, "flac", safeFileName(artist, title)),
                    )
                }
            } catch (e: Exception) {
                Timber.tag("MornyeRepo").w(e, "Endpoint failed: %s", url)
                lastReason = e.message?.take(60) ?: "Network error"
            }
        }
        return Result.failure(IllegalStateException(lastReason))
    }

    private fun extractStreamUrl(rawJson: String, title: String, artist: String): String? = runCatching {
        val trimmed = rawJson.trim()
        if (trimmed.startsWith("[")) {
            val arr = JSONArray(trimmed)
            return bestMatchFromArray(arr, title, artist)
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
            if (v.startsWith("http://") || v.startsWith("https://")) return v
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

MORNYE_DOWNLOADER_V13_KT = r"""package com.metrolist.music.ditch.mornye

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.ContentValues
import android.content.Context
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.DocumentsContract
import android.provider.MediaStore
import android.widget.Toast
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.core.app.NotificationCompat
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
import okhttp3.Request
import java.io.File
import java.io.FileOutputStream
import java.io.InputStream
import java.io.OutputStream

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

data class PendingMornyeDownload(
    val trackId: String,
    val title: String,
    val artist: String,
    val album: String?,
)

object MornyeLosslessDownloader {
    private const val CHANNEL_ID = "ditch_mornye_flac_downloads"
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    private val _tasks = MutableStateFlow<Map<String, MornyeDownloadTask>>(emptyMap())
    val tasks: StateFlow<Map<String, MornyeDownloadTask>> = _tasks.asStateFlow()

    private val _needsRepoSetupPrompt = MutableStateFlow<PendingMornyeDownload?>(null)
    val needsRepoSetupPrompt: StateFlow<PendingMornyeDownload?> = _needsRepoSetupPrompt.asStateFlow()

    fun dismissRepoSetupPrompt() {
        _needsRepoSetupPrompt.value = null
    }

    fun resumePendingAfterRepoSaved(context: Context) {
        val pending = _needsRepoSetupPrompt.value ?: return
        _needsRepoSetupPrompt.value = null
        enqueueDownload(context, pending.trackId, pending.title, pending.artist, pending.album, showToast = true)
    }

    fun enqueueDownload(
        context: Context,
        trackId: String,
        title: String,
        artist: String,
        album: String? = null,
        showToast: Boolean = true,
    ) {
        val app = context.applicationContext
        val cleanTitle = title.trim().ifBlank { "Track $trackId" }
        val cleanArtist = artist.trim()

        scope.launch {
            if (!MornyeRepositoryManager.hasUsableRepository(app)) {
                _needsRepoSetupPrompt.value = PendingMornyeDownload(trackId, cleanTitle, cleanArtist, album)
                return@launch
            }
            putTask(MornyeDownloadTask(trackId, cleanTitle, cleanArtist, album, MornyeDownloadState.Queued))
            if (showToast) showToastMessage(app, "Downloading FLAC: $cleanTitle")
            runDownload(app, trackId, cleanTitle, cleanArtist, album)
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

    private fun putTask(task: MornyeDownloadTask) {
        _tasks.update { it + (task.trackId to task) }
    }

    private fun showToastMessage(ctx: Context, message: String) {
        scope.launch(Dispatchers.Main) { Toast.makeText(ctx, message, Toast.LENGTH_LONG).show() }
    }

    private fun updateNotification(ctx: Context, notifId: Int, title: String, text: String, progress: Int, ongoing: Boolean) {
        runCatching {
            val nm = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                if (nm.getNotificationChannel(CHANNEL_ID) == null) {
                    nm.createNotificationChannel(
                        NotificationChannel(CHANNEL_ID, "Ditch FLAC Downloads", NotificationManager.IMPORTANCE_LOW),
                    )
                }
            }
            val builder = NotificationCompat.Builder(ctx, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_ditch_download_flac)
                .setContentTitle(title)
                .setContentText(text)
                .setOnlyAlertOnce(true)
                .setOngoing(ongoing)
            if (ongoing) {
                builder.setProgress(100, progress.coerceIn(0, 100), progress < 0)
            } else {
                builder.setProgress(0, 0, false).setAutoCancel(true)
            }
            nm.notify(notifId, builder.build())
        }
    }

    private suspend fun runDownload(ctx: Context, id: String, title: String, artist: String, album: String?) {
        val notifId = (id.hashCode() and 0x7FFF) + 4100
        val prefs = ctx.dataStore.data.first()
        val format = MornyeDownloadFormat.fromName(prefs[MornyeDownloadFormatKey])
        val maxSr = prefs[MornyeMaxSampleRateKey] ?: 192000
        val dupEnabled = prefs[MornyeDuplicateFilterEnabledKey] ?: true
        val matchByTags = prefs[MornyeDuplicateMatchByTagsKey] ?: true
        val autoVerify = prefs[MornyeAutoHiResVerifyKey] ?: true
        val treeUri = prefs[DitchPublicDownloadTreeUriKey]

        if (dupEnabled) {
            putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.CheckingDuplicate))
            val dup = MornyeDuplicateFilter.checkDuplicate(ctx, title, artist, treeUri, matchByTags)
            if (dup.isDuplicate) {
                val existing = dup.matchedEntry?.displayName ?: title
                putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.SkippedDuplicate(existing, dup.reason)))
                showToastMessage(ctx, "Skipped duplicate: $existing")
                return
            }
        }

        putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.ResolvingRepository))
        updateNotification(ctx, notifId, title, "Resolving lossless FLAC stream...", -1, ongoing = true)

        val stream = MornyeRepositoryManager.resolveLosslessStream(ctx, id, title, artist, album, format, maxSr)
            .getOrElse { err ->
                if (err.message == "NO_MORNYE_REPO") {
                    _needsRepoSetupPrompt.value = PendingMornyeDownload(id, title, artist, album)
                    updateNotification(ctx, notifId, title, "Add a Mornye repo URL to download FLAC", 0, ongoing = false)
                    return
                }
                val msg = err.message ?: "Mornye repo rejected query"
                putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Failed(msg)))
                updateNotification(ctx, notifId, "FLAC Failed: $title", msg, 0, ongoing = false)
                showToastMessage(ctx, "FLAC Error: $msg")
                return
            }

        putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Downloading(0f, stream.repoName, stream.bitDepth)))
        val savedUri = runCatching {
            writeFlacToPublicFolder(ctx, stream.downloadUrl, stream.suggestedFileName, treeUri) { prog ->
                putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Downloading(prog, stream.repoName, stream.bitDepth)))
                updateNotification(ctx, notifId, title, "Downloading FLAC (${(prog * 100).toInt()}%) • ${stream.repoName}", (prog * 100).toInt(), ongoing = true)
            }
        }.getOrElse { err ->
            val msg = err.message ?: "FLAC write error"
            putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Failed(msg)))
            updateNotification(ctx, notifId, "FLAC Failed: $title", msg, 0, ongoing = false)
            showToastMessage(ctx, "FLAC Error: $msg")
            return
        }

        val report = if (autoVerify) {
            putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.VerifyingHiRes))
            runCatching { HiResAudioAnalyzer.analyzeUri(ctx, savedUri, true) }.getOrNull()
        } else null

        putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Completed(savedUri, stream.suggestedFileName, report)))
        updateNotification(ctx, notifId, "Saved FLAC", stream.suggestedFileName, 100, ongoing = false)
        showToastMessage(ctx, "Saved FLAC: ${stream.suggestedFileName}")
    }

    private fun writeFlacToPublicFolder(
        ctx: Context,
        url: String,
        fileName: String,
        treeUriString: String?,
        onProgress: (Float) -> Unit,
    ): Uri {
        val req = Request.Builder().url(url).header("User-Agent", "Ditch-Mornye/1.0 (Android; OkHttp)").build()
        MornyeRepositoryManager.httpClient.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) error("FLAC server HTTP ${resp.code}")
            val body = resp.body ?: error("Empty FLAC response")
            val totalLen = body.contentLength()

            if (!treeUriString.isNullOrBlank()) {
                val treeUri = Uri.parse(treeUriString)
                val parentDocId = DocumentsContract.getTreeDocumentId(treeUri)
                val parentDocUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, parentDocId)
                val created = DocumentsContract.createDocument(ctx.contentResolver, parentDocUri, "audio/flac", fileName)
                    ?: error("Cannot create $fileName in selected public folder")
                ctx.contentResolver.openOutputStream(created, "w")!!.use { out ->
                    copyStream(body.byteStream(), out, totalLen, onProgress)
                }
                return created
            }

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val values = ContentValues().apply {
                    put(MediaStore.Audio.Media.DISPLAY_NAME, fileName)
                    put(MediaStore.Audio.Media.MIME_TYPE, "audio/flac")
                    put(MediaStore.Audio.Media.RELATIVE_PATH, "${Environment.DIRECTORY_MUSIC}/$DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR")
                    put(MediaStore.Audio.Media.IS_PENDING, 1)
                }
                val itemUri = ctx.contentResolver.insert(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, values)
                    ?: error("MediaStore insert failed for /Music/Ditch/")
                ctx.contentResolver.openOutputStream(itemUri, "w")!!.use { out ->
                    copyStream(body.byteStream(), out, totalLen, onProgress)
                }
                ctx.contentResolver.update(itemUri, ContentValues().apply { put(MediaStore.Audio.Media.IS_PENDING, 0) }, null, null)
                val publicPath = File(
                    Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC),
                    "$DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR/$fileName",
                ).absolutePath
                MediaScannerConnection.scanFile(ctx, arrayOf(publicPath), arrayOf("audio/flac"), null)
                return itemUri
            }

            @Suppress("DEPRECATION")
            val dir = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC), DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR).apply { mkdirs() }
            val outFile = File(dir, fileName)
            FileOutputStream(outFile).use { out -> copyStream(body.byteStream(), out, totalLen, onProgress) }
            MediaScannerConnection.scanFile(ctx, arrayOf(outFile.absolutePath), arrayOf("audio/flac"), null)
            return Uri.fromFile(outFile)
        }
    }

    private fun copyStream(input: InputStream, output: OutputStream, totalBytes: Long, onProgress: (Float) -> Unit) {
        val buffer = ByteArray(32768)
        var copied = 0L
        var lastEmit = 0L
        while (true) {
            val read = input.read(buffer)
            if (read <= 0) break
            output.write(buffer, 0, read)
            copied += read
            val now = System.currentTimeMillis()
            if (totalBytes > 0L && now - lastEmit > 140L) {
                onProgress((copied.toFloat() / totalBytes.toFloat()).coerceIn(0f, 1f))
                lastEmit = now
            }
        }
        output.flush()
        onProgress(1f)
    }
}

val LocalMornyeDownloader = staticCompositionLocalOf<MornyeLosslessDownloader> {
    error("MornyeLosslessDownloader not provided")
}
"""

MORNYE_QUICK_REPO_DIALOG_KT = r"""package com.metrolist.music.ui.ditch.glass

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.metrolist.music.ditch.mornye.MornyeExtensionRepo
import com.metrolist.music.ditch.mornye.MornyeLosslessDownloader
import com.metrolist.music.ditch.mornye.MornyeRepositoryManager
import kotlinx.coroutines.launch

@Composable
fun MornyeQuickRepoSetupDialog() {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val pending by MornyeLosslessDownloader.needsRepoSetupPrompt.collectAsStateWithLifecycle()
    val task = pending ?: return

    var repoName by rememberSaveable { mutableStateOf("My Mornye FLAC Repo") }
    var repoUrl by rememberSaveable { mutableStateOf("https://") }
    var statusMsg by remember { mutableStateOf("Paste your Mornye / Tidal / Qobuz / Subsonic repo URL below.") }
    var testing by remember { mutableStateOf(false) }

    AlertDialog(
        onDismissRequest = { MornyeLosslessDownloader.dismissRepoSetupPrompt() },
        containerColor = Color(0xFF10151E),
        titleContentColor = Color.White,
        textContentColor = Color.White.copy(alpha = 0.85f),
        title = {
            Text(
                text = "Configure Mornye FLAC Repo",
                fontWeight = FontWeight.Bold,
                fontSize = 18.sp,
            )
        },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    text = "Track queued: ${task.title}",
                    color = MornyeAccentBlue,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 13.sp,
                )
                OutlinedTextField(
                    value = repoName,
                    onValueChange = { repoName = it },
                    label = { Text("Repository Name") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = repoUrl,
                    onValueChange = { repoUrl = it },
                    label = { Text("Repository URL (https://...)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Text(text = statusMsg, fontSize = 12.sp, color = Color.White.copy(alpha = 0.72f))
                OutlinedButton(
                    enabled = !testing && (repoUrl.startsWith("http://") || repoUrl.startsWith("https://")),
                    onClick = {
                        scope.launch {
                            testing = true
                            statusMsg = "Testing connection..."
                            val probe = MornyeRepositoryManager.testRepositoryConnection(
                                MornyeExtensionRepo("probe", repoName, repoUrl.trim()),
                            )
                            statusMsg = probe.statusMessage
                            testing = false
                        }
                    },
                    shape = RoundedCornerShape(12.dp),
                ) {
                    Text(if (testing) "Testing..." else "Test Connection")
                }
            }
        },
        confirmButton = {
            Button(
                enabled = repoUrl.startsWith("http://") || repoUrl.startsWith("https://"),
                onClick = {
                    scope.launch {
                        MornyeRepositoryManager.addRepository(ctx, repoName, repoUrl)
                        MornyeLosslessDownloader.resumePendingAfterRepoSaved(ctx)
                    }
                },
            ) {
                Text("Save & Download FLAC")
            }
        },
        dismissButton = {
            TextButton(onClick = { MornyeLosslessDownloader.dismissRepoSetupPrompt() }) {
                Text("Cancel")
            }
        },
    )
}
"""


# ---------------------------------------------------------------------------
# 3. Real Source-Format Audio Quality Inspector (Fixes False "24-bit" Pill)
# ---------------------------------------------------------------------------

LIVE_AUDIO_INSPECTOR_KT = r"""@file:OptIn(androidx.media3.common.util.UnstableApi::class)

package com.metrolist.music.ditch.audio

import android.content.Context
import android.net.Uri
import androidx.media3.common.C
import androidx.media3.common.Player
import com.metrolist.music.ditch.playback.DitchLocalMediaSupport

data class LiveAudioQualityInfo(
    val pillLabel: String,
    val codecName: String,
    val mimeType: String,
    val bitrateKbps: Int,
    val sampleRateHz: Int,
    val bitDepth: Int,
    val channels: Int,
    val isLossless: Boolean,
    val isHiRes24: Boolean,
)

object DitchLiveAudioInspector {

    suspend fun inspectCurrentTrack(
        context: Context,
        player: Player,
        mediaId: String?,
    ): LiveAudioQualityInfo {
        val mediaItem = player.currentMediaItem
        val uri = mediaItem?.localConfiguration?.uri ?: mediaId?.let { runCatching { Uri.parse(it) }.getOrNull() }

        var mime = ""
        var codecs = ""
        var bitrateKbps = 0
        var sampleRateHz = 0
        var channels = 2
        var pcmEncoding = C.ENCODING_INVALID

        runCatching {
            for (group in player.currentTracks.groups) {
                if (group.type == C.TRACK_TYPE_AUDIO && group.isSelected) {
                    for (i in 0 until group.length) {
                        if (group.isTrackSelected(i)) {
                            val fmt = group.getTrackFormat(i)
                            mime = fmt.sampleMimeType.orEmpty().lowercase()
                            codecs = fmt.codecs.orEmpty().lowercase()
                            if (fmt.bitrate > 0) bitrateKbps = fmt.bitrate / 1000
                            if (fmt.sampleRate > 0) sampleRateHz = fmt.sampleRate
                            if (fmt.channelCount > 0) channels = fmt.channelCount
                            pcmEncoding = fmt.pcmEncoding
                            break
                        }
                    }
                    break
                }
            }
        }

        if (DitchLocalMediaSupport.isLocalUri(uri) && uri != null) {
            val normalized = DitchLocalMediaSupport.normalizeLocalUri(uri.toString())
            val rpt = runCatching { HiResAudioAnalyzer.analyzeUri(context, normalized) }.getOrNull()
            if (rpt != null) {
                val c = rpt.codec.uppercase().ifBlank { "AUDIO" }
                val lossless = c in setOf("FLAC", "ALAC", "WAV", "PCM")
                val hiRes = lossless && rpt.bitDepth >= 24
                val pill = when {
                    hiRes -> "24-bit Hi-Res"
                    lossless && rpt.bitDepth >= 16 -> "${rpt.bitDepth}-bit $c"
                    lossless -> c
                    rpt.bitrateKbps > 0 -> "$c • ${rpt.bitrateKbps}k"
                    else -> c
                }
                return LiveAudioQualityInfo(
                    pillLabel = pill,
                    codecName = c,
                    mimeType = mime.ifBlank { "audio/${c.lowercase()}" },
                    bitrateKbps = rpt.bitrateKbps.takeIf { it > 0 } ?: bitrateKbps,
                    sampleRateHz = rpt.sampleRateHz.takeIf { it > 0 } ?: sampleRateHz.takeIf { it > 0 } ?: 44100,
                    bitDepth = if (lossless) rpt.bitDepth.coerceAtLeast(16) else 0,
                    channels = rpt.channels.coerceAtLeast(1),
                    isLossless = lossless,
                    isHiRes24 = hiRes,
                )
            }
        }

        val isFlac = mime.contains("flac") || codecs.contains("flac")
        val isAlac = mime.contains("alac") || codecs.contains("alac")
        val isWavPcm = mime.contains("audio/raw") || mime.contains("wav")
        val isLossless = isFlac || isAlac || isWavPcm

        val codecName = when {
            isFlac -> "FLAC"
            isAlac -> "ALAC"
            isWavPcm -> "PCM"
            mime.contains("opus") || codecs.contains("opus") -> "OPUS"
            mime.contains("mp4a") || mime.contains("aac") || codecs.contains("mp4a") -> "AAC"
            mime.contains("mpeg") || mime.contains("mp3") -> "MP3"
            mime.contains("vorbis") -> "OGG"
            else -> "OPUS"
        }

        val bitDepth = if (isLossless) {
            when (pcmEncoding) {
                C.ENCODING_PCM_24BIT, C.ENCODING_PCM_24BIT_BIG_ENDIAN,
                C.ENCODING_PCM_32BIT, C.ENCODING_PCM_32BIT_BIG_ENDIAN -> 24
                else -> 16
            }
        } else 0

        val isHiRes24 = isLossless && bitDepth >= 24
        val effBitrate = if (bitrateKbps > 0) bitrateKbps else if (!isLossless && codecName == "OPUS") 160 else 0
        val pill = when {
            isHiRes24 -> "24-bit Hi-Res"
            isLossless -> "16-bit $codecName"
            effBitrate > 0 -> "$codecName • ${effBitrate}k"
            else -> codecName
        }

        return LiveAudioQualityInfo(
            pillLabel = pill,
            codecName = codecName,
            mimeType = mime.ifBlank { "audio/${codecName.lowercase()}" },
            bitrateKbps = effBitrate,
            sampleRateHz = sampleRateHz.takeIf { it > 0 } ?: 48000,
            bitDepth = bitDepth,
            channels = channels.coerceAtLeast(1),
            isLossless = isLossless,
            isHiRes24 = isHiRes24,
        )
    }
}
"""


# ---------------------------------------------------------------------------
# 4. Glass Player (Synced Heart + Tappable Accurate Quality Pill) & Glass Library
# ---------------------------------------------------------------------------

def build_glass_ui_v13_kt(repo_root: Path) -> str:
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
            args_lines.append("navController = navController ?: return@show,")
        if "playerBottomSheetState" in pm_sig:
            args_lines.append("playerBottomSheetState = playerBottomSheetState,")
        if "onShowDetailsDialog" in pm_sig:
            args_lines.append("onShowDetailsDialog = {},")
        args_lines.append("onDismiss = menuState::dismiss,")
        menu_action = "menuState.show {\n                                PlayerMenu(\n                                    " + "\n                                    ".join(args_lines) + "\n                                )\n                            }"
    else:
        menu_action = "MornyeLosslessDownloader.enqueueDownload(ctx, song.id, song.title, artistStr, song.album?.title)"

    pc_file = repo_root / "app/src/main/kotlin/com/metrolist/music/playback/PlayerConnection.kt"
    pc_src = pc_file.read_text(encoding="utf-8", errors="ignore") if pc_file.exists() else ""
    like_action = "playerConnection.toggleLike()" if "fun toggleLike(" in pc_src else "db.query { dbSong?.song?.let { update(it.toggleLike()) } }"

    return r"""@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.metrolist.music.ui.ditch.glass

import android.content.Context
import android.content.res.Configuration
import androidx.compose.animation.core.*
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
import androidx.compose.material3.*
import androidx.compose.runtime.*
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
import com.metrolist.music.extensions.togglePlayPause
import com.metrolist.music.playback.PlayerConnection
import com.metrolist.music.ui.component.BottomSheetState
import com.metrolist.music.ui.component.LocalDitchOfflineMode
import com.metrolist.music.ui.component.LocalMenuState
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
    val menuState = LocalMenuState.current
    val config = LocalConfiguration.current
    val meta by playerConnection.mediaMetadata.collectAsStateWithLifecycle()
    val isPlaying by playerConnection.isEffectivelyPlaying.collectAsStateWithLifecycle()
    val shuffleEnabled by playerConnection.shuffleModeEnabled.collectAsStateWithLifecycle()
    val song = meta ?: return

    val dbSong by remember(song.id) { db.song(song.id) }.collectAsStateWithLifecycle(null)
    val isLiked = dbSong?.song?.liked == true

    val (progressStyleRaw, setProgressStyleRaw) = rememberPreference(MornyeGlassProgressStyleKey, MornyeGlassProgressStyle.WAVY.name)
    val progressStyle = remember(progressStyleRaw) { MornyeGlassProgressStyle.fromStored(progressStyleRaw) }

    var showQueueSheet by remember { mutableStateOf(false) }
    var showLyricsSheet by remember { mutableStateOf(false) }
    var showSignalSheet by remember { mutableStateOf(false) }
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

        val isLandscape = config.orientation == Configuration.ORIENTATION_LANDSCAPE || maxWidth > maxHeight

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
                    onClick = {
                        __MENU_ACTION__
                    },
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
                Box(Modifier.weight(0.42f), contentAlignment = Alignment.Center) {
                    MornyeLiquidGlassSurface(
                        modifier = Modifier.heightIn(max = 220.dp).aspectRatio(1f).mornyeAlbumCoverMotion(isPlaying = isPlaying),
                        shape = RoundedCornerShape(24.dp),
                    ) {
                        AsyncImage(model = song.thumbnailUrl, contentDescription = song.title, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                    }
                }
                Column(Modifier.weight(0.58f).fillMaxHeight(), verticalArrangement = Arrangement.SpaceBetween) {
                    topBarContent()
                    Column {
                        titleAndHeartRow(21.sp)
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

    if (showQueueSheet) {
        ModalBottomSheet(onDismissRequest = { showQueueSheet = false }, containerColor = Color(0xFF0E121A)) {
            val player = playerConnection.player
            val count = remember(song.id) { player.mediaItemCount }
            val currentIdx = remember(song.id) { player.currentMediaItemIndex }
            Column(Modifier.fillMaxWidth().padding(16.dp)) {
                MornyeEditorialHeader("Up Next Queue ($count)", fontSize = 20.sp)
                Spacer(Modifier.height(10.dp))
                LazyColumn(Modifier.heightIn(max = 380.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(count) { idx ->
                        val item = remember(idx, count) { player.getMediaItemAt(idx) }
                        val active = idx == currentIdx
                        MornyeLiquidGlassSurface(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(16.dp),
                            onClick = { player.seekTo(idx, 0L); player.play(); showQueueSheet = false },
                        ) {
                            Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                                Text("${idx + 1}", color = if (active) MornyeAccentBlue else Color.White.copy(alpha = 0.6f), fontWeight = FontWeight.Bold, modifier = Modifier.width(28.dp))
                                Text(
                                    text = item.mediaMetadata.title?.toString().orEmpty().ifBlank { item.mediaId },
                                    color = if (active) MornyeAccentBlue else Color.White,
                                    fontWeight = if (active) FontWeight.Bold else FontWeight.Normal,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.weight(1f),
                                )
                            }
                        }
                    }
                }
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
""".replace("__MENU_IMPORT__", menu_import).replace("__MENU_ACTION__", menu_action).replace("__LIKE_ACTION__", like_action)


# ---------------------------------------------------------------------------
# 5. Upgraded M3U Importer: Matches BOTH Meld Room SongEntity AND MediaStore
# ---------------------------------------------------------------------------

def build_m3u_room_and_mediastore_importer_kt(base_kt: Path) -> str:
    dao_files = list((base_kt / "db").rglob("*.kt")) if (base_kt / "db").exists() else []
    dao_text = "\n".join(f.read_text(encoding="utf-8", errors="ignore") for f in dao_files)

    if "fun allSongs(" in dao_text:
        room_songs_expr = "database.allSongs().first()"
    elif "fun downloadedSongsByNameAsc(" in dao_text:
        room_songs_expr = "database.downloadedSongsByNameAsc().first()"
    else:
        room_songs_expr = "emptyList()"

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
import java.nio.charset.StandardCharsets
import java.text.Normalizer
import java.util.UUID

enum class DitchPlaylistVisibilityScope(val code: String, val label: String) {
    BOTH("BOTH", "Both Modes"),
    OFFLINE_ONLY("OFFLINE_ONLY", "Offline Mode Only"),
    ONLINE_ONLY("ONLINE_ONLY", "Online Mode Only");
}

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
    val scope: DitchPlaylistVisibilityScope,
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

private data class MatchCandidate(
    val songIdOrUri: String,
    val displayName: String,
    val normTitle: String,
    val normArtist: String,
    val normCombined: String,
    val isRoomEntity: Boolean,
)

object PixelPlayerImporter {

    fun observeImportedPlaylists(context: Context): Flow<List<ImportedPixelPlaylist>> =
        context.dataStore.data.map { parseStored(it[DitchImportedPlaylistsJsonKey]) }

    suspend fun getImportedPlaylists(context: Context): List<ImportedPixelPlaylist> =
        parseStored(context.dataStore.data.first()[DitchImportedPlaylistsJsonKey])

    suspend fun deleteImportedPlaylist(context: Context, playlistId: String) =
        saveStored(context, getImportedPlaylists(context).filterNot { it.id == playlistId })

    fun normalizeTrackText(raw: String): String {
        val decomposed = Normalizer.normalize(raw, Normalizer.Form.NFD)
        return decomposed
            .replace(Regex("\\p{InCombiningDiacriticalMarks}+"), "")
            .replace(Regex("\\.(flac|wav|alac|m4a|mp3|opus|ogg|aac)$", RegexOption.IGNORE_CASE), "")
            .replace(Regex("[(\\[{].*?(official|video|audio|lyric|flac|remaster|explicit|clean|hi-res|24-?bit|16-?bit).*?[)\\]}]", RegexOption.IGNORE_CASE), " ")
            .replace(Regex("\\b(feat\\.?|ft\\.?|featuring)\\b.*", RegexOption.IGNORE_CASE), " ")
            .replace(Regex("[^a-zA-Z0-9\\s]"), " ")
            .replace(Regex("\\s+"), " ")
            .trim()
            .lowercase()
    }

    suspend fun importFromUri(
        context: Context,
        uri: Uri,
        database: MusicDatabase? = null,
        scope: DitchPlaylistVisibilityScope = DitchPlaylistVisibilityScope.BOTH,
    ): Result<PixelPlayerImportResult> = withContext(Dispatchers.IO) {
        runCatching {
            val fileName = queryName(context, uri)
            val candidates = buildMatchPool(context, database)
            val text = context.contentResolver.openInputStream(uri)?.bufferedReader(StandardCharsets.UTF_8)?.use { it.readText() }
                ?: error("Cannot open selected M3U file")

            val tracks = parseM3u(text)
            if (tracks.isEmpty()) error("No tracks found in $fileName")

            val pid = "m3u_${UUID.randomUUID().toString().take(8)}"
            val scopePrefs = context.getSharedPreferences("ditch_playlist_scopes", Context.MODE_PRIVATE).edit()
            scopePrefs.putString(pid, scope.code)

            val matchedTracks = tracks.map { tr -> matchTrack(tr, candidates) }
            val resolved = ImportedPixelPlaylist(
                id = pid,
                name = fileName.substringBeforeLast('.').ifBlank { "Imported M3U Playlist" },
                sourceFormat = "M3U Playlist",
                scope = scope,
                importedAtMs = System.currentTimeMillis(),
                tracks = matchedTracks,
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
                                if (sid.startsWith("content://") || sid.startsWith("file://") || sid.startsWith("/")) {
                                    insert(SongEntity(id = sid, title = tr.title))
                                }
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

    private suspend fun buildMatchPool(context: Context, database: MusicDatabase?): List<MatchCandidate> {
        val out = mutableListOf<MatchCandidate>()

        if (database != null) {
            runCatching {
                val roomSongs = __ROOM_SONGS_EXPR__
                roomSongs.forEach { s ->
                    val artistStr = s.artists.joinToString(" ") { it.name }
                    val nt = normalizeTrackText(s.song.title)
                    val na = normalizeTrackText(artistStr)
                    out.add(
                        MatchCandidate(
                            songIdOrUri = s.song.id,
                            displayName = s.song.title,
                            normTitle = nt,
                            normArtist = na,
                            normCombined = "$na $nt".trim(),
                            isRoomEntity = true,
                        ),
                    )
                }
            }
        }

        val localMap = LinkedHashMap<String, PublicFolderAudioEntry>()
        val tree = context.dataStore.data.first()[DitchPublicDownloadTreeUriKey]
        MornyeDuplicateFilter.scanTargetFolderAudioEntries(context, tree).forEach { localMap[it.uri.toString()] = it }
        runCatching {
            val cols = arrayOf(MediaStore.Audio.Media._ID, MediaStore.Audio.Media.DISPLAY_NAME, MediaStore.Audio.Media.SIZE, MediaStore.Audio.Media.ARTIST, MediaStore.Audio.Media.TITLE)
            context.contentResolver.query(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, cols, null, null, null)?.use { c ->
                while (c.moveToNext()) {
                    val u = ContentUris.withAppendedId(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, c.getLong(0))
                    localMap.putIfAbsent(u.toString(), PublicFolderAudioEntry(u, c.getString(1).orEmpty(), c.getLong(2), c.getString(3).orEmpty(), c.getString(4).orEmpty()))
                }
            }
        }
        localMap.values.forEach { e ->
            val nt = normalizeTrackText(e.titleTag.ifBlank { e.displayName })
            val na = normalizeTrackText(e.artistTag)
            val fn = normalizeTrackText(e.displayName)
            out.add(
                MatchCandidate(
                    songIdOrUri = e.uri.toString(),
                    displayName = e.displayName,
                    normTitle = nt,
                    normArtist = na,
                    normCombined = if (na.isNotBlank()) "$na $nt" else fn,
                    isRoomEntity = false,
                ),
            )
        }
        return out
    }

    private fun matchTrack(tr: ImportedPixelTrack, pool: List<MatchCandidate>): ImportedPixelTrack {
        val nt = normalizeTrackText(tr.title)
        val na = normalizeTrackText(tr.artist)
        val nc = "$na $nt".trim()
        if (nt.length < 2) return tr

        val hit = pool.firstOrNull { c ->
            (nc.length >= 5 && c.normCombined == nc) ||
                (c.normTitle == nt && (na.isBlank() || c.normArtist.contains(na) || na.contains(c.normArtist))) ||
                (nt.length >= 4 && c.normCombined.contains(nt) && (na.length < 3 || c.normCombined.contains(na)))
        }
        return if (hit != null) {
            tr.copy(matchedLocalUri = hit.songIdOrUri, matchedFileName = hit.displayName)
        } else tr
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
""".replace("__ROOM_SONGS_EXPR__", room_songs_expr)


# ---------------------------------------------------------------------------
# 6. Safe Navigation Graph Registration + Safe Navigation Helper
# ---------------------------------------------------------------------------

def wrap_safe_navigation_calls(src: str) -> str:
    """Wrap direct `navController.navigate("ditch_...")` / `navController.navigate("settings/ditch/...")` calls safely."""
    helper_def = (
        "private fun safeDitchNavigate(navController: NavController, route: String, fallbackRoute: String = \"settings\") {\n"
        "    runCatching {\n"
        "        navController.navigate(route)\n"
        "    }.onFailure {\n"
        "        runCatching { navController.navigate(fallbackRoute) }\n"
        "    }\n"
        "}\n"
    )
    pattern = re.compile(r"""navController\.navigate\(\s*["']((?:ditch_|settings/ditch/)[^"']+)["']\s*\)""")
    if not pattern.search(src):
        return src

    replaced = pattern.sub(r'safeDitchNavigate(navController, "\1")', src)
    if "fun safeDitchNavigate(" not in replaced:
        fn_match = re.search(r"(?m)^(?:@Composable\s+)?(?:private\s+|internal\s+)?fun\s+", replaced)
        if fn_match:
            replaced = replaced[: fn_match.start()] + helper_def + "\n" + replaced[fn_match.start() :]
        else:
            replaced = replaced.rstrip() + "\n\n" + helper_def
    return replaced


def patch_nav_settings_and_main(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # A. Fix MornyeFloatingNavigation.kt so sliding/tapping Library ALWAYS navigates cleanly
    nav_pill = base_kt / "ui/ditch/glass/MornyeFloatingNavigation.kt"
    if nav_pill.exists():
        s = nav_pill.read_text(encoding="utf-8")
        s = s.replace(
            "onNavigateTab(target, isRouteSelected(target, currentRoute))",
            "onNavigateTab(target, targetIdx == selectedIndex)",
        )
        s = s.replace(
            "else -> currentRoute == screen.route || (currentRoute == null && screen == Screens.Home)",
            "Screens.Library -> currentRoute == Screens.Library.route\n    else -> currentRoute == screen.route || (currentRoute == null && screen == Screens.Home)",
        )
        write_text(nav_pill, normalize_kt_header(s), dry_run, stats)

    # B. SettingsScreen.kt: Pin prominent "Additional Features" card at TOP in ALL 3 modes + safe navigation
    st = base_kt / "ui/screens/settings/SettingsScreen.kt"
    if st.exists():
        s = st.read_text(encoding="utf-8")
        top_b, top_e = "// >>> DITCH_V4_SETTINGS_TOP_PIN", "// <<< DITCH_V4_SETTINGS_TOP_PIN"
        pinned_top_card = "\n".join([
            f"        {top_b}",
            "        DitchUiEngineSelectorCard(",
            "            useLiquidGlass = LocalDitchUiEngine.current.isGlassEnabled,",
            "            modifier = Modifier.fillMaxWidth(),",
            "        )",
            "        Spacer(modifier = Modifier.height(12.dp))",
            "        Material3SettingsGroup(",
            '            title = "Additional Features (Mornye FLAC Repos, Offline & EQ)",',
            "            items = listOf(",
            "                Material3SettingsItem(",
            "                    icon = painterResource(R.drawable.ic_ditch_repo),",
            '                    title = { Text("Mornye FLAC Extension Repositories") },',
            '                    description = { Text("Paste repo URLs, test & download lossless FLAC") },',
            '                    onClick = { safeDitchNavigate(navController, "settings/ditch/mornye_repos") },',
            "                ),",
            "                Material3SettingsItem(",
            "                    icon = painterResource(R.drawable.ic_ditch_equalizer),",
            '                    title = { Text("10-Band Equalizer & Presets") },',
            '                    description = { Text("Bass Boost, Virtualizer & AutoEQ preset importer") },',
            '                    onClick = { safeDitchNavigate(navController, "settings/ditch/equalizer") },',
            "                ),",
            "                Material3SettingsItem(",
            "                    icon = painterResource(R.drawable.ic_ditch_pixelplayer_import),",
            '                    title = { Text("Import M3U Playlist") },',
            '                    description = { Text("Match against Room & MediaStore with Offline/Online scope") },',
            '                    onClick = { safeDitchNavigate(navController, "settings/ditch/pixelplayer_import") },',
            "                ),",
            "            ),",
            "        )",
            "        Spacer(modifier = Modifier.height(14.dp))",
            f"        {top_e}",
        ])
        if top_b in s and top_e in s:
            s = re.sub(rf"[ \t]*{re.escape(top_b)}.*?{re.escape(top_e)}", lambda _m: pinned_top_card, s, flags=re.DOTALL)
        s = wrap_safe_navigation_calls(s)
        write_text(
            st,
            normalize_kt_header(
                s,
                (
                    "androidx.compose.foundation.layout.fillMaxWidth",
                    "androidx.navigation.NavController",
                    "com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine",
                    "com.metrolist.music.ui.screens.ditch.DitchUiEngineSelectorCard",
                ),
            ),
            dry_run,
            stats,
        )

    # B2. ThemeScreen.kt: Wrap any Ditch route navigation safely
    theme_scr = base_kt / "ui/screens/settings/ThemeScreen.kt"
    if theme_scr.exists():
        ts = theme_scr.read_text(encoding="utf-8")
        ts = wrap_safe_navigation_calls(ts)
        write_text(theme_scr, normalize_kt_header(ts, ("androidx.navigation.NavController",)), dry_run, stats)

    # B3. NavigationBuilder.kt: Explicitly register all Ditch routes (ditch_mornye_repo,
    #     ditch_additional_features, ditch_offline_storage, ditch_equalizer, and settings/ditch/*)
    nav_builder = base_kt / "ui/screens/NavigationBuilder.kt"
    if nav_builder.exists():
        ns = nav_builder.read_text(encoding="utf-8")
        route_b, route_e = "// >>> DITCH_V13_EXPLICIT_ROUTES", "// <<< DITCH_V13_EXPLICIT_ROUTES"
        route_block = "\n".join([
            f"    {route_b}",
            '    composable("ditch_mornye_repo") { MornyeRepositoriesScreen(navController) }',
            '    composable("ditch_additional_features") { MornyeRepositoriesScreen(navController) }',
            '    composable("ditch_offline_storage") { DitchOfflinePlayerSettingsScreen(navController) }',
            '    composable("ditch_equalizer") { DitchEqualizerScreen(navController) }',
            '    composable("settings/ditch/mornye_repos") { MornyeRepositoriesScreen(navController) }',
            '    composable("settings/ditch/download_filters") { DitchDownloadFiltersScreen(navController) }',
            '    composable("settings/ditch/hires_analyzer") { HiResAnalyzerScreen(navController) }',
            '    composable("settings/ditch/offline_player") { DitchOfflinePlayerSettingsScreen(navController) }',
            '    composable("settings/ditch/ffmpeg_codecs") { DitchFfmpegCodecsScreen(navController) }',
            '    composable("settings/ditch/device_capabilities") { DitchDeviceCapabilitiesScreen(navController) }',
            '    composable("settings/ditch/pixelplayer_import") { PixelPlayerImportScreen(navController) }',
            '    composable("settings/ditch/equalizer") { DitchEqualizerScreen(navController) }',
            f"    {route_e}",
        ])
        if route_b in ns and route_e in ns:
            ns = re.sub(rf"[ \t]*{re.escape(route_b)}.*?{re.escape(route_e)}", lambda _m: route_block, ns, flags=re.DOTALL)
        else:
            last_brace = ns.rfind("}")
            if last_brace != -1:
                ns = ns[:last_brace] + "\n" + route_block + "\n}\n"
        write_text(
            nav_builder,
            normalize_kt_header(
                ns,
                (
                    "com.metrolist.music.ui.screens.ditch.DitchDeviceCapabilitiesScreen",
                    "com.metrolist.music.ui.screens.ditch.DitchDownloadFiltersScreen",
                    "com.metrolist.music.ui.screens.ditch.DitchEqualizerScreen",
                    "com.metrolist.music.ui.screens.ditch.DitchFfmpegCodecsScreen",
                    "com.metrolist.music.ui.screens.ditch.DitchOfflinePlayerSettingsScreen",
                    "com.metrolist.music.ui.screens.ditch.HiResAnalyzerScreen",
                    "com.metrolist.music.ui.screens.ditch.MornyeRepositoriesScreen",
                    "com.metrolist.music.ui.screens.ditch.PixelPlayerImportScreen",
                ),
            ),
            dry_run,
            stats,
        )

    # C. MainActivity.kt: Render MornyeQuickRepoSetupDialog() at root & import LocalMornyeDownloader
    main_kt = base_kt / "MainActivity.kt"
    if main_kt.exists():
        s = main_kt.read_text(encoding="utf-8")
        dlg_b, dlg_e = "// >>> DITCH_MORNYE_QUICK_REPO_DIALOG", "// <<< DITCH_MORNYE_QUICK_REPO_DIALOG"
        dlg_blk = "\n".join([
            f"                    {dlg_b}",
            "                    MornyeQuickRepoSetupDialog()",
            f"                    {dlg_e}",
        ])
        if dlg_b in s and dlg_e in s:
            s = re.sub(rf"[ \t]*{re.escape(dlg_b)}.*?{re.escape(dlg_e)}", lambda _m: dlg_blk, s, flags=re.DOTALL)
        elif "// >>> DITCH_FIRST_LAUNCH_ONBOARDING" in s:
            s = s.replace("// >>> DITCH_FIRST_LAUNCH_ONBOARDING", dlg_blk + "\n                    // >>> DITCH_FIRST_LAUNCH_ONBOARDING", 1)
        s = re.sub(r"(?m)^val\s+LocalMornyeDownloader\b[^\n]*\n?", "", s)
        write_text(
            main_kt,
            normalize_kt_header(
                s,
                (
                    "com.metrolist.music.ditch.mornye.LocalMornyeDownloader",
                    "com.metrolist.music.ui.ditch.glass.MornyeQuickRepoSetupDialog",
                ),
            ),
            dry_run,
            stats,
        )

    # C2. Ensure LocalMornyeDownloader import is present across Mornye / PixelPlayer screens
    for rel_p in (
        "ui/screens/ditch/DitchPixelPlayerSettingsScreens.kt",
        "ui/screens/ditch/MornyeDownloaderScreens.kt",
        "ui/screens/ditch/MornyeRepositoriesScreen.kt",
    ):
        tf = base_kt / rel_p
        if tf.exists():
            ts = tf.read_text(encoding="utf-8")
            ts = re.sub(r"(?m)^import\s+com\.metrolist\.music\.LocalMornyeDownloader\s*\n", "", ts)
            write_text(
                tf,
                normalize_kt_header(ts, ("com.metrolist.music.ditch.mornye.LocalMornyeDownloader",)),
                dry_run,
                stats,
            )

    # D. DitchOfflineHomeScreen.kt: Respect playlist visibility scope (`OFFLINE_ONLY` | `BOTH`)
    off_home = base_kt / "ui/screens/ditch/DitchOfflineHomeScreen.kt"
    if off_home.exists():
        s = off_home.read_text(encoding="utf-8")
        s = s.replace(
            "items = importedPlaylists,",
            'items = importedPlaylists.filter { it.scope.code != "ONLINE_ONLY" },',
        )
        write_text(off_home, normalize_kt_header(s), dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 13: Ditch Final Production Polish.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    res_dir = root / "app/src/main/res"
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    patch_branding_version_and_vectors(root, res_dir, args.dry_run, stats)

    write_text(base_kt / "ditch/mornye/MornyeExtensionRepository.kt", MORNYE_REPO_V13_KT, args.dry_run, stats)
    write_text(base_kt / "ditch/mornye/MornyeLosslessDownloader.kt", MORNYE_DOWNLOADER_V13_KT, args.dry_run, stats)
    write_text(base_kt / "ui/ditch/glass/MornyeQuickRepoSetupDialog.kt", MORNYE_QUICK_REPO_DIALOG_KT, args.dry_run, stats)
    write_text(base_kt / "ditch/audio/DitchLiveAudioInspector.kt", LIVE_AUDIO_INSPECTOR_KT, args.dry_run, stats)
    write_text(base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt", build_glass_ui_v13_kt(root), args.dry_run, stats)
    write_text(base_kt / "ditch/pixelplayer/PixelPlayerImporter.kt", build_m3u_room_and_mediastore_importer_kt(base_kt), args.dry_run, stats)

    patch_nav_settings_and_main(base_kt, args.dry_run, stats)

    print("\n" + "=" * 64)
    print(f"Ditch Part 13 Final Polish Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}")
    print("Run: ./gradlew assembleFossRelease")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
