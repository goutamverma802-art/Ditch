```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 20: Surgical V6 UI & Gesture Fixes
=======================================================================
Non-destructive, idempotent patch script designed to run right after
`19_surgical_v6.py` at the end of `.github/workflows/ditch.yml`.

Applies 3 targeted in-place fixes to `MornyeGlassUiExperience.kt`:
  1. Fixes `⋮` More Options `IllegalStateException` crash by removing
     `.verticalScroll(...)` from the outer `Column` wrapping `PlayerMenu`
     (which already contains a `LazyColumn`) and bounding the sheet to
     `.heightIn(max = 520.dp)`.
  2. Adds smooth edge auto-scrolling (`LaunchedEffect` + `lazyListState.scrollBy`)
     when dragging a song within `64.dp` of the top or bottom edge of the
     Up Next Queue `LazyColumn`.
  3. Upgrades the Glass Player's downward drag-to-dismiss gesture with
     `VelocityTracker` (dismissing past `130.dp` or velocity > `900f`) while
     keeping horizontal progress-bar seeking strictly isolated.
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
# 1. Fix `⋮` More Options Infinite-Height Crash
# ---------------------------------------------------------------------------

def fix_more_options_nested_scroll_crash(src: str) -> str:
    av_match = re.search(r"AnimatedVisibility\(\s*visible\s*=\s*showMoreOptionsGlass\b", src)
    if not av_match:
        return src
    paren_end = find_matching_delim(src, av_match.start() + len("AnimatedVisibility"), "(", ")")
    body_open = src.find("{", paren_end) if paren_end != -1 else -1
    body_end = find_matching_delim(src, body_open, "{", "}") if body_open != -1 else -1
    if body_end == -1:
        return src

    block = src[av_match.start() : body_end]

    # Bound sheet height cleanly to 520.dp
    block = re.sub(r"\.heightIn\(\s*max\s*=\s*\d+\.dp\s*\)", ".heightIn(max = 520.dp)", block)

    # Remove .verticalScroll(rememberScrollState()) from the outer Column wrapping PlayerMenu
    block = re.sub(r"\n?[ \t]*\.verticalScroll\(\s*rememberScrollState\(\)\s*\)", "", block)

    # Wrap PlayerMenu(...) in a bounded Box(Modifier.fillMaxWidth().weight(1f, fill = false))
    if "weight(1f, fill = false)" not in block:
        pm_match = re.search(r"PlayerMenu\s*\(", block)
        if pm_match:
            pm_end = find_matching_delim(block, pm_match.end() - 1, "(", ")")
            if pm_end != -1:
                pm_call = block[pm_match.start() : pm_end]
                wrapped = (
                    "Box(modifier = Modifier.fillMaxWidth().weight(1f, fill = false)) {\n"
                    f"                                {pm_call}\n"
                    "                            }"
                )
                block = block[: pm_match.start()] + wrapped + block[pm_end:]

    return src[: av_match.start()] + block + src[body_end:]


# ---------------------------------------------------------------------------
# 2. Auto-Scroll While Dragging in Up Next Queue
# ---------------------------------------------------------------------------

AUTO_SCROLL_QUEUE_SHEET_KT = r"""if (showQueueSheet) {
        ModalBottomSheet(onDismissRequest = { showQueueSheet = false }, containerColor = Color(0xFF0E121A)) {
            val player = playerConnection.player
            val density = LocalDensity.current
            val rowSlotHeightPx = with(density) { 68.dp.toPx() }
            val edgeScrollZonePx = with(density) { 64.dp.toPx() }
            val queueListState = rememberLazyListState()

            var queueRev by remember { mutableIntStateOf(0) }
            val count = remember(song.id, queueRev) { player.mediaItemCount }
            val currentIdx = remember(song.id, queueRev) { player.currentMediaItemIndex }

            var draggingIndex by remember { mutableStateOf<Int?>(null) }
            var dragOffsetPx by remember { mutableFloatStateOf(0f) }
            var totalScrolledPx by remember { mutableFloatStateOf(0f) }
            var pointerViewportY by remember { mutableFloatStateOf(0f) }
            var viewportHeightPx by remember { mutableFloatStateOf(0f) }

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
                            totalScrolledPx += consumed
                        }
                    }
                    delay(16L)
                }
            }

            Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp)) {
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    MornyeEditorialHeader("Up Next Queue ($count)", fontSize = 20.sp)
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
                                        onDragStart = { startOffset ->
                                            val itemTop = queueListState.layoutInfo.visibleItemsInfo
                                                .firstOrNull { it.index == idx }?.offset?.toFloat() ?: 0f
                                            pointerViewportY = itemTop + startOffset.y
                                            draggingIndex = idx
                                            dragOffsetPx = 0f
                                            totalScrolledPx = 0f
                                        },
                                        onDrag = { change, dragAmount ->
                                            change.consume()
                                            dragOffsetPx += dragAmount.y
                                            pointerViewportY += dragAmount.y
                                        },
                                        onDragEnd = {
                                            val from = draggingIndex
                                            if (from != null && count > 1) {
                                                val deltaSlots = ((dragOffsetPx + totalScrolledPx) / rowSlotHeightPx).roundToInt()
                                                val to = (from + deltaSlots).coerceIn(0, count - 1)
                                                if (to != from) {
                                                    runCatching { player.moveMediaItem(from, to) }
                                                    queueRev++
                                                }
                                            }
                                            draggingIndex = null
                                            dragOffsetPx = 0f
                                            totalScrolledPx = 0f
                                        },
                                        onDragCancel = {
                                            draggingIndex = null
                                            dragOffsetPx = 0f
                                            totalScrolledPx = 0f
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


def patch_queue_auto_scroll(src: str) -> str:
    q_match = re.search(r"if\s*\(\s*showQueueSheet\s*\)\s*\{", src)
    if not q_match or "edgeScrollZonePx" in src:
        return src
    q_end = find_matching_delim(src, q_match.end() - 1, "{", "}")
    if q_end == -1:
        return src
    return src[: q_match.start()] + AUTO_SCROLL_QUEUE_SHEET_KT + src[q_end:]


# ---------------------------------------------------------------------------
# 3. Fix Downward Drag-to-Dismiss Gesture With Velocity Tracking
# ---------------------------------------------------------------------------

def fix_downward_drag_dismiss(src: str) -> str:
    # Lower dismiss threshold from 140.dp to 130.dp
    src = src.replace("140.dp.toPx()", "130.dp.toPx()")

    if "VelocityTracker()" in src:
        return src

    # Ensure seeking cancels any accidental vertical offset
    if "LaunchedEffect(isSeekingBar)" not in src and "val dragOffsetY = remember { Animatable(0f) }" in src:
        src = src.replace(
            "val dragOffsetY = remember { Animatable(0f) }",
            "val dragOffsetY = remember { Animatable(0f) }\n"
            "    LaunchedEffect(isSeekingBar) { if (isSeekingBar && dragOffsetY.value > 0f) dragOffsetY.snapTo(0f) }",
            1,
        )

    # Upgrade detectVerticalDragGestures block to track velocity (> 900f dismisses smoothly)
    drag_pat = re.compile(
        r"var upwardSwipeAccum = 0f\s*"
        r"detectVerticalDragGestures\(\s*"
        r"onDragStart = \{ upwardSwipeAccum = 0f \},\s*"
        r"onVerticalDrag = \{ change, dragAmount ->(.*?)\},\s*"
        r"onDragEnd = \{(.*?)\},\s*"
        r"onDragCancel = \{(.*?)\},\s*"
        r"\)",
        flags=re.DOTALL,
    )

    upgraded_drag = r"""var upwardSwipeAccum = 0f
                val velocityTracker = VelocityTracker()
                detectVerticalDragGestures(
                    onDragStart = {
                        upwardSwipeAccum = 0f
                        velocityTracker.resetTracking()
                    },
                    onVerticalDrag = { change, dragAmount ->
                        if (isSeekingBar) return@detectVerticalDragGestures
                        velocityTracker.addPosition(change.uptimeMillis, change.position)
                        if (dragOffsetY.value > 0f || dragAmount > 0f) {
                            change.consume()
                            val nextY = (dragOffsetY.value + dragAmount).coerceAtLeast(0f)
                            dragScope.launch { dragOffsetY.snapTo(nextY) }
                        } else {
                            upwardSwipeAccum += dragAmount
                        }
                    },
                    onDragEnd = {
                        if (isSeekingBar) return@detectVerticalDragGestures
                        val velocityY = velocityTracker.calculateVelocity().y
                        if (dragOffsetY.value > 0f) {
                            if (dragOffsetY.value >= dismissThresholdPx || velocityY > 900f) {
                                dragScope.launch {
                                    dragOffsetY.animateTo(screenHeightPx, spring(dampingRatio = 0.82f, stiffness = 380f))
                                    onCollapse()
                                    dragOffsetY.snapTo(0f)
                                }
                            } else {
                                dragScope.launch {
                                    dragOffsetY.animateTo(0f, spring(dampingRatio = 0.82f, stiffness = 380f))
                                }
                            }
                        } else if (upwardSwipeAccum < -75f) {
                            showQueueSheet = true
                        }
                    },
                    onDragCancel = {
                        if (dragOffsetY.value > 0f) {
                            dragScope.launch {
                                dragOffsetY.animateTo(0f, spring(dampingRatio = 0.82f, stiffness = 380f))
                            }
                        }
                    },
                )"""

    if drag_pat.search(src):
        src = drag_pat.sub(lambda _m: upgraded_drag, src, count=1)

    return src


def patch_glass_ui_experience(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    ui_file = base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt"
    if not ui_file.exists():
        print(f"[WARN] {ui_file} not found; skipping.")
        return

    s = ui_file.read_text(encoding="utf-8")
    s = fix_more_options_nested_scroll_crash(s)
    s = patch_queue_auto_scroll(s)
    s = fix_downward_drag_dismiss(s)

    s = normalize_kt_header(
        s,
        (
            "androidx.compose.foundation.gestures.scrollBy",
            "androidx.compose.foundation.lazy.rememberLazyListState",
            "androidx.compose.ui.input.pointer.util.VelocityTracker",
            "androidx.compose.ui.layout.onSizeChanged",
        ),
    )
    write_if_changed(ui_file, s, dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 20: Surgical V6 UI & Gesture Fixes.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    patch_glass_ui_experience(base_kt, args.dry_run, stats)

    print("\n" + "=" * 64)
    print(f"Ditch Part 20 UI & Gesture Fixes Done — Updated: {stats['updated']}, Unchanged: {stats['unchanged']}")
    print("Run: ./gradlew assembleFossRelease")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
