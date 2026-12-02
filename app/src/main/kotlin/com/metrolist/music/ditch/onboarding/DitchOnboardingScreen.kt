
package com.metrolist.music.ditch.onboarding

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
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
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.core.graphics.drawable.toBitmap
import com.metrolist.music.R
import com.metrolist.music.ditch.ui.DitchUiEngine
import com.metrolist.music.ditch.ui.ditchGlassSurface

/**
 * First-launch onboarding experience for Ditch:
 * 1. Lets the user preview and choose between Material You and Mornye Liquid Glass Blur live.
 * 2. Requests required media/storage and notification permissions cleanly across Android 8-15+.
 */
@Composable
fun DitchOnboardingScreen(
    selectedUiEngine: DitchUiEngine,
    onSelectUiEngine: (DitchUiEngine) -> Unit,
    onComplete: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    var permissionCheckTick by remember { mutableIntStateOf(0) }

    val requiredPermissions = remember { requiredOnboardingPermissions() }
    val storageGranted = remember(permissionCheckTick) { hasStorageAudioPermission(context) }
    val notificationsGranted = remember(permissionCheckTick) { hasNotificationPermission(context) }
    val allGranted = storageGranted && notificationsGranted

    val permissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestMultiplePermissions(),
    ) {
        permissionCheckTick++
    }

    val appIconBitmap = remember {
        ContextCompat.getDrawable(context, R.mipmap.ic_ditch_icon_01)
            ?.toBitmap(width = 256, height = 256)
            ?.asImageBitmap()
    }

    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        modifier = modifier
            .fillMaxSize()
            .statusBarsPadding()
            .navigationBarsPadding()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 20.dp),
    ) {
        Spacer(modifier = Modifier.height(12.dp))

        // Ditch Vinyl Emblem
        if (appIconBitmap != null) {
            Surface(
                shape = CircleShape,
                tonalElevation = 6.dp,
                border = BorderStroke(
                    width = 1.5.dp,
                    color = MaterialTheme.colorScheme.primary.copy(alpha = 0.55f),
                ),
                modifier = Modifier.size(84.dp),
            ) {
                Image(
                    bitmap = appIconBitmap,
                    contentDescription = stringResource(R.string.app_name),
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxSize(),
                )
            }
        }

        Spacer(modifier = Modifier.height(16.dp))

        Text(
            text = stringResource(R.string.ditch_onboarding_welcome),
            style = MaterialTheme.typography.headlineMedium,
            fontWeight = FontWeight.Bold,
            textAlign = TextAlign.Center,
        )

        Spacer(modifier = Modifier.height(6.dp))

        Text(
            text = stringResource(R.string.ditch_onboarding_subtitle),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
            modifier = Modifier.padding(horizontal = 8.dp),
        )

        Spacer(modifier = Modifier.height(24.dp))

        // Section 1: Live Dual UI Engine Choice
        Text(
            text = stringResource(R.string.ditch_onboarding_step_theme),
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.SemiBold,
            modifier = Modifier.fillMaxWidth(),
        )

        Spacer(modifier = Modifier.height(10.dp))

        Row(
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            OnboardingThemeCard(
                title = stringResource(R.string.ditch_ui_material_you),
                description = stringResource(R.string.ditch_ui_material_you_desc),
                selected = selectedUiEngine == DitchUiEngine.MATERIAL_YOU,
                isGlassStyle = false,
                onClick = { onSelectUiEngine(DitchUiEngine.MATERIAL_YOU) },
                modifier = Modifier.weight(1f),
            )
            OnboardingThemeCard(
                title = stringResource(R.string.ditch_ui_glass_blur),
                description = stringResource(R.string.ditch_ui_glass_blur_desc),
                selected = selectedUiEngine == DitchUiEngine.MORNYE_GLASS_BLUR,
                isGlassStyle = true,
                onClick = { onSelectUiEngine(DitchUiEngine.MORNYE_GLASS_BLUR) },
                modifier = Modifier.weight(1f),
            )
        }

        Spacer(modifier = Modifier.height(8.dp))

        Text(
            text = stringResource(R.string.ditch_ui_engine_switch_hint),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.fillMaxWidth(),
        )

        Spacer(modifier = Modifier.height(24.dp))

        // Section 2: Storage & Media Permissions
        Text(
            text = stringResource(R.string.ditch_onboarding_step_permissions),
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.SemiBold,
            modifier = Modifier.fillMaxWidth(),
        )

        Spacer(modifier = Modifier.height(10.dp))

        Column(
            verticalArrangement = Arrangement.spacedBy(10.dp),
            modifier = Modifier
                .fillMaxWidth()
                .ditchGlassSurface(shape = RoundedCornerShape(20.dp))
                .padding(14.dp),
        ) {
            PermissionStatusRow(
                title = stringResource(R.string.ditch_onboarding_storage_title),
                description = stringResource(R.string.ditch_onboarding_storage_desc),
                granted = storageGranted,
            )
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                PermissionStatusRow(
                    title = stringResource(R.string.ditch_onboarding_notifications_title),
                    description = stringResource(R.string.ditch_onboarding_notifications_desc),
                    granted = notificationsGranted,
                )
            }

            Spacer(modifier = Modifier.height(4.dp))

            FilledTonalButton(
                onClick = {
                    val missing = requiredPermissions.filter {
                        ContextCompat.checkSelfPermission(context, it) != PackageManager.PERMISSION_GRANTED
                    }
                    if (missing.isNotEmpty()) {
                        permissionLauncher.launch(missing.toTypedArray())
                    }
                },
                enabled = !allGranted,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(
                    text = if (allGranted) {
                        stringResource(R.string.ditch_onboarding_all_granted)
                    } else {
                        stringResource(R.string.ditch_onboarding_grant_permissions)
                    },
                )
            }
        }

        Spacer(modifier = Modifier.height(28.dp))

        Button(
            onClick = onComplete,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier
                .fillMaxWidth()
                .height(52.dp),
        ) {
            Text(
                text = stringResource(R.string.ditch_onboarding_continue),
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
            )
        }

        if (!allGranted) {
            Spacer(modifier = Modifier.height(4.dp))
            TextButton(onClick = onComplete) {
                Text(
                    text = stringResource(R.string.ditch_onboarding_skip_permissions),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        Spacer(modifier = Modifier.height(16.dp))
    }
}

@Composable
private fun OnboardingThemeCard(
    title: String,
    description: String,
    selected: Boolean,
    isGlassStyle: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val shape = RoundedCornerShape(20.dp)
    val borderColor = if (selected) {
        MaterialTheme.colorScheme.primary
    } else {
        MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.45f)
    }

    Column(
        modifier = modifier
            .ditchGlassSurface(shape = shape, forceGlass = isGlassStyle)
            .border(
                width = if (selected) 2.dp else 1.dp,
                color = borderColor,
                shape = shape,
            )
            .clickable(onClick = onClick)
            .padding(14.dp),
    ) {
        // Visual header bar previewing Material You vs Mornye Liquid Glass
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(54.dp)
                .clip(RoundedCornerShape(14.dp))
                .background(
                    if (isGlassStyle) {
                        Brush.linearGradient(
                            colors = listOf(
                                MaterialTheme.colorScheme.primary.copy(alpha = 0.72f),
                                MaterialTheme.colorScheme.tertiary.copy(alpha = 0.58f),
                                MaterialTheme.colorScheme.secondary.copy(alpha = 0.45f),
                            ),
                        )
                    } else {
                        Brush.linearGradient(
                            colors = listOf(
                                MaterialTheme.colorScheme.primaryContainer,
                                MaterialTheme.colorScheme.secondaryContainer,
                            ),
                        )
                    },
                )
                .border(
                    width = 1.dp,
                    color = if (isGlassStyle) Color.White.copy(alpha = 0.4f) else Color.Transparent,
                    shape = RoundedCornerShape(14.dp),
                ),
            contentAlignment = Alignment.Center,
        ) {
            Box(
                modifier = Modifier
                    .fillMaxWidth(0.72f)
                    .height(22.dp)
                    .clip(RoundedCornerShape(8.dp))
                    .background(
                        if (isGlassStyle) {
                            Color.White.copy(alpha = 0.24f)
                        } else {
                            MaterialTheme.colorScheme.surface.copy(alpha = 0.92f)
                        },
                    ),
            )
        }

        Spacer(modifier = Modifier.height(10.dp))

        Text(
            text = title,
            style = MaterialTheme.typography.titleSmall,
            fontWeight = FontWeight.Bold,
            color = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
        )

        Spacer(modifier = Modifier.height(4.dp))

        Text(
            text = description,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            minLines = 3,
        )
    }
}

@Composable
private fun PermissionStatusRow(
    title: String,
    description: String,
    granted: Boolean,
) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                text = description,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Spacer(modifier = Modifier.width(10.dp))
        Surface(
            shape = RoundedCornerShape(999.dp),
            color = if (granted) {
                MaterialTheme.colorScheme.primaryContainer
            } else {
                MaterialTheme.colorScheme.surfaceVariant
            },
        ) {
            Text(
                text = stringResource(
                    if (granted) R.string.ditch_onboarding_permission_granted
                    else R.string.ditch_onboarding_permission_needed,
                ),
                style = MaterialTheme.typography.labelSmall,
                fontWeight = FontWeight.SemiBold,
                color = if (granted) {
                    MaterialTheme.colorScheme.onPrimaryContainer
                } else {
                    MaterialTheme.colorScheme.onSurfaceVariant
                },
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
            )
        }
    }
}

private fun requiredOnboardingPermissions(): List<String> = buildList {
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
        add(Manifest.permission.READ_MEDIA_AUDIO)
        add(Manifest.permission.POST_NOTIFICATIONS)
    } else {
        add(Manifest.permission.READ_EXTERNAL_STORAGE)
        if (Build.VERSION.SDK_INT <= Build.VERSION_CODES.Q) {
            add(Manifest.permission.WRITE_EXTERNAL_STORAGE)
        }
    }
}

private fun hasStorageAudioPermission(context: Context): Boolean {
    return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
        ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_MEDIA_AUDIO,
        ) == PackageManager.PERMISSION_GRANTED
    } else {
        ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_EXTERNAL_STORAGE,
        ) == PackageManager.PERMISSION_GRANTED
    }
}

private fun hasNotificationPermission(context: Context): Boolean {
    return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
        ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.POST_NOTIFICATIONS,
        ) == PackageManager.PERMISSION_GRANTED
    } else {
        true
    }
}
