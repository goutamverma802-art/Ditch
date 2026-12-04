```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — V4 Part 9a:
  1. Draggable Refractive Glass Tab Bubble on Bottom Nav Pill + Hidden in Material You
  2. Fix Glass Player Ghosting (#000000 opaque base), Exact Icons (MoreVert,
     SkipPrevious, QueueMusic + swipe-up), Live Lyrics, Glass Progress Styles
     (Wavy/Squiggly/Classic/Glowing) & Two-Column Landscape/PiP Layout
  3. Pin 3-Way UI Engine + Additional Features in Settings Across ALL 3 Modes
     & Keep Meld AMOLED Black / Theme / Player Settings Accessible
  4. Combined Online + Offline Playlists in Glass UI Library
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Dict, Optional, Sequence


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


def ensure_imports(src: str, imports: Sequence[str], marker: str) -> str:
    b, e = f"// >>> {marker}", f"// <<< {marker}"
    block = "\n".join([b, *[f"import {i}" for i in imports], e])
    if b in src and e in src:
        return re.sub(rf"{re.escape(b)}.*?{re.escape(e)}", block, src, flags=re.DOTALL)
    m = list(re.finditer(r"^import\s+[^\n]+$", src, flags=re.MULTILINE))
    idx = m[-1].end() if m else re.search(r"^package\s+[^\n]+$", src, flags=re.MULTILINE).end()
    return src[:idx] + "\n" + block + src[idx:]


# ---------------------------------------------------------------------------
# 1. Draggable Refractive Glass Tab Bubble + Strict Material You Hiding
# ---------------------------------------------------------------------------

DRAGGABLE_NAV_KT = r"""package com.metrolist.music.ui.ditch.glass

import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import coil3.compose.AsyncImage
import com.metrolist.music.R
import com.metrolist.music.models.MediaMetadata
import com.metrolist.music.playback.PlayerConnection
import com.metrolist.music.ui.screens.Screens
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

@Composable
fun MornyeFloatingNavigationHost(
    currentRoute: String?,
    shouldShowNavigationBar: Boolean,
    isCollapsed: Boolean,
    sheetProgress: Float,
    playerConnection: PlayerConnection?,
    onNavigateTab: (Screens, Boolean) -> Unit,
    onSearchLongClick: () -> Unit,
    onHomeLongHold: () -> Unit,
    onExpandPlayer: () -> Unit,
    onExpandNavPill: () -> Unit,
    modifier: Modifier = Modifier,
) {
    // Strictly hidden in Material You mode
    if (!LocalDitchUiEngine.current.isGlassEnabled) return

    val mediaMetadata by (playerConnection?.mediaMetadata?.collectAsStateWithLifecycle()
        ?: remember { mutableStateOf<MediaMetadata?>(null) })
    val isPlaying by (playerConnection?.isEffectivelyPlaying?.collectAsStateWithLifecycle()
        ?: remember { mutableStateOf(false) })

    val hasMiniPlayer = playerConnection != null && mediaMetadata != null
    val clampedProgress = sheetProgress.coerceIn(0f, 1f)
    if (clampedProgress >= 0.96f) return

    val navTabs = remember { listOf(Screens.Home, Screens.Library, Screens.Search) }
    val effectiveCollapsed = isCollapsed && shouldShowNavigationBar

    Box(
        modifier = modifier
            .fillMaxWidth()
            .navigationBarsPadding()
            .padding(horizontal = 16.dp, vertical = 10.dp)
            .graphicsLayer {
                translationY = clampedProgress * 180.dp.toPx()
                alpha = (1f - clampedProgress * 2.4f).coerceIn(0f, 1f)
            },
        contentAlignment = Alignment.BottomCenter,
    ) {
        if (!shouldShowNavigationBar) {
            AnimatedVisibility(visible = hasMiniPlayer, enter = fadeIn(tween(200)), exit = fadeOut(tween(160))) {
                mediaMetadata?.let { meta ->
                    MornyeGlassMiniPlayerCapsule(meta, isPlaying, false, onExpandPlayer, { playerConnection?.togglePlayPause() }, { playerConnection?.seekToNext() }, Modifier.fillMaxWidth())
                }
            }
        } else {
            AnimatedContent(
                targetState = effectiveCollapsed,
                transitionSpec = {
                    (fadeIn(tween(220)) + scaleIn(initialScale = 0.92f, animationSpec = spring(0.72f, 380f))) togetherWith
                        (fadeOut(tween(160)) + scaleOut(targetScale = 0.94f))
                },
                label = "mornyeBottomNavMorph",
            ) { collapsed ->
                if (!collapsed) {
                    Column(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp), Alignment.CenterHorizontally) {
                        if (hasMiniPlayer && mediaMetadata != null) {
                            MornyeGlassMiniPlayerCapsule(mediaMetadata!!, isPlaying, false, onExpandPlayer, { playerConnection?.togglePlayPause() }, { playerConnection?.seekToNext() }, Modifier.fillMaxWidth())
                        }
                        MornyeDraggableNavPill(navTabs, currentRoute, onNavigateTab, onSearchLongClick, onHomeLongHold)
                    }
                } else {
                    MornyeCollapsedNavRow(
                        currentRoute = currentRoute,
                        mediaMetadata = mediaMetadata,
                        isPlaying = isPlaying,
                        hasMiniPlayer = hasMiniPlayer,
                        onExpandNavPill = onExpandNavPill,
                        onNavigateSearch = { onNavigateTab(Screens.Search, isRouteSelected(Screens.Search, currentRoute)) },
                        onSearchLongClick = onSearchLongClick,
                        onHomeLongHold = onHomeLongHold,
                        onExpandPlayer = onExpandPlayer,
                        onTogglePlayPause = { playerConnection?.togglePlayPause() },
                    )
                }
            }
        }
    }
}

private fun isRouteSelected(screen: Screens, currentRoute: String?): Boolean = when (screen) {
    Screens.Search -> currentRoute == Screens.Search.route || currentRoute?.startsWith("search/") == true
    else -> currentRoute == screen.route || (currentRoute == null && screen == Screens.Home)
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun MornyeDraggableNavPill(
    tabs: List<Screens>,
    currentRoute: String?,
    onNavigateTab: (Screens, Boolean) -> Unit,
    onSearchLongClick: () -> Unit,
    onHomeLongHold: () -> Unit,
) {
    val config = LocalMornyeGlassConfig.current
    val labelFont = if (config.serifHeadersEnabled) FontFamily.Serif else FontFamily.SansSerif
    val scope = rememberCoroutineScope()
    val density = LocalDensity.current

    val selectedIndex = remember(tabs, currentRoute) {
        tabs.indexOfFirst { isRouteSelected(it, currentRoute) }.coerceAtLeast(0)
    }
    val bubblePos = remember { Animatable(selectedIndex.toFloat()) }
    var isDragging by remember { mutableStateOf(false) }

    LaunchedEffect(selectedIndex, isDragging) {
        if (!isDragging) {
            bubblePos.animateTo(selectedIndex.toFloat(), spring(dampingRatio = 0.72f, stiffness = 360f))
        }
    }

    val bubbleScale by animateFloatAsState(
        targetValue = if (isDragging) 1.08f else 1.0f,
        animationSpec = spring(dampingRatio = Spring.DampingRatioMediumBouncy, stiffness = 420f),
        label = "glassLensScale",
    )

    MornyeLiquidGlassSurface(
        modifier = Modifier.fillMaxWidth().height(68.dp),
        shape = RoundedCornerShape(34.dp),
        tintColor = Color(0xFF0E1117),
    ) {
        BoxWithConstraints(
            modifier = Modifier
                .fillMaxSize()
                .padding(horizontal = 8.dp, vertical = 6.dp),
        ) {
            val tabWidth = maxWidth / tabs.size.toFloat()
            val tabWidthPx = with(density) { tabWidth.toPx() }.coerceAtLeast(1f)

            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .pointerInput(tabs, tabWidthPx) {
                        detectHorizontalDragGestures(
                            onDragStart = { isDragging = true },
                            onHorizontalDrag = { change, dragAmount ->
                                change.consume()
                                val next = (bubblePos.value + dragAmount / tabWidthPx)
                                    .coerceIn(0f, (tabs.size - 1).toFloat())
                                scope.launch { bubblePos.snapTo(next) }
                            },
                            onDragEnd = {
                                val targetIdx = bubblePos.value.roundToInt().coerceIn(0, tabs.lastIndex)
                                isDragging = false
                                val target = tabs[targetIdx]
                                onNavigateTab(target, isRouteSelected(target, currentRoute))
                                scope.launch {
                                    bubblePos.animateTo(targetIdx.toFloat(), spring(dampingRatio = 0.72f, stiffness = 360f))
                                }
                            },
                            onDragCancel = {
                                isDragging = false
                                scope.launch {
                                    bubblePos.animateTo(selectedIndex.toFloat(), spring(dampingRatio = 0.72f, stiffness = 360f))
                                }
                            },
                        )
                    },
            ) {
                // Finger-draggable refractive glass lens capsule
                Box(
                    modifier = Modifier
                        .offset { IntOffset((bubblePos.value * tabWidthPx).roundToInt(), 0) }
                        .width(tabWidth)
                        .fillMaxHeight()
                        .graphicsLayer {
                            scaleX = bubbleScale
                            scaleY = bubbleScale
                        }
                        .clip(RoundedCornerShape(28.dp))
                        .background(
                            Brush.verticalGradient(
                                listOf(
                                    Color.White.copy(alpha = if (isDragging) 0.25f else 0.16f),
                                    MornyeAccentBlue.copy(alpha = if (isDragging) 0.22f else 0.12f),
                                    Color.White.copy(alpha = 0.08f),
                                ),
                            ),
                        )
                        .border(
                            width = if (isDragging) 1.4.dp else 1.dp,
                            brush = Brush.linearGradient(
                                listOf(
                                    Color.White.copy(alpha = if (isDragging) 0.78f else 0.45f),
                                    MornyeAccentBlue.copy(alpha = 0.35f),
                                    Color.White.copy(alpha = 0.20f),
                                ),
                            ),
                            shape = RoundedCornerShape(28.dp),
                        ),
                )

                Row(
                    modifier = Modifier.fillMaxSize(),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    tabs.forEachIndexed { idx, screen ->
                        val isSelected = idx == selectedIndex
                        val lensProximity = (1f - kotlin.math.abs(bubblePos.value - idx)).coerceIn(0f, 1f)
                        val contentTint = lerp(Color.White.copy(alpha = 0.85f), MornyeAccentBlue, lensProximity)
                        val (iconRes, labelRes) = when (screen) {
                            Screens.Home -> R.drawable.ic_ditch_glass_home to R.string.mornye_glass_nav_home
                            Screens.Library -> R.drawable.ic_ditch_glass_library to R.string.mornye_glass_nav_library
                            else -> R.drawable.ic_ditch_glass_search to R.string.mornye_glass_nav_search
                        }

                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .fillMaxHeight()
                                .clip(RoundedCornerShape(28.dp))
                                .combinedClickable(
                                    onClick = { onNavigateTab(screen, isSelected) },
                                    onLongClick = {
                                        when (screen) {
                                            Screens.Search -> onSearchLongClick()
                                            Screens.Home -> onHomeLongHold()
                                            else -> Unit
                                        }
                                    },
                                ),
                            contentAlignment = Alignment.Center,
                        ) {
                            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                Icon(painterResource(iconRes), stringResource(labelRes), tint = contentTint, modifier = Modifier.size(22.dp))
                                Spacer(Modifier.height(2.dp))
                                Text(
                                    text = stringResource(labelRes),
                                    color = contentTint,
                                    fontFamily = labelFont,
                                    fontWeight = if (lensProximity > 0.5f) FontWeight.SemiBold else FontWeight.Normal,
                                    fontSize = 11.sp,
                                    maxLines = 1,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun MornyeCollapsedNavRow(
    currentRoute: String?,
    mediaMetadata: MediaMetadata?,
    isPlaying: Boolean,
    hasMiniPlayer: Boolean,
    onExpandNavPill: () -> Unit,
    onNavigateSearch: () -> Unit,
    onSearchLongClick: () -> Unit,
    onHomeLongHold: () -> Unit,
    onExpandPlayer: () -> Unit,
    onTogglePlayPause: () -> Unit,
) {
    val activeIconRes = if (currentRoute == Screens.Library.route) R.drawable.ic_ditch_glass_library else R.drawable.ic_ditch_glass_home
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
        MornyeLiquidGlassSurface(
            modifier = Modifier.size(54.dp).combinedClickable(onClick = onExpandNavPill, onLongClick = onHomeLongHold),
            shape = CircleShape,
            tintColor = Color(0xFF141820),
        ) { Icon(painterResource(activeIconRes), null, tint = MornyeAccentBlue, modifier = Modifier.size(23.dp)) }

        if (hasMiniPlayer && mediaMetadata != null) {
            Spacer(Modifier.width(10.dp))
            MornyeGlassMiniPlayerCapsule(mediaMetadata, isPlaying, true, onExpandPlayer, onTogglePlayPause, {}, Modifier.weight(1f))
            Spacer(Modifier.width(10.dp))
        } else Spacer(Modifier.weight(1f))

        MornyeLiquidGlassSurface(
            modifier = Modifier.size(54.dp).combinedClickable(onClick = onNavigateSearch, onLongClick = onSearchLongClick),
            shape = CircleShape,
            tintColor = Color(0xFF141820),
        ) { Icon(painterResource(R.drawable.ic_ditch_glass_search), null, tint = Color.White, modifier = Modifier.size(23.dp)) }
    }
}

@Composable
fun MornyeGlassMiniPlayerCapsule(
    metadata: MediaMetadata,
    isPlaying: Boolean,
    compact: Boolean,
    onExpandPlayer: () -> Unit,
    onTogglePlayPause: () -> Unit,
    onNext: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val config = LocalMornyeGlassConfig.current
    val titleFont = if (config.serifHeadersEnabled) FontFamily.Serif else FontFamily.SansSerif
    val artistText = remember(metadata.artists) { metadata.artists.joinToString(", ") { it.name } }
    MornyeLiquidGlassSurface(modifier = modifier.height(if (compact) 54.dp else 58.dp), shape = RoundedCornerShape(29.dp), tintColor = Color(0xFF161B22), onClick = onExpandPlayer) {
        Row(Modifier.fillMaxWidth().padding(start = 8.dp, end = if (compact) 4.dp else 8.dp), verticalAlignment = Alignment.CenterVertically) {
            AsyncImage(metadata.thumbnailUrl, metadata.title, contentScale = ContentScale.Crop, modifier = Modifier.size(if (compact) 38.dp else 42.dp).clip(RoundedCornerShape(10.dp)).background(Color.White.copy(0.08f)))
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(metadata.title, color = Color.White, fontFamily = titleFont, fontWeight = FontWeight.SemiBold, fontSize = if (compact) 13.5.sp else 14.5.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                if (artistText.isNotBlank()) Text(artistText, color = Color.White.copy(0.72f), fontFamily = titleFont, fontSize = if (compact) 11.sp else 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            IconButton(onClick = onTogglePlayPause, modifier = Modifier.size(38.dp)) {
                Icon(painterResource(if (isPlaying) R.drawable.ic_ditch_glass_pause else R.drawable.ic_ditch_glass_play), null, tint = Color.White, modifier = Modifier.size(22.dp))
            }
            if (!compact) IconButton(onClick = onNext, modifier = Modifier.size(38.dp)) {
                Icon(painterResource(R.drawable.ic_ditch_glass_next), null, tint = Color.White, modifier = Modifier.size(20.dp))
            }
        }
    }
}
"""


# ---------------------------------------------------------------------------
# 2. Glass UI Library (Online + Offline) & Full Glass Player (Zero Ghosting,
#    MoreVert, SkipPrevious, QueueMusic + Swipe-Up, Lyrics, Glass Progress,
#    Two-Column Landscape/PiP)
# ---------------------------------------------------------------------------

def build_glass_ui_experience_kt(repo_root: Path) -> str:
    # Inspect PlayerMenu.kt to call Meld's exact PlayerMenu signature cleanly
    pm_file = repo_root / "app/src/main/kotlin/com/metrolist/music/ui/menu/PlayerMenu.kt"
    pm_src = pm_file.read_text(encoding="utf-8", errors="ignore") if pm_file.exists() else ""
    has_player_menu = "fun PlayerMenu(" in pm_src
    has_details_cb = "onShowDetailsDialog" in pm_src

    menu_import = "import com.metrolist.music.ui.menu.PlayerMenu" if has_player_menu else ""
    menu_action = (
        """menuState.show {
                            PlayerMenu(
                                mediaMetadata = song,
                                navController = navController,
                                playerBottomSheetState = playerBottomSheetState,
                                """ + ("onShowDetailsDialog = {},\n                                " if has_details_cb else "") + """onDismiss = menuState::dismiss,
                            )
                        }"""
        if has_player_menu
        else """MornyeLosslessDownloader.enqueueDownload(ctx, song.id, song.title, artistStr, song.album?.title)"""
    )

    return r"""package com.metrolist.music.ui.ditch.glass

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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.QueueMusic
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.SkipNext
import androidx.compose.material.icons.rounded.SkipPrevious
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
import androidx.media3.common.Player
import androidx.navigation.NavController
import coil3.compose.AsyncImage
import com.metrolist.music.LocalDatabase
import com.metrolist.music.LocalPlayerAwareWindowInsets
import com.metrolist.music.R
import com.metrolist.music.ditch.mornye.MornyeLosslessDownloader
import com.metrolist.music.ditch.pixelplayer.PixelPlayerImporter
import com.metrolist.music.extensions.togglePlayPause
import com.metrolist.music.playback.PlayerConnection
import com.metrolist.music.ui.component.BottomSheetState
import com.metrolist.music.ui.component.DitchAudioQualityBadge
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

/**
 * Glass UI Library: displays BOTH Online playlists (YouTube/Spotify synced) and
 * Offline playlists when Online, and strictly filters to Offline/Both when Offline.
 */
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

    val insets = LocalPlayerAwareWindowInsets.current.only(WindowInsetsSides.Top + WindowInsetsSides.Bottom).asPaddingValues()

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(top = insets.calculateTopPadding() + 8.dp, bottom = insets.calculateBottomPadding() + 36.dp, start = 16.dp, end = 16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        // 1. Offline & Local Playlists pinned right at the TOP first
        item(key = "glass_lib_local_header") {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                MornyeEditorialHeader(if (isOffline) "Offline Playlists" else "Your Playlists", fontSize = 22.sp)
                Text("${localRoomPlaylists.size + visibleImported.size}", color = MornyeAccentBlue, fontWeight = FontWeight.Bold)
            }
        }

        item(key = "glass_lib_local_row") {
            if (localRoomPlaylists.isEmpty() && visibleImported.isEmpty()) {
                MornyeLiquidGlassSurface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp)) {
                    Text("No local playlists in this mode yet. Import an M3U playlist or create one.", color = Color.White.copy(0.75f), modifier = Modifier.padding(16.dp))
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
                            subtitle = "${pl.matchedCount}/${pl.tracks.size} offline",
                            thumbUrl = null,
                            badge = pl.scope.label,
                            onClick = { navController.navigate("settings/ditch/pixelplayer_import") },
                        )
                    }
                }
            }
        }

        // 2. Online Synced Playlists (shown alongside Offline playlists when Online)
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

        // 3. Smart Library Capsules
        item(key = "glass_lib_smart_pills") {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                MornyeLiquidGlassSurface(Modifier.weight(1f), shape = RoundedCornerShape(22.dp), onClick = { navController.navigate("auto_playlist/downloaded") }) {
                    Column(Modifier.padding(16.dp)) {
                        Text("Downloaded", color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                        Text("${downloadedSongs.size} songs", color = Color.White.copy(0.70f), fontSize = 12.5.sp)
                    }
                }
                if (!isOffline) {
                    MornyeLiquidGlassSurface(Modifier.weight(1f), shape = RoundedCornerShape(22.dp), onClick = { navController.navigate("auto_playlist/liked") }) {
                        Column(Modifier.padding(16.dp)) {
                            Text("Liked Songs", color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                            Text("${likedSongs.size} songs", color = Color.White.copy(0.70f), fontSize = 12.5.sp)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun GlassPlaylistCard(title: String, subtitle: String, thumbUrl: String?, badge: String, onClick: () -> Unit) {
    MornyeLiquidGlassSurface(modifier = Modifier.width(156.dp), shape = RoundedCornerShape(22.dp), onClick = onClick) {
        Column(Modifier.padding(12.dp)) {
            Box(Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(14.dp)).background(Color.White.copy(0.10f)), Alignment.Center) {
                if (!thumbUrl.isNullOrBlank()) AsyncImage(thumbUrl, null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                else Icon(painterResource(R.drawable.ic_ditch_glass_library), null, tint = MornyeAccentBlue, modifier = Modifier.size(34.dp))
            }
            Spacer(Modifier.height(8.dp))
            Text(title, color = Color.White, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text("$subtitle • $badge", color = Color.White.copy(0.68f), fontSize = 11.5.sp, maxLines = 1)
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
                detectTapGestures { offset -> onSeek((offset.x / size.width.toFloat()).coerceIn(0f, 1f)) }
            },
    ) {
        val midY = size.height / 2f
        val thumbX = size.width * clamped
        // Frosted inactive track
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
        // Refractive glass thumb orb
        drawCircle(MornyeAccentBlue.copy(alpha = 0.35f), radius = 10.dp.toPx(), center = Offset(thumbX, midY))
        drawCircle(Color.White, radius = 6.5.dp.toPx(), center = Offset(thumbX, midY))
    }
}

/**
 * Full-Screen Mornye Liquid Glass Now Playing Player:
 *   - 100% opaque #000000 base layer eliminating any ghosting from underlying UI
 *   - MoreVert menu pill, SkipPrevious, QueueMusic + swipe-up sheet, Live Lyrics sheet
 *   - Glass Progress Bar animations + Two-Column Landscape / PiP support
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MornyeGlassFullPlayerOverlay(
    playerConnection: PlayerConnection,
    navController: NavController,
    playerBottomSheetState: BottomSheetState,
    onCollapse: () -> Unit,
) {
    val ctx = LocalContext.current
    val db = LocalDatabase.current
    val menuState = LocalMenuState.current
    val config = LocalConfiguration.current
    val meta by playerConnection.mediaMetadata.collectAsStateWithLifecycle()
    val isPlaying by playerConnection.isEffectivelyPlaying.collectAsStateWithLifecycle()
    val shuffleEnabled by playerConnection.shuffleModeEnabled.collectAsStateWithLifecycle()
    val song = meta ?: return

    val (progressStyleRaw, setProgressStyleRaw) = rememberPreference(MornyeGlassProgressStyleKey, MornyeGlassProgressStyle.WAVY.name)
    val progressStyle = remember(progressStyleRaw) { MornyeGlassProgressStyle.fromStored(progressStyleRaw) }

    var showQueueSheet by remember { mutableStateOf(false) }
    var showLyricsSheet by remember { mutableStateOf(false) }
    var posMs by remember(song.id) { mutableLongStateOf(0L) }
    var durMs by remember(song.id) { mutableLongStateOf(song.duration * 1000L) }

    LaunchedEffect(song.id, isPlaying) {
        while (true) {
            runCatching {
                posMs = playerConnection.player.currentPosition.coerceAtLeast(0L)
                val d = playerConnection.player.duration
                if (d > 0L) durMs = d
            }
            delay(250L)
        }
    }

    val artistStr = remember(song.artists) { song.artists.joinToString(", ") { it.name } }
    val progress = if (durMs > 0L) (posMs.toFloat() / durMs.toFloat()).coerceIn(0f, 1f) else 0f

    // 100% OPAQUE #000000 base eliminates ghosting completely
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
                    DitchAudioQualityBadge(bitDepth = 24, compact = true)
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = Color.White.copy(0.12f),
                        modifier = Modifier.clickable {
                            val next = MornyeGlassProgressStyle.entries[(progressStyle.ordinal + 1) % MornyeGlassProgressStyle.entries.size]
                            setProgressStyleRaw(next.name)
                        },
                    ) {
                        Text(progressStyle.label, color = Color.White, fontSize = 11.sp, modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp))
                    }
                }
                MornyeGlassCirclePill(
                    onClick = {
                        __MENU_ACTION__
                    },
                    size = 40.dp,
                ) {
                    Icon(Icons.Rounded.MoreVert, "Options", tint = Color.White, modifier = Modifier.size(20.dp))
                }
            }
        }

        val transportControls: @Composable () -> Unit = {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceEvenly, Alignment.CenterVertically) {
                MornyeGlassCirclePill(onClick = { playerConnection.player.shuffleModeEnabled = !shuffleEnabled }, size = 38.dp) {
                    Icon(painterResource(R.drawable.ic_ditch_glass_shuffle), null, tint = if (shuffleEnabled) MornyeAccentBlue else Color.White.copy(0.8f), modifier = Modifier.size(18.dp))
                }
                MornyeGlassCirclePill(onClick = { playerConnection.seekToPrevious() }, size = 46.dp) {
                    Icon(Icons.Rounded.SkipPrevious, "Previous", tint = Color.White, modifier = Modifier.size(26.dp))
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
                    Icon(Icons.Rounded.SkipNext, "Next", tint = Color.White, modifier = Modifier.size(26.dp))
                }
                MornyeGlassCirclePill(onClick = { showQueueSheet = true }, size = 38.dp) {
                    Icon(Icons.AutoMirrored.Rounded.QueueMusic, "Queue", tint = Color.White.copy(0.9f), modifier = Modifier.size(19.dp))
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
            // Compact two-column Landscape / PiP Glass Player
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
                        AsyncImage(song.thumbnailUrl, song.title, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                    }
                }
                Column(Modifier.weight(0.58f).fillMaxHeight(), verticalArrangement = Arrangement.SpaceBetween) {
                    topBarContent()
                    Column {
                        MornyeEditorialHeader(text = song.title, fontSize = 21.sp, maxLines = 1)
                        Text(artistStr.ifBlank { "Ditch Lossless" }, color = Color.White.copy(0.74f), fontFamily = FontFamily.Serif, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        MornyeGlassAnimatedProgressBar(progress, isPlaying, progressStyle, { f -> if (durMs > 0L) playerConnection.player.seekTo((f * durMs).toLong()) })
                        Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                            Text(formatMs(posMs), color = Color.White.copy(0.65f), fontSize = 11.sp)
                            Text(formatMs(durMs), color = Color.White.copy(0.65f), fontSize = 11.sp)
                        }
                    }
                    transportControls()
                    bottomActionPills()
                }
            }
        } else {
            // Portrait Full-Screen Glass Player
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
                    AsyncImage(song.thumbnailUrl, song.title, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                }
                Column(Modifier.fillMaxWidth()) {
                    MornyeEditorialHeader(text = song.title, fontSize = 25.sp, maxLines = 1)
                    Spacer(Modifier.height(3.dp))
                    Text(artistStr.ifBlank { "Ditch Lossless" }, color = Color.White.copy(0.74f), fontFamily = FontFamily.Serif, fontSize = 15.5.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Spacer(Modifier.height(10.dp))
                    MornyeGlassAnimatedProgressBar(progress, isPlaying, progressStyle, { f -> if (durMs > 0L) playerConnection.player.seekTo((f * durMs).toLong()) })
                    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                        Text(formatMs(posMs), color = Color.White.copy(0.65f), fontSize = 12.sp)
                        Text(formatMs(durMs), color = Color.White.copy(0.65f), fontSize = 12.sp)
                    }
                }
                transportControls()
                bottomActionPills()
            }
        }
    }

    // Live Frosted Queue Modal Sheet (opened by Queue button or swipe-up)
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
                                Text("${idx + 1}", color = if (active) MornyeAccentBlue else Color.White.copy(0.6f), fontWeight = FontWeight.Bold, modifier = Modifier.width(28.dp))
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

    // Live Synced Lyrics Modal Sheet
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
                    Text("No synced lyrics cached for this track yet.", color = Color.White.copy(0.70f), textAlign = TextAlign.Center, modifier = Modifier.padding(vertical = 32.dp))
                } else {
                    LazyColumn(Modifier.heightIn(max = 420.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        itemsIndexed(parsedLines) { idx, (timeMs, text) ->
                            val isCurrent = idx == activeLineIdx
                            Text(
                                text = text,
                                color = if (isCurrent) Color.White else Color.White.copy(0.42f),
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
"""


# ---------------------------------------------------------------------------
# 3. Settings & MainActivity Patching
# ---------------------------------------------------------------------------

def patch_settings_and_main(repo_root: Path, base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # A. SettingsScreen.kt: Pin 3-Way UI Engine + Additional Features at top in ALL 3 modes
    st = base_kt / "ui/screens/settings/SettingsScreen.kt"
    if st.exists():
        s = st.read_text(encoding="utf-8")
        s = ensure_imports(s, ("com.metrolist.music.ui.screens.ditch.DitchUiEngineSelectorCard",), "DITCH_V4_SETTINGS_IMP")
        top_b, top_e = "// >>> DITCH_V4_SETTINGS_TOP_PIN", "// <<< DITCH_V4_SETTINGS_TOP_PIN"
        top_blk = "\n".join([
            f"        {top_b}",
            "        DitchUiEngineSelectorCard(useLiquidGlass = false)",
            "        Spacer(modifier = Modifier.height(14.dp))",
            f"        {top_e}",
        ])
        if top_b in s and top_e in s:
            s = re.sub(rf"[ \t]*{re.escape(top_b)}.*?{re.escape(top_e)}", top_blk, s, flags=re.DOTALL)
        else:
            s = re.sub(
                r"(Spacer\(\s*Modifier\.windowInsetsPadding\([^)]*WindowInsetsSides\.Top[^)]*\)\s*\))",
                r"\1\n" + top_blk,
                s,
                count=1,
                flags=re.DOTALL,
            )
        write_text(st, s, dry_run, stats)

    # B. DitchAppearanceScreen.kt: Keep Meld AMOLED Black / Theme / Palette accessible in Mixed & Glass UI
    app_scr = base_kt / "ui/screens/ditch/DitchAppearanceScreen.kt"
    if app_scr.exists():
        s = app_scr.read_text(encoding="utf-8")
        if "Open Meld Theme, AMOLED Black & Colors" not in s:
            s = s.replace(
                "// 5. Replay First-Launch Onboarding Comparison",
                'MornyeLiquidGlassSurface(\n'
                '                modifier = Modifier.fillMaxWidth(),\n'
                '                shape = RoundedCornerShape(22.dp),\n'
                '                tintColor = Color(0xFF141820),\n'
                '                onClick = { navController.navigate("settings/appearance/theme") },\n'
                '            ) {\n'
                '                Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically) {\n'
                '                    Icon(painterResource(R.drawable.ic_ditch_glass_palette), null, tint = MornyeAccentBlue, modifier = Modifier.size(22.dp))\n'
                '                    Spacer(Modifier.width(12.dp))\n'
                '                    Column(Modifier.weight(1f)) {\n'
                '                        Text("Meld Theme, AMOLED Black & Colors", color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)\n'
                '                        Text("Configure Pure AMOLED Black, dynamic colors & Meld theme palettes", color = Color.White.copy(0.70f), style = MaterialTheme.typography.bodySmall)\n'
                '                    }\n'
                '                }\n'
                '            }\n'
                '            Spacer(modifier = Modifier.height(14.dp))\n'
                '            // 5. Replay First-Launch Onboarding Comparison',
                1,
            )
            write_text(app_scr, s, dry_run, stats)

    # C. MainActivity.kt: Pass navController + playerBottomSheetState to MornyeGlassFullPlayerOverlay & suppress ghosting
    main_kt = base_kt / "MainActivity.kt"
    if main_kt.exists():
        s = main_kt.read_text(encoding="utf-8")
        overlay_b, overlay_e = "// >>> DITCH_FULL_GLASS_PLAYER_OVERLAY", "// <<< DITCH_FULL_GLASS_PLAYER_OVERLAY"
        new_overlay = "\n".join([
            f"                    {overlay_b}",
            "                    if (ditchUiEngine.isFullGlassUi && activePlayerConnection != null && playerBottomSheetState.isExpanded) {",
            "                        MornyeGlassFullPlayerOverlay(",
            "                            playerConnection = activePlayerConnection,",
            "                            navController = navController,",
            "                            playerBottomSheetState = playerBottomSheetState,",
            "                            onCollapse = { playerBottomSheetState.collapseSoft() },",
            "                        )",
            "                    }",
            f"                    {overlay_e}",
        ])
        if overlay_b in s and overlay_e in s:
            s = re.sub(rf"[ \t]*{re.escape(overlay_b)}.*?{re.escape(overlay_e)}", new_overlay, s, flags=re.DOTALL)

        # Hide underlying BottomSheetPlayer alpha when full Glass UI player is expanded
        s = s.replace(
            "alpha = (p * 5f).coerceIn(0f, 1f)",
            "alpha = if (ditchUiEngine.isFullGlassUi) 0f else (p * 5f).coerceIn(0f, 1f)",
        )
        write_text(main_kt, s, dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="V4 Part 9a: Draggable Glass Nav Pill, Zero-Ghosting Glass Player & Settings Access.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"created": 0, "updated": 0, "unchanged": 0}

    write_text(base_kt / "ui/ditch/glass/MornyeFloatingNavigation.kt", DRAGGABLE_NAV_KT, args.dry_run, stats)
    write_text(base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt", build_glass_ui_experience_kt(root), args.dry_run, stats)
    patch_settings_and_main(root, base_kt, args.dry_run, stats)

    print(f"\nV4 Part 9a Done — Created: {stats['created']}, Updated: {stats['updated']}, Unchanged: {stats['unchanged']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
