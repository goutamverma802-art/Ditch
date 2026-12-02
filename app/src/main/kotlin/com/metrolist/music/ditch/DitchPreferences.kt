
package com.metrolist.music.ditch.preferences

import android.content.Context
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import com.metrolist.music.ditch.ui.DitchUiEngine
import com.metrolist.music.utils.dataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.map
import java.io.IOException

/**
 * Stores all Ditch-specific settings inside DataStore Preferences (plus a lightweight
 * synchronous mirror for early Activity lifecycle checks like onStart permission gating).
 *
 * CRITICAL: Never touches Meld's Room InternalDatabase (v41) so existing Meld .db backups
 * restore with zero schema conflicts.
 */
object DitchPreferences {
    private const val SYNC_PREFS_NAME = "ditch_sync_flags"
    private const val SYNC_KEY_ONBOARDING_DONE = "onboarding_done"

    val UiEngineKey = stringPreferencesKey("ditch_ui_engine")
    val OnboardingCompletedKey = booleanPreferencesKey("ditch_onboarding_completed")
    val OfflineModeKey = booleanPreferencesKey("ditch_offline_mode")
    val DownloadDirectoryUriKey = stringPreferencesKey("ditch_download_directory_uri")

    fun uiEngineFlow(context: Context): Flow<DitchUiEngine> =
        context.dataStore.data
            .catch { if (it !is IOException) throw it }
            .map { prefs ->
                DitchUiEngine.fromKey(prefs[UiEngineKey])
            }

    fun onboardingCompletedFlow(context: Context): Flow<Boolean> =
        context.dataStore.data
            .catch { if (it !is IOException) throw it }
            .map { prefs ->
                prefs[OnboardingCompletedKey] ?: false
            }

    fun isOnboardingCompletedSync(context: Context): Boolean =
        context.getSharedPreferences(SYNC_PREFS_NAME, Context.MODE_PRIVATE)
            .getBoolean(SYNC_KEY_ONBOARDING_DONE, false)

    suspend fun setUiEngine(context: Context, engine: DitchUiEngine) {
        context.dataStore.edit { prefs ->
            prefs[UiEngineKey] = engine.name
        }
    }

    suspend fun setOnboardingCompleted(context: Context, completed: Boolean) {
        context.getSharedPreferences(SYNC_PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putBoolean(SYNC_KEY_ONBOARDING_DONE, completed)
            .apply()

        context.dataStore.edit { prefs ->
            prefs[OnboardingCompletedKey] = completed
        }
    }
}
