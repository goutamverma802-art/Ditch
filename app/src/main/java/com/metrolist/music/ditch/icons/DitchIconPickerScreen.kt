```kotlin
package com.metrolist.music.ditch.icons

import android.graphics.BitmapFactory
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.core.graphics.drawable.toBitmap
import com.metrolist.music.R
import kotlinx.coroutines.launch

/**
 * Self-contained Jetpack Compose App Icon Picker supporting all 34 pre-installed
 * `<activity-alias>` icons plus the `+` custom image shortcut creator.
 *
 * Uses zero external Material Icons dependencies so it compiles cleanly against
 * Meld's exact Compose / Material3 dependency set.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DitchIconPickerScreen(
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    var activeSlotIndex by remember {
        mutableIntStateOf(DitchIconManager.getActiveSlotIndex(context))
    }
    var customIconFile by remember {
        mutableStateOf(DitchIconManager.getSavedCustomIconFile(context))
    }
    var showCustomInfoDialog by remember { mutableStateOf(false) }

    val imagePickerLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocument(),
    ) { uri ->
        if (uri != null) {
            scope.launch {
                when (val result = DitchIconManager.createCustomPinnedShortcut(context, uri)) {
                    is CustomIconResult.PinnedShortcutRequested -> {
                        customIconFile = result.savedFile
                        Toast.makeText(
                            context,
                            R.string.ditch_custom_shortcut_requested,
                            Toast.LENGTH_LONG,
                        ).show()
                    }
                    is CustomIconResult.SavedLauncherUnsupported -> {
                        customIconFile = result.savedFile
                        Toast.makeText(
                            context,
                            R.string.ditch_custom_shortcut_unsupported,
                            Toast.LENGTH_LONG,
                        ).show()
                    }
                    is CustomIconResult.Error -> {
                        Toast.makeText(
                            context,
                            R.string.ditch_custom_icon_load_error,
                            Toast.LENGTH_SHORT,
                        ).show()
                    }
                }
            }
        }
    }

    if (showCustomInfoDialog) {
        AlertDialog(
            onDismissRequest = { showCustomInfoDialog = false },
            title = { Text(text = stringResource(R.string.ditch_custom_icon_info_title)) },
            text = { Text(text = stringResource(R.string.ditch_custom_icon_info_body)) },
            confirmButton = {
                TextButton(
                    onClick = {
                        showCustomInfoDialog = false
                        imagePickerLauncher.launch(arrayOf("image/*"))
                    },
                ) {
                    Text(text = stringResource(R.string.ditch_custom_icon))
                }
            },
            dismissButton = {
                TextButton(onClick = { showCustomInfoDialog = false }) {
                    Text(text = stringResource(R.string.dismiss))
                }
            },
        )
    }

    Scaffold(
        modifier = modifier,
        topBar = {
            TopAppBar(
                title = { Text(text = stringResource(R.string.ditch_app_icon)) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        BackArrowGlyph(tint = MaterialTheme.colorScheme.onSurface)
                    }
                },
            )
        },
    ) { innerPadding ->
        LazyVerticalGrid(
            columns = GridCells.Fixed(4),
            contentPadding = PaddingValues(
                start = 16.dp,
                end = 16.dp,
                top = innerPadding.calculateTopPadding() + 8.dp,
                bottom = innerPadding.calculateBottomPadding() + 24.dp,
            ),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
            modifier = Modifier.fillMaxSize(),
        ) {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Card(
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.55f),
                    ),
                    shape = RoundedCornerShape(16.dp),
                ) {
                    Column(modifier = Modifier.padding(14.dp)) {
                        Text(
                            text = stringResource(R.string.ditch_custom_icon_info_title),
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Spacer(modifier = Modifier.height(4.dp))
                        Text(
                            text = stringResource(R.string.ditch_custom_icon_info_body),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }

            // "+" Custom Image Tile (Pinned Home-Screen Shortcut)
            item {
                CustomAddIconTile(
                    customIconPath = customIconFile?.absolutePath,
                    onClick = { showCustomInfoDialog = true },
                )
            }

            // 34 Pre-Installed <activity-alias> Launcher Icon Slots
            items(DitchIconManager.slots, key = { it.index }) { slot ->
                val isSelected = slot.index == activeSlotIndex
                IconSlotTile(
                    slot = slot,
                    isSelected = isSelected,
                    onClick = {
                        if (!isSelected && DitchIconManager.applyIconSlot(context, slot.index)) {
                            activeSlotIndex = slot.index
                            Toast.makeText(
                                context,
                                R.string.ditch_icon_applied,
                                Toast.LENGTH_SHORT,
                            ).show()
                        }
                    },
                )
            }
        }
    }
}

@Composable
private fun IconSlotTile(
    slot: DitchIconSlot,
    isSelected: Boolean,
    onClick: () -> Unit,
) {
    val context = LocalContext.current
    // Render AdaptiveIconDrawable safely via Bitmap instead of painterResource()
    val iconBitmap = remember(slot.mipmapRes) {
        ContextCompat.getDrawable(context, slot.mipmapRes)
            ?.toBitmap(width = 192, height = 192)
            ?.asImageBitmap()
    }

    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .clickable(onClick = onClick)
            .padding(4.dp),
    ) {
        Surface(
            shape = RoundedCornerShape(18.dp),
            border = if (isSelected) {
                BorderStroke(2.5.dp, MaterialTheme.colorScheme.primary)
            } else {
                BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.4f))
            },
            modifier = Modifier
                .fillMaxWidth()
                .aspectRatio(1f),
        ) {
            Box(contentAlignment = Alignment.Center) {
                if (iconBitmap != null) {
                    Image(
                        bitmap = iconBitmap,
                        contentDescription = slot.label,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxSize(),
                    )
                }
                if (isSelected) {
                    Box(
                        contentAlignment = Alignment.Center,
                        modifier = Modifier
                            .align(Alignment.TopEnd)
                            .padding(6.dp)
                            .size(20.dp)
                            .clip(CircleShape)
                            .background(MaterialTheme.colorScheme.primary),
                    ) {
                        CheckGlyph(tint = MaterialTheme.colorScheme.onPrimary)
                    }
                }
            }
        }
        Spacer(modifier = Modifier.height(6.dp))
        Text(
            text = slot.label,
            style = MaterialTheme.typography.labelSmall,
            fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Normal,
            color = if (isSelected) {
                MaterialTheme.colorScheme.primary
            } else {
                MaterialTheme.colorScheme.onSurface
            },
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            textAlign = TextAlign.Center,
        )
    }
}

@Composable
private fun CustomAddIconTile(
    customIconPath: String?,
    onClick: () -> Unit,
) {
    val savedPreview = remember(customIconPath) {
        customIconPath?.let { path ->
            BitmapFactory.decodeFile(path)?.asImageBitmap()
        }
    }

    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .clickable(onClick = onClick)
            .padding(4.dp),
    ) {
        Surface(
            shape = RoundedCornerShape(18.dp),
            color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.5f),
            border = BorderStroke(1.5.dp, MaterialTheme.colorScheme.primary),
            modifier = Modifier
                .fillMaxWidth()
                .aspectRatio(1f),
        ) {
            Box(contentAlignment = Alignment.Center) {
                if (savedPreview != null) {
                    Image(
                        bitmap = savedPreview,
                        contentDescription = stringResource(R.string.ditch_custom_icon),
                        contentScale = ContentScale.Crop,
                        alpha = 0.45f,
                        modifier = Modifier.fillMaxSize(),
                    )
                }
                PlusGlyph(tint = MaterialTheme.colorScheme.primary)
            }
        }
        Spacer(modifier = Modifier.height(6.dp))
        Text(
            text = stringResource(R.string.ditch_custom_icon),
            style = MaterialTheme.typography.labelSmall,
            fontWeight = FontWeight.SemiBold,
            color = MaterialTheme.colorScheme.primary,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            textAlign = TextAlign.Center,
        )
    }
}

@Composable
private fun PlusGlyph(tint: Color) {
    Canvas(modifier = Modifier.size(28.dp)) {
        val stroke = 3.dp.toPx()
        val cx = size.width / 2f
        val cy = size.height / 2f
        drawLine(tint, Offset(cx, 4.dp.toPx()), Offset(cx, size.height - 4.dp.toPx()), stroke, StrokeCap.Round)
        drawLine(tint, Offset(4.dp.toPx(), cy), Offset(size.width - 4.dp.toPx(), cy), stroke, StrokeCap.Round)
    }
}

@Composable
private fun CheckGlyph(tint: Color) {
    Canvas(modifier = Modifier.size(12.dp)) {
        val stroke = 2.dp.toPx()
        drawLine(tint, Offset(size.width * 0.18f, size.height * 0.54f), Offset(size.width * 0.42f, size.height * 0.78f), stroke, StrokeCap.Round)
        drawLine(tint, Offset(size.width * 0.42f, size.height * 0.78f), Offset(size.width * 0.84f, size.height * 0.26f), stroke, StrokeCap.Round)
    }
}

@Composable
private fun BackArrowGlyph(tint: Color) {
    Canvas(modifier = Modifier.size(24.dp)) {
        val stroke = 2.2.dp.toPx()
        val cy = size.height / 2f
        drawLine(tint, Offset(size.width * 0.8f, cy), Offset(size.width * 0.22f, cy), stroke, StrokeCap.Round)
        drawLine(tint, Offset(size.width * 0.48f, size.height * 0.24f), Offset(size.width * 0.22f, cy), stroke, StrokeCap.Round)
        drawLine(tint, Offset(size.width * 0.48f, size.height * 0.76f), Offset(size.width * 0.22f, cy), stroke, StrokeCap.Round)
    }
}
```
