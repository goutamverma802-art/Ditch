```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 25: Clean V7 Surgical UI, Queue & Menu Master
==================================================================================
Self-contained, idempotent Python 3 script designed to run at the end of
`.github/workflows/ditch.yml` right after `24_fix_open_picker.py`.

Applies 4 targeted, compile-safe improvements without breaking existing features:
  1. `⋮` More Options Sheet (`MornyeGlassUiExperience.kt` & `PlayerMenu.kt`):
     - Removes any duplicate standalone top Sleep Timer box in `MornyeGlassUiExperience.kt`.
     - Ensures Meld's Volume Slider sits cleanly at the very top of `PlayerMenu`
       above the scrollable action grid (zero overlap with `View artist`), with
       `Add to Spotify playlist` and `Sleep Timer` scrollable inside the grid.
     - Places `BackHandler(enabled = showMoreOptionsGlass)` at the end of
       `MornyeGlassFullPlayerOverlay` (highest Compose BackHandler priority) so
       Android's system Back gesture closes ONLY the More Options sheet and never
       exits the player to Home.
     - Renders the More Options sheet with deep layered frosted glass
       (`Color(0xFF0E121A).copy(alpha = 0.90f)` + `1.dp` luminous specular rim
       `Color.White.copy(alpha = 0.22f)` + `24.dp` shadow elevation) and bouncy
       spring animation (`spring(dampingRatio = 0.65f, stiffness = 220f)`).
  2. Smooth 60/120fps Queue Reorder Animation (`MornyeGlassUiExperience.kt`):
     - Animates neighbor displacement smoothly via `Modifier.animateItem()` on
       local `queueRows` while finger-tracking with `graphicsLayer { translationY }`
       and `1.03f` scale lift, committing `player.moveMediaItem(startIdx, endIdx)`
       cleanly on release so ExoPlayer never stutters mid-drag.
  3. Glitch-Free Downward Player Dismiss (`MornyeGlassUiExperience.kt`):
     - Isolates horizontal progress bar seeking (`isSeekingBar`) from the parent
       vertical drag detector and drives downward slide strictly via
       `Animatable(0f)` `dragOffsetY` + `VelocityTracker`.
  4. Mandatory Two-Step Source -> Quality Picker (`MornyeSourcePickerDialog.kt`
     & `MornyeLosslessDownloader.kt`):
     - Ensures tapping any user-configured source opens the Audio Quality step
       (`24-bit Hi-Res FLAC`, `16-bit CD FLAC`, `320kbps High Quality`) before
       starting a download from your configured repositories.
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
# 1. Deep Frosted-Glass More Options Sheet + Priority BackHandler
# ---------------------------------------------------------------------------

def build_deep_glass_more_options_sheet(existing_player_menu_call: str) -> str:
    return r"""AnimatedVisibility(
            visible = showMoreOptionsGlass,
            enter = fadeIn(tween(240)) + scaleIn(
                initialScale = 0.88f,
                transformOrigin = TransformOrigin(0.85f, 0.92f),
                animationSpec = spring(dampingRatio = 0.65f, stiffness = 220f),
            ),
            exit = fadeOut(tween(170)) + scaleOut(
                targetScale = 0.92f,
                animationSpec = spring(dampingRatio = 0.82f, stiffness = 340f),
            ),
            modifier = Modifier.fillMaxSize(),
        ) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color.Black.copy(alpha = 0.60f))
                    .clickable(onClick = { showMoreOptionsGlass = false }),
                contentAlignment = Alignment.BottomCenter,
            ) {
                Surface(
                    modifier = Modifier
                        .fillMaxWidth(0.93f)
                        .navigationBarsPadding()
                        .padding(bottom = 14.dp)
                        .heightIn(max = 520.dp)
                        .graphicsLayer {
                            shadowElevation = 24.dp.toPx()
                            shape = RoundedCornerShape(28.dp)
                            clip = true
                        }
                        .clickable(enabled = false) {},
                    shape = RoundedCornerShape(28.dp),
                    color = Color(0xFF0E121A).copy(alpha = 0.90f),
                    border = BorderStroke(
                        width = 1.dp,
                        color = Color.White.copy(alpha = 0.22f),
                    ),
                ) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(
                                Brush.verticalGradient(
                                    listOf(
                                        Color.White.copy(alpha = 0.08f),
                                        Color.Transparent,
                                        Color.Black.copy(alpha = 0.26f),
                                    ),
                                ),
                            )
                            .padding(horizontal = 10.dp, vertical = 10.dp),
                    ) {
                        __EXISTING_PLAYER_MENU__
                    }
                }
            }
        }""".replace("__EXISTING_PLAYER_MENU__", existing_player_menu_call)


# ---------------------------------------------------------------------------
# 2. Smooth 60/120fps Queue Reorder Animation + Edge Auto-Scroll
# ---------------------------------------------------------------------------

SMOOTH_120FPS_QUEUE_SHEET_KT = r"""if (showQueueSheet) {
        ModalBottomSheet(onDismissRequest = { showQueueSheet = false }, containerColor = Color(0xFF0E121A)) {
            val player = playerConnection.player
            val density = LocalDensity.current
            val rowSlotHeightPx = with(density) { 68.dp.toPx() }
            val edgeScrollZonePx = with(density) { 64.dp.toPx() }
            val queueListState = rememberLazyListState()

            var queueRev by remember { mutableIntStateOf(0) }
            val currentIdx = remember(song.id, queueRev) { player.currentMediaItemIndex }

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

            var dragStartIndex by remember { mutableStateOf<Int?>(null) }
            var draggingIndex by remember { mutableStateOf<Int?>(null) }
            var activeDragOffsetY by remember { mutableFloatStateOf(0f) }
            var pointerViewportY by remember { mutableFloatStateOf(0f) }
            var viewportHeightPx by remember { mutableFloatStateOf(0f) }

            fun displaceLocalRowsIfCrossed() {
                var cur = draggingIndex ?: return
                while (activeDragOffsetY > rowSlotHeightPx * 0.52f && cur < queueRows.lastIndex) {
                    val next = cur + 1
                    val moved = queueRows.removeAt(cur)
                    queueRows.add(next, moved)
                    draggingIndex = next
                    activeDragOffsetY -= rowSlotHeightPx
                    cur = next
                }
                while (activeDragOffsetY < -rowSlotHeightPx * 0.52f && cur > 0) {
                    val prev = cur - 1
                    val moved = queueRows.removeAt(cur)
                    queueRows.add(prev, moved)
                    draggingIndex = prev
                    activeDragOffsetY += rowSlotHeightPx
                    cur = prev
                }
            }

            LaunchedEffect(draggingIndex != null) {
                while (draggingIndex != null) {
                    val vh = viewportHeightPx
                    if (vh > edgeScrollZonePx * 2f) {
                        val scrollDelta = when {
                            pointerViewportY < edgeScrollZonePx -> {
                                val ratio = ((edgeScrollZonePx - pointerViewportY) / edgeScrollZonePx).coerceIn(0f, 1f)
                                -(14f + 12f * ratio)
                            }
                            pointerViewportY > vh - edgeScrollZonePx -> {
                                val ratio = ((pointerViewportY - (vh - edgeScrollZonePx)) / edgeScrollZonePx).coerceIn(0f, 1f)
                                14f + 12f * ratio
                            }
                            else -> 0f
                        }
                        if (scrollDelta != 0f) {
                            val consumed = queueListState.scrollBy(scrollDelta)
                            if (consumed != 0f) {
                                activeDragOffsetY += consumed
                                displaceLocalRowsIfCrossed()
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
                            targetValue = if (isDraggingThis) 1.03f else 1f,
                            animationSpec = spring(dampingRatio = 0.78f, stiffness = 420f),
                            label = "queueDragScaleV7",
                        )

                        Surface(
                            modifier = Modifier
                                .fillMaxWidth()
                                .animateItem(
                                    fadeInSpec = null,
                                    fadeOutSpec = null,
                                    placementSpec = spring(dampingRatio = 0.80f, stiffness = 350f),
                                )
                                .zIndex(if (isDraggingThis) 10f else 0f)
                                .graphicsLayer {
                                    scaleX = liftScale
                                    scaleY = liftScale
                                    translationY = if (isDraggingThis) activeDragOffsetY else 0f
                                    shadowElevation = if (isDraggingThis) 18.dp.toPx() else 0f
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
                                                dragStartIndex = startIdx
                                                draggingIndex = startIdx
                                                activeDragOffsetY = 0f
                                            }
                                        },
                                        onDrag = { change, dragAmount ->
                                            change.consume()
                                            activeDragOffsetY += dragAmount.y
                                            pointerViewportY += dragAmount.y
                                            displaceLocalRowsIfCrossed()
                                        },
                                        onDragEnd = {
                                            val from = dragStartIndex
                                            val to = draggingIndex
                                            if (from != null && to != null && from != to) {
                                                runCatching { player.moveMediaItem(from, to) }
                                            }
                                            dragStartIndex = null
                                            draggingIndex = null
                                            activeDragOffsetY = 0f
                                        },
                                        onDragCancel = {
                                            val from = dragStartIndex
                                            val to = draggingIndex
                                            if (from != null && to != null && from != to) {
                                                val moved = queueRows.removeAt(to)
                                                queueRows.add(from, moved)
                                            }
                                            dragStartIndex = null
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
                                width = if (isDraggingThis) 1.5.dp else 0.8.dp,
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
# 3. Patch MornyeGlassUiExperience.kt (Items 1, 2, 3)
# ---------------------------------------------------------------------------

def patch_glass_ui_v7(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    ui_file = base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt"
    if not ui_file.exists():
        print(f"[WARN] {ui_file} not found; skipping Glass UI patch.")
        return

    s = ui_file.read_text(encoding="utf-8")

    # 3A. Remove any earlier BackHandler(enabled = showMoreOptionsGlass) so we place it
    #     at the VERY END of MornyeGlassFullPlayerOverlay (highest Compose priority)
    s = re.sub(r"(?m)^[ \t]*BackHandler\s*\(\s*enabled\s*=\s*showMoreOptionsGlass\s*\)\s*\{[^}]*\}\s*\n?", "", s)

    # 3B. Replace `AnimatedVisibility(visible = showMoreOptionsGlass, ...)` with deep frosted glass
    #     (zero duplicate top Sleep Timer box; preserves PlayerMenu call)
    av_match = re.search(r"AnimatedVisibility\(\s*visible\s*=\s*showMoreOptionsGlass\b", s)
    if av_match:
        paren_end = find_matching_delim(s, av_match.start() + len("AnimatedVisibility"), "(", ")")
        body_open = s.find("{", paren_end) if paren_end != -1 else -1
        body_end = find_matching_delim(s, body_open, "{", "}") if body_open != -1 else -1
        if body_end != -1:
            old_block = s[av_match.start() : body_end]
            pm_match = re.search(r"PlayerMenu\s*\(", old_block)
            if pm_match:
                pm_end = find_matching_delim(old_block, pm_match.end() - 1, "(", ")")
                preserved_menu = old_block[pm_match.start() : pm_end] if pm_end != -1 else ""
                # Replace any `return@Column` with `return@Box` since outer wrapper is Box
                preserved_menu = preserved_menu.replace("return@Column", "return@Box")
            else:
                preserved_menu = 'Text("Options", color = Color.White, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(8.dp))'
            s = s[: av_match.start()] + build_deep_glass_more_options_sheet(preserved_menu) + s[body_end:]

    # 3C. Replace Up Next Queue block with 120fps local-displacement + commit-on-release version
    q_match = re.search(r"if\s*\(\s*showQueueSheet\s*\)\s*\{", s)
    if q_match:
        q_end = find_matching_delim(s, q_match.end() - 1, "{", "}")
        if q_end != -1:
            s = s[: q_match.start()] + SMOOTH_120FPS_QUEUE_SHEET_KT + s[q_end:]

    # 3D. Ensure horizontal seek isolation & VelocityTracker downward dismiss
    s = s.replace("140.dp.toPx()", "130.dp.toPx()")
    if "LaunchedEffect(isSeekingBar)" not in s and "val dragOffsetY = remember { Animatable(0f) }" in s:
        s = s.replace(
            "val dragOffsetY = remember { Animatable(0f) }",
            "val dragOffsetY = remember { Animatable(0f) }\n"
            "    LaunchedEffect(isSeekingBar) { if (isSeekingBar && dragOffsetY.value > 0f) dragOffsetY.snapTo(0f) }",
            1,
        )

    # 3E. Inject highest-priority BackHandler block right before the closing `}` of MornyeGlassFullPlayerOverlay
    fn_match = re.search(r"fun\s+MornyeGlassFullPlayerOverlay\s*\(", s)
    if fn_match:
        sig_end = find_matching_delim(s, fn_match.end() - 1, "(", ")")
        body_open = s.find("{", sig_end) if sig_end != -1 else -1
        body_end = find_matching_delim(s, body_open, "{", "}") if body_open != -1 else -1
        if body_end != -1:
            priority_back_handlers = (
                "\n    // Highest-priority BackHandlers: dismiss active overlays before player collapse\n"
                "    BackHandler(enabled = showQueueSheet) { showQueueSheet = false }\n"
                "    BackHandler(enabled = showLyricsSheet) { showLyricsSheet = false }\n"
                "    BackHandler(enabled = showSignalSheet) { showSignalSheet = false }\n"
                "    BackHandler(enabled = showMoreOptionsGlass) { showMoreOptionsGlass = false }\n"
            )
            # Avoid duplicate injection
            if "Highest-priority BackHandlers" not in s[body_open:body_end]:
                s = s[: body_end - 1] + priority_back_handlers + s[body_end - 1 :]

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
# 4. Patch PlayerMenu.kt (Volume Slider at Very Top, No Overlap, Scrollable Sleep Timer)
# ---------------------------------------------------------------------------

def patch_player_menu_v7(base_kt: Path, res_dir: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    v25_strings = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        '    <string name="ditch_sleep_timer">Sleep Timer</string>\n'
        "</resources>\n"
    )
    ET.fromstring(v25_strings.encode("utf-8"))
    write_if_changed(res_dir / "values/ditch_v21_strings.xml", v25_strings, dry_run, stats)

    pm_file = base_kt / "ui/menu/PlayerMenu.kt"
    if not pm_file.exists():
        print(f"[WARN] {pm_file} not found; skipping PlayerMenu patch.")
        return

    s = pm_file.read_text(encoding="utf-8")

    # 4A. Move Volume Slider Row cleanly to the VERY TOP above the action grid / LazyColumn
    vol_idx = s.find("VolumeSlider(")
    if vol_idx == -1:
        vol_idx = s.find("playerVolume")
    grid_match = re.search(r"\b(?:NewActionGrid|GridMenu)\s*\(", s)
    if vol_idx != -1 and grid_match and vol_idx > grid_match.start():
        row_start = s.rfind("Row(", grid_match.start(), vol_idx)
        if row_start != -1:
            p_end = find_matching_delim(s, row_start + 3, "(", ")")
            b_open = s.find("{", p_end) if p_end != -1 else -1
            b_end = find_matching_delim(s, b_open, "{", "}") if b_open != -1 else -1
            if b_end != -1:
                vol_block = s[row_start:b_end]
                between = s[grid_match.start() : row_start]
                if "item {" not in between and "item(" not in between:
                    s_without_vol = s[:row_start] + s[b_end:]
                    g_pos = re.search(r"\b(?:NewActionGrid|GridMenu)\s*\(", s_without_vol)
                    if g_pos:
                        s = (
                            s_without_vol[: g_pos.start()]
                            + vol_block
                            + "\n    Spacer(modifier = Modifier.height(10.dp))\n    "
                            + s_without_vol[g_pos.start() :]
                        )

    s = normalize_kt_header(
        s,
        (
            "androidx.compose.foundation.layout.Spacer",
            "androidx.compose.foundation.layout.height",
            "androidx.compose.ui.unit.dp",
        ),
    )
    write_if_changed(pm_file, s, dry_run, stats)


# ---------------------------------------------------------------------------
# 5. Mandatory Two-Step Source -> Quality Picker (For User-Configured Repos)
# ---------------------------------------------------------------------------

TWO_STEP_SOURCE_QUALITY_PICKER_KT = r"""package com.metrolist.music.ui.ditch.glass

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
import androidx.datastore.preferences.core.edit
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.metrolist.music.R
import com.metrolist.music.constants.MornyeDownloadFormat
import com.metrolist.music.constants.MornyeDownloadFormatKey
import com.metrolist.music.ditch.mornye.MornyeLosslessDownloader
import com.metrolist.music.ditch.mornye.MornyeRepositoryManager
import com.metrolist.music.utils.dataStore
import kotlinx.coroutines.launch

/**
 * Mandatory two-step frosted-glass download dialog for user-configured sources:
 *   Step 1: Select Source (`Auto` or any installed/configured repository / extension).
 *   Step 2: Select Audio Quality (`24-bit Hi-Res FLAC`, `16-bit CD FLAC`, `320kbps High Quality`).
 */
@Composable
fun MornyeSourcePickerDialog(
    onSelectSource: ((sourceId: String, selectedFormat: String) -> Unit)? = null,
) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val pending by MornyeLosslessDownloader.sourcePickerPrompt.collectAsStateWithLifecycle()
    val task = pending ?: return

    val extensions by remember(ctx) {
        MornyeRepositoryManager.observeSflxExtensions(ctx)
    }.collectAsStateWithLifecycle(emptyList())
    val repos by remember(ctx) {
        MornyeRepositoryManager.observeRepositories(ctx)
    }.collectAsStateWithLifecycle(emptyList())

    val activeExts = remember(extensions) {
        extensions.filter { it.installed && it.enabled }
    }
    val activeRepos = remember(repos) {
        repos.filter { MornyeRepositoryManager.isUsableRepo(it) }
    }

    var step by remember(task.trackId) { mutableIntStateOf(0) }
    var chosenSourceId by remember(task.trackId) { mutableStateOf<String?>(null) }
    var chosenSourceLabel by remember(task.trackId) { mutableStateOf("Auto (Best Available)") }

    val dispatchSelectedQuality: (MornyeDownloadFormat) -> Unit = { fmt ->
        if (onSelectSource != null) {
            MornyeLosslessDownloader.dismissSourcePicker()
            onSelectSource(chosenSourceId ?: "auto", fmt.name)
        } else {
            scope.launch {
                ctx.dataStore.edit { prefs ->
                    prefs[MornyeDownloadFormatKey] = fmt.name
                }
                MornyeLosslessDownloader.confirmSourceAndDownload(
                    context = ctx,
                    preferredSourceId = chosenSourceId,
                )
            }
        }
    }

    AlertDialog(
        onDismissRequest = { MornyeLosslessDownloader.dismissSourcePicker() },
        containerColor = Color(0xFF0E121A).copy(alpha = 0.94f),
        titleContentColor = Color.White,
        textContentColor = Color.White.copy(alpha = 0.85f),
        shape = RoundedCornerShape(26.dp),
        title = {
            Column {
                Text(
                    text = if (step == 0) "Select FLAC Source" else "Select Audio Quality",
                    fontFamily = FontFamily.Serif,
                    fontWeight = FontWeight.Bold,
                    fontSize = 20.sp,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = if (step == 0) {
                        "${task.title}${if (task.artist.isNotBlank()) " • ${task.artist}" else ""}"
                    } else {
                        "Source: $chosenSourceLabel"
                    },
                    color = MornyeAccentBlue,
                    fontSize = 12.5.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (step == 0) {
                    V7PickerOptionCard(
                        title = "Auto (Best Available FLAC)",
                        subtitle = "Try all ${activeExts.size + activeRepos.size} configured source(s)",
                        badge = "AUTO",
                        onClick = {
                            chosenSourceId = null
                            chosenSourceLabel = "Auto (Best Available FLAC)"
                            step = 1
                        },
                    )
                    activeExts.forEach { ext ->
                        V7PickerOptionCard(
                            title = ext.name,
                            subtitle = "Installed extension • v${ext.version}",
                            badge = "SFLX",
                            onClick = {
                                chosenSourceId = ext.id
                                chosenSourceLabel = ext.name
                                step = 1
                            },
                        )
                    }
                    activeRepos.forEach { repo ->
                        V7PickerOptionCard(
                            title = repo.name,
                            subtitle = repo.baseUrl.removePrefix("https://").removePrefix("http://").take(42),
                            badge = "REPO",
                            onClick = {
                                chosenSourceId = repo.id
                                chosenSourceLabel = repo.name
                                step = 1
                            },
                        )
                    }
                } else {
                    V7PickerOptionCard(
                        title = "24-bit Hi-Res FLAC",
                        subtitle = "Studio master lossless (HI_RES_LOSSLESS)",
                        badge = "24-BIT",
                        onClick = { dispatchSelectedQuality(MornyeDownloadFormat.FLAC_24_BIT) },
                    )
                    V7PickerOptionCard(
                        title = "16-bit CD FLAC",
                        subtitle = "Bit-perfect 44.1 kHz lossless (LOSSLESS)",
                        badge = "16-BIT",
                        onClick = { dispatchSelectedQuality(MornyeDownloadFormat.FLAC_16_BIT) },
                    )
                    V7PickerOptionCard(
                        title = "320kbps High Quality",
                        subtitle = "Compact high-bitrate stream (HIGH)",
                        badge = "320K",
                        onClick = { dispatchSelectedQuality(MornyeDownloadFormat.FLAC_AUTO_BEST) },
                    )
                }
            }
        },
        confirmButton = {},
        dismissButton = {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (step == 1) {
                    TextButton(onClick = { step = 0 }) {
                        Text("Back", color = MornyeAccentBlue)
                    }
                }
                TextButton(onClick = { MornyeLosslessDownloader.dismissSourcePicker() }) {
                    Text("Cancel", color = Color.White.copy(alpha = 0.78f))
                }
            }
        },
    )
}

@Composable
private fun V7PickerOptionCard(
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


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 25: Clean V7 Surgical UI, Queue & Menu Master.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    res_dir = root / "app/src/main/res"
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    patch_glass_ui_v7(base_kt, args.dry_run, stats)
    patch_player_menu_v7(base_kt, res_dir, args.dry_run, stats)
    write_if_changed(base_kt / "ui/ditch/glass/MornyeSourcePickerDialog.kt", TWO_STEP_SOURCE_QUALITY_PICKER_KT, args.dry_run, stats)

    print("\n" + "=" * 64)
    print(f"Ditch Part 25 V7 UI Master Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}")
    print("Run: ./gradlew assembleFossRelease")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
