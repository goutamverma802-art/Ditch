```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 8: V3 Kotlin Compile Collision Fixer
Fixes the 5 exact Kotlin compiler collisions from 7a/7b merge on top of 1..6b.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Dict, Optional, Sequence


def write_if_changed(path: Path, text: str, dry_run: bool, stats: Dict[str, int]) -> bool:
    norm = text.replace("\r\n", "\n")
    if path.exists() and path.read_text(encoding="utf-8") == norm:
        return False
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(norm, encoding="utf-8", newline="\n")
    stats["fixed"] += 1
    print(f"{'[DRY] ' if dry_run else ''}[FIXED] {path}")
    return True


def deduplicate_imports(src: str) -> str:
    seen = set()
    out = []
    for line in src.splitlines():
        st = line.strip()
        if st.startswith("import "):
            if st in seen:
                continue
            seen.add(st)
        out.append(line)
    return "\n".join(out) + ("\n" if src.endswith("\n") else "")


def add_import(src: str, fqn: str) -> str:
    if re.search(rf"(?m)^import\s+{re.escape(fqn)}\s*$", src):
        return src
    m = list(re.finditer(r"^import\s+[^\n]+$", src, flags=re.MULTILINE))
    if m:
        idx = m[-1].end()
        return src[:idx] + f"\nimport {fqn}" + src[idx:]
    pkg = re.search(r"^package\s+[^\n]+$", src, flags=re.MULTILINE)
    if pkg:
        return src[: pkg.end()] + f"\n\nimport {fqn}" + src[pkg.end() :]
    return f"import {fqn}\n" + src


CLEAN_LOSSLESS_DOWNLOADER_KT = r"""package com.metrolist.music.ditch.mornye

import android.content.ContentValues
import android.content.Context
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.widget.Toast
import androidx.documentfile.provider.DocumentFile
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
        val app = context.applicationContext
        val cleanTitle = title.trim().ifBlank { "Track $trackId" }
        val cleanArtist = artist.trim()
        putTask(MornyeDownloadTask(trackId, cleanTitle, cleanArtist, album, MornyeDownloadState.Queued))
        if (showToast) showShortToast(app, "Queuing lossless FLAC: $cleanTitle")
        scope.launch { runDownload(app, trackId, cleanTitle, cleanArtist, album) }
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

    private fun showShortToast(ctx: Context, message: String) {
        scope.launch(Dispatchers.Main) { Toast.makeText(ctx, message, Toast.LENGTH_SHORT).show() }
    }

    private suspend fun runDownload(ctx: Context, id: String, title: String, artist: String, album: String?) {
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
                showShortToast(ctx, "Skipped duplicate: $existing")
                return
            }
        }

        putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.ResolvingRepository))
        val stream = MornyeRepositoryManager.resolveLosslessStream(ctx, id, title, artist, album, format, maxSr)
            .getOrElse { err ->
                val msg = err.message ?: "Mornye repo failed"
                putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Failed(msg)))
                showShortToast(ctx, msg)
                return
            }

        putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Downloading(0f, stream.repoName, stream.bitDepth)))
        val savedUri = runCatching {
            writeFlacToPublicFolder(ctx, stream.downloadUrl, stream.suggestedFileName, treeUri) { prog ->
                putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Downloading(prog, stream.repoName, stream.bitDepth)))
            }
        }.getOrElse { err ->
            val msg = "FLAC write error: ${err.message}"
            putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Failed(msg)))
            showShortToast(ctx, msg)
            return
        }

        val report = if (autoVerify) {
            putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.VerifyingHiRes))
            runCatching { HiResAudioAnalyzer.analyzeUri(ctx, savedUri, true) }.getOrNull()
        } else null

        putTask(MornyeDownloadTask(id, title, artist, album, MornyeDownloadState.Completed(savedUri, stream.suggestedFileName, report)))
        showShortToast(ctx, "Saved FLAC: ${stream.suggestedFileName}")
    }

    private fun writeFlacToPublicFolder(
        ctx: Context,
        url: String,
        fileName: String,
        treeUriString: String?,
        onProgress: (Float) -> Unit,
    ): Uri {
        val req = Request.Builder().url(url).header("User-Agent", "Ditch-Mornye/3.0").build()
        MornyeRepositoryManager.httpClient.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) error("FLAC server HTTP ${resp.code}")
            val body = resp.body ?: error("Empty FLAC response")
            val totalLen = body.contentLength()

            if (!treeUriString.isNullOrBlank()) {
                val rootDoc = DocumentFile.fromTreeUri(ctx, Uri.parse(treeUriString)) ?: error("Invalid public folder URI")
                rootDoc.findFile(fileName)?.delete()
                val outDoc = rootDoc.createFile("audio/flac", fileName) ?: error("Cannot create $fileName")
                ctx.contentResolver.openOutputStream(outDoc.uri, "w")!!.use { out ->
                    copyStream(body.byteStream(), out, totalLen, onProgress)
                }
                return outDoc.uri
            }

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val values = ContentValues().apply {
                    put(MediaStore.Audio.Media.DISPLAY_NAME, fileName)
                    put(MediaStore.Audio.Media.MIME_TYPE, "audio/flac")
                    put(MediaStore.Audio.Media.RELATIVE_PATH, "${Environment.DIRECTORY_MUSIC}/$DITCH_DEFAULT_PUBLIC_MUSIC_SUBDIR")
                    put(MediaStore.Audio.Media.IS_PENDING, 1)
                }
                val itemUri = ctx.contentResolver.insert(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, values)
                    ?: error("MediaStore insert failed")
                ctx.contentResolver.openOutputStream(itemUri, "w")!!.use { out ->
                    copyStream(body.byteStream(), out, totalLen, onProgress)
                }
                ctx.contentResolver.update(itemUri, ContentValues().apply { put(MediaStore.Audio.Media.IS_PENDING, 0) }, null, null)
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
            if (totalBytes > 0L && now - lastEmit > 120L) {
                onProgress((copied.toFloat() / totalBytes.toFloat()).coerceIn(0f, 1f))
                lastEmit = now
            }
        }
        output.flush()
        onProgress(1f)
    }
}
"""


def fix_item_1_and_2(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # A. Strip duplicate MornyeDownloadState / MornyeDownloadTask / MornyeLosslessDownloader / LocalMornyeDownloader from MornyeExtensionRepository.kt
    repo_file = base_kt / "ditch/mornye/MornyeExtensionRepository.kt"
    if repo_file.exists():
        s = repo_file.read_text(encoding="utf-8")
        cut_idx = s.find("sealed class MornyeDownloadState")
        if cut_idx != -1:
            s = s[:cut_idx].rstrip() + "\n"
        s = re.sub(r"(?m)^val\s+LocalMornyeDownloader\b[^\n]*\n?", "", s)
        write_if_changed(repo_file, s, dry_run, stats)

    # B. Write clean, self-contained MornyeLosslessDownloader.kt (no duplicate LocalMornyeDownloader)
    dl_file = base_kt / "ditch/mornye/MornyeLosslessDownloader.kt"
    write_if_changed(dl_file, CLEAN_LOSSLESS_DOWNLOADER_KT, dry_run, stats)

    # C. Fix MainActivity.kt duplicate `val isLiquidGlassMode` and top-level `val LocalMornyeDownloader`
    main_kt = base_kt / "MainActivity.kt"
    if main_kt.exists():
        s = main_kt.read_text(encoding="utf-8")
        s = re.sub(r"(?m)^import\s+com\.metrolist\.music\.ditch\.mornye\.LocalMornyeDownloader\s*\n", "", s)
        s = add_import(s, "androidx.compose.runtime.staticCompositionLocalOf")
        s = add_import(s, "com.metrolist.music.ditch.mornye.MornyeLosslessDownloader")

        # Keep ONLY the first `val isLiquidGlassMode = ...` declaration
        seen_glass_flag = False
        lines_out = []
        for line in s.splitlines():
            if re.match(r"^\s*val\s+isLiquidGlassMode\b", line):
                if seen_glass_flag:
                    continue
                seen_glass_flag = True
            lines_out.append(line)
        s = "\n".join(lines_out) + "\n"

        # Fix any broken `val LocalMornyeDownloader = ... provides ...` inside CompositionLocalProvider
        s = re.sub(
            r"val\s+LocalMornyeDownloader\s*=\s*staticCompositionLocalOf[^}\n]*\}\s*provides\s+MornyeLosslessDownloader",
            "LocalMornyeDownloader provides MornyeLosslessDownloader",
            s,
        )

        # Ensure single top-level `val LocalMornyeDownloader` exists at bottom of MainActivity.kt
        if not re.search(r"(?m)^val\s+LocalMornyeDownloader\b", s):
            top_decl = 'val LocalMornyeDownloader = staticCompositionLocalOf<MornyeLosslessDownloader> { error("No MornyeLosslessDownloader provided") }\n'
            if "val LocalDownloadUtil" in s:
                s = re.sub(
                    r"(?m)^(val\s+LocalDownloadUtil\b[^\n]*\n)",
                    r"\1" + top_decl,
                    s,
                    count=1,
                )
            else:
                s = s.rstrip() + "\n" + top_decl

        s = deduplicate_imports(s)
        write_if_changed(main_kt, s, dry_run, stats)

    # D. Update DitchPixelPlayerSettingsScreens.kt & MornyeDownloaderScreens.kt to import `com.metrolist.music.LocalMornyeDownloader`
    for rel in (
        "ui/screens/ditch/DitchPixelPlayerSettingsScreens.kt",
        "ui/screens/ditch/MornyeDownloaderScreens.kt",
    ):
        p = base_kt / rel
        if not p.exists():
            continue
        s = p.read_text(encoding="utf-8")
        s = re.sub(r"(?m)^import\s+com\.metrolist\.music\.ditch\.mornye\.LocalMornyeDownloader\s*\n", "", s)
        s = re.sub(r"(?m)^val\s+LocalMornyeDownloader\b[^\n]*\n?", "", s)
        s = add_import(s, "com.metrolist.music.LocalMornyeDownloader")
        s = deduplicate_imports(s)
        write_if_changed(p, s, dry_run, stats)


def fix_item_3_service_and_player_conn(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    svc = base_kt / "playback/MusicService.kt"
    if svc.exists():
        s = deduplicate_imports(svc.read_text(encoding="utf-8"))
        write_if_changed(svc, s, dry_run, stats)

    pc = base_kt / "playback/PlayerConnection.kt"
    if pc.exists():
        s = pc.read_text(encoding="utf-8")
        s = s.replace("queue.preloadItem?.mediaId", "queue.preloadItem?.id")
        s = re.sub(r"\bpreloadItem\?\.mediaId\b", "preloadItem?.id", s)
        s = deduplicate_imports(s)
        write_if_changed(pc, s, dry_run, stats)


def fix_item_4_offline_bar(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    bar = base_kt / "ui/component/DitchOfflineModeBar.kt"
    if not bar.exists():
        return
    s = bar.read_text(encoding="utf-8")
    s = add_import(s, "androidx.compose.material3.FilterChip")
    # Ensure any function calling FilterChip has @Composable right above its `fun ` declaration
    s = re.sub(
        r"(?m)^(?<!@Composable\n)((?:private\s+|internal\s+)?fun\s+[A-Za-z0-9_]+\s*\([^)]*\)\s*\{(?:(?!\nfun\s).)*?\bFilterChip\b)",
        r"@Composable\n\1",
        s,
        flags=re.DOTALL,
    )
    s = deduplicate_imports(s)
    write_if_changed(bar, s, dry_run, stats)


def fix_item_5_onboarding_label_res(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # Discover exact label property on DitchIconOption & DitchUiEngine
    icon_prefs = base_kt / "constants/DitchIconPreferences.kt"
    icon_prop = "label"
    if icon_prefs.exists():
        txt = icon_prefs.read_text(encoding="utf-8")
        m = re.search(r"enum\s+class\s+DitchIconOption\s*\((.*?)\)", txt, flags=re.DOTALL)
        if m:
            for cand in ("label", "labelRes", "titleRes", "nameRes"):
                if re.search(rf"\bval\s+{cand}\b", m.group(1)):
                    icon_prop = cand
                    break

    ui_prefs = base_kt / "constants/DitchUiPreferences.kt"
    engine_prop = "label"
    if ui_prefs.exists():
        txt = ui_prefs.read_text(encoding="utf-8")
        m = re.search(r"enum\s+class\s+DitchUiEngine\s*\((.*?)\)", txt, flags=re.DOTALL)
        if m:
            for cand in ("label", "labelRes", "titleRes", "nameRes"):
                if re.search(rf"\bval\s+{cand}\b", m.group(1)):
                    engine_prop = cand
                    break

    onb = base_kt / "ui/screens/ditch/DitchOnboardingScreen.kt"
    if onb.exists():
        s = onb.read_text(encoding="utf-8")
        if engine_prop == "label":
            s = re.sub(r"stringResource\(\s*(?:id\s*=\s*)?selectedEngine\.labelRes\s*\)", "selectedEngine.label", s)
            s = re.sub(r"stringResource\(\s*(?:id\s*=\s*)?([A-Za-z0-9_.]+)\.labelRes\s*\)", r"\1.label", s)
        else:
            s = s.replace(".labelRes", f".{engine_prop}")
        if icon_prop == "label":
            s = re.sub(r"stringResource\(\s*(?:id\s*=\s*)?(option|opt)\.labelRes\s*\)", r"\1.label", s)
        else:
            s = re.sub(r"\b(option|opt)\.labelRes\b", rf"\1.{icon_prop}", s)
        s = deduplicate_imports(s)
        write_if_changed(onb, s, dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 8: Fix V3 Kotlin compiler collisions.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"fixed": 0}

    fix_item_1_and_2(base_kt, args.dry_run, stats)
    fix_item_3_service_and_player_conn(base_kt, args.dry_run, stats)
    fix_item_4_offline_bar(base_kt, args.dry_run, stats)
    fix_item_5_onboarding_label_res(base_kt, args.dry_run, stats)

    print(f"\nPart 8 V3 Compile Fixer Done — {stats['fixed']} file(s) patched.")
    print("Run: ./gradlew assembleFossRelease")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
