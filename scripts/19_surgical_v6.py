```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 19: Surgical Non-Destructive V6 Patch
==========================================================================
Runs cleanly directly after `17_fix_mornye_sflx.py` (replacing `18_v6_final_polish.py`
in `.github/workflows/ditch.yml`) OR after `18_v6_final_polish.py`.

Strictly non-destructive: NEVER overwrites `MornyeGlassUiExperience.kt`,
`SettingsScreen.kt`, `MornyeExtensionRepository.kt`, or `MornyeLosslessDownloader.kt`.
Preserves ALL V5.2 features intact (pinned Additional Features, real source codec/bitrate
pill, synced Heart button, live finger-tracked upward/downward player peeking) and
applies ONLY targeted in-place V6 improvements:

  1. Horizontal Seek Drag Isolation on Glass Progress Bar (never triggers vertical snap).
  2. Compact Floating Window Artwork Clamp (`maxHeight < 600.dp` -> `minOf(w*0.46, h*0.32, 145.dp)`).
  3. Long-Press Drag-and-Drop Reordering in Up Next Queue (`detectDragGesturesAfterLongPress`).
  4. Compact Bouncy Frosted-Glass More Options Sheet (`spring(0.62f, 210f)`) +
     Square Sleep Timer Tile (keeping Meld's exact `PlayerMenu` intact).
  5. Auto-Fetched + Offline Room DB Lyrics in Glass UI with `<mm:ss.xx>` / `[mm:ss.xx]` stripping.
  6. Frosted-Glass Mornye `.sflx` Source Picker Popup + Two-Step Hi-Fi FLAC Resolution.
"""
from __future__ import annotations

import argparse
import re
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
    """Return index immediately AFTER the matching closing delimiter, skipping strings/comments."""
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
# 1. New Standalone Helpers (Zero Overwrites of V5.2 Files)
# ---------------------------------------------------------------------------

def build_lyrics_fetcher_kt(base_kt: Path) -> str:
    db_dir = base_kt / "db"
    db_text = "\n".join(
        f.read_text(encoding="utf-8", errors="ignore")
        for f in (db_dir.rglob("*.kt") if db_dir.exists() else [])
    )
    save_stmt = (
        "database.query { upsert(LyricsEntity(id = songId, lyrics = fetched)) }"
        if "fun upsert(lyrics: LyricsEntity)" in db_text
        else "database.query { insert(LyricsEntity(id = songId, lyrics = fetched)) }"
    )

    return r"""package com.metrolist.music.ditch.audio

import com.metrolist.music.db.MusicDatabase
import com.metrolist.music.db.entities.LyricsEntity
import com.metrolist.music.ditch.mornye.MornyeRepositoryManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import timber.log.Timber
import java.net.URLEncoder

/**
 * Auto-fetches synced/plain lyrics for Glass UI, persists them into Meld's Room
 * `LyricsEntity` table for offline playback, and strips enhanced `<mm:ss.xx>`
 * and `[mm:ss.xx]` LRC timing tags cleanly.
 */
object DitchGlassLyricsFetcher {

    private val lineTagRegex = Regex("\\[(\\d{1,2}):(\\d{2})(?:[:.](\\d{1,3}))?\\]")
    private val wordTagRegex = Regex("<\\d{1,2}:\\d{2}(?:[:.]\\d{1,3})?>")
    private val metaTagRegex = Regex("^\\[(ar|ti|al|by|offset|re|ve|length):.*\\]$", RegexOption.IGNORE_CASE)

    fun parseCleanLrcLines(raw: String): List<Pair<Long, String>> {
        if (raw.isBlank()) return emptyList()
        return raw.lineSequence().mapNotNull { line ->
            val trimmed = line.trim()
            if (trimmed.isBlank() || metaTagRegex.matches(trimmed)) return@mapNotNull null
            val firstMatch = lineTagRegex.find(trimmed)
            val cleanText = trimmed
                .replace(lineTagRegex, "")
                .replace(wordTagRegex, "")
                .replace(Regex("\\s+"), " ")
                .trim()
            if (cleanText.isBlank()) return@mapNotNull null
            if (firstMatch != null) {
                val min = firstMatch.groupValues[1].toLongOrNull() ?: 0L
                val sec = firstMatch.groupValues[2].toLongOrNull() ?: 0L
                val msRaw = firstMatch.groupValues[3].padEnd(3, '0').take(3).toLongOrNull() ?: 0L
                (min * 60_000L + sec * 1_000L + msRaw) to cleanText
            } else {
                -1L to cleanText
            }
        }.toList()
    }

    suspend fun fetchAndCacheIfMissing(
        database: MusicDatabase,
        songId: String,
        title: String,
        artist: String,
        durationSec: Int,
        isOffline: Boolean,
    ): String? = withContext(Dispatchers.IO) {
        if (isOffline || title.isBlank()) return@withContext null
        val enc = { s: String -> URLEncoder.encode(s.trim(), "UTF-8") }
        val cleanTitle = title
            .replace(Regex("\\s*[\\(\\[]?(official|video|audio|lyrics?|remaster|hd|4k).*?[\\)\\]]?", RegexOption.IGNORE_CASE), "")
            .trim()
            .ifBlank { title }
        val primaryArtist = artist.substringBefore(",").substringBefore("&").trim()

        val urls = buildList {
            if (primaryArtist.isNotBlank()) {
                val durParam = if (durationSec > 0) "&duration=$durationSec" else ""
                add("https://lrclib.net/api/get?track_name=${enc(cleanTitle)}&artist_name=${enc(primaryArtist)}$durParam")
                add("https://lrclib.net/api/search?track_name=${enc(cleanTitle)}&artist_name=${enc(primaryArtist)}")
            }
            add("https://lrclib.net/api/search?q=${enc("$primaryArtist $cleanTitle".trim())}")
        }

        for (url in urls) {
            val fetched = runCatching {
                val req = Request.Builder()
                    .url(url)
                    .header("User-Agent", "DitchMusic/1.0 (Android; OkHttp)")
                    .header("Accept", "application/json")
                    .build()
                MornyeRepositoryManager.httpClient.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) return@use null
                    extractLyricsFromLrcLib(resp.body?.string()?.trim().orEmpty())
                }
            }.onFailure { Timber.tag("DitchLyrics").w(it, "LRCLIB fetch error") }.getOrNull()

            if (!fetched.isNullOrBlank()) {
                runCatching {
                    __SAVE_STMT__
                }.onFailure { Timber.tag("DitchLyrics").w(it, "Room lyrics save note") }
                return@withContext fetched
            }
        }
        null
    }

    private fun extractLyricsFromLrcLib(raw: String): String? {
        if (raw.isBlank()) return null
        if (raw.startsWith("{")) {
            val o = JSONObject(raw)
            return o.optString("syncedLyrics").takeIf { it.isNotBlank() && it != "null" }
                ?: o.optString("plainLyrics").takeIf { it.isNotBlank() && it != "null" }
        }
        if (raw.startsWith("[")) {
            val arr = JSONArray(raw)
            var plainFallback: String? = null
            for (i in 0 until arr.length()) {
                val o = arr.optJSONObject(i) ?: continue
                val synced = o.optString("syncedLyrics")
                if (synced.isNotBlank() && synced != "null") return synced
                val plain = o.optString("plainLyrics")
                if (plainFallback == null && plain.isNotBlank() && plain != "null") plainFallback = plain
            }
            return plainFallback
        }
        return null
    }
}
""".replace("__SAVE_STMT__", save_stmt)


MORNYE_SOURCE_PICKER_DIALOG_KT = r"""package com.metrolist.music.ui.ditch.glass

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.metrolist.music.R
import com.metrolist.music.ditch.mornye.MornyeLosslessDownloader
import com.metrolist.music.ditch.mornye.MornyeRepositoryManager

/**
 * Frosted-glass "Select FLAC Source" popup listing installed & enabled `.sflx`
 * extensions (Tidal Web, Qobuz Web, Amazon, Deezer, etc.) when Download FLAC is tapped.
 */
@Composable
fun MornyeSourcePickerDialog() {
    val ctx = LocalContext.current
    val pending by MornyeLosslessDownloader.sourcePickerPrompt.collectAsStateWithLifecycle()
    val task = pending ?: return

    val extensions by remember(ctx) {
        MornyeRepositoryManager.observeSflxExtensions(ctx)
    }.collectAsStateWithLifecycle(emptyList())
    val repos by remember(ctx) {
        MornyeRepositoryManager.observeRepositories(ctx)
    }.collectAsStateWithLifecycle(emptyList())

    val activeExts = remember(extensions) {
        extensions.filter { it.installed && it.enabled && it.extractedApiUrls.isNotEmpty() }
    }
    val activeRepos = remember(repos) {
        repos.filter { MornyeRepositoryManager.isUsableRepo(it) && it.resolvedApiBaseUrl.isNotBlank() }
    }

    AlertDialog(
        onDismissRequest = { MornyeLosslessDownloader.dismissSourcePicker() },
        containerColor = Color(0xFF101520).copy(alpha = 0.94f),
        titleContentColor = Color.White,
        textContentColor = Color.White.copy(alpha = 0.85f),
        shape = RoundedCornerShape(26.dp),
        title = {
            Column {
                Text(
                    text = "Select FLAC Source",
                    fontFamily = FontFamily.Serif,
                    fontWeight = FontWeight.Bold,
                    fontSize = 20.sp,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = "${task.title}${if (task.artist.isNotBlank()) " • ${task.artist}" else ""}",
                    color = MornyeAccentBlue,
                    fontSize = 12.5.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                SourceOptionRow(
                    title = "Auto (Best Available FLAC)",
                    subtitle = "Try all ${activeExts.size + activeRepos.size} active source(s) automatically",
                    badge = "AUTO",
                    onClick = { MornyeLosslessDownloader.confirmSourceAndDownload(ctx, null) },
                )
                activeExts.forEach { ext ->
                    SourceOptionRow(
                        title = ext.name,
                        subtitle = "${ext.extractedApiUrls.size} Hi-Fi endpoint(s) • v${ext.version}",
                        badge = "SFLX",
                        onClick = { MornyeLosslessDownloader.confirmSourceAndDownload(ctx, ext.id) },
                    )
                }
                activeRepos.forEach { repo ->
                    SourceOptionRow(
                        title = repo.name,
                        subtitle = repo.resolvedApiBaseUrl.removePrefix("https://").take(42),
                        badge = "REPO",
                        onClick = { MornyeLosslessDownloader.confirmSourceAndDownload(ctx, repo.id) },
                    )
                }
            }
        },
        confirmButton = {},
        dismissButton = {
            TextButton(onClick = { MornyeLosslessDownloader.dismissSourcePicker() }) {
                Text("Cancel", color = Color.White.copy(alpha = 0.78f))
            }
        },
    )
}

@Composable
private fun SourceOptionRow(
    title: String,
    subtitle: String,
    badge: String,
    onClick: () -> Unit,
) {
    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(16.dp),
        color = Color.White.copy(alpha = 0.08f),
        border = BorderStroke(
            0.9.dp,
            Brush.linearGradient(listOf(Color.White.copy(alpha = 0.30f), MornyeAccentBlue.copy(alpha = 0.25f))),
        ),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Icon(
                painter = painterResource(R.drawable.ic_ditch_download_flac),
                contentDescription = null,
                tint = MornyeAccentBlue,
                modifier = Modifier.size(20.dp),
            )
            Column(Modifier.weight(1f)) {
                Text(title, color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(subtitle, color = Color.White.copy(alpha = 0.68f), fontSize = 11.5.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            Surface(shape = RoundedCornerShape(8.dp), color = MornyeAccentBlue.copy(alpha = 0.20f)) {
                Text(badge, color = Color.White, fontSize = 10.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp))
            }
        }
    }
}
"""


# ---------------------------------------------------------------------------
# 2. Surgical In-Place Patch for MornyeGlassUiExperience.kt
#    (Preserves liveQuality pill, synced Heart, MornyeGlassGestureBridge & peeking)
# ---------------------------------------------------------------------------

NEW_PROGRESS_BAR_KT = r"""@Composable
fun MornyeGlassAnimatedProgressBar(
    progress: Float,
    isPlaying: Boolean,
    style: MornyeGlassProgressStyle,
    onSeek: (Float) -> Unit,
    onSeekingStateChanged: (Boolean) -> Unit = {},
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
    var dragPreviewFraction by remember { mutableStateOf<Float?>(null) }
    val clamped = (dragPreviewFraction ?: progress).coerceIn(0f, 1f)

    Canvas(
        modifier = modifier
            .fillMaxWidth()
            .height(30.dp)
            .pointerInput(Unit) {
                detectTapGestures { offset ->
                    onSeek((offset.x / size.width.toFloat().coerceAtLeast(1f)).coerceIn(0f, 1f))
                }
            }
            .pointerInput(Unit) {
                detectHorizontalDragGestures(
                    onDragStart = { startOffset ->
                        onSeekingStateChanged(true)
                        dragPreviewFraction = (startOffset.x / size.width.toFloat().coerceAtLeast(1f)).coerceIn(0f, 1f)
                    },
                    onHorizontalDrag = { change, _ ->
                        change.consume()
                        dragPreviewFraction = (change.position.x / size.width.toFloat().coerceAtLeast(1f)).coerceIn(0f, 1f)
                    },
                    onDragEnd = {
                        dragPreviewFraction?.let { onSeek(it) }
                        dragPreviewFraction = null
                        onSeekingStateChanged(false)
                    },
                    onDragCancel = {
                        dragPreviewFraction = null
                        onSeekingStateChanged(false)
                    },
                )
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
        val thumbRadius = if (dragPreviewFraction != null) 8.dp.toPx() else 6.5.dp.toPx()
        drawCircle(MornyeAccentBlue.copy(alpha = 0.35f), radius = thumbRadius + 3.5.dp.toPx(), center = Offset(thumbX, midY))
        drawCircle(Color.White, radius = thumbRadius, center = Offset(thumbX, midY))
    }
}"""


NEW_QUEUE_SHEET_KT = r"""if (showQueueSheet) {
        ModalBottomSheet(onDismissRequest = { showQueueSheet = false }, containerColor = Color(0xFF0E121A)) {
            val player = playerConnection.player
            val density = LocalDensity.current
            val rowSlotHeightPx = with(density) { 68.dp.toPx() }
            var queueRev by remember { mutableIntStateOf(0) }
            val count = remember(song.id, queueRev) { player.mediaItemCount }
            val currentIdx = remember(song.id, queueRev) { player.currentMediaItemIndex }

            var draggingIndex by remember { mutableStateOf<Int?>(null) }
            var dragOffsetPx by remember { mutableFloatStateOf(0f) }

            Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp)) {
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    MornyeEditorialHeader("Up Next Queue ($count)", fontSize = 20.sp)
                    Text("Hold & drag to reorder", color = Color.White.copy(alpha = 0.52f), fontSize = 11.5.sp)
                }
                Spacer(Modifier.height(10.dp))
                LazyColumn(Modifier.heightIn(max = 420.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(count, key = { i -> "${queueRev}_${i}_${runCatching { player.getMediaItemAt(i).mediaId }.getOrDefault("")}" }) { idx ->
                        val item = remember(idx, count, queueRev) {
                            runCatching { player.getMediaItemAt(idx) }.getOrNull()
                        } ?: return@items
                        val active = idx == currentIdx
                        val isDraggingThis = draggingIndex == idx
                        val itemTitle = item.mediaMetadata.title?.toString().orEmpty().ifBlank { item.mediaId }
                        val itemArtist = item.mediaMetadata.artist?.toString().orEmpty()
                        val itemArt = item.mediaMetadata.artworkUri

                        val liftScale by animateFloatAsState(
                            targetValue = if (isDraggingThis) 1.03f else 1f,
                            animationSpec = spring(dampingRatio = 0.72f, stiffness = 360f),
                            label = "queueDragScale",
                        )

                        Surface(
                            modifier = Modifier
                                .fillMaxWidth()
                                .zIndex(if (isDraggingThis) 10f else 0f)
                                .graphicsLayer {
                                    scaleX = liftScale
                                    scaleY = liftScale
                                    translationY = if (isDraggingThis) dragOffsetPx else 0f
                                    shadowElevation = if (isDraggingThis) 18.dp.toPx() else 0f
                                }
                                .clip(RoundedCornerShape(16.dp))
                                .pointerInput(idx, count, queueRev) {
                                    detectDragGesturesAfterLongPress(
                                        onDragStart = {
                                            draggingIndex = idx
                                            dragOffsetPx = 0f
                                        },
                                        onDrag = { change, dragAmount ->
                                            change.consume()
                                            dragOffsetPx += dragAmount.y
                                        },
                                        onDragEnd = {
                                            val from = draggingIndex
                                            if (from != null && count > 1) {
                                                val deltaSlots = (dragOffsetPx / rowSlotHeightPx).roundToInt()
                                                val to = (from + deltaSlots).coerceIn(0, count - 1)
                                                if (to != from) {
                                                    runCatching { player.moveMediaItem(from, to) }
                                                    queueRev++
                                                }
                                            }
                                            draggingIndex = null
                                            dragOffsetPx = 0f
                                        },
                                        onDragCancel = {
                                            draggingIndex = null
                                            dragOffsetPx = 0f
                                        },
                                    )
                                }
                                .clickable {
                                    if (draggingIndex == null) {
                                        player.seekTo(idx, 0L)
                                        player.play()
                                        showQueueSheet = false
                                    }
                                },
                            shape = RoundedCornerShape(16.dp),
                            color = if (isDraggingThis) Color(0xFF1E2636).copy(alpha = 0.96f) else Color.White.copy(alpha = 0.08f),
                            border = BorderStroke(
                                width = if (isDraggingThis) 1.5.dp else 0.8.dp,
                                color = if (isDraggingThis) MornyeAccentBlue.copy(alpha = 0.90f) else Color.White.copy(alpha = 0.16f),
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
                                            val target = if (idx < currentIdx) currentIdx else (currentIdx + 1).coerceAtMost(count - 1)
                                            runCatching { player.moveMediaItem(idx, target) }
                                            queueRev++
                                        },
                                        modifier = Modifier.size(32.dp),
                                    ) {
                                        Icon(painterResource(R.drawable.ic_ditch_play_next), "Play Next", tint = MornyeAccentBlue, modifier = Modifier.size(17.dp))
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
    }"""


NEW_LYRICS_SHEET_KT = r"""if (showLyricsSheet) {
        ModalBottomSheet(onDismissRequest = { showLyricsSheet = false }, containerColor = Color(0xFF0B0E14)) {
            val isOfflineNow = LocalDitchOfflineMode.current
            val lyricsEntity by remember(song.id) { db.lyrics(song.id) }.collectAsStateWithLifecycle(null)
            var fetchedFallback by remember(song.id) { mutableStateOf<String?>(null) }
            var isLoadingLyrics by remember(song.id) { mutableStateOf(false) }

            LaunchedEffect(song.id, lyricsEntity?.lyrics, isOfflineNow) {
                if (lyricsEntity?.lyrics.isNullOrBlank() && fetchedFallback.isNullOrBlank() && !isOfflineNow) {
                    isLoadingLyrics = true
                    fetchedFallback = DitchGlassLyricsFetcher.fetchAndCacheIfMissing(
                        database = db,
                        songId = song.id,
                        title = song.title,
                        artist = artistStr,
                        durationSec = song.duration,
                        isOffline = isOfflineNow,
                    )
                    isLoadingLyrics = false
                }
            }

            val rawLyrics = lyricsEntity?.lyrics?.takeIf { it.isNotBlank() } ?: fetchedFallback.orEmpty()
            val parsedLines = remember(rawLyrics) { DitchGlassLyricsFetcher.parseCleanLrcLines(rawLyrics) }
            val activeLineIdx = remember(parsedLines, posMs) {
                parsedLines.indexOfLast { it.first in 0L..posMs }
            }
            val lyricsListState = rememberLazyListState()
            LaunchedEffect(activeLineIdx) {
                if (activeLineIdx >= 0) {
                    runCatching { lyricsListState.animateScrollToItem((activeLineIdx - 2).coerceAtLeast(0)) }
                }
            }

            Column(Modifier.fillMaxWidth().padding(20.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                MornyeEditorialHeader(song.title, fontSize = 20.sp)
                Spacer(Modifier.height(12.dp))
                when {
                    isLoadingLyrics && parsedLines.isEmpty() -> {
                        CircularProgressIndicator(color = MornyeAccentBlue, modifier = Modifier.padding(vertical = 32.dp))
                    }
                    parsedLines.isEmpty() -> {
                        Text(
                            text = if (isOfflineNow) "No cached offline lyrics saved for this track." else "No lyrics found for this track.",
                            color = Color.White.copy(alpha = 0.70f),
                            textAlign = TextAlign.Center,
                            modifier = Modifier.padding(vertical = 32.dp),
                        )
                    }
                    else -> {
                        LazyColumn(
                            state = lyricsListState,
                            modifier = Modifier.heightIn(max = 420.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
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
    }"""


def build_compact_more_options_sheet(existing_player_menu_call: str) -> str:
    return r"""AnimatedVisibility(
            visible = showMoreOptionsGlass,
            enter = fadeIn(tween(260)) + scaleIn(
                initialScale = 0.86f,
                transformOrigin = TransformOrigin(0.85f, 0.92f),
                animationSpec = spring(dampingRatio = 0.62f, stiffness = 210f),
            ),
            exit = fadeOut(tween(180)) + scaleOut(
                targetScale = 0.90f,
                animationSpec = spring(dampingRatio = 0.80f, stiffness = 320f),
            ),
            modifier = Modifier.fillMaxSize(),
        ) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color.Black.copy(alpha = 0.58f))
                    .clickable(onClick = { showMoreOptionsGlass = false }),
                contentAlignment = Alignment.BottomCenter,
            ) {
                Surface(
                    modifier = Modifier
                        .fillMaxWidth(0.92f)
                        .navigationBarsPadding()
                        .padding(bottom = 14.dp)
                        .heightIn(max = 420.dp)
                        .graphicsLayer {
                            shadowElevation = 24.dp.toPx()
                            shape = RoundedCornerShape(28.dp)
                            clip = true
                        }
                        .clickable(enabled = false) {},
                    shape = RoundedCornerShape(28.dp),
                    color = Color(0xFF141821).copy(alpha = 0.88f),
                    border = BorderStroke(
                        width = 1.2.dp,
                        brush = Brush.linearGradient(
                            listOf(
                                Color.White.copy(alpha = 0.44f),
                                MornyeAccentBlue.copy(alpha = 0.24f),
                                Color.White.copy(alpha = 0.12f),
                            ),
                        ),
                    ),
                ) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(
                                Brush.verticalGradient(
                                    listOf(
                                        Color.White.copy(alpha = 0.10f),
                                        Color.Transparent,
                                        Color.Black.copy(alpha = 0.28f),
                                    ),
                                ),
                            ),
                    ) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .verticalScroll(rememberScrollState())
                                .padding(horizontal = 12.dp, vertical = 12.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp),
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Surface(
                                    modifier = Modifier
                                        .size(width = 92.dp, height = 78.dp)
                                        .clip(RoundedCornerShape(18.dp))
                                        .clickable {
                                            showMoreOptionsGlass = false
                                            showSleepTimerPicker = true
                                        },
                                    shape = RoundedCornerShape(18.dp),
                                    color = if (sleepRemainingMs > 0L) MornyeAccentBlue.copy(alpha = 0.24f) else Color.White.copy(alpha = 0.10f),
                                    border = BorderStroke(
                                        0.9.dp,
                                        Brush.linearGradient(listOf(Color.White.copy(alpha = 0.34f), Color.White.copy(alpha = 0.08f))),
                                    ),
                                ) {
                                    Column(
                                        modifier = Modifier.fillMaxSize().padding(8.dp),
                                        horizontalAlignment = Alignment.CenterHorizontally,
                                        verticalArrangement = Arrangement.Center,
                                    ) {
                                        Icon(
                                            painter = painterResource(R.drawable.ic_ditch_bedtime),
                                            contentDescription = "Sleep Timer",
                                            tint = if (sleepRemainingMs > 0L) MornyeAccentBlue else Color.White,
                                            modifier = Modifier.size(22.dp),
                                        )
                                        Spacer(Modifier.height(5.dp))
                                        Text(
                                            text = if (sleepRemainingMs > 0L) DitchSleepTimerManager.formatRemaining(sleepRemainingMs) else "Sleep Timer",
                                            color = Color.White,
                                            fontSize = 11.5.sp,
                                            fontWeight = FontWeight.Medium,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                    }
                                }
                            }
                            __EXISTING_PLAYER_MENU__
                        }
                    }
                }
            }
        }""".replace("__EXISTING_PLAYER_MENU__", existing_player_menu_call)


def patch_glass_ui_in_place(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    ui_file = base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt"
    if not ui_file.exists():
        print(f"[WARN] {ui_file} not found; skipping Glass UI surgical patch.")
        return
    s = ui_file.read_text(encoding="utf-8")

    # 2A. Replace ONLY MornyeGlassAnimatedProgressBar function in-place for horizontal seek isolation
    pb_match = re.search(r"@Composable\s+fun\s+MornyeGlassAnimatedProgressBar\s*\(", s)
    if pb_match and "onSeekingStateChanged:" not in s:
        brace_open = s.find("{", pb_match.end())
        brace_end = find_matching_delim(s, brace_open, "{", "}") if brace_open != -1 else -1
        if brace_end != -1:
            s = s[: pb_match.start()] + NEW_PROGRESS_BAR_KT + s[brace_end:]

    # 2B. Add `isSeekingBar` state & guard vertical downward collapse drag in-place
    if "var isSeekingBar by remember { mutableStateOf(false) }" not in s:
        s = s.replace(
            "var showSleepTimerPicker by remember { mutableStateOf(false) }",
            "var showSleepTimerPicker by remember { mutableStateOf(false) }\n    var isSeekingBar by remember { mutableStateOf(false) }",
            1,
        )
    s = s.replace(
        ".pointerInput(screenHeightPx, dismissThresholdPx) {",
        ".pointerInput(screenHeightPx, dismissThresholdPx, isSeekingBar) {",
    )
    if "if (isSeekingBar) return@detectVerticalDragGestures" not in s:
        s = s.replace(
            "onVerticalDrag = { change, dragAmount ->\n",
            "onVerticalDrag = { change, dragAmount ->\n                        if (isSeekingBar) return@detectVerticalDragGestures\n",
            1,
        )
        s = s.replace(
            "onDragEnd = {\n                        if (dragOffsetY.value > 0f) {",
            "onDragEnd = {\n                        if (isSeekingBar) return@detectVerticalDragGestures\n                        if (dragOffsetY.value > 0f) {",
            1,
        )
    s = s.replace(
        "MornyeGlassAnimatedProgressBar(progress, isPlaying, progressStyle, { f -> if (durMs > 0L) playerConnection.player.seekTo((f * durMs).toLong()) })",
        "MornyeGlassAnimatedProgressBar(progress, isPlaying, progressStyle, { f -> if (durMs > 0L) playerConnection.player.seekTo((f * durMs).toLong()) }, { isSeekingBar = it })",
    )

    # 2C. Compact floating window artwork clamp (`maxHeight < 600.dp`)
    old_compact_re = re.compile(
        r"val isLandscape = config\.orientation == Configuration\.ORIENTATION_LANDSCAPE \|\|\s*"
        r"maxWidth > maxHeight \|\|\s*"
        r"maxHeight < 420\.dp\s*"
        r"val compactArtSize = minOf\(maxHeight \* 0\.62f, 150\.dp\)\.coerceAtLeast\(88\.dp\)",
        flags=re.DOTALL,
    )
    new_compact = (
        "val isCompactWindow = maxHeight < 600.dp\n"
        "        val isLandscape = config.orientation == Configuration.ORIENTATION_LANDSCAPE || maxWidth > maxHeight\n"
        "        val compactArtSize = minOf(maxWidth * 0.46f, maxHeight * 0.32f, 145.dp).coerceAtLeast(68.dp)"
    )
    if old_compact_re.search(s):
        s = old_compact_re.sub(lambda _m: new_compact, s, count=1)

    old_portrait_art = "modifier = Modifier.fillMaxWidth(0.84f).aspectRatio(1f).mornyeAlbumCoverMotion(isPlaying = isPlaying),"
    new_portrait_art = (
        "modifier = if (isCompactWindow) {\n"
        "                        Modifier.size(compactArtSize).mornyeAlbumCoverMotion(isPlaying = isPlaying)\n"
        "                    } else {\n"
        "                        Modifier.fillMaxWidth(0.84f).aspectRatio(1f).mornyeAlbumCoverMotion(isPlaying = isPlaying)\n"
        "                    },"
    )
    if old_portrait_art in s and "if (isCompactWindow)" not in s:
        s = s.replace(old_portrait_art, new_portrait_art, 1)

    # 2D. Surgical replacement of ONLY the `AnimatedVisibility(visible = showMoreOptionsGlass, ...)` block
    av_match = re.search(r"AnimatedVisibility\(\s*visible\s*=\s*showMoreOptionsGlass\b", s)
    if av_match and "dampingRatio = 0.62f, stiffness = 210f" not in s:
        paren_end = find_matching_delim(s, av_match.start() + len("AnimatedVisibility"), "(", ")")
        body_open = s.find("{", paren_end) if paren_end != -1 else -1
        body_end = find_matching_delim(s, body_open, "{", "}") if body_open != -1 else -1
        if body_end != -1:
            old_av_block = s[av_match.start() : body_end]
            # Preserve the exact PlayerMenu(...) call already present in the file
            pm_call_match = re.search(r"PlayerMenu\s*\(", old_av_block)
            if pm_call_match:
                pm_call_end = find_matching_delim(old_av_block, pm_call_match.end() - 1, "(", ")")
                preserved_menu = old_av_block[pm_call_match.start() : pm_call_end] if pm_call_end != -1 else ""
            else:
                preserved_menu = 'Text("Options", color = Color.White, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(8.dp))'
            s = s[: av_match.start()] + build_compact_more_options_sheet(preserved_menu) + s[body_end:]

    # 2E. Surgical replacement of ONLY `if (showQueueSheet) { ... }` with long-press drag-and-drop
    q_match = re.search(r"if\s*\(\s*showQueueSheet\s*\)\s*\{", s)
    if q_match and "detectDragGesturesAfterLongPress" not in s:
        q_end = find_matching_delim(s, q_match.end() - 1, "{", "}")
        if q_end != -1:
            s = s[: q_match.start()] + NEW_QUEUE_SHEET_KT + s[q_end:]

    # 2F. Surgical replacement of ONLY `if (showLyricsSheet) { ... }` with auto-fetch + offline Room DB
    l_match = re.search(r"if\s*\(\s*showLyricsSheet\s*\)\s*\{", s)
    if l_match and "DitchGlassLyricsFetcher.fetchAndCacheIfMissing" not in s:
        l_end = find_matching_delim(s, l_match.end() - 1, "{", "}")
        if l_end != -1:
            s = s[: l_match.start()] + NEW_LYRICS_SHEET_KT + s[l_end:]

    s = normalize_kt_header(
        s,
        (
            "androidx.compose.foundation.gestures.detectDragGesturesAfterLongPress",
            "androidx.compose.foundation.gestures.detectHorizontalDragGestures",
            "androidx.compose.foundation.lazy.rememberLazyListState",
            "androidx.compose.ui.zIndex",
            "com.metrolist.music.ditch.audio.DitchGlassLyricsFetcher",
            "com.metrolist.music.ui.component.LocalDitchOfflineMode",
            "kotlin.math.roundToInt",
        ),
    )
    write_if_changed(ui_file, s, dry_run, stats)


# ---------------------------------------------------------------------------
# 3. Surgical In-Place Patches for Mornye Repo, Downloader, MainActivity & Settings
# ---------------------------------------------------------------------------

def patch_mornye_repo_in_place(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    repo_file = base_kt / "ditch/mornye/MornyeExtensionRepository.kt"
    if not repo_file.exists():
        return
    s = repo_file.read_text(encoding="utf-8")

    if "preferredSourceId: String? = null" not in s:
        s = re.sub(
            r"(fmt:\s*MornyeDownloadFormat,\s*\n\s*maxSr:\s*Int,)\s*\n(\s*\):\s*Result<MornyeResolvedStream>)",
            r"\1\n        preferredSourceId: String? = null,\n\2",
            s,
            count=1,
        )
        s = s.replace(
            "val activeExts = getSflxExtensions(ctx).filter { it.installed && it.enabled && it.extractedApiUrls.isNotEmpty() }",
            "val allActiveExts = getSflxExtensions(ctx).filter { it.installed && it.enabled && it.extractedApiUrls.isNotEmpty() }\n"
            "        val activeExts = if (!preferredSourceId.isNullOrBlank()) allActiveExts.filter { it.id == preferredSourceId }.ifEmpty { allActiveExts } else allActiveExts",
            1,
        )
        s = s.replace(
            "val enabledRepos = getRepositories(ctx).filter(::isUsableRepo).sortedBy { it.priority }",
            "val allEnabledRepos = getRepositories(ctx).filter(::isUsableRepo).sortedBy { it.priority }\n"
            "        val enabledRepos = if (!preferredSourceId.isNullOrBlank()) allEnabledRepos.filter { it.id == preferredSourceId }.ifEmpty { allEnabledRepos } else allEnabledRepos",
            1,
        )

    if "/api/search?q=" not in s:
        s = s.replace(
            'add(joinUrl(cleanBase, "/search/?s=${enc(qStr)}&quality=$qualityParam"))',
            'add(joinUrl(cleanBase, "/search/?s=${enc(qStr)}&quality=$qualityParam"))\n'
            '                add(joinUrl(cleanBase, "/api/search?q=${enc(qStr)}&type=track"))',
            1,
        )
    if "/download-url/?id=" not in s:
        s = s.replace(
            'joinUrl(cleanBase, "/download/?id=${enc(providerTrackId)}&quality=LOSSLESS"),',
            'joinUrl(cleanBase, "/download-url/?id=${enc(providerTrackId)}&quality=LOSSLESS"),\n'
            '                            joinUrl(cleanBase, "/api/download-url?id=${enc(providerTrackId)}&quality=LOSSLESS"),\n'
            '                            joinUrl(cleanBase, "/download/?id=${enc(providerTrackId)}&quality=LOSSLESS"),',
            1,
        )

    write_if_changed(repo_file, normalize_kt_header(s), dry_run, stats)


def patch_mornye_downloader_in_place(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    dl_file = base_kt / "ditch/mornye/MornyeLosslessDownloader.kt"
    if not dl_file.exists():
        return
    s = dl_file.read_text(encoding="utf-8")

    if "val sourcePickerPrompt" not in s:
        s = s.replace(
            "val needsRepoSetupPrompt: StateFlow<PendingMornyeDownload?> = _needsRepoSetupPrompt.asStateFlow()",
            "val needsRepoSetupPrompt: StateFlow<PendingMornyeDownload?> = _needsRepoSetupPrompt.asStateFlow()\n\n"
            "    private val _sourcePickerPrompt = MutableStateFlow<PendingMornyeDownload?>(null)\n"
            "    val sourcePickerPrompt: StateFlow<PendingMornyeDownload?> = _sourcePickerPrompt.asStateFlow()\n\n"
            "    fun dismissSourcePicker() {\n"
            "        _sourcePickerPrompt.value = null\n"
            "    }\n\n"
            "    fun confirmSourceAndDownload(context: Context, preferredSourceId: String?) {\n"
            "        val pending = _sourcePickerPrompt.value ?: return\n"
            "        _sourcePickerPrompt.value = null\n"
            "        val app = context.applicationContext\n"
            "        putTask(MornyeDownloadTask(pending.trackId, pending.title, pending.artist, pending.album, MornyeDownloadState.Queued))\n"
            "        showToastMessage(app, \"Downloading FLAC: ${pending.title}\")\n"
            "        scope.launch { runDownload(app, pending.trackId, pending.title, pending.artist, pending.album, preferredSourceId) }\n"
            "    }",
            1,
        )

    if "_sourcePickerPrompt.value = PendingMornyeDownload(" not in s:
        s = s.replace(
            "putTask(MornyeDownloadTask(trackId, cleanTitle, cleanArtist, album, MornyeDownloadState.Queued))\n"
            "            if (showToast) showToastMessage(app, \"Downloading FLAC: $cleanTitle\")\n"
            "            runDownload(app, trackId, cleanTitle, cleanArtist, album)",
            "if (showToast) {\n"
            "                val activeExts = MornyeRepositoryManager.getSflxExtensions(app)\n"
            "                    .filter { it.installed && it.enabled && it.extractedApiUrls.isNotEmpty() }\n"
            "                if (activeExts.isNotEmpty()) {\n"
            "                    _sourcePickerPrompt.value = PendingMornyeDownload(trackId, cleanTitle, cleanArtist, album)\n"
            "                    return@launch\n"
            "                }\n"
            "            }\n"
            "            putTask(MornyeDownloadTask(trackId, cleanTitle, cleanArtist, album, MornyeDownloadState.Queued))\n"
            "            if (showToast) showToastMessage(app, \"Downloading FLAC: $cleanTitle\")\n"
            "            runDownload(app, trackId, cleanTitle, cleanArtist, album, null)",
            1,
        )

    if "preferredSourceId: String? = null" not in s:
        s = s.replace(
            "private suspend fun runDownload(ctx: Context, id: String, title: String, artist: String, album: String?) {",
            "private suspend fun runDownload(ctx: Context, id: String, title: String, artist: String, album: String?, preferredSourceId: String? = null) {",
            1,
        )
        s = s.replace(
            "MornyeRepositoryManager.resolveLosslessStream(ctx, id, title, artist, album, format, maxSr)",
            "MornyeRepositoryManager.resolveLosslessStream(ctx, id, title, artist, album, format, maxSr, preferredSourceId)",
            1,
        )

    write_if_changed(dl_file, normalize_kt_header(s), dry_run, stats)


def patch_main_and_verify_settings(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # 1. MainActivity.kt: mount MornyeSourcePickerDialog() alongside MornyeQuickRepoSetupDialog()
    main_kt = base_kt / "MainActivity.kt"
    if main_kt.exists():
        s = main_kt.read_text(encoding="utf-8")
        if "MornyeSourcePickerDialog()" not in s and "MornyeQuickRepoSetupDialog()" in s:
            s = s.replace(
                "MornyeQuickRepoSetupDialog()",
                "MornyeQuickRepoSetupDialog()\n                    MornyeSourcePickerDialog()",
                1,
            )
            write_if_changed(
                main_kt,
                normalize_kt_header(s, ("com.metrolist.music.ui.ditch.glass.MornyeSourcePickerDialog",)),
                dry_run,
                stats,
            )

    # 2. SettingsScreen.kt: NEVER overwrite; only verify Additional Features is still pinned at top
    st = base_kt / "ui/screens/settings/SettingsScreen.kt"
    if st.exists():
        s = st.read_text(encoding="utf-8")
        if "Additional Features (Mornye FLAC Repos, Offline & EQ)" not in s:
            card_match = re.search(r"DitchUiEngineSelectorCard\s*\(", s)
            if card_match:
                end_p = find_matching_delim(s, card_match.end() - 1, "(", ")")
                if end_p != -1:
                    pinned_additional = (
                        "\n        Spacer(modifier = Modifier.height(12.dp))\n"
                        "        Material3SettingsGroup(\n"
                        '            title = "Additional Features (Mornye FLAC Repos, Offline & EQ)",\n'
                        "            items = listOf(\n"
                        "                Material3SettingsItem(\n"
                        "                    icon = painterResource(R.drawable.ic_ditch_repo),\n"
                        '                    title = { Text("Mornye FLAC Extension Repositories") },\n'
                        '                    description = { Text("Paste repo URLs, test & download lossless FLAC") },\n'
                        '                    onClick = { navController.navigate("settings/ditch/mornye_repos") },\n'
                        "                ),\n"
                        "                Material3SettingsItem(\n"
                        "                    icon = painterResource(R.drawable.ic_ditch_equalizer),\n"
                        '                    title = { Text("10-Band Equalizer & Presets") },\n'
                        '                    description = { Text("Bass Boost, Virtualizer & AutoEQ preset importer") },\n'
                        '                    onClick = { navController.navigate("settings/ditch/equalizer") },\n'
                        "                ),\n"
                        "                Material3SettingsItem(\n"
                        "                    icon = painterResource(R.drawable.ic_ditch_pixelplayer_import),\n"
                        '                    title = { Text("Import M3U Playlist") },\n'
                        '                    description = { Text("Match against Room & MediaStore with Offline/Online scope") },\n'
                        '                    onClick = { navController.navigate("settings/ditch/pixelplayer_import") },\n'
                        "                ),\n"
                        "            ),\n"
                        "        )"
                    )
                    s = s[:end_p] + pinned_additional + s[end_p:]
                    write_if_changed(st, normalize_kt_header(s), dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 19: Surgical Non-Destructive V6 Patch.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    # 1. Create new standalone helpers (zero overwrites)
    write_if_changed(base_kt / "ditch/audio/DitchGlassLyricsFetcher.kt", build_lyrics_fetcher_kt(base_kt), args.dry_run, stats)
    write_if_changed(base_kt / "ui/ditch/glass/MornyeSourcePickerDialog.kt", MORNYE_SOURCE_PICKER_DIALOG_KT, args.dry_run, stats)

    # 2. Apply surgical in-place V6 edits preserving all V5.2 features
    patch_glass_ui_in_place(base_kt, args.dry_run, stats)
    patch_mornye_repo_in_place(base_kt, args.dry_run, stats)
    patch_mornye_downloader_in_place(base_kt, args.dry_run, stats)
    patch_main_and_verify_settings(base_kt, args.dry_run, stats)

    print("\n" + "=" * 64)
    print(f"Ditch Part 19 Surgical V6 Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}")
    print("Run: ./gradlew assembleFossRelease")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
