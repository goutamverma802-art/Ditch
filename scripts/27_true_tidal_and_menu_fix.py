```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 27: Surgical Menu, Swipe-Dismiss & 120Hz Queue Fix
=======================================================================================
Self-contained, idempotent Python 3 script designed to run at the end of
`.github/workflows/ditch.yml` right after `26_fix_source_picker_param.py`.

Applies 3 targeted, compile-safe Jetpack Compose UI & gesture improvements:
  1. Remove Overlapping Volume Bar & Deepen Dark Frosted Glass on More Options
     (`MornyeGlassUiExperience.kt` & `PlayerMenu.kt`):
     - Strips any overlapping custom volume `Box` overlay and deduplicates stray
       volume slider injections so ONLY Meld's single clean Volume Slider sits at
       the top of `PlayerMenu` above the scrollable grid (never overlapping `View artist`).
     - Upgrades the More Options sheet to deep multi-layered dark frosted glass:
       `Color(0xFF0A0D14).copy(alpha = 0.95f)` + `1.dp` luminous rim
       `Color.White.copy(alpha = 0.24f)` + `28.dp` shadow elevation.
  2. Responsive Downward Swipe-to-Dismiss on Glass Player (`MornyeGlassUiExperience.kt`):
     - Lowers the downward dismiss threshold from `130.dp` to `72.dp` and the
       downward fling velocity threshold from `900f` to `450f` so natural swipes
       dismiss smoothly onto Home without snapping back.
  3. Jitter-Free 120Hz Queue Reorder Animation (`MornyeGlassUiExperience.kt`):
     - Accumulates continuous `activeDragOffsetY` on `graphicsLayer { translationY }`
       and swaps row indices strictly when crossing `60%` of row height (`>= 44.dp`),
       preventing micro-jitter while preserving `Modifier.animateItem()` neighbor
       gliding and `64.dp` edge auto-scroll.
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
    """Return index immediately after the matching closing delimiter, skipping strings/comments."""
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
# 1. Deep Dark Frosted Glass More Options Sheet (`MornyeGlassUiExperience.kt`)
# ---------------------------------------------------------------------------

def build_deep_dark_glass_more_options(existing_player_menu_call: str) -> str:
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
                    .background(Color.Black.copy(alpha = 0.64f))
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
                            shadowElevation = 28.dp.toPx()
                            shape = RoundedCornerShape(28.dp)
                            clip = true
                        }
                        .clickable(enabled = false) {},
                    shape = RoundedCornerShape(28.dp),
                    color = Color(0xFF0A0D14).copy(alpha = 0.95f),
                    border = BorderStroke(
                        width = 1.dp,
                        color = Color.White.copy(alpha = 0.24f),
                    ),
                ) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(
                                Brush.verticalGradient(
                                    listOf(
                                        Color.White.copy(alpha = 0.09f),
                                        Color(0xFF0A0D14).copy(alpha = 0.88f),
                                        Color.Black.copy(alpha = 0.42f),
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
# 2. Jitter-Free 120Hz Queue Reorder Animation (60% / 44dp Hysteresis Threshold)
# ---------------------------------------------------------------------------

JITTER_FREE_QUEUE_SHEET_KT = r"""if (showQueueSheet) {
        ModalBottomSheet(onDismissRequest = { showQueueSheet = false }, containerColor = Color(0xFF0E121A)) {
            val player = playerConnection.player
            val density = LocalDensity.current
            val rowSlotHeightPx = with(density) { 68.dp.toPx() }
            val swapThresholdPx = maxOf(rowSlotHeightPx * 0.60f, with(density) { 44.dp.toPx() })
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
                while (activeDragOffsetY >= swapThresholdPx && cur < queueRows.lastIndex) {
                    val next = cur + 1
                    val moved = queueRows.removeAt(cur)
                    queueRows.add(next, moved)
                    draggingIndex = next
                    activeDragOffsetY -= rowSlotHeightPx
                    cur = next
                }
                while (activeDragOffsetY <= -swapThresholdPx && cur > 0) {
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
                            animationSpec = spring(dampingRatio = 0.80f, stiffness = 420f),
                            label = "queueDragScaleV27",
                        )

                        Surface(
                            modifier = Modifier
                                .fillMaxWidth()
                                .animateItem(
                                    fadeInSpec = null,
                                    fadeOutSpec = null,
                                    placementSpec = spring(dampingRatio = 0.82f, stiffness = 360f),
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
# 3. Patch MornyeGlassUiExperience.kt & PlayerMenu.kt
# ---------------------------------------------------------------------------

def patch_glass_ui_v27(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    ui_file = base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt"
    if not ui_file.exists():
        print(f"[WARN] {ui_file} not found; skipping Glass UI patch.")
        return

    s = ui_file.read_text(encoding="utf-8")

    # 3A. Upgrade More Options sheet to deep dark frosted glass (0xFF0A0D14 @ 0.95f, 1dp white@0.24f, 28dp shadow)
    #     and strip any custom overlapping Volume Box if one was injected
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
                preserved_menu = preserved_menu.replace("return@Column", "return@Box")
            else:
                preserved_menu = 'Text("Options", color = Color.White, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(8.dp))'
            s = s[: av_match.start()] + build_deep_dark_glass_more_options(preserved_menu) + s[body_end:]

    # 3B. Responsive downward swipe-to-dismiss: lower threshold to 72.dp and fling velocity to 450f
    s = re.sub(
        r"val\s+dismissThresholdPx\s*=\s*with\(dragDensity\)\s*\{\s*\d+\.dp\.toPx\(\)\s*\}",
        "val dismissThresholdPx = with(dragDensity) { 72.dp.toPx() }",
        s,
    )
    s = re.sub(r"velocityY\s*>\s*\d+f", "velocityY > 450f", s)

    # 3C. Replace Up Next Queue block with jitter-free 120Hz 60% / 44dp threshold implementation
    q_match = re.search(r"if\s*\(\s*showQueueSheet\s*\)\s*\{", s)
    if q_match:
        q_end = find_matching_delim(s, q_match.end() - 1, "{", "}")
        if q_end != -1:
            s = s[: q_match.start()] + JITTER_FREE_QUEUE_SHEET_KT + s[q_end:]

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


def patch_player_menu_remove_overlapping_volume_bar(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    pm_file = base_kt / "ui/menu/PlayerMenu.kt"
    if not pm_file.exists():
        print(f"[WARN] {pm_file} not found; skipping PlayerMenu patch.")
        return

    s = pm_file.read_text(encoding="utf-8")

    # 1. Remove any custom overlapping `Box` wrapper around VolumeSlider / playerVolume
    #    that sits as a sibling overlay over LazyColumn/View artist
    idx = 0
    while True:
        box_m = re.search(r"\bBox\s*\([^)]*\)\s*\{", s[idx:])
        if not box_m:
            break
        abs_start = idx + box_m.start()
        brace_open = idx + box_m.end() - 1
        brace_end = find_matching_delim(s, brace_open, "{", "}")
        if brace_end == -1:
            break
        block = s[abs_start:brace_end]
        # Only strip custom overlay Boxes that explicitly wrap a VolumeSlider with align(Alignment.Top/Bottom)
        if ("VolumeSlider(" in block or "playerVolume" in block) and "Alignment." in block and "LazyColumn" not in block:
            s = s[:abs_start] + s[brace_end:]
            idx = abs_start
        else:
            idx = brace_end

    # 2. If `VolumeSlider(` appears more than once (e.g., hoisted duplicate + original),
    #    keep the FIRST clean top occurrence and remove the duplicate Row
    vol_positions = [m.start() for m in re.finditer(r"\bVolumeSlider\s*\(", s)]
    if len(vol_positions) > 1:
        for dup_pos in reversed(vol_positions[1:]):
            row_start = s.rfind("Row(", max(0, dup_pos - 400), dup_pos)
            if row_start != -1:
                p_end = find_matching_delim(s, row_start + 3, "(", ")")
                b_open = s.find("{", p_end) if p_end != -1 else -1
                b_end = find_matching_delim(s, b_open, "{", "}") if b_open != -1 else -1
                if b_end != -1 and dup_pos < b_end:
                    s = s[:row_start] + s[b_end:]

    s = normalize_kt_header(s)
    write_if_changed(pm_file, s, dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 27: Deep Glass More Options, Responsive Swipe-Dismiss & Jitter-Free Queue.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    patch_glass_ui_v27(base_kt, args.dry_run, stats)
    patch_player_menu_remove_overlapping_volume_bar(base_kt, args.dry_run, stats)

    print("\n" + "=" * 64)
    print(f"Ditch Part 27 UI & Gesture Fix Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}")
    print("Run: ./gradlew assembleFossRelease")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
