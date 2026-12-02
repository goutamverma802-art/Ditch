
package com.metrolist.music.ditch.ui

import android.os.Build
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import coil3.request.ImageRequest
import coil3.request.crossfade
import com.metrolist.music.R
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * Ditch's toggleable Dual UI Engine:
 * - [MATERIAL_YOU]: Preserves Meld's exact opaque Material You layout, surfaces, icons, and aspect ratios.
 * - [MORNYE_GLASS_BLUR]: Activates Mornye's animated Liquid Glass blur backdrop and frosted surfaces
 *   while preserving 100% of Meld's icons, layouts, aspect ratios, and three-dot menus.
 */
enum class DitchUiEngine {
    MATERIAL_YOU,
    MORNYE_GLASS_BLUR,
    ;

    val isGlassBlur: Boolean
        get() = this == MORNYE_GLASS_BLUR

    companion object {
        fun fromKey(raw: String?): DitchUiEngine =
            entries.firstOrNull { it.name == raw } ?: MATERIAL_YOU
    }
}

val LocalDitchUiEngine = compositionLocalOf { DitchUiEngine.MATERIAL_YOU }

/**
 * Full-screen animated Liquid Glass backdrop inspired by Mornye:
 * - Blurs the currently playing album artwork (API 31+ RenderEffect blur, with soft gradient fallback on API 26-30).
 * - Animates three flowing ambient liquid light orbs tinted by the active theme color.
 * - Applies a contrast-safe dark/light frosted veil so every Meld icon, text label, and 3-dot menu remains legible.
 */
@Composable
fun DitchLiquidGlassBackdrop(
    enabled: Boolean,
    artworkUrl: String?,
    accentColor: Color,
    darkTheme: Boolean,
    pureBlack: Boolean,
    modifier: Modifier = Modifier,
) {
    val primaryColor = MaterialTheme.colorScheme.primary
    val tertiaryColor = MaterialTheme.colorScheme.tertiary
    val secondaryColor = MaterialTheme.colorScheme.secondary

    AnimatedVisibility(
        visible = enabled,
        enter = fadeIn(animationSpec = tween(durationMillis = 420, easing = FastOutSlowInEasing)),
        exit = fadeOut(animationSpec = tween(durationMillis = 320, easing = FastOutSlowInEasing)),
        modifier = modifier.fillMaxSize(),
    ) {
        val infiniteTransition = rememberInfiniteTransition(label = "ditchLiquidGlassOrbs")
        val phase by infiniteTransition.animateFloat(
            initialValue = 0f,
            targetValue = (2.0 * PI).toFloat(),
            animationSpec = infiniteRepeatable(
                animation = tween(durationMillis = 22_000, easing = LinearEasing),
                repeatMode = RepeatMode.Restart,
            ),
            label = "orbPhase",
        )
        val breathe by infiniteTransition.animateFloat(
            initialValue = 0.88f,
            targetValue = 1.14f,
            animationSpec = infiniteRepeatable(
                animation = tween(durationMillis = 9_500, easing = FastOutSlowInEasing),
                repeatMode = RepeatMode.Reverse,
            ),
            label = "orbBreathe",
        )

        val baseColor = when {
            pureBlack -> Color(0xFF040508)
            darkTheme -> Color(0xFF0B0E17)
            else -> Color(0xFFEBF0F9)
        }

        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(baseColor),
        ) {
            // Layer 1: Blurred album artwork when available
            if (!artworkUrl.isNullOrBlank()) {
                val blurModifier = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    Modifier.blur(54.dp)
                } else {
                    Modifier
                }
                AsyncImage(
                    model = ImageRequest.Builder(LocalContext.current)
                        .data(artworkUrl)
                        .crossfade(650)
                        .build(),
                    contentDescription = null,
                    contentScale = ContentScale.Crop,
                    alpha = if (darkTheme) 0.44f else 0.28f,
                    modifier = Modifier
                        .fillMaxSize()
                        .then(blurModifier),
                )
            }

            // Layer 2: Flowing Mornye-style liquid light orbs
            Canvas(modifier = Modifier.fillMaxSize()) {
                val w = size.width
                val h = size.height
                val minDim = minOf(w, h)

                val orb1Center = Offset(
                    x = w * (0.28f + 0.16f * cos(phase)),
                    y = h * (0.22f + 0.10f * sin(phase)),
                )
                val orb2Center = Offset(
                    x = w * (0.76f + 0.14f * sin(phase * 0.8f)),
                    y = h * (0.56f + 0.12f * cos(phase * 0.8f)),
                )
                val orb3Center = Offset(
                    x = w * (0.36f + 0.18f * cos(phase * 0.6f + 1.5f)),
                    y = h * (0.84f + 0.08f * sin(phase * 0.6f)),
                )

                val orbAlphaPrimary = if (darkTheme) 0.34f else 0.28f
                val orbAlphaSecondary = if (darkTheme) 0.26f else 0.22f

                drawCircle(
                    brush = Brush.radialGradient(
                        colors = listOf(accentColor.copy(alpha = orbAlphaPrimary), Color.Transparent),
                        center = orb1Center,
                        radius = minDim * 0.92f * breathe,
                    ),
                    center = orb1Center,
                    radius = minDim * 0.92f * breathe,
                )

                drawCircle(
                    brush = Brush.radialGradient(
                        colors = listOf(tertiaryColor.copy(alpha = orbAlphaSecondary), Color.Transparent),
                        center = orb2Center,
                        radius = minDim * 0.85f,
                    ),
                    center = orb2Center,
                    radius = minDim * 0.85f,
                )

                drawCircle(
                    brush = Brush.radialGradient(
                        colors = listOf(
                            primaryColor.copy(alpha = orbAlphaSecondary),
                            secondaryColor.copy(alpha = orbAlphaSecondary * 0.45f),
                            Color.Transparent,
                        ),
                        center = orb3Center,
                        radius = minDim * 0.90f / breathe,
                    ),
                    center = orb3Center,
                    radius = minDim * 0.90f / breathe,
                )
            }

            // Layer 3: Subtle vertical frosted gradient veil for consistent text contrast
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(
                        Brush.verticalGradient(
                            colors = if (darkTheme) {
                                listOf(
                                    baseColor.copy(alpha = if (pureBlack) 0.62f else 0.42f),
                                    baseColor.copy(alpha = if (pureBlack) 0.50f else 0.30f),
                                    baseColor.copy(alpha = if (pureBlack) 0.72f else 0.52f),
                                )
                            } else {
                                listOf(
                                    Color.White.copy(alpha = 0.48f),
                                    Color.White.copy(alpha = 0.34f),
                                    Color.White.copy(alpha = 0.56f),
                                )
                            },
                        ),
                    ),
            )
        }
    }
}

/**
 * Smoothly adapts MaterialTheme.colorScheme surfaces when Mornye Glass Blur is enabled so
 * Meld's existing screens, cards, settings groups, and three-dot menus automatically take on
 * a frosted glass appearance without changing layouts, aspect ratios, or icons.
 *
 * When [uiEngine] is [DitchUiEngine.MATERIAL_YOU], passes Meld's exact colorScheme through untouched.
 */
@Composable
fun DitchGlassThemeWrapper(
    uiEngine: DitchUiEngine,
    darkTheme: Boolean,
    pureBlack: Boolean,
    content: @Composable () -> Unit,
) {
    val baseScheme = MaterialTheme.colorScheme
    val isGlass = uiEngine.isGlassBlur
    val animSpec = tween<Color>(durationMillis = 360, easing = FastOutSlowInEasing)

    val glassSurfaceAlpha = when {
        !isGlass -> 1f
        pureBlack -> 0.56f
        darkTheme -> 0.58f
        else -> 0.66f
    }
    val glassContainerAlpha = when {
        !isGlass -> 1f
        pureBlack -> 0.64f
        darkTheme -> 0.62f
        else -> 0.72f
    }
    // Keep menus, bottom sheets (3-dot More Options), and dialogs highly legible
    val glassElevatedAlpha = when {
        !isGlass -> 1f
        pureBlack -> 0.88f
        darkTheme -> 0.86f
        else -> 0.90f
    }

    val animatedBackground by animateColorAsState(
        targetValue = if (isGlass) Color.Transparent else baseScheme.background,
        animationSpec = animSpec,
        label = "glassBg",
    )
    val animatedSurface by animateColorAsState(
        targetValue = baseScheme.surface.copy(alpha = glassSurfaceAlpha),
        animationSpec = animSpec,
        label = "glassSurface",
    )
    val animatedSurfaceContainerLowest by animateColorAsState(
        targetValue = baseScheme.surfaceContainerLowest.copy(alpha = glassContainerAlpha),
        animationSpec = animSpec,
        label = "glassContainerLowest",
    )
    val animatedSurfaceContainerLow by animateColorAsState(
        targetValue = baseScheme.surfaceContainerLow.copy(alpha = glassContainerAlpha),
        animationSpec = animSpec,
        label = "glassContainerLow",
    )
    val animatedSurfaceContainer by animateColorAsState(
        targetValue = baseScheme.surfaceContainer.copy(alpha = glassContainerAlpha),
        animationSpec = animSpec,
        label = "glassContainer",
    )
    val animatedSurfaceContainerHigh by animateColorAsState(
        targetValue = baseScheme.surfaceContainerHigh.copy(alpha = glassElevatedAlpha),
        animationSpec = animSpec,
        label = "glassContainerHigh",
    )
    val animatedSurfaceContainerHighest by animateColorAsState(
        targetValue = baseScheme.surfaceContainerHighest.copy(alpha = glassElevatedAlpha),
        animationSpec = animSpec,
        label = "glassContainerHighest",
    )
    val animatedSurfaceVariant by animateColorAsState(
        targetValue = baseScheme.surfaceVariant.copy(alpha = if (isGlass) 0.58f else 1f),
        animationSpec = animSpec,
        label = "glassSurfaceVariant",
    )

    val effectiveScheme = if (isGlass) {
        baseScheme.copy(
            background = animatedBackground,
            surface = animatedSurface,
            surfaceContainerLowest = animatedSurfaceContainerLowest,
            surfaceContainerLow = animatedSurfaceContainerLow,
            surfaceContainer = animatedSurfaceContainer,
            surfaceContainerHigh = animatedSurfaceContainerHigh,
            surfaceContainerHighest = animatedSurfaceContainerHighest,
            surfaceVariant = animatedSurfaceVariant,
        )
    } else {
        baseScheme
    }

    MaterialTheme(
        colorScheme = effectiveScheme,
        typography = MaterialTheme.typography,
        shapes = MaterialTheme.shapes,
        content = content,
    )
}

/**
 * Helper color for TopAppBar & NavigationBar chrome that stays opaque in Material You
 * and switches to frosted translucent glass in Mornye Glass Blur mode.
 */
@Composable
fun rememberDitchBarContainerColor(
    pureBlack: Boolean,
    darkTheme: Boolean,
): Color {
    val uiEngine = LocalDitchUiEngine.current
    val target = if (uiEngine.isGlassBlur) {
        when {
            pureBlack -> Color(0xFF0A0C12).copy(alpha = 0.68f)
            darkTheme -> MaterialTheme.colorScheme.surfaceContainer.copy(alpha = 0.58f)
            else -> Color.White.copy(alpha = 0.62f)
        }
    } else {
        if (pureBlack) Color.Black else MaterialTheme.colorScheme.surfaceContainer
    }
    val animated by animateColorAsState(
        targetValue = target,
        animationSpec = tween(durationMillis = 320),
        label = "ditchBarColor",
    )
    return animated
}

/**
 * Reusable Mornye-style frosted glass modifier with specular top-left rim lighting.
 * Automatically falls back to clean Material You surface styling when Glass Blur is off.
 */
fun Modifier.ditchGlassSurface(
    shape: Shape = RoundedCornerShape(20.dp),
    borderWidth: Dp = 1.dp,
    forceGlass: Boolean = false,
): Modifier = composed {
    val isGlass = forceGlass || LocalDitchUiEngine.current.isGlassBlur
    if (!isGlass) {
        this
            .clip(shape)
            .background(MaterialTheme.colorScheme.surfaceContainerHigh, shape)
    } else {
        val highlight = Color.White.copy(alpha = 0.30f)
        val shadowRim = Color.White.copy(alpha = 0.08f)
        this
            .clip(shape)
            .background(
                brush = Brush.linearGradient(
                    colors = listOf(
                        MaterialTheme.colorScheme.surfaceContainerHigh.copy(alpha = 0.56f),
                        MaterialTheme.colorScheme.surfaceContainerLow.copy(alpha = 0.42f),
                    ),
                ),
                shape = shape,
            )
            .border(
                border = BorderStroke(
                    width = borderWidth,
                    brush = Brush.linearGradient(
                        colors = listOf(highlight, shadowRim),
                    ),
                ),
                shape = shape,
            )
    }
}

/**
 * Instant UI Engine switcher dialog accessible from Settings.
 * Toggles between Material You and Mornye Glass Blur live with zero app restart.
 */
@Composable
fun DitchUiEnginePickerDialog(
    currentEngine: DitchUiEngine,
    onSelectEngine: (DitchUiEngine) -> Unit,
    onDismiss: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = {
            Text(
                text = stringResource(R.string.ditch_ui_engine_picker_title),
                style = MaterialTheme.typography.titleLarge,
            )
        },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                UiEngineOptionRow(
                    title = stringResource(R.string.ditch_ui_material_you),
                    description = stringResource(R.string.ditch_ui_material_you_desc),
                    selected = currentEngine == DitchUiEngine.MATERIAL_YOU,
                    isGlassPreview = false,
                    onClick = { onSelectEngine(DitchUiEngine.MATERIAL_YOU) },
                )
                UiEngineOptionRow(
                    title = stringResource(R.string.ditch_ui_glass_blur),
                    description = stringResource(R.string.ditch_ui_glass_blur_desc),
                    selected = currentEngine == DitchUiEngine.MORNYE_GLASS_BLUR,
                    isGlassPreview = true,
                    onClick = { onSelectEngine(DitchUiEngine.MORNYE_GLASS_BLUR) },
                )
            }
        },
        confirmButton = {
            TextButton(onClick = onDismiss) {
                Text(text = stringResource(R.string.dismiss))
            }
        },
    )
}

@Composable
private fun UiEngineOptionRow(
    title: String,
    description: String,
    selected: Boolean,
    isGlassPreview: Boolean,
    onClick: () -> Unit,
) {
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = if (selected) {
            MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.45f)
        } else {
            MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.35f)
        },
        border = BorderStroke(
            width = if (selected) 1.5.dp else 1.dp,
            color = if (selected) {
                MaterialTheme.colorScheme.primary
            } else {
                MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.4f)
            },
        ),
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .clickable(onClick = onClick),
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier.padding(12.dp),
        ) {
            // Mini swatch preview distinguishing Material You vs Mornye Liquid Glass
            Box(
                modifier = Modifier
                    .size(36.dp)
                    .clip(CircleShape)
                    .background(
                        if (isGlassPreview) {
                            Brush.linearGradient(
                                listOf(
                                    MaterialTheme.colorScheme.primary.copy(alpha = 0.85f),
                                    MaterialTheme.colorScheme.tertiary.copy(alpha = 0.70f),
                                    Color.White.copy(alpha = 0.35f),
                                ),
                            )
                        } else {
                            Brush.linearGradient(
                                listOf(
                                    MaterialTheme.colorScheme.primaryContainer,
                                    MaterialTheme.colorScheme.secondaryContainer,
                                ),
                            )
                        },
                    )
                    .border(
                        width = 1.dp,
                        color = if (isGlassPreview) {
                            Color.White.copy(alpha = 0.5f)
                        } else {
                      MaterialTheme.colorScheme.outlineVariant
                        },
                        shape = CircleShape,
                    ),
            )
            Spacer(modifier = Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = description,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            RadioButton(
                selected = selected,
                onClick = onClick,
            )
        }
    }
}
