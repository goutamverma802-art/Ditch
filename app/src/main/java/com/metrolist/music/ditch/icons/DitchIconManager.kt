```kotlin
package com.metrolist.music.ditch.icons

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.annotation.DrawableRes
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat
import com.metrolist.music.R
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileOutputStream

/**
 * Represents one of the 34 pre-compiled `<activity-alias>` launcher icons declared
 * in AndroidManifest.xml.
 */
data class DitchIconSlot(
    val index: Int,
    val aliasClassName: String,
    val label: String,
    @DrawableRes val mipmapRes: Int,
)

sealed interface CustomIconResult {
    data class PinnedShortcutRequested(val savedFile: File) : CustomIconResult
    data class SavedLauncherUnsupported(val savedFile: File) : CustomIconResult
    data class Error(val message: String) : CustomIconResult
}

/**
 * Manages Ditch's 34 static `<activity-alias>` launcher icons plus the crash-safe `+`
 * custom image flow.
 *
 * Why Android requires two mechanisms:
 * 1. Main app-drawer icons MUST come from pre-declared `<activity-alias>` entries whose
 *    bitmaps are compiled into the signed APK. Android's OS security model forbids mutating
 *    app-drawer icons dynamically from user storage at runtime.
 * 2. For the `+` custom image picker, Ditch safely downsamples and center-crops the user's
 *    selected photo to 512x512 (avoiding OOM / Binder TransactionTooLargeException) and asks
 *    the launcher to pin a custom home-screen shortcut via `ShortcutManagerCompat`.
 */
object DitchIconManager {

    private const val NAMESPACE = "com.metrolist.music"
    private const val PREFS_NAME = "ditch_icon_prefs"
    private const val KEY_ACTIVE_SLOT = "active_icon_slot"
    private const val KEY_CUSTOM_ICON_PATH = "custom_icon_path"
    private const val LEGACY_STATIC_ALIAS = "MainActivityStatic"
    private const val CUSTOM_SHORTCUT_ID_PREFIX = "ditch_custom_icon_"
    private const val TARGET_ICON_SIZE_PX = 512

    val slots: List<DitchIconSlot> = listOf(
        DitchIconSlot(1, "MainActivityAlias", "Prism Vinyl", R.mipmap.ic_ditch_icon_01),
        DitchIconSlot(2, "DitchIcon02", "Indigo Etched", R.mipmap.ic_ditch_icon_02),
        DitchIconSlot(3, "DitchIcon03", "Tunnel Lens", R.mipmap.ic_ditch_icon_03),
        DitchIconSlot(4, "DitchIcon04", "Vinyl 04", R.mipmap.ic_ditch_icon_04),
        DitchIconSlot(5, "DitchIcon05", "Vinyl 05", R.mipmap.ic_ditch_icon_05),
        DitchIconSlot(6, "DitchIcon06", "Vinyl 06", R.mipmap.ic_ditch_icon_06),
        DitchIconSlot(7, "DitchIcon07", "Vinyl 07", R.mipmap.ic_ditch_icon_07),
        DitchIconSlot(8, "DitchIcon08", "Vinyl 08", R.mipmap.ic_ditch_icon_08),
        DitchIconSlot(9, "DitchIcon09", "Vinyl 09", R.mipmap.ic_ditch_icon_09),
        DitchIconSlot(10, "DitchIcon10", "Vinyl 10", R.mipmap.ic_ditch_icon_10),
        DitchIconSlot(11, "DitchIcon11", "Vinyl 11", R.mipmap.ic_ditch_icon_11),
        DitchIconSlot(12, "DitchIcon12", "Vinyl 12", R.mipmap.ic_ditch_icon_12),
        DitchIconSlot(13, "DitchIcon13", "Vinyl 13", R.mipmap.ic_ditch_icon_13),
        DitchIconSlot(14, "DitchIcon14", "Vinyl 14", R.mipmap.ic_ditch_icon_14),
        DitchIconSlot(15, "DitchIcon15", "Vinyl 15", R.mipmap.ic_ditch_icon_15),
        DitchIconSlot(16, "DitchIcon16", "Vinyl 16", R.mipmap.ic_ditch_icon_16),
        DitchIconSlot(17, "DitchIcon17", "Vinyl 17", R.mipmap.ic_ditch_icon_17),
        DitchIconSlot(18, "DitchIcon18", "Vinyl 18", R.mipmap.ic_ditch_icon_18),
        DitchIconSlot(19, "DitchIcon19", "Vinyl 19", R.mipmap.ic_ditch_icon_19),
        DitchIconSlot(20, "DitchIcon20", "Vinyl 20", R.mipmap.ic_ditch_icon_20),
        DitchIconSlot(21, "DitchIcon21", "Vinyl 21", R.mipmap.ic_ditch_icon_21),
        DitchIconSlot(22, "DitchIcon22", "Vinyl 22", R.mipmap.ic_ditch_icon_22),
        DitchIconSlot(23, "DitchIcon23", "Vinyl 23", R.mipmap.ic_ditch_icon_23),
        DitchIconSlot(24, "DitchIcon24", "Vinyl 24", R.mipmap.ic_ditch_icon_24),
        DitchIconSlot(25, "DitchIcon25", "Vinyl 25", R.mipmap.ic_ditch_icon_25),
        DitchIconSlot(26, "DitchIcon26", "Vinyl 26", R.mipmap.ic_ditch_icon_26),
        DitchIconSlot(27, "DitchIcon27", "Vinyl 27", R.mipmap.ic_ditch_icon_27),
        DitchIconSlot(28, "DitchIcon28", "Vinyl 28", R.mipmap.ic_ditch_icon_28),
        DitchIconSlot(29, "DitchIcon29", "Vinyl 29", R.mipmap.ic_ditch_icon_29),
        DitchIconSlot(30, "DitchIcon30", "Vinyl 30", R.mipmap.ic_ditch_icon_30),
        DitchIconSlot(31, "DitchIcon31", "Vinyl 31", R.mipmap.ic_ditch_icon_31),
        DitchIconSlot(32, "DitchIcon32", "Vinyl 32", R.mipmap.ic_ditch_icon_32),
        DitchIconSlot(33, "DitchIcon33", "Vinyl 33", R.mipmap.ic_ditch_icon_33),
        DitchIconSlot(34, "DitchIcon34", "Vinyl 34", R.mipmap.ic_ditch_icon_34),
    )

    fun getActiveSlotIndex(context: Context): Int {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val saved = prefs.getInt(KEY_ACTIVE_SLOT, -1)
        if (saved in 1..slots.size) return saved

        // Fallback: inspect live PackageManager state
        val pm = context.packageManager
        val active = slots.firstOrNull { slot ->
            val cn = ComponentName(context.packageName, "$NAMESPACE.${slot.aliasClassName}")
            val state = pm.getComponentEnabledSetting(cn)
            state == PackageManager.COMPONENT_ENABLED_STATE_ENABLED ||
                (slot.index == 1 && state == PackageManager.COMPONENT_ENABLED_STATE_DEFAULT)
        }
        return active?.index ?: 1
    }

    fun getSavedCustomIconFile(context: Context): File? {
        val path = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_CUSTOM_ICON_PATH, null) ?: return null
        return File(path).takeIf { it.exists() && it.isFile }
    }

    /**
     * Switches the active launcher icon safely:
     * 1. Enables the target alias FIRST so there is never a moment with zero launcher icons.
     * 2. Disables every other alias (including Meld's legacy MainActivityStatic shim).
     * 3. Uses DONT_KILL_APP to avoid abrupt crashes while the user is in Settings.
     */
    fun applyIconSlot(context: Context, targetSlotIndex: Int): Boolean {
        val targetSlot = slots.firstOrNull { it.index == targetSlotIndex } ?: return false
        val pm = context.packageManager
        val appPackage = context.packageName

        val targetComponent = ComponentName(appPackage, "$NAMESPACE.${targetSlot.aliasClassName}")
        pm.setComponentEnabledSetting(
            targetComponent,
            PackageManager.COMPONENT_ENABLED_STATE_ENABLED,
            PackageManager.DONT_KILL_APP,
        )

        slots.forEach { slot ->
            if (slot.index != targetSlot.index) {
                val cn = ComponentName(appPackage, "$NAMESPACE.${slot.aliasClassName}")
                val current = pm.getComponentEnabledSetting(cn)
                if (current != PackageManager.COMPONENT_ENABLED_STATE_DISABLED) {
                    pm.setComponentEnabledSetting(
                        cn,
                        PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
                        PackageManager.DONT_KILL_APP,
                    )
                }
            }
        }

        // Keep Meld's legacy static alias disabled
        val legacyCn = ComponentName(appPackage, "$NAMESPACE.$LEGACY_STATIC_ALIAS")
        if (pm.getComponentEnabledSetting(legacyCn) != PackageManager.COMPONENT_ENABLED_STATE_DISABLED) {
            pm.setComponentEnabledSetting(
                legacyCn,
                PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
                PackageManager.DONT_KILL_APP,
            )
        }

        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putInt(KEY_ACTIVE_SLOT, targetSlot.index)
            .apply()

        return true
    }

    /**
     * Handles the `+` custom icon flow: safely decodes & crops any image picked from the
     * device file explorer, saves a 512x512 PNG into private storage, and requests a pinned
     * home-screen shortcut targeting MainActivity directly (so it never breaks when aliases change).
     */
    suspend fun createCustomPinnedShortcut(
        context: Context,
        imageUri: Uri,
        shortcutLabel: String = context.getString(R.string.app_name),
    ): CustomIconResult = withContext(Dispatchers.IO) {
        val bitmap = decodeSquareIconBitmap(context, imageUri, TARGET_ICON_SIZE_PX)
            ?: return@withContext CustomIconResult.Error("Unable to decode selected image.")

        val iconDir = File(context.filesDir, "custom_icons").apply { mkdirs() }
        val savedFile = File(iconDir, "ditch_custom_icon.png")
        FileOutputStream(savedFile).use { out ->
            bitmap.compress(Bitmap.CompressFormat.PNG, 95, out)
        }

        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_CUSTOM_ICON_PATH, savedFile.absolutePath)
            .apply()

        if (!ShortcutManagerCompat.isRequestPinShortcutSupported(context)) {
            bitmap.recycle()
            return@withContext CustomIconResult.SavedLauncherUnsupported(savedFile)
        }

        val launchIntent = Intent(Intent.ACTION_MAIN).apply {
            addCategory(Intent.CATEGORY_LAUNCHER)
            setClassName(context.packageName, "$NAMESPACE.MainActivity")
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }

        val shortcut = ShortcutInfoCompat.Builder(
            context,
            "$CUSTOM_SHORTCUT_ID_PREFIX${System.currentTimeMillis()}",
        )
            .setShortLabel(shortcutLabel)
            .setLongLabel(shortcutLabel)
            .setIcon(IconCompat.createWithAdaptiveBitmap(bitmap))
            .setIntent(launchIntent)
            .build()

        val requested = withContext(Dispatchers.Main) {
            ShortcutManagerCompat.requestPinShortcut(context, shortcut, null)
        }
        bitmap.recycle()

        if (requested) {
            CustomIconResult.PinnedShortcutRequested(savedFile)
        } else {
            CustomIconResult.SavedLauncherUnsupported(savedFile)
        }
    }

    private fun decodeSquareIconBitmap(
        context: Context,
        uri: Uri,
        targetSize: Int,
    ): Bitmap? {
        return try {
            val boundsOptions = BitmapFactory.Options().apply {
                inJustDecodeBounds = true
            }
            context.contentResolver.openInputStream(uri)?.use { stream ->
                BitmapFactory.decodeStream(stream, null, boundsOptions)
            }

            if (boundsOptions.outWidth <= 0 || boundsOptions.outHeight <= 0) {
                return null
            }

            val sampleSize = calculateInSampleSize(
                boundsOptions.outWidth,
                boundsOptions.outHeight,
                targetSize,
                targetSize,
            )
            val decodeOptions = BitmapFactory.Options().apply {
                inSampleSize = sampleSize
                inPreferredConfig = Bitmap.Config.ARGB_8888
            }

            val decoded = context.contentResolver.openInputStream(uri)?.use { stream ->
                BitmapFactory.decodeStream(stream, null, decodeOptions)
            } ?: return null

            val minSide = minOf(decoded.width, decoded.height)
            val cropX = (decoded.width - minSide) / 2
            val cropY = (decoded.height - minSide) / 2
            val square = Bitmap.createBitmap(decoded, cropX, cropY, minSide, minSide)
            if (square !== decoded) decoded.recycle()

            val scaled = if (minSide != targetSize) {
                Bitmap.createScaledBitmap(square, targetSize, targetSize, true).also {
                    if (it !== square) square.recycle()
                }
            } else {
                square
            }
            scaled
        } catch (_: Throwable) {
            null
        }
    }

    private fun calculateInSampleSize(
        width: Int,
        height: Int,
        reqWidth: Int,
        reqHeight: Int,
    ): Int {
        var inSampleSize = 1
        if (height > reqHeight || width > reqWidth) {
            val halfHeight = height / 2
            val halfWidth = width / 2
            while (halfHeight / inSampleSize >= reqHeight && halfWidth / inSampleSize >= reqWidth) {
                inSampleSize *= 2
            }
        }
        return inSampleSize
    }
}
```
