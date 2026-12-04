import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KT = ROOT / "app/src/main/kotlin/com/metrolist/music"

ss = KT / "ui/screens/settings/SettingsScreen.kt"
if ss.exists():
    lines = ss.read_text(encoding="utf-8").splitlines()
    out = []
    for ln in lines:
        st = ln.strip()
        if st in (")", "},", ");") and out and (out[-1].strip().endswith("{") or out[-1].strip().endswith("(") or out[-1].strip() == ""):
            continue
        if "DitchUiEngineSelectorCard" in ln or "ditch_ui_engine_top" in ln or "LocalDitchUiEngine" in ln:
            continue
        out.append(ln)
    ss.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("[FIXED] SettingsScreen.kt")

mg_code = '''package com.metrolist.music.ui.ditch.glass

import android.content.res.Configuration
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.QueueMusic
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.Lyrics
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Repeat
import androidx.compose.material.icons.rounded.RepeatOne
import androidx.compose.material.icons.rounded.Shuffle
import androidx.compose.material.icons.rounded.SkipNext
import androidx.compose.material.icons.rounded.SkipPrevious
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import kotlinx.coroutines.launch
import kotlin.math.PI
import kotlin.math.roundToInt
import kotlin.math.sin

data class MornyeNavItem(
    val route: String,
    val label: String,
    val icon: ImageVector,
)

@Composable
fun MornyeDraggableGlassNavBar(
    items: List<MornyeNavItem>,
    selectedIndex: Int,
    onSelectTab: (Int) -> Unit,
    modifier: Modifier = Modifier,
) {
    if (items.isEmpty()) return
    val scope = rememberCoroutineScope()
    val density = LocalDensity.current
    val animatedIndex = remember { Animatable(selectedIndex.toFloat()) }
    var isDragging by remember { mutableStateOf(false) }

    LaunchedEffect(selectedIndex) {
        if (!isDragging) {
            animatedIndex.animateTo(
                targetValue = selectedIndex.toFloat(),
                animationSpec = spring(dampingRatio = 0.72f, stiffness = Spring.StiffnessMediumLow)
            )
        }
    }

    val lensScale by animateFloatAsState(
        targetValue = if (isDragging) 1.09f else 1.0f,
        animationSpec = spring(dampingRatio = 0.65f, stiffness = Spring.StiffnessMedium),
        label = "glass_lens_scale"
    )

    BoxWithConstraints(
        modifier = modifier
            .clip(CircleShape)
            .background(Brush.verticalGradient(listOf(Color(0xFF1F242D).copy(alpha = 0.88f), Color(0xFF11141A).copy(alpha = 0.94f))))
            .border(1.dp, Brush.verticalGradient(listOf(Color.White.copy(alpha = 0.34f), Color.White.copy(alpha = 0.08f))), CircleShape)
            .padding(5.dp)
    ) {
        val count = items.size
        val tabWidthPx = with(density) { (maxWidth / count).toPx() }
        val tabWidthDp = maxWidth / count

        Box(
            modifier = Modifier
                .offset { IntOffset((animatedIndex.value * tabWidthPx).roundToInt(), 0) }
                .width(tabWidthDp)
                .height(48.dp)
                .scale(lensScale)
                .clip(CircleShape)
                .background(Brush.radialGradient(listOf(Color.White.copy(alpha = if (isDragging) 0.28f else 0.18f), Color(0xFF8AB4F8).copy(alpha = if (isDragging) 0.22f else 0.12f))))
                .border(1.2.dp, Brush.linearGradient(listOf(Color.White.copy(alpha = 0.55f), Color.White.copy(alpha = 0.12f))), CircleShape)
        )

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(48.dp)
                .pointerInput(count, tabWidthPx) {
                    detectHorizontalDragGestures(
                        onDragStart = { isDragging = true },
                        onDragEnd = {
                            isDragging = false
                            val target = animatedIndex.value.roundToInt().coerceIn(0, count - 1)
                            scope.launch { animatedIndex.animateTo(target.toFloat(), spring(dampingRatio = 0.72f, stiffness = Spring.StiffnessMediumLow)) }
                            onSelectTab(target)
                        },
                        onDragCancel = {
                            isDragging = false
                            scope.launch { animatedIndex.animateTo(selectedIndex.toFloat()) }
                        },
                        onHorizontalDrag = { change, dragAmount ->
                            change.consume()
                            val deltaTabs = if (tabWidthPx > 0f) dragAmount / tabWidthPx else 0f
                            val next = (animatedIndex.value + deltaTabs).coerceIn(0f, (count - 1).toFloat())
                            scope.launch { animatedIndex.snapTo(next) }
                        }
                    )
                },
            verticalAlignment = Alignment.CenterVertically
        ) {
            items.forEachIndexed { idx, item ->
                val active = idx == selectedIndex
                Column(
                    modifier = Modifier.weight(1f).fillMaxHeight().clip(CircleShape).clickable { onSelectTab(idx) },
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center
                ) {
                    Icon(imageVector = item.icon, contentDescription = item.label, tint = if (active) Color.White else Color.White.copy(alpha = 0.62f), modifier = Modifier.size(20.dp))
                    Text(text = item.label, fontSize = 10.sp, fontWeight = if (active) FontWeight.SemiBold else FontWeight.Normal, color = if (active) Color.White else Color.White.copy(alpha = 0.62f), maxLines = 1)
                }
            }
        }
    }
}

@Composable
fun MornyeGlassFullPlayerOverlay(
    title: String,
    artist: String,
    artworkUrl: String?,
    isPlaying: Boolean,
    positionMs: Long,
    durationMs: Long,
    shuffleEnabled: Boolean,
    repeatMode: Int,
    progressStyle: String = "wavy",
    onCollapse: () -> Unit,
    onPlayPause: () -> Unit,
    onPrevious: () -> Unit,
    onNext: () -> Unit,
    onToggleShuffle: () -> Unit,
    onToggleRepeat: () -> Unit,
    onSeek: (Long) -> Unit,
    onOpenQueue: () -> Unit,
    onOpenLyrics: () -> Unit,
    onOpenMenu: () -> Unit,
    onDownloadFlac: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val configuration = LocalConfiguration.current
    val isLandscape = configuration.orientation == Configuration.ORIENTATION_LANDSCAPE
    var dragAccum by remember { mutableFloatStateOf(0f) }

    Box(
        modifier = modifier
            .fillMaxSize()
            .background(Color(0xFF06080C))
            .pointerInput(Unit) {
                detectVerticalDragGestures(
                    onDragStart = { dragAccum = 0f },
                    onDragEnd = {
                        if (dragAccum < -90f) onOpenQueue()
                        else if (dragAccum > 120f) onCollapse()
                        dragAccum = 0f
                    },
                    onVerticalDrag = { change, dragAmount ->
                        change.consume()
                        dragAccum += dragAmount
                    }
                )
            }
    ) {
        if (!artworkUrl.isNullOrBlank()) {
            AsyncImage(model = artworkUrl, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize().blur(64.dp))
        }
        Box(modifier = Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color(0xFF080A0F).copy(alpha = 0.68f), Color(0xFF06080C).copy(alpha = 0.88f)))))

        if (isLandscape) {
            Row(
                modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(horizontal = 24.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(24.dp)
            ) {
                Box(modifier = Modifier.fillMaxHeight(0.84f).aspectRatio(1f).clip(RoundedCornerShape(24.dp)).background(Color.White.copy(alpha = 0.08f)).border(1.dp, Color.White.copy(alpha = 0.22f), RoundedCornerShape(24.dp))) {
                    AsyncImage(model = artworkUrl, contentDescription = title, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                }
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.SpaceBetween) {
                    PlayerTopBar(onCollapse = onCollapse, onOpenMenu = onOpenMenu)
                    Spacer(Modifier.height(8.dp))
                    PlayerTitleBlock(title = title, artist = artist)
                    Spacer(Modifier.height(10.dp))
                    GlassProgressSection(positionMs = positionMs, durationMs = durationMs, isPlaying = isPlaying, style = progressStyle, onSeek = onSeek)
                    Spacer(Modifier.height(10.dp))
                    PlayerControlRow(isPlaying = isPlaying, shuffleEnabled = shuffleEnabled, repeatMode = repeatMode, onPlayPause = onPlayPause, onPrevious = onPrevious, onNext = onNext, onToggleShuffle = onToggleShuffle, onToggleRepeat = onToggleRepeat)
                    Spacer(Modifier.height(10.dp))
                    PlayerBottomPills(onOpenLyrics = onOpenLyrics, onOpenQueue = onOpenQueue)
                }
            }
        } else {
            Column(
                modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(horizontal = 22.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.SpaceBetween,
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                PlayerTopBar(onCollapse = onCollapse, onOpenMenu = onOpenMenu)
                Box(modifier = Modifier.fillMaxWidth(0.84f).aspectRatio(1f).clip(RoundedCornerShape(28.dp)).background(Color.White.copy(alpha = 0.08f)).border(1.dp, Color.White.copy(alpha = 0.24f), RoundedCornerShape(28.dp))) {
                    AsyncImage(model = artworkUrl, contentDescription = title, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                }
                Column(modifier = Modifier.fillMaxWidth()) {
                    PlayerTitleBlock(title = title, artist = artist)
                    Spacer(Modifier.height(14.dp))
                    GlassProgressSection(positionMs = positionMs, durationMs = durationMs, isPlaying = isPlaying, style = progressStyle, onSeek = onSeek)
                    Spacer(Modifier.height(16.dp))
                    PlayerControlRow(isPlaying = isPlaying, shuffleEnabled = shuffleEnabled, repeatMode = repeatMode, onPlayPause = onPlayPause, onPrevious = onPrevious, onNext = onNext, onToggleShuffle = onToggleShuffle, onToggleRepeat = onToggleRepeat)
                    Spacer(Modifier.height(16.dp))
                    PlayerBottomPills(onOpenLyrics = onOpenLyrics, onOpenQueue = onOpenQueue)
                }
            }
        }
    }
}

@Composable
private fun PlayerTopBar(onCollapse: () -> Unit, onOpenMenu: () -> Unit) {
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = onCollapse, modifier = Modifier.size(40.dp).clip(CircleShape).background(Color.White.copy(alpha = 0.12f)).border(1.dp, Color.White.copy(alpha = 0.22f), CircleShape)) {
            Icon(imageVector = Icons.Rounded.KeyboardArrowDown, contentDescription = "Collapse", tint = Color.White)
        }
        Text(text = "NOW PLAYING", fontSize = 11.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 1.4.sp, color = Color.White.copy(alpha = 0.72f))
        IconButton(onClick = onOpenMenu, modifier = Modifier.size(40.dp).clip(CircleShape).background(Color.White.copy(alpha = 0.12f)).border(1.dp, Color.White.copy(alpha = 0.22f), CircleShape)) {
            Icon(imageVector = Icons.Rounded.MoreVert, contentDescription = "More options", tint = Color.White)
        }
    }
}

@Composable
private fun PlayerTitleBlock(title: String, artist: String) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Text(text = title.ifBlank { "Unknown Track" }, fontSize = 22.sp, fontWeight = FontWeight.Bold, color = Color.White, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Spacer(Modifier.height(4.dp))
        Text(text = artist.ifBlank { "Unknown Artist" }, fontSize = 14.sp, color = Color.White.copy(alpha = 0.72f), maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
private fun GlassProgressSection(positionMs: Long, durationMs: Long, isPlaying: Boolean, style: String, onSeek: (Long) -> Unit) {
    val safeDuration = durationMs.coerceAtLeast(1L)
    val fraction = (positionMs.toFloat() / safeDuration.toFloat()).coerceIn(0f, 1f)
    val infiniteTransition = rememberInfiniteTransition(label = "glass_wave")
    val phase by infiniteTransition.animateFloat(
        initialValue = 0f,
        targetValue = (2f * PI).toFloat(),
        animationSpec = infiniteRepeatable(animation = tween(durationMillis = 1600, easing = FastOutSlowInEasing), repeatMode = RepeatMode.Restart),
        label = "wave_phase"
    )

    Column(modifier = Modifier.fillMaxWidth()) {
        Box(modifier = Modifier.fillMaxWidth().height(28.dp), contentAlignment = Alignment.Center) {
            if (style.equals("wavy", ignoreCase = true) || style.equals("squiggly", ignoreCase = true)) {
                Canvas(modifier = Modifier.fillMaxWidth().height(16.dp)) {
                    val w = size.width
                    val midY = size.height / 2f
                    val activeX = w * fraction
                    drawLine(color = Color.White.copy(alpha = 0.22f), start = Offset(activeX, midY), end = Offset(w, midY), strokeWidth = 4.dp.toPx(), cap = StrokeCap.Round)
                    val path = Path()
                    val amp = if (isPlaying) 3.2.dp.toPx() else 0f
                    var x = 0f
                    path.moveTo(0f, midY)
                    while (x <= activeX) {
                        path.lineTo(x, midY + sin(x * 0.065f + phase) * amp)
                        x += 4f
                    }
                    drawPath(path = path, color = Color.White, style = Stroke(width = 4.dp.toPx(), cap = StrokeCap.Round))
                }
            }
            Slider(
                value = fraction,
                onValueChange = { onSeek((it * safeDuration).toLong()) },
                colors = SliderDefaults.colors(
                    thumbColor = Color.White,
                    activeTrackColor = if (style.equals("wavy", true)) Color.Transparent else Color.White,
                    inactiveTrackColor = if (style.equals("wavy", true)) Color.Transparent else Color.White.copy(alpha = 0.24f)
                ),
                modifier = Modifier.fillMaxWidth()
            )
        }
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text(formatGlassTime(positionMs), fontSize = 11.sp, color = Color.White.copy(alpha = 0.68f))
            Text(formatGlassTime(durationMs), fontSize = 11.sp, color = Color.White.copy(alpha = 0.68f))
        }
    }
}

@Composable
private fun PlayerControlRow(isPlaying: Boolean, shuffleEnabled: Boolean, repeatMode: Int, onPlayPause: () -> Unit, onPrevious: () -> Unit, onNext: () -> Unit, onToggleShuffle: () -> Unit, onToggleRepeat: () -> Unit) {
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceEvenly, verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = onToggleShuffle, modifier = Modifier.size(38.dp)) {
            Icon(imageVector = Icons.Rounded.Shuffle, contentDescription = "Shuffle", tint = if (shuffleEnabled) Color.White else Color.White.copy(alpha = 0.45f), modifier = Modifier.size(20.dp))
        }
        IconButton(onClick = onPrevious, modifier = Modifier.size(46.dp)) {
            Icon(imageVector = Icons.Rounded.SkipPrevious, contentDescription = "Previous", tint = Color.White, modifier = Modifier.size(30.dp))
        }
        Box(modifier = Modifier.size(64.dp).clip(CircleShape).background(Color.White.copy(alpha = 0.92f)).clickable { onPlayPause() }, contentAlignment = Alignment.Center) {
            Icon(imageVector = if (isPlaying) Icons.Rounded.Pause else Icons.Rounded.PlayArrow, contentDescription = if (isPlaying) "Pause" else "Play", tint = Color(0xFF0A0D12), modifier = Modifier.size(32.dp))
        }
        IconButton(onClick = onNext, modifier = Modifier.size(46.dp)) {
            Icon(imageVector = Icons.Rounded.SkipNext, contentDescription = "Next", tint = Color.White, modifier = Modifier.size(30.dp))
        }
        IconButton(onClick = onToggleRepeat, modifier = Modifier.size(38.dp)) {
            Icon(imageVector = if (repeatMode == 1) Icons.Rounded.RepeatOne else Icons.Rounded.Repeat, contentDescription = "Repeat", tint = if (repeatMode != 0) Color.White else Color.White.copy(alpha = 0.45f), modifier = Modifier.size(20.dp))
        }
    }
}

@Composable
private fun PlayerBottomPills(onOpenLyrics: () -> Unit, onOpenQueue: () -> Unit) {
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
        GlassActionChip(icon = Icons.Rounded.Lyrics, label = "Lyrics", onClick = onOpenLyrics, modifier = Modifier.weight(1f))
        GlassActionChip(icon = Icons.AutoMirrored.Rounded.QueueMusic, label = "Queue", onClick = onOpenQueue, modifier = Modifier.weight(1f))
    }
}

@Composable
private fun GlassActionChip(icon: ImageVector, label: String, onClick: () -> Unit, modifier: Modifier = Modifier) {
    Row(
        modifier = modifier.height(38.dp).clip(CircleShape).background(Color.White.copy(alpha = 0.12f)).border(1.dp, Color.White.copy(alpha = 0.22f), CircleShape).clickable { onClick() }.padding(horizontal = 14.dp),
        horizontalArrangement = Arrangement.Center,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(imageVector = icon, contentDescription = label, tint = Color.White, modifier = Modifier.size(16.dp))
        Spacer(Modifier.width(6.dp))
        Text(text = label, fontSize = 12.sp, fontWeight = FontWeight.Medium, color = Color.White)
    }
}

private fun formatGlassTime(ms: Long): String {
    val totalSec = (ms / 1000L).coerceAtLeast(0L)
    return "%d:%02d".format(totalSec / 60L, totalSec % 60L)
}
'''

mg = KT / "ui/ditch/glass/MornyeGlassUiExperience.kt"
mg.parent.mkdir(parents=True, exist_ok=True)
mg.write_text(mg_code.strip() + "\n", encoding="utf-8")
print("[FIXED] Rebuilt clean MornyeGlassUiExperience.kt")
