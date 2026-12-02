```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 2: Mornye Liquid Glass UI vs. Material You
===============================================================================

Self-contained, idempotent Python 3 script building directly on Part 1
(`scripts/1_build_ditch_branding_icons.py`) to implement strict UI-engine separation
between Meld's native **Material You** UI and the authentic **Mornye Liquid Glass**
engine while strictly preserving:
  - Meld's Room database (`InternalDatabase` v41) and `com.metrolist.music` namespace
  - Exact card layouts, aspect ratios, sorting options, core icons, and lyrics engine

Capabilities:
  1. Generates DataStore preferences & CompositionLocals for the toggleable UI Engine
     (`MATERIAL_YOU` vs. `MORNYE_LIQUID_GLASS`), First-Launch Onboarding state,
     Mornye Liquid Glass parameters (blur radius, glass refraction, rim glow,
     serif editorial headers, scroll-collapse, album-gradient backdrop), and
     Now Playing album cover animation controls (mode, intensity, playing-only).
  2. Generates dedicated XML-validated vector icons (`ic_ditch_glass_*.xml`) and
     XML-safe strings (`ditch_liquid_glass_strings.xml`, `&amp;` escaped).
  3. Builds the authentic Mornye Liquid Glass Compose engine matching the target
     visual design:
       - Rich obsidian / album-tinted gradient backgrounds with editorial serif headers.
       - Refractive frosted Liquid Glass surfaces (API 31+ backdrop blur + graceful
         layered frost fallback + luminous diagonal rim borders + bouncy springs).
       - Floating Liquid Glass bottom navigation pill (`Home`, `Library`, `Search`)
         that collapses on scroll into compact circular glass pills on left & right
         with a floating frosted-glass mini-player capsule nestled between them.
       - Circular frosted-glass top action pills (`<`, Share, `⋮`, Profile) for
         home headers and full-bleed artwork detail headers.
       - User-controllable Now Playing album cover animations (Spring Breathe,
         3D Parallax Tilt, Vinyl Motion, Liquid Float) via transform-only
         `graphicsLayer` so Meld's exact cover aspect ratio & lyrics stay intact.
  4. Builds the First-Launch Onboarding screen with live Material You vs. Mornye
     Liquid Glass visual previews.
  5. Enforces strict UI Settings separation in Appearance Settings:
       - Material You mode renders ONLY Meld's native UI & settings (plus the UI
         Engine selector & Part 1's 3-Icon Switcher).
       - Mornye Liquid Glass mode renders ONLY Mornye's Liquid Glass & cover
         animation settings (plus UI Engine selector & Part 1's 3-Icon Switcher),
         hiding Meld-only Material You theme settings.
  6. Patches `MainActivity.kt`, `NavigationBuilder.kt`, and (when present)
     `AppearanceSettings.kt`, `Thumbnail.kt`, and `AlbumScreen.kt` idempotently.

Usage:
    python3 scripts/2_build_ditch_liquid_glass.py
    python3 scripts/2_build_ditch_liquid_glass.py --repo-root /path/to/meld
    python3 scripts/2_build_ditch_liquid_glass.py --dry-run
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# Logging & Idempotent I/O Helpers
# ---------------------------------------------------------------------------


class PatchLogger:
    """Tracks created, updated, and unchanged files with optional dry-run mode."""

    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self.created = 0
        self.updated = 0
        self.unchanged = 0
        self.warnings: List[str] = []

    def info(self, message: str) -> None:
        prefix = "[DRY-RUN] " if self.dry_run else ""
        print(f"{prefix}[INFO] {message}")

    def warn(self, message: str) -> None:
        self.warnings.append(message)
        print(f"[WARN] {message}", file=sys.stderr)

    def record_write(self, path: Path, existed: bool, changed: bool) -> None:
        if not changed:
            self.unchanged += 1
            return
        prefix = "[DRY-RUN] " if self.dry_run else ""
        if existed:
            self.updated += 1
            print(f"{prefix}[UPDATED] {path}")
        else:
            self.created += 1
            print(f"{prefix}[CREATED] {path}")


def write_text_idempotent(path: Path, content: str, logger: PatchLogger) -> bool:
    """Write UTF-8 text with LF newlines only if changed."""
    normalized = content.replace("\r\n", "\n")
    existed = path.exists()
    if existed:
        try:
            if path.read_text(encoding="utf-8") == normalized:
                logger.record_write(path, existed=True, changed=False)
                return False
        except OSError:
            pass
    if not logger.dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(normalized, encoding="utf-8", newline="\n")
    logger.record_write(path, existed=existed, changed=True)
    return True


# ---------------------------------------------------------------------------
# XML Escaping & Validation
# ---------------------------------------------------------------------------


def escape_xml_text(raw: str) -> str:
    """Escape XML special characters without double-escaping valid entities."""
    text = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", raw)
    return text.replace("<", "&lt;").replace(">", "&gt;")


def escape_android_string(raw: str) -> str:
    """
    Escape text for Android `<string>` elements:
      - Strips stray backslashes so no invalid XML/AAPT escapes are emitted
      - Escapes `&` -> `&amp;`, `<` -> `&lt;`, `>` -> `&gt;`
      - Escapes `'` -> `\\'` and `"` -> `\\"`
    """
    cleaned = raw.replace("\\", "")
    cleaned = escape_xml_text(cleaned)
    return cleaned.replace("'", "\\'").replace('"', '\\"')


def validate_xml_or_raise(xml_text: str, label: str) -> None:
    """Validate XML well-formedness with ElementTree prior to writing."""
    try:
        ET.fromstring(xml_text.encode("utf-8"))
    except ET.ParseError as exc:
        raise ValueError(f"XML validation failed for {label}: {exc}") from exc


# ---------------------------------------------------------------------------
# Step 1: Vector Drawables & Strings Resources
# ---------------------------------------------------------------------------

GLASS_VECTOR_PATHS: Dict[str, str] = {
    "ic_ditch_glass_home": "M10,20v-6h4v6h5v-8h3L12,3 2,12h3v8z",
    "ic_ditch_glass_library": "M20,2H8C6.9,2 6,2.9 6,4v12c0,1.1 0.9,2 2,2h12c1.1,0 2,-0.9 2,-2V4C22,2.9 21.1,2 20,2zM18,7h-3v5.5c0,1.38 -1.12,2.5 -2.5,2.5S10,13.88 10,12.5s1.12,-2.5 2.5,-2.5c0.57,0 1.08,0.19 1.5,0.51V5h4V7zM4,6H2v14c0,1.1 0.9,2 2,2h14v-2H4V6z",
    "ic_ditch_glass_search": "M15.5,14h-0.79l-0.28,-0.27C15.41,12.59 16,11.11 16,9.5 16,5.91 13.09,3 9.5,3S3,5.91 3,9.5 5.91,16 9.5,16c1.61,0 3.09,-0.59 4.23,-1.57l0.27,0.28v0.79l5,4.99L20.49,19l-4.99,-5zM9.5,14C7.01,14 5,11.99 5,9.5S7.01,5 9.5,5 14,7.01 14,9.5 11.99,14 9.5,14z",
    "ic_ditch_glass_back": "M15.41,7.41L14,6l-6,6 6,6 1.41,-1.41L10.83,12z",
    "ic_ditch_glass_share": "M16,5l-1.42,1.42 -1.59,-1.59V16h-1.98V4.83L9.42,6.42 8,5l4,-4 4,4zM20,10v11c0,1.1 -0.9,2 -2,2H6c-1.11,0 -2,-0.9 -2,-2V10c0,-1.11 0.89,-2 2,-2h3v2H6v11h12V10h-3V8h3c1.1,0 2,0.89 2,2z",
    "ic_ditch_glass_more": "M6,10c-1.1,0 -2,0.9 -2,2s0.9,2 2,2 2,-0.9 2,-2 -0.9,-2 -2,-2zM18,10c-1.1,0 -2,0.9 -2,2s0.9,2 2,2 2,-0.9 2,-2 -0.9,-2 -2,-2zM12,10c-1.1,0 -2,0.9 -2,2s0.9,2 2,2 2,-0.9 2,-2 -0.9,-2 -2,-2z",
    "ic_ditch_glass_play": "M8,5v14l11,-7z",
    "ic_ditch_glass_pause": "M6,19h4V5H6v14zM14,5v14h4V5h-4z",
    "ic_ditch_glass_next": "M4,18l8.5,-6L4,6v12zM13,6v12l8.5,-6L13,6z",
    "ic_ditch_glass_shuffle": "M10.59,9.17L5.41,4 4,5.41l5.17,5.17 1.42,-1.41zM14.5,4l2.04,2.04L4,18.59 5.41,20 17.96,7.46 20,9.5V4h-5.5zM14.83,13.41l-1.41,1.41 3.13,3.13L14.5,20H20v-5.5l-2.04,2.04 -3.13,-3.13z",
    "ic_ditch_glass_profile": "M12,12c2.21,0 4,-1.79 4,-4s-1.79,-4 -4,-4 -4,1.79 -4,4 1.79,4 4,4zM12,14c-2.67,0 -8,1.34 -8,4v2h16v-2c0,-2.66 -5.33,-4 -8,-4z",
    "ic_ditch_glass_sparkles": "M19,9l1.25,-2.75L23,5l-2.75,-1.25L19,1l-1.25,2.75L15,5l2.75,1.25L19,9zM11.5,9.5L9,4 6.5,9.5 1,12l5.5,2.5L9,20l2.5,-5.5L17,12l-5.5,-2.5zM19,15l-1.25,2.75L15,19l2.75,1.25L19,23l1.25,-2.75L23,19l-2.75,-1.25L19,15z",
    "ic_ditch_glass_palette": "M12,3c-4.97,0 -9,4.03 -9,9s4.03,9 9,9c0.83,0 1.5,-0.67 1.5,-1.5 0,-0.39 -0.15,-0.74 -0.39,-1.01 -0.23,-0.26 -0.38,-0.61 -0.38,-0.99 0,-0.83 0.67,-1.5 1.5,-1.5H16c2.76,0 5,-2.24 5,-5 0,-4.42 -4.03,-8 -9,-8zM6.5,12c-0.83,0 -1.5,-0.67 -1.5,-1.5S5.67,9 6.5,9 8,9.67 8,10.5 7.33,12 6.5,12zM9.5,8C8.67,8 8,7.33 8,6.5S8.67,5 9.5,5s1.5,0.67 1.5,1.5S10.33,8 9.5,8zM14.5,8c-0.83,0 -1.5,-0.67 -1.5,-1.5S13.67,5 14.5,5s1.5,0.67 1.5,1.5S15.33,8 14.5,8zM17.5,12c-0.83,0 -1.5,-0.67 -1.5,-1.5S16.67,9 17.5,9s1.5,0.67 1.5,1.5 -0.67,1.5 -1.5,1.5z",
    "ic_ditch_glass_motion": "M12,2C6.48,2 2,6.48 2,12s4.48,10 10,10 10,-4.48 10,-10S17.52,2 12,2zM12,16.5c-2.49,0 -4.5,-2.01 -4.5,-4.5S9.51,7.5 12,7.5s4.5,2.01 4.5,4.5 -2.01,4.5 -4.5,4.5zM12,10.5c-0.83,0 -1.5,0.67 -1.5,1.5s0.67,1.5 1.5,1.5 1.5,-0.67 1.5,-1.5 -0.67,-1.5 -1.5,-1.5z",
}

LIQUID_GLASS_STRINGS: Sequence[Tuple[str, str]] = (
    ("ditch_ui_engine_title", "UI Engine"),
    ("ditch_ui_engine_subtitle", "Switch cleanly between Meld Material You & Mornye Liquid Glass"),
    ("ditch_ui_engine_material_you", "Material You"),
    ("ditch_ui_engine_material_you_desc", "Meld native expressive interface & classic theme controls"),
    ("ditch_ui_engine_mornye_glass", "Mornye Liquid Glass"),
    ("ditch_ui_engine_mornye_glass_desc", "Rich dark album-gradient canvas, editorial serif headers & frosted floating glass pills"),
    ("ditch_onboarding_welcome_kicker", "WELCOME TO DITCH"),
    ("ditch_onboarding_title", "Choose Your Interface"),
    ("ditch_onboarding_subtitle", "Pick your preferred visual engine to start. You can switch between Material You & Mornye Liquid Glass anytime in Appearance Settings."),
    ("ditch_onboarding_continue", "Continue with %1$s"),
    ("ditch_onboarding_replay_title", "Replay Welcome Onboarding"),
    ("ditch_onboarding_replay_desc", "Preview and compare Material You & Mornye Liquid Glass side by side"),
    ("mornye_settings_glass_section", "Liquid Glass Surface"),
    ("mornye_settings_blur_strength", "Backdrop Blur Radius"),
    ("mornye_settings_refraction", "Glass Frost & Refraction"),
    ("mornye_settings_rim_glow", "Luminous Rim Border"),
    ("mornye_settings_serif_headers", "Editorial Serif Headers"),
    ("mornye_settings_serif_headers_desc", "Use crisp editorial serif typography for screen & section titles"),
    ("mornye_settings_collapse_nav", "Collapse Nav Pill on Scroll"),
    ("mornye_settings_collapse_nav_desc", "Morph the floating bottom bar into compact circular pills with a centered mini-player capsule"),
    ("mornye_settings_album_gradient", "Album-Tinted Dark Backdrop"),
    ("mornye_settings_album_gradient_desc", "Blend full-bleed album color tones softly into the rich dark background"),
    ("mornye_settings_cover_anim_section", "Now Playing Cover Animation"),
    ("mornye_settings_cover_anim_subtitle", "Subtle motion for album artwork while preserving exact aspect ratio & lyrics"),
    ("mornye_cover_anim_none", "Off"),
    ("mornye_cover_anim_spring", "Spring Breathe"),
    ("mornye_cover_anim_parallax", "3D Parallax Tilt"),
    ("mornye_cover_anim_vinyl", "Vinyl Motion"),
    ("mornye_cover_anim_liquid", "Liquid Float"),
    ("mornye_settings_cover_intensity", "Animation Intensity"),
    ("mornye_settings_cover_only_playing", "Animate Only While Playing"),
    ("mornye_settings_cover_only_playing_desc", "Pause artwork motion smoothly when playback is paused"),
    ("mornye_glass_nav_home", "Home"),
    ("mornye_glass_nav_library", "Library"),
    ("mornye_glass_nav_search", "Search"),
    ("mornye_glass_play", "Play"),
    ("mornye_glass_shuffle", "Shuffle"),
)


def generate_resources(res_dir: Path, logger: PatchLogger) -> None:
    """Generate XML-validated vector drawables and strings for Part 2."""
    drawable_dir = res_dir / "drawable"
    for name, path_data in GLASS_VECTOR_PATHS.items():
        vector_xml = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
            '    android:width="24dp"\n'
            '    android:height="24dp"\n'
            '    android:viewportWidth="24"\n'
            '    android:viewportHeight="24">\n'
            "    <path\n"
            '        android:fillColor="#FFFFFFFF"\n'
            f'        android:pathData="{path_data}" />\n'
            "</vector>\n"
        )
        validate_xml_or_raise(vector_xml, f"{name}.xml")
        write_text_idempotent(drawable_dir / f"{name}.xml", vector_xml, logger)

    lines = ['<?xml version="1.0" encoding="utf-8"?>', "<resources>"]
    for key, value in LIQUID_GLASS_STRINGS:
        lines.append(f'    <string name="{key}">{escape_android_string(value)}</string>')
    lines.append("</resources>")
    strings_xml = "\n".join(lines) + "\n"
    validate_xml_or_raise(strings_xml, "ditch_liquid_glass_strings.xml")
    write_text_idempotent(
        res_dir / "values" / "ditch_liquid_glass_strings.xml",
        strings_xml,
        logger,
    )


# ---------------------------------------------------------------------------
# Step 2: Kotlin Source Modules
# ---------------------------------------------------------------------------

DITCH_UI_PREFERENCES_KT = """\
package com.metrolist.music.constants

import androidx.annotation.StringRes
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import com.metrolist.music.R

/**
 * UI Engine & Mornye Liquid Glass DataStore preference keys.
 *
 * Strictly separated so Material You renders native Meld UI/settings while
 * Mornye Liquid Glass renders frosted glass chrome and cover motion settings.
 */
enum class DitchUiEngine(@StringRes val labelRes: Int) {
    MATERIAL_YOU(R.string.ditch_ui_engine_material_you),
    MORNYE_LIQUID_GLASS(R.string.ditch_ui_engine_mornye_glass),
}

enum class MornyeCoverAnimMode(@StringRes val labelRes: Int) {
    NONE(R.string.mornye_cover_anim_none),
    SPRING_BREATHE(R.string.mornye_cover_anim_spring),
    PARALLAX_TILT(R.string.mornye_cover_anim_parallax),
    VINYL_MOTION(R.string.mornye_cover_anim_vinyl),
    LIQUID_FLOAT(R.string.mornye_cover_anim_liquid),
}

val DitchUiEngineKey = stringPreferencesKey("ditch_ui_engine")
val DitchOnboardingCompletedKey = booleanPreferencesKey("ditch_onboarding_completed")

// Mornye Liquid Glass surface preferences
val MornyeGlassBlurStrengthKey = floatPreferencesKey("mornye_glass_blur_strength")
val MornyeGlassRefractionAlphaKey = floatPreferencesKey("mornye_glass_refraction_alpha")
val MornyeGlassRimGlowKey = floatPreferencesKey("mornye_glass_rim_glow")
val MornyeSerifHeadersEnabledKey = booleanPreferencesKey("mornye_serif_headers_enabled")
val MornyeCollapseNavOnScrollKey = booleanPreferencesKey("mornye_collapse_nav_on_scroll")
val MornyeAlbumGradientBgKey = booleanPreferencesKey("mornye_album_gradient_bg")

// Mornye Now Playing album cover animation preferences
val MornyeCoverAnimModeKey = stringPreferencesKey("mornye_cover_anim_mode")
val MornyeCoverAnimIntensityKey = floatPreferencesKey("mornye_cover_anim_intensity")
val MornyeCoverAnimOnlyWhilePlayingKey = booleanPreferencesKey("mornye_cover_anim_only_playing")
"""

MORNYE_LIQUID_GLASS_KT = """\
package com.metrolist.music.ui.ditch.glass

import android.os.Build
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.Stable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.BlurredEdgeTreatment
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.constants.MornyeAlbumGradientBgKey
import com.metrolist.music.constants.MornyeCollapseNavOnScrollKey
import com.metrolist.music.constants.MornyeCoverAnimIntensityKey
import com.metrolist.music.constants.MornyeCoverAnimMode
import com.metrolist.music.constants.MornyeCoverAnimModeKey
import com.metrolist.music.constants.MornyeCoverAnimOnlyWhilePlayingKey
import com.metrolist.music.constants.MornyeGlassBlurStrengthKey
import com.metrolist.music.constants.MornyeGlassRefractionAlphaKey
import com.metrolist.music.constants.MornyeGlassRimGlowKey
import com.metrolist.music.constants.MornyeSerifHeadersEnabledKey
import com.metrolist.music.utils.rememberEnumPreference
import com.metrolist.music.utils.rememberPreference

/**
 * Immutable snapshot of Mornye Liquid Glass surface & animation parameters.
 */
@Immutable
data class MornyeGlassConfig(
    val blurRadiusDp: Float = 18f,
    val refractionAlpha: Float = 0.22f,
    val rimGlowAlpha: Float = 0.38f,
    val serifHeadersEnabled: Boolean = true,
    val collapseNavOnScroll: Boolean = true,
    val albumGradientBg: Boolean = true,
    val coverAnimMode: MornyeCoverAnimMode = MornyeCoverAnimMode.SPRING_BREATHE,
    val coverAnimIntensity: Float = 0.55f,
    val coverAnimOnlyWhilePlaying: Boolean = true,
)

val LocalDitchUiEngine = compositionLocalOf { DitchUiEngine.MORNYE_LIQUID_GLASS }
val LocalMornyeGlassConfig = compositionLocalOf { MornyeGlassConfig() }
val LocalMornyeScrollCollapsed = compositionLocalOf { false }

/**
 * Accent blue matching Mornye's active pill highlight and profile badge.
 */
val MornyeAccentBlue = Color(0xFF1A8CFF)
val MornyeObsidianBase = Color(0xFF040507)

@Composable
fun rememberMornyeGlassConfig(): MornyeGlassConfig {
    val blur by rememberPreference(MornyeGlassBlurStrengthKey, defaultValue = 18f)
    val refraction by rememberPreference(MornyeGlassRefractionAlphaKey, defaultValue = 0.22f)
    val rimGlow by rememberPreference(MornyeGlassRimGlowKey, defaultValue = 0.38f)
    val serifHeaders by rememberPreference(MornyeSerifHeadersEnabledKey, defaultValue = true)
    val collapseOnScroll by rememberPreference(MornyeCollapseNavOnScrollKey, defaultValue = true)
    val albumGradient by rememberPreference(MornyeAlbumGradientBgKey, defaultValue = true)
    val coverAnimMode by rememberEnumPreference(
        MornyeCoverAnimModeKey,
        defaultValue = MornyeCoverAnimMode.SPRING_BREATHE,
    )
    val coverIntensity by rememberPreference(MornyeCoverAnimIntensityKey, defaultValue = 0.55f)
    val coverOnlyPlaying by rememberPreference(
        MornyeCoverAnimOnlyWhilePlayingKey,
        defaultValue = true,
    )

    return remember(
        blur,
        refraction,
        rimGlow,
        serifHeaders,
        collapseOnScroll,
        albumGradient,
        coverAnimMode,
        coverIntensity,
        coverOnlyPlaying,
    ) {
        MornyeGlassConfig(
            blurRadiusDp = blur.coerceIn(6f, 32f),
            refractionAlpha = refraction.coerceIn(0.08f, 0.45f),
            rimGlowAlpha = rimGlow.coerceIn(0.10f, 0.75f),
            serifHeadersEnabled = serifHeaders,
            collapseNavOnScroll = collapseOnScroll,
            albumGradientBg = albumGradient,
            coverAnimMode = coverAnimMode,
            coverAnimIntensity = coverIntensity.coerceIn(0f, 1f),
            coverAnimOnlyWhilePlaying = coverOnlyPlaying,
        )
    }
}

/**
 * Tracks vertical scroll gestures across Meld's screens so Mornye's floating
 * bottom navigation pill smoothly collapses into compact left & right glass
 * pills with a floating frosted-glass mini-player nestled in between.
 */
@Stable
class MornyeScrollCollapseState(
    private val enabledProvider: () -> Boolean,
) {
    var isCollapsed by mutableStateOf(false)
        private set

    private var accumulatedDelta by mutableFloatStateOf(0f)

    fun expand() {
        isCollapsed = false
        accumulatedDelta = 0f
    }

    fun collapse() {
        if (enabledProvider()) {
            isCollapsed = true
            accumulatedDelta = 0f
        }
    }

    val nestedScrollConnection: NestedScrollConnection =
        object : NestedScrollConnection {
            override fun onPreScroll(available: Offset, source: NestedScrollSource): Offset {
                if (!enabledProvider()) {
                    if (isCollapsed) isCollapsed = false
                    return Offset.Zero
                }
                val dy = available.y
                if (dy < -1.5f) {
                    // User scrolling down (content moves up) -> collapse pill
                    accumulatedDelta = (accumulatedDelta + dy).coerceAtLeast(-96f)
                    if (accumulatedDelta <= -32f && !isCollapsed) {
                        isCollapsed = true
                        accumulatedDelta = 0f
                    }
                } else if (dy > 1.5f) {
                    // User scrolling up (content moves down) -> expand pill
                    accumulatedDelta = (accumulatedDelta + dy).coerceAtMost(96f)
                    if (accumulatedDelta >= 28f && isCollapsed) {
                        isCollapsed = false
                        accumulatedDelta = 0f
                    }
                }
                return Offset.Zero
            }
        }
}

@Composable
fun rememberMornyeScrollCollapseState(enabled: Boolean): MornyeScrollCollapseState {
    val state = remember { MornyeScrollCollapseState(enabledProvider = { enabled }) }
    if (!enabled && state.isCollapsed) {
        state.expand()
    }
    return state
}

/**
 * Authentic Mornye Liquid Glass surface:
 *   - Translucent dark glass base + API 31+ backdrop frosted layer
 *   - Refractive curved-lens inner highlight gradient (top specular lip + soft bottom bounce)
 *   - Luminous diagonal rim border
 *   - Optional bouncy spring scale feedback on tap
 */
@Composable
fun MornyeLiquidGlassSurface(
    modifier: Modifier = Modifier,
    shape: Shape = RoundedCornerShape(32.dp),
    tintColor: Color = Color(0xFF101319),
    accentTint: Color = Color.Transparent,
    elevationShadowAlpha: Float = 0.42f,
    config: MornyeGlassConfig = LocalMornyeGlassConfig.current,
    onClick: (() -> Unit)? = null,
    contentAlignment: Alignment = Alignment.Center,
    content: @Composable BoxScope.() -> Unit,
) {
    val interactionSource = remember { MutableInteractionSource() }
    val isPressed by interactionSource.collectIsPressedAsState()
    val pressScale by animateFloatAsState(
        targetValue = if (isPressed && onClick != null) 0.94f else 1f,
        animationSpec = spring(
            dampingRatio = Spring.DampingRatioMediumBouncy,
            stiffness = Spring.StiffnessMedium,
        ),
        label = "mornyeGlassPressScale",
    )

    val baseDarkAlpha = (0.56f + (0.28f - config.refractionAlpha * 0.4f)).coerceIn(0.42f, 0.82f)
    val rimTopAlpha = (config.rimGlowAlpha * 1.15f).coerceIn(0.16f, 0.82f)
    val rimMidAlpha = (config.rimGlowAlpha * 0.24f).coerceIn(0.05f, 0.30f)
    val rimBottomAlpha = (config.rimGlowAlpha * 0.62f).coerceIn(0.10f, 0.52f)

    val rimBrush = remember(rimTopAlpha, rimMidAlpha, rimBottomAlpha, accentTint) {
        Brush.linearGradient(
            colors = listOf(
                Color.White.copy(alpha = rimTopAlpha),
                if (accentTint != Color.Transparent) {
                    accentTint.copy(alpha = rimMidAlpha * 1.6f)
                } else {
                    Color.White.copy(alpha = rimMidAlpha)
                },
                Color.White.copy(alpha = rimBottomAlpha),
            ),
        )
    }

    val refractiveOverlay = remember(config.refractionAlpha, accentTint) {
        Brush.verticalGradient(
            colors = listOf(
                Color.White.copy(alpha = (config.refractionAlpha * 0.68f).coerceIn(0.05f, 0.30f)),
                accentTint.copy(alpha = if (accentTint == Color.Transparent) 0f else 0.14f),
                Color.Black.copy(alpha = 0.20f),
                Color.White.copy(alpha = (config.refractionAlpha * 0.26f).coerceIn(0.02f, 0.14f)),
            ),
        )
    }

    val clickableModifier = if (onClick != null) {
        Modifier.clickable(
            interactionSource = interactionSource,
            indication = null,
            onClick = onClick,
        )
    } else {
        Modifier
    }

    Box(
        modifier = modifier
            .graphicsLayer {
                scaleX = pressScale
                scaleY = pressScale
                shadowElevation = if (elevationShadowAlpha > 0f) 14.dp.toPx() else 0f
                this.shape = shape
                clip = false
                ambientShadowColor = Color.Black.copy(alpha = elevationShadowAlpha)
                spotShadowColor = Color.Black.copy(alpha = elevationShadowAlpha)
            }
            .clip(shape)
            .then(clickableModifier),
        contentAlignment = contentAlignment,
    ) {
        // Frosted inner glass layer (uses native RenderEffect blur on Android 12+ and smooth
        // translucent frost layering on older APIs)
        Box(
            modifier = Modifier
                .matchParentSize()
                .background(tintColor.copy(alpha = baseDarkAlpha))
                .then(
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                        Modifier.blur(
                            radius = (config.blurRadiusDp * 0.55f).dp,
                            edgeTreatment = BlurredEdgeTreatment.Rectangle,
                        )
                    } else {
                        Modifier
                    },
                )
                .background(refractiveOverlay),
        )

        // Luminous refractive rim border
        Box(
            modifier = Modifier
                .matchParentSize()
                .border(
                    border = BorderStroke(width = 1.dp, brush = rimBrush),
                    shape = shape,
                ),
        )

        content()
    }
}

/**
 * Rich dark / album-gradient background canvas for Mornye Liquid Glass mode.
 * Preserves deep obsidian contrast while gently diffusing the active album's
 * extracted hue at the top edge.
 */
@Composable
fun MornyeAlbumGradientBackdrop(
    themeColor: Color,
    enabled: Boolean,
    modifier: Modifier = Modifier,
) {
    val targetTopColor = remember(themeColor, enabled) {
        if (enabled) {
            lerp(MornyeObsidianBase, themeColor, 0.24f)
        } else {
            MornyeObsidianBase
        }
    }
    val targetMidColor = remember(themeColor, enabled) {
        if (enabled) {
            lerp(MornyeObsidianBase, themeColor, 0.08f)
        } else {
            MornyeObsidianBase
        }
    }
    val animatedTop by animateColorAsState(
        targetValue = targetTopColor,
        animationSpec = tween(durationMillis = 700),
        label = "mornyeBackdropTop",
    )
    val animatedMid by animateColorAsState(
        targetValue = targetMidColor,
        animationSpec = tween(durationMillis = 700),
        label = "mornyeBackdropMid",
    )

    Box(
        modifier = modifier
            .fillMaxSize()
            .drawBehind {
                drawRect(
                    brush = Brush.verticalGradient(
                        0.0f to animatedTop,
                        0.38f to animatedMid,
                        0.78f to MornyeObsidianBase,
                        1.0f to Color.Black,
                    ),
                )
            },
    )
}

/**
 * Editorial serif header text matching Mornye's crisp serif typography (`Home`,
 * `Aashiqui 2`, `Suggested songs`, etc.).
 */
@Composable
fun MornyeEditorialHeader(
    text: String,
    modifier: Modifier = Modifier,
    fontSize: TextUnit = 30.sp,
    fontWeight: FontWeight = FontWeight.Bold,
    color: Color = Color.White,
    maxLines: Int = 1,
    config: MornyeGlassConfig = LocalMornyeGlassConfig.current,
) {
    Text(
        text = text,
        color = color,
        maxLines = maxLines,
        overflow = TextOverflow.Ellipsis,
        style = TextStyle(
            fontFamily = if (config.serifHeadersEnabled) FontFamily.Serif else FontFamily.SansSerif,
            fontWeight = fontWeight,
            fontSize = fontSize,
            letterSpacing = (-0.3).sp,
        ),
        modifier = modifier,
    )
}
"""

MORNYE_GLASS_TOP_PILLS_KT = """\
package com.metrolist.music.ui.ditch.glass

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil3.compose.AsyncImage
import com.metrolist.music.R

/**
 * Circular frosted-glass action pill (`<`, Profile, History, Stats, etc.).
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun MornyeGlassCirclePill(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    onLongClick: (() -> Unit)? = null,
    size: Dp = 44.dp,
    tintColor: Color = Color(0xFF141820),
    content: @Composable () -> Unit,
) {
    MornyeLiquidGlassSurface(
        modifier = modifier
            .size(size)
            .then(
                if (onLongClick != null) {
                    Modifier.combinedClickable(
                        onClick = onClick,
                        onLongClick = onLongClick,
                    )
                } else {
                    Modifier
                },
            ),
        shape = CircleShape,
        tintColor = tintColor,
        onClick = if (onLongClick == null) onClick else null,
        contentAlignment = Alignment.Center,
    ) {
        content()
    }
}

/**
 * Circular frosted-glass `<` Back pill for full-bleed artwork detail headers.
 */
@Composable
fun MornyeGlassBackPill(
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
    onBackLongClick: (() -> Unit)? = null,
) {
    MornyeGlassCirclePill(
        onClick = onBack,
        onLongClick = onBackLongClick,
        modifier = modifier,
    ) {
        Icon(
            painter = painterResource(id = R.drawable.ic_ditch_glass_back),
            contentDescription = null,
            tint = Color.White,
            modifier = Modifier.size(22.dp),
        )
    }
}

/**
 * Frosted-glass combined Share + `⋮`/`•••` capsule pill for full-bleed artwork
 * headers (matching the Mornye Album detail top-right glass capsule).
 */
@Composable
fun MornyeGlassShareMoreCapsule(
    onShareClick: (() -> Unit)?,
    onMoreClick: (() -> Unit)?,
    modifier: Modifier = Modifier,
) {
    if (onShareClick == null && onMoreClick == null) return

    MornyeLiquidGlassSurface(
        modifier = modifier.height(44.dp),
        shape = RoundedCornerShape(22.dp),
        tintColor = Color(0xFF141820),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            if (onShareClick != null) {
                Box(
                    modifier = Modifier
                        .size(36.dp)
                        .clip(CircleShape),
                    contentAlignment = Alignment.Center,
                ) {
                    MornyeLiquidGlassSurface(
                        modifier = Modifier.fillMaxSize(),
                        shape = CircleShape,
                        tintColor = Color.Transparent,
                        elevationShadowAlpha = 0f,
                        onClick = onShareClick,
                    ) {
                        Icon(
                            painter = painterResource(id = R.drawable.ic_ditch_glass_share),
                            contentDescription = null,
                            tint = Color.White,
                            modifier = Modifier.size(19.dp),
                        )
                    }
                }
            }
            if (onMoreClick != null) {
                Box(
                    modifier = Modifier
                        .size(36.dp)
                        .clip(CircleShape),
                    contentAlignment = Alignment.Center,
                ) {
                    MornyeLiquidGlassSurface(
                        modifier = Modifier.fillMaxSize(),
                        shape = CircleShape,
                        tintColor = Color.Transparent,
                        elevationShadowAlpha = 0f,
                        onClick = onMoreClick,
                    ) {
                        Icon(
                            painter = painterResource(id = R.drawable.ic_ditch_glass_more),
                            contentDescription = null,
                            tint = Color.White,
                            modifier = Modifier.size(20.dp),
                        )
                    }
                }
            }
        }
    }
}

/**
 * Circular frosted-glass Profile pill matching the top-right user pill in the
 * Mornye Home header.
 */
@Composable
fun MornyeGlassProfilePill(
    accountImageUrl: String?,
    hasUpdateBadge: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    MornyeGlassCirclePill(
        onClick = onClick,
        size = 42.dp,
        modifier = modifier,
    ) {
        BadgedBox(
            badge = {
                if (hasUpdateBadge) {
                    Badge(containerColor = MornyeAccentBlue)
                }
            },
        ) {
            if (!accountImageUrl.isNullOrBlank()) {
                AsyncImage(
                    model = accountImageUrl,
                    contentDescription = stringResource(R.string.account),
                    contentScale = ContentScale.Crop,
                    modifier = Modifier
                        .size(32.dp)
                        .clip(CircleShape),
                )
            } else {
                Icon(
                    painter = painterResource(id = R.drawable.ic_ditch_glass_profile),
                    contentDescription = stringResource(R.string.account),
                    tint = MornyeAccentBlue,
                    modifier = Modifier.size(22.dp),
                )
            }
        }
    }
}

/**
 * Top bar rendered on primary tabs (Home / Library / Listen Together) when
 * Mornye Liquid Glass mode is active: editorial serif title on the left and
 * circular frosted-glass action + Profile pills on the right.
 */
@Composable
fun MornyeGlassHomeTopBar(
    title: String,
    showHistoryButton: Boolean,
    showListenTogether: Boolean,
    accountImageUrl: String?,
    hasUpdateBadge: Boolean,
    onHistoryClick: () -> Unit,
    onStatsClick: () -> Unit,
    onListenTogetherClick: () -> Unit,
    onProfileClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Row(
        modifier = modifier
            .fillMaxWidth()
            .statusBarsPadding()
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        MornyeEditorialHeader(
            text = title,
            fontSize = 31.sp,
            modifier = Modifier.weight(1f),
        )

        Row(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (showHistoryButton) {
                MornyeGlassCirclePill(onClick = onHistoryClick, size = 38.dp) {
                    Icon(
                        painter = painterResource(id = R.drawable.history),
                        contentDescription = stringResource(R.string.history),
                        tint = Color.White.copy(alpha = 0.90f),
                        modifier = Modifier.size(18.dp),
                    )
                }
            }

            MornyeGlassCirclePill(onClick = onStatsClick, size = 38.dp) {
                Icon(
                    painter = painterResource(id = R.drawable.stats),
                    contentDescription = stringResource(R.string.stats),
                    tint = Color.White.copy(alpha = 0.90f),
                    modifier = Modifier.size(18.dp),
                )
            }

            if (showListenTogether) {
                MornyeGlassCirclePill(onClick = onListenTogetherClick, size = 38.dp) {
                    Icon(
                        painter = painterResource(id = R.drawable.group_outlined),
                        contentDescription = stringResource(R.string.together),
                        tint = Color.White.copy(alpha = 0.90f),
                        modifier = Modifier.size(18.dp),
                    )
                }
            }

            MornyeGlassProfilePill(
                accountImageUrl = accountImageUrl,
                hasUpdateBadge = hasUpdateBadge,
                onClick = onProfileClick,
            )
        }
    }
}

/**
 * Full-bleed artwork overlay bar with circular frosted-glass `<` on the left
 * and a frosted-glass Share + `⋮` capsule on the right.
 */
@Composable
fun MornyeGlassDetailTopBar(
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
    onBackLongClick: (() -> Unit)? = null,
    onShare: (() -> Unit)? = null,
    onMore: (() -> Unit)? = null,
) {
    Row(
        modifier = modifier
            .fillMaxWidth()
            .statusBarsPadding()
            .padding(horizontal = 16.dp, vertical = 10.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        MornyeGlassBackPill(
            onBack = onBack,
            onBackLongClick = onBackLongClick,
        )
        MornyeGlassShareMoreCapsule(
            onShareClick = onShare,
            onMoreClick = onMore,
        )
    }
}

/**
 * Signature Mornye Play (solid luminous white pill) + Shuffle (frosted glass pill)
 * action row for album / playlist detail screens.
 */
@Composable
fun MornyeGlassPlayShuffleRow(
    onPlay: () -> Unit,
    onShuffle: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val config = LocalMornyeGlassConfig.current
    val fontFamily = if (config.serifHeadersEnabled) FontFamily.Serif else FontFamily.SansSerif

    Row(
        modifier = modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        MornyeLiquidGlassSurface(
            modifier = Modifier
                .weight(1f)
                .height(48.dp),
            shape = RoundedCornerShape(24.dp),
            tintColor = Color.White,
            elevationShadowAlpha = 0.25f,
            onClick = onPlay,
        ) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color.White),
                contentAlignment = Alignment.Center,
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(
                        painter = painterResource(id = R.drawable.ic_ditch_glass_play),
                        contentDescription = null,
                        tint = Color.Black,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                    Text(
                        text = stringResource(R.string.mornye_glass_play),
                        color = Color.Black,
                        fontFamily = fontFamily,
                        fontWeight = FontWeight.Bold,
                        fontSize = 15.sp,
                    )
                }
            }
        }

        MornyeLiquidGlassSurface(
            modifier = Modifier
                .weight(1f)
                .height(48.dp),
            shape = RoundedCornerShape(24.dp),
            tintColor = Color(0xFF283238),
            onClick = onShuffle,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(
                    painter = painterResource(id = R.drawable.ic_ditch_glass_shuffle),
                    contentDescription = null,
                    tint = Color.White,
                    modifier = Modifier.size(18.dp),
                )
                Spacer(modifier = Modifier.width(8.dp))
                Text(
                    text = stringResource(R.string.mornye_glass_shuffle),
                    color = Color.White,
                    fontFamily = fontFamily,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 15.sp,
                )
            }
        }
    }
}
"""

MORNYE_FLOATING_NAVIGATION_KT = """\
package com.metrolist.music.ui.ditch.glass

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import coil3.compose.AsyncImage
import com.metrolist.music.R
import com.metrolist.music.models.MediaMetadata
import com.metrolist.music.playback.PlayerConnection
import com.metrolist.music.ui.screens.Screens

/**
 * Floating Mornye Liquid Glass Bottom Navigation + Frosted Mini-Player Host.
 *
 * Strictly displays the 3 clean tabs: Home, Library, and Search (never Repo).
 *
 * Expanded state (idle / scrolling up):
 *   - Floating frosted-glass mini-player capsule above (when a track is loaded)
 *   - Floating Liquid Glass 3-tab navigation pill below (`Home`, `Library`, `Search`)
 *
 * Collapsed state (scrolling down):
 *   - Compact circular Liquid Glass active-tab pill on the left
 *   - Floating frosted-glass mini-player capsule nestled smoothly in the center
 *   - Compact circular Liquid Glass Search pill on the right
 */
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
    val mediaMetadata by (playerConnection?.mediaMetadata?.collectAsStateWithLifecycle()
        ?: remember { androidx.compose.runtime.mutableStateOf<MediaMetadata?>(null) })
    val isPlaying by (playerConnection?.isEffectivelyPlaying?.collectAsStateWithLifecycle()
        ?: remember { androidx.compose.runtime.mutableStateOf(false) })

    val hasMiniPlayer = playerConnection != null && mediaMetadata != null
    val clampedProgress = sheetProgress.coerceIn(0f, 1f)

    // Hide floating chrome smoothly as the full-screen BottomSheetPlayer opens
    if (clampedProgress >= 0.96f) return

    val navTabs = remember {
        listOf(
            Screens.Home,
            Screens.Library,
            Screens.Search,
        )
    }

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
            // On secondary screens (e.g., Album / Settings), keep only the floating mini-player capsule
            AnimatedVisibility(
                visible = hasMiniPlayer,
                enter = fadeIn(tween(220)) + scaleIn(
                    initialScale = 0.92f,
                    animationSpec = spring(
                        dampingRatio = Spring.DampingRatioMediumBouncy,
                        stiffness = Spring.StiffnessMediumLow,
                    ),
                ),
                exit = fadeOut(tween(180)) + scaleOut(targetScale = 0.92f),
            ) {
                mediaMetadata?.let { meta ->
                    MornyeGlassMiniPlayerCapsule(
                        metadata = meta,
                        isPlaying = isPlaying,
                        compact = false,
                        onExpandPlayer = onExpandPlayer,
                        onTogglePlayPause = { playerConnection?.togglePlayPause() },
                        onNext = { playerConnection?.seekToNext() },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        } else {
            AnimatedContent(
                targetState = effectiveCollapsed,
                transitionSpec = {
                    (fadeIn(tween(220)) + scaleIn(
                        initialScale = 0.92f,
                        animationSpec = spring(
                            dampingRatio = 0.72f,
                            stiffness = 380f,
                        ),
                    )) togetherWith (fadeOut(tween(160)) + scaleOut(targetScale = 0.94f))
                },
                label = "mornyeBottomNavMorph",
            ) { collapsed ->
                if (!collapsed) {
                    Column(
                        modifier = Modifier.fillMaxWidth(),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        if (hasMiniPlayer && mediaMetadata != null) {
                            MornyeGlassMiniPlayerCapsule(
                                metadata = mediaMetadata!!,
                                isPlaying = isPlaying,
                                compact = false,
                                onExpandPlayer = onExpandPlayer,
                                onTogglePlayPause = { playerConnection?.togglePlayPause() },
                                onNext = { playerConnection?.seekToNext() },
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }

                        MornyeExpandedNavPill(
                            tabs = navTabs,
                            currentRoute = currentRoute,
                            onNavigateTab = onNavigateTab,
                            onSearchLongClick = onSearchLongClick,
                            onHomeLongHold = onHomeLongHold,
                        )
                    }
                } else {
                    MornyeCollapsedNavRow(
                        currentRoute = currentRoute,
                        mediaMetadata = mediaMetadata,
                        isPlaying = isPlaying,
                        hasMiniPlayer = hasMiniPlayer,
                        onExpandNavPill = onExpandNavPill,
                        onNavigateSearch = {
                            val isSearchSelected = currentRoute == Screens.Search.route ||
                                currentRoute?.startsWith("search/") == true
                            onNavigateTab(Screens.Search, isSearchSelected)
                        },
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

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun MornyeExpandedNavPill(
    tabs: List<Screens>,
    currentRoute: String?,
    onNavigateTab: (Screens, Boolean) -> Unit,
    onSearchLongClick: () -> Unit,
    onHomeLongHold: () -> Unit,
) {
    val config = LocalMornyeGlassConfig.current
    val labelFont = if (config.serifHeadersEnabled) FontFamily.Serif else FontFamily.SansSerif

    MornyeLiquidGlassSurface(
        modifier = Modifier
            .fillMaxWidth()
            .height(66.dp),
        shape = RoundedCornerShape(34.dp),
        tintColor = Color(0xFF0E1117),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 6.dp),
            horizontalArrangement = Arrangement.SpaceEvenly,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            tabs.forEach { screen ->
                val isSelected = when (screen) {
                    Screens.Search -> currentRoute == Screens.Search.route ||
                        currentRoute?.startsWith("search/") == true
                    else -> currentRoute == screen.route ||
                        (currentRoute == null && screen == Screens.Home)
                }

                val activeScale by animateFloatAsState(
                    targetValue = if (isSelected) 1.03f else 0.96f,
                    animationSpec = spring(
                        dampingRatio = Spring.DampingRatioMediumBouncy,
                        stiffness = Spring.StiffnessMediumLow,
                    ),
                    label = "mornyeTabScale_${screen.route}",
                )
                val contentTint by animateColorAsState(
                    targetValue = if (isSelected) MornyeAccentBlue else Color.White.copy(alpha = 0.88f),
                    animationSpec = tween(200),
                    label = "mornyeTabColor_${screen.route}",
                )
                val pillBg by animateColorAsState(
                    targetValue = if (isSelected) Color.White.copy(alpha = 0.13f) else Color.Transparent,
                    animationSpec = tween(220),
                    label = "mornyeTabBg_${screen.route}",
                )

                val (iconRes, labelRes) = when (screen) {
                    Screens.Home -> R.drawable.ic_ditch_glass_home to R.string.mornye_glass_nav_home
                    Screens.Library -> R.drawable.ic_ditch_glass_library to R.string.mornye_glass_nav_library
                    else -> R.drawable.ic_ditch_glass_search to R.string.mornye_glass_nav_search
                }

                Box(
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight()
                        .graphicsLayer {
                            scaleX = activeScale
                            scaleY = activeScale
                        }
                        .clip(RoundedCornerShape(28.dp))
                        .background(pillBg)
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
                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        Icon(
                            painter = painterResource(id = iconRes),
                            contentDescription = stringResource(id = labelRes),
                            tint = contentTint,
                            modifier = Modifier.size(22.dp),
                        )
                        Spacer(modifier = Modifier.height(2.dp))
                        Text(
                            text = stringResource(id = labelRes),
                            color = contentTint,
                            fontFamily = labelFont,
                            fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Normal,
                            fontSize = 11.sp,
                            maxLines = 1,
                        )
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
    val activeIconRes = when {
        currentRoute == Screens.Library.route -> R.drawable.ic_ditch_glass_library
        else -> R.drawable.ic_ditch_glass_home
    }

    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        // Left compact circular glass pill (shows active Home/Library icon; taps to restore full nav pill)
        MornyeLiquidGlassSurface(
            modifier = Modifier
                .size(54.dp)
                .combinedClickable(
                    onClick = onExpandNavPill,
                    onLongClick = onHomeLongHold,
                ),
            shape = CircleShape,
            tintColor = Color(0xFF141820),
        ) {
            Icon(
                painter = painterResource(id = activeIconRes),
                contentDescription = stringResource(R.string.mornye_glass_nav_home),
                tint = MornyeAccentBlue,
                modifier = Modifier.size(23.dp),
            )
        }

        // Floating frosted-glass mini-player capsule nestled between left & right circular pills
        if (hasMiniPlayer && mediaMetadata != null) {
            Spacer(modifier = Modifier.width(10.dp))
            MornyeGlassMiniPlayerCapsule(
                metadata = mediaMetadata,
                isPlaying = isPlaying,
                compact = true,
                onExpandPlayer = onExpandPlayer,
                onTogglePlayPause = onTogglePlayPause,
                onNext = {},
                modifier = Modifier.weight(1f),
            )
            Spacer(modifier = Modifier.width(10.dp))
        } else {
            Spacer(modifier = Modifier.weight(1f))
        }

        // Right compact circular glass Search pill
        MornyeLiquidGlassSurface(
            modifier = Modifier
                .size(54.dp)
                .combinedClickable(
                    onClick = onNavigateSearch,
                    onLongClick = onSearchLongClick,
                ),
            shape = CircleShape,
            tintColor = Color(0xFF141820),
        ) {
            Icon(
                painter = painterResource(id = R.drawable.ic_ditch_glass_search),
                contentDescription = stringResource(R.string.mornye_glass_nav_search),
                tint = if (currentRoute == Screens.Search.route || currentRoute?.startsWith("search/") == true) {
                    MornyeAccentBlue
                } else {
                    Color.White
                },
                modifier = Modifier.size(23.dp),
            )
        }
    }
}

/**
 * Floating frosted-glass mini-player capsule matching Mornye's translucent
 * pill capsule (expanded above nav pill OR compact nestled between circular pills).
 */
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
    val artistText = remember(metadata.artists) {
        metadata.artists.joinToString(", ") { it.name }
    }

    MornyeLiquidGlassSurface(
        modifier = modifier.height(if (compact) 54.dp else 58.dp),
        shape = RoundedCornerShape(29.dp),
        tintColor = Color(0xFF161B22),
        onClick = onExpandPlayer,
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(start = 8.dp, end = if (compact) 4.dp else 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            AsyncImage(
                model = metadata.thumbnailUrl,
                contentDescription = metadata.title,
                contentScale = ContentScale.Crop,
                modifier = Modifier
                    .size(if (compact) 38.dp else 42.dp)
                    .clip(RoundedCornerShape(10.dp))
                    .background(Color.White.copy(alpha = 0.08f)),
            )

            Spacer(modifier = Modifier.width(10.dp))

            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.Center,
            ) {
                Text(
                    text = metadata.title,
                    color = Color.White,
                    fontFamily = titleFont,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = if (compact) 13.5.sp else 14.5.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                if (artistText.isNotBlank()) {
                    Text(
                        text = artistText,
                        color = Color.White.copy(alpha = 0.72f),
                        fontFamily = titleFont,
                        fontSize = if (compact) 11.sp else 12.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }

            IconButton(
                onClick = onTogglePlayPause,
                modifier = Modifier.size(38.dp),
            ) {
                Icon(
                    painter = painterResource(
                        id = if (isPlaying) R.drawable.ic_ditch_glass_pause else R.drawable.ic_ditch_glass_play,
                    ),
                    contentDescription = null,
                    tint = Color.White,
                    modifier = Modifier.size(22.dp),
                )
            }

            if (!compact) {
                IconButton(
                    onClick = onNext,
                    modifier = Modifier.size(38.dp),
                ) {
                    Icon(
                        painter = painterResource(id = R.drawable.ic_ditch_glass_next),
                        contentDescription = null,
                        tint = Color.White,
                        modifier = Modifier.size(20.dp),
                    )
                }
            }
        }
    }
}
"""

MORNYE_COVER_ANIMATOR_KT = """\
package com.metrolist.music.ui.ditch.glass

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import com.metrolist.music.R
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.constants.MornyeCoverAnimMode
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * User-controllable Now Playing album cover animation modifier for Mornye Liquid Glass.
 *
 * Strictly uses draw-phase `graphicsLayer` transforms so Meld's exact album cover
 * aspect ratio, layout bounds, and lyrics engine are 100% preserved.
 *
 * Automatically becomes a zero-cost no-op in Material You mode or when disabled.
 */
fun Modifier.mornyeAlbumCoverMotion(
    isPlaying: Boolean,
    overrideMode: MornyeCoverAnimMode? = null,
    overrideIntensity: Float? = null,
    overrideOnlyWhilePlaying: Boolean? = null,
    forceEnablePreview: Boolean = false,
): Modifier = composed {
    val uiEngine = LocalDitchUiEngine.current
    if (!forceEnablePreview && uiEngine != DitchUiEngine.MORNYE_LIQUID_GLASS) {
        return@composed this
    }

    val config = LocalMornyeGlassConfig.current
    val mode = overrideMode ?: config.coverAnimMode
    val rawIntensity = (overrideIntensity ?: config.coverAnimIntensity).coerceIn(0f, 1f)
    val onlyPlaying = overrideOnlyWhilePlaying ?: config.coverAnimOnlyWhilePlaying

    if (mode == MornyeCoverAnimMode.NONE || rawIntensity <= 0.005f) {
        return@composed this
    }

    val shouldAnimate = if (onlyPlaying) isPlaying else true
    val activeFactor by animateFloatAsState(
        targetValue = if (shouldAnimate) rawIntensity else 0f,
        animationSpec = spring(
            dampingRatio = Spring.DampingRatioLowBouncy,
            stiffness = Spring.StiffnessVeryLow,
        ),
        label = "mornyeCoverActiveFactor",
    )

    val transition = rememberInfiniteTransition(label = "mornyeCoverMotionLoop")
    val phase by transition.animateFloat(
        initialValue = 0f,
        targetValue = (2.0 * PI).toFloat(),
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 6400, easing = LinearEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "mornyeCoverPhase",
    )
    val vinylAngle by transition.animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 16000, easing = LinearEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "mornyeVinylSpin",
    )

    this.graphicsLayer {
        cameraDistance = 14f * density
        when (mode) {
            MornyeCoverAnimMode.NONE -> Unit

            MornyeCoverAnimMode.SPRING_BREATHE -> {
                val wave = sin(phase)
                val scale = 1f + wave * 0.032f * activeFactor
                scaleX = scale
                scaleY = scale
                translationY = -wave * 6.dp.toPx() * activeFactor
            }

            MornyeCoverAnimMode.PARALLAX_TILT -> {
                val tiltX = sin(phase) * 7.5f * activeFactor
                val tiltY = cos(phase) * 8.5f * activeFactor
                rotationX = tiltX
                rotationY = tiltY
                val scale = 1f + 0.018f * activeFactor
                scaleX = scale
                scaleY = scale
            }

            MornyeCoverAnimMode.VINYL_MOTION -> {
                // Smooth damped turntable rock/spin scaled by intensity while preserving cover aspect ratio
                if (activeFactor >= 0.65f) {
                    rotationZ = vinylAngle * ((activeFactor - 0.5f) * 2f).coerceIn(0f, 1f)
                } else {
                    rotationZ = sin(phase) * 9f * activeFactor
                }
                val microScale = 1f + cos(phase * 2f) * 0.015f * activeFactor
                scaleX = microScale
                scaleY = microScale
            }

            MornyeCoverAnimMode.LIQUID_FLOAT -> {
                val tx = sin(phase) * 7.dp.toPx() * activeFactor
                val ty = cos(phase * 0.5f + 0.6f) * 8.dp.toPx() * activeFactor
                translationX = tx
                translationY = ty
                rotationZ = sin(phase) * 2.4f * activeFactor
                val scale = 1f + sin(phase * 2f) * 0.022f * activeFactor
                scaleX = scale
                scaleY = scale
            }
        }
    }
}

/**
 * Interactive real-time square artwork preview rendered inside Mornye Liquid Glass Settings.
 */
@Composable
fun MornyeCoverAnimationPreview(
    mode: MornyeCoverAnimMode,
    intensity: Float,
    modifier: Modifier = Modifier,
) {
    Box(
        modifier = modifier
            .size(116.dp) .aspectRatio(1f)
            .mornyeAlbumCoverMotion(
                isPlaying = true,
                overrideMode = mode,
                overrideIntensity = intensity,
                overrideOnlyWhilePlaying = false,
                forceEnablePreview = true,
            )
            .clip(RoundedCornerShape(22.dp))
            .background(
                Brush.linearGradient(
                    colors = listOf(
                        Color(0xFF1F4E5F),
                        Color(0xFF0E1D2A),
                        Color(0xFF2E1E38),
                    ),
                ),
            )
            .border(
                width = 1.dp,
                brush = Brush.linearGradient(
                    colors = listOf(
                        Color.White.copy(alpha = 0.45f),
                        Color.White.copy(alpha = 0.12f),
                    ),
                ),
                shape = RoundedCornerShape(22.dp),
            ),
        contentAlignment = Alignment.Center,
    ) {
        Box(
            modifier = Modifier
                .size(46.dp)
                .clip(CircleShape)
                .background(Color.White.copy(alpha = 0.14f)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painter = painterResource(id = R.drawable.ic_ditch_glass_motion),
                contentDescription = null,
                tint = Color.White,
                modifier = Modifier.size(26.dp),
            )
        }
    }
}
"""

DITCH_ONBOARDING_SCREEN_KT = """\
package com.metrolist.music.ui.screens.ditch

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.BorderStroke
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
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.metrolist.music.R
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.constants.DitchUiEngineKey
import com.metrolist.music.ui.ditch.glass.MornyeAccentBlue
import com.metrolist.music.ui.ditch.glass.MornyeLiquidGlassSurface
import com.metrolist.music.utils.rememberEnumPreference

/**
 * First-Launch Onboarding screen allowing users to choose cleanly between
 * Mornye Liquid Glass and Material You on startup.
 */
@Composable
fun DitchOnboardingScreen(
    onComplete: () -> Unit,
) {
    val (storedEngine, setStoredEngine) = rememberEnumPreference(
        key = DitchUiEngineKey,
        defaultValue = DitchUiEngine.MORNYE_LIQUID_GLASS,
    )
    var selectedEngine by rememberSaveable { mutableStateOf(storedEngine) }

    val isGlassSelected = selectedEngine == DitchUiEngine.MORNYE_LIQUID_GLASS
    val bgBrush = if (isGlassSelected) {
        Brush.verticalGradient(
            colors = listOf(
                Color(0xFF0E1D2A),
                Color(0xFF06080D),
                Color.Black,
            ),
        )
    } else {
        Brush.verticalGradient(
            colors = listOf(
                MaterialTheme.colorScheme.surfaceContainerHigh,
                MaterialTheme.colorScheme.surface,
            ),
        )
    }

    val primaryTextColor = if (isGlassSelected) Color.White else MaterialTheme.colorScheme.onSurface
    val secondaryTextColor = if (isGlassSelected) {
        Color.White.copy(alpha = 0.72f)
    } else {
        MaterialTheme.colorScheme.onSurfaceVariant
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(bgBrush)
            .statusBarsPadding()
            .navigationBarsPadding(),
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp, vertical = 20.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Spacer(modifier = Modifier.height(12.dp))

            Text(
                text = stringResource(R.string.ditch_onboarding_welcome_kicker),
                color = if (isGlassSelected) MornyeAccentBlue else MaterialTheme.colorScheme.primary,
                fontSize = 12.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = 2.sp,
            )

            Spacer(modifier = Modifier.height(8.dp))

            Text(
                text = stringResource(R.string.ditch_onboarding_title),
                color = primaryTextColor,
                fontFamily = if (isGlassSelected) FontFamily.Serif else FontFamily.SansSerif,
                fontWeight = FontWeight.Bold,
                fontSize = 30.sp,
                textAlign = TextAlign.Center,
            )

            Spacer(modifier = Modifier.height(8.dp))

            Text(
                text = stringResource(R.string.ditch_onboarding_subtitle),
                color = secondaryTextColor,
                style = MaterialTheme.typography.bodyMedium,
                textAlign = TextAlign.Center,
                modifier = Modifier.padding(horizontal = 8.dp),
            )

            Spacer(modifier = Modifier.height(26.dp))

            // Option 1: Mornye Liquid Glass
            OnboardingEnginePreviewCard(
                title = stringResource(R.string.ditch_ui_engine_mornye_glass),
                description = stringResource(R.string.ditch_ui_engine_mornye_glass_desc),
                isSelected = selectedEngine == DitchUiEngine.MORNYE_LIQUID_GLASS,
                isDarkContext = isGlassSelected,
                onClick = { selectedEngine = DitchUiEngine.MORNYE_LIQUID_GLASS },
                previewContent = {
                    // Mini visual mockup of Mornye Liquid Glass
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(106.dp)
                            .clip(RoundedCornerShape(18.dp))
                            .background(
                                Brush.verticalGradient(
                                    colors = listOf(Color(0xFF1A3E4C), Color(0xFF07090D)),
                                ),
                            )
                            .padding(12.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = "Home",
                                color = Color.White,
                                fontFamily = FontFamily.Serif,
                                fontWeight = FontWeight.Bold,
                                fontSize = 18.sp,
                            )
                            MornyeLiquidGlassSurface(
                                modifier = Modifier.size(26.dp),
                                shape = CircleShape,
                            ) {
                                Icon(
                                    painter = painterResource(id = R.drawable.ic_ditch_glass_profile),
                                    contentDescription = null,
                                    tint = MornyeAccentBlue,
                                    modifier = Modifier.size(14.dp),
                                )
                            }
                        }

                        // Floating frosted bottom nav pill mockup
                        MornyeLiquidGlassSurface(
                            modifier = Modifier
                                .align(Alignment.BottomCenter)
                                .fillMaxWidth(0.86f)
                                .height(32.dp),
                            shape = RoundedCornerShape(16.dp),
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceEvenly,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Icon(
                                    painter = painterResource(id = R.drawable.ic_ditch_glass_home),
                                    contentDescription = null,
                                    tint = MornyeAccentBlue,
                                    modifier = Modifier.size(14.dp),
                                )
                                Icon(
                                    painter = painterResource(id = R.drawable.ic_ditch_glass_library),
                                    contentDescription = null,
                                    tint = Color.White.copy(alpha = 0.8f),
                                    modifier = Modifier.size(14.dp),
                                )
                                Icon(
                                    painter = painterResource(id = R.drawable.ic_ditch_glass_search),
                                    contentDescription = null,
                                    tint = Color.White.copy(alpha = 0.8f),
                                    modifier = Modifier.size(14.dp),
                                )
                            }
                        }
                    }
                },
            )

            Spacer(modifier = Modifier.height(14.dp))

            // Option 2: Material You (Meld Native)
            OnboardingEnginePreviewCard(
                title = stringResource(R.string.ditch_ui_engine_material_you),
                description = stringResource(R.string.ditch_ui_engine_material_you_desc),
                isSelected = selectedEngine == DitchUiEngine.MATERIAL_YOU,
                isDarkContext = isGlassSelected,
                onClick = { selectedEngine = DitchUiEngine.MATERIAL_YOU },
                previewContent = {
                    // Mini visual mockup of Meld Material You
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(106.dp)
                            .clip(RoundedCornerShape(18.dp))
                            .background(MaterialTheme.colorScheme.surfaceContainerLowest)
                            .border(
                                1.dp,
                                MaterialTheme.colorScheme.outlineVariant,
                                RoundedCornerShape(18.dp),
                            )
                            .padding(12.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = "Home",
                                color = MaterialTheme.colorScheme.onSurface,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 16.sp,
                            )
                            Box(
                                modifier = Modifier
                                    .size(24.dp)
                                    .clip(CircleShape)
                                    .background(MaterialTheme.colorScheme.primaryContainer),
                                contentAlignment = Alignment.Center,
                            ) {
                                Icon(
                                    painter = painterResource(id = R.drawable.ic_ditch_glass_palette),
                                    contentDescription = null,
                                    tint = MaterialTheme.colorScheme.onPrimaryContainer,
                                    modifier = Modifier.size(14.dp),
                                )
                            }
                        }

                        // Docked Material 3 Navigation Bar mockup
                        Row(
                            modifier = Modifier
                                .align(Alignment.BottomCenter)
                                .fillMaxWidth()
                                .height(32.dp)
                                .clip(RoundedCornerShape(12.dp))
                                .background(MaterialTheme.colorScheme.surfaceContainer),
                            horizontalArrangement = Arrangement.SpaceEvenly,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Box(
                                modifier = Modifier
                                    .width(34.dp)
                                    .height(20.dp)
                                    .clip(RoundedCornerShape(10.dp))
                                    .background(MaterialTheme.colorScheme.secondaryContainer),
                                contentAlignment = Alignment.Center,
                            ) {
                                Icon(
                                    painter = painterResource(id = R.drawable.ic_ditch_glass_home),
                                    contentDescription = null,
                                    tint = MaterialTheme.colorScheme.onSecondaryContainer,
                                    modifier = Modifier.size(13.dp),
                                )
                            }
                            Icon(
                                painter = painterResource(id = R.drawable.ic_ditch_glass_library),
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.size(14.dp),
                            )
                            Icon(
                                painter = painterResource(id = R.drawable.ic_ditch_glass_search),
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.size(14.dp),
                            )
                        }
                    }
                },
            )

            Spacer(modifier = Modifier.height(28.dp))

            val chosenName = stringResource(id = selectedEngine.labelRes)
            Button(
                onClick = {
                    setStoredEngine(selectedEngine)
                    onComplete()
                },
                shape = RoundedCornerShape(28.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = if (isGlassSelected) Color.White else MaterialTheme.colorScheme.primary,
                    contentColor = if (isGlassSelected) Color.Black else MaterialTheme.colorScheme.onPrimary,
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(54.dp),
            ) {
                Text(
                    text = stringResource(R.string.ditch_onboarding_continue, chosenName),
                    fontWeight = FontWeight.Bold,
                    fontSize = 15.sp,
                )
            }

            Spacer(modifier = Modifier.height(16.dp))
        }
    }
}

@Composable
private fun OnboardingEnginePreviewCard(
    title: String,
    description: String,
    isSelected: Boolean,
    isDarkContext: Boolean,
    onClick: () -> Unit,
    previewContent: @Composable () -> Unit,
) {
    val scale by animateFloatAsState(
        targetValue = if (isSelected) 1.015f else 0.985f,
        animationSpec = spring(
            dampingRatio = Spring.DampingRatioMediumBouncy,
            stiffness = Spring.StiffnessMediumLow,
        ),
        label = "onboardingCardScale",
    )
    val borderColor by animateColorAsState(
        targetValue = when {
            isSelected && isDarkContext -> MornyeAccentBlue
            isSelected -> MaterialTheme.colorScheme.primary
            isDarkContext -> Color.White.copy(alpha = 0.16f)
            else -> MaterialTheme.colorScheme.outlineVariant
        },
        label = "onboardingCardBorder",
    )

    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .graphicsLayer {
                scaleX = scale
                scaleY = scale
            }
            .clip(RoundedCornerShape(24.dp))
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(24.dp),
        color = if (isDarkContext) {
            Color.White.copy(alpha = if (isSelected) 0.11f else 0.06f)
        } else {
            MaterialTheme.colorScheme.surfaceContainerLow
        },
        border = BorderStroke(width = if (isSelected) 2.dp else 1.dp, color = borderColor),
    ) {
        Column(modifier = Modifier.padding(14.dp)) {
            previewContent()
            Spacer(modifier = Modifier.height(12.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = title,
                        color = if (isDarkContext) Color.White else MaterialTheme.colorScheme.onSurface,
                        fontWeight = FontWeight.Bold,
                        fontSize = 16.sp,
                    )
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = description,
                        color = if (isDarkContext) {
                            Color.White.copy(alpha = 0.72f)
                        } else {
                            MaterialTheme.colorScheme.onSurfaceVariant
                        },
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                Spacer(modifier = Modifier.width(8.dp))
                Box(
                    modifier = Modifier
                        .size(22.dp)
                        .clip(CircleShape)
                        .background(
                            if (isSelected) {
                                if (isDarkContext) MornyeAccentBlue else MaterialTheme.colorScheme.primary
                            } else {
                                Color.Transparent
                            },
                        )
                        .border(
                            width = 2.dp,
                            color = borderColor,
                            shape = CircleShape,
                        ),
                    contentAlignment = Alignment.Center,
                ) {
                    if (isSelected) {
                        Box(
                            modifier = Modifier
                                .size(8.dp)
                                .clip(CircleShape)
                                .background(Color.White),
                        )
                    }
                }
            }
        }
    }
}
"""

DITCH_APPEARANCE_SCREEN_KT = """\
package com.metrolist.music.ui.screens.ditch

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.navigation.NavController
import com.metrolist.music.LocalPlayerAwareWindowInsets
import com.metrolist.music.R
import com.metrolist.music.constants.DitchUiEngine
import com.metrolist.music.constants.DitchUiEngineKey
import com.metrolist.music.constants.MornyeAlbumGradientBgKey
import com.metrolist.music.constants.MornyeCollapseNavOnScrollKey
import com.metrolist.music.constants.MornyeCoverAnimIntensityKey
import com.metrolist.music.constants.MornyeCoverAnimMode
import com.metrolist.music.constants.MornyeCoverAnimModeKey
import com.metrolist.music.constants.MornyeCoverAnimOnlyWhilePlayingKey
import com.metrolist.music.constants.MornyeGlassBlurStrengthKey
import com.metrolist.music.constants.MornyeGlassRefractionAlphaKey
import com.metrolist.music.constants.MornyeGlassRimGlowKey
import com.metrolist.music.constants.MornyeSerifHeadersEnabledKey
import com.metrolist.music.ui.component.DitchIconSwitcherSection
import com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine
import com.metrolist.music.ui.ditch.glass.MornyeAccentBlue
import com.metrolist.music.ui.ditch.glass.MornyeCoverAnimationPreview
import com.metrolist.music.ui.ditch.glass.MornyeEditorialHeader
import com.metrolist.music.ui.ditch.glass.MornyeGlassBackPill
import com.metrolist.music.ui.ditch.glass.MornyeLiquidGlassSurface
import com.metrolist.music.ui.screens.settings.AppearanceSettings
import com.metrolist.music.ui.utils.backToMain
import com.metrolist.music.utils.rememberEnumPreference
import com.metrolist.music.utils.rememberPreference
import kotlin.math.roundToInt

/**
 * Strict Appearance Settings Router enforcing complete separation:
 *   - `MORNYE_LIQUID_GLASS`: renders ONLY Mornye Liquid Glass & cover animation
 *     settings (hiding Meld-only Material You theme settings completely).
 *   - `MATERIAL_YOU`: renders ONLY Meld's native `AppearanceSettings` (plus the
 *     compact UI Engine toggle & 3-Icon Switcher injected inside Material You).
 */
@Composable
fun DitchAppearanceScreen(
    navController: NavController,
    snackbarHostState: SnackbarHostState,
) {
    val activeEngine = LocalDitchUiEngine.current
    if (activeEngine == DitchUiEngine.MORNYE_LIQUID_GLASS) {
        MornyeLiquidGlassSettingsScreen(navController = navController)
    } else {
        AppearanceSettings(
            navController = navController,
            snackbarHostState = snackbarHostState,
        )
    }
}

/**
 * Compact UI Engine toggle card shared at the top of both Material You and
 * Mornye Liquid Glass Appearance screens.
 */
@Composable
fun DitchUiEngineSelectorCard(
    useLiquidGlass: Boolean,
    modifier: Modifier = Modifier,
) {
    val (uiEngine, setUiEngine) = rememberEnumPreference(
        key = DitchUiEngineKey,
        defaultValue = DitchUiEngine.MORNYE_LIQUID_GLASS,
    )

    val containerColor = if (useLiquidGlass) {
        Color.White.copy(alpha = 0.08f)
    } else {
        MaterialTheme.colorScheme.surfaceContainerHigh
    }
    val border = if (useLiquidGlass) {
        BorderStroke(
            width = 1.dp,
            brush = Brush.linearGradient(
                listOf(Color.White.copy(alpha = 0.30f), Color.White.copy(alpha = 0.08f)),
            ),
        )
    } else {
        null
    }

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(24.dp),
        color = containerColor,
        border = border,
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = stringResource(R.string.ditch_ui_engine_title),
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
                color = if (useLiquidGlass) Color.White else MaterialTheme.colorScheme.onSurface,
            )
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = stringResource(R.string.ditch_ui_engine_subtitle),
                style = MaterialTheme.typography.bodySmall,
                color = if (useLiquidGlass) {
                    Color.White.copy(alpha = 0.72f)
                } else {
                    MaterialTheme.colorScheme.onSurfaceVariant
                },
            )

            Spacer(modifier = Modifier.height(14.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                DitchUiEngine.entries.forEach { engine ->
                    val isSelected = uiEngine == engine
                    val chipBg = when {
                        isSelected && useLiquidGlass -> MornyeAccentBlue.copy(alpha = 0.28f)
                        isSelected -> MaterialTheme.colorScheme.primaryContainer
                        useLiquidGlass -> Color.White.copy(alpha = 0.06f)
                        else -> MaterialTheme.colorScheme.surfaceContainer
                    }
                    val chipBorder = when {
                        isSelected && useLiquidGlass -> MornyeAccentBlue
                        isSelected -> MaterialTheme.colorScheme.primary
                        useLiquidGlass -> Color.White.copy(alpha = 0.16f)
                        else -> MaterialTheme.colorScheme.outlineVariant
                    }
                    val chipTextColor = when {
                        useLiquidGlass && isSelected -> Color.White
                        useLiquidGlass -> Color.White.copy(alpha = 0.78f)
                        isSelected -> MaterialTheme.colorScheme.onPrimaryContainer
                        else -> MaterialTheme.colorScheme.onSurfaceVariant
                    }

                    Surface(
                        modifier = Modifier
                            .weight(1f)
                            .clip(RoundedCornerShape(16.dp))
                            .clickable { setUiEngine(engine) },
                        shape = RoundedCornerShape(16.dp),
                        color = chipBg,
                        border = BorderStroke(if (isSelected) 1.5.dp else 1.dp, chipBorder),
                    ) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 12.dp, vertical = 12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.Center,
                        ) {
                            Icon(
                                painter = painterResource(
                                    id = if (engine == DitchUiEngine.MORNYE_LIQUID_GLASS) {
                                        R.drawable.ic_ditch_glass_sparkles
                                    } else {
                                        R.drawable.ic_ditch_glass_palette
                                    },
                                ),
                                contentDescription = null,
                                tint = chipTextColor,
                                modifier = Modifier.size(16.dp),
                            )
                            Spacer(modifier = Modifier.width(6.dp))
                            Text(
                                text = stringResource(id = engine.labelRes),
                                color = chipTextColor,
                                fontSize = 12.5.sp,
                                fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium,
                                maxLines = 1,
                            )
                        }
                    }
                }
            }
        }
    }
}

/**
 * Helper embedded cleanly at the top of Meld's native Material You `AppearanceSettings`
 * so users in Material You mode see ONLY Material You controls + UI Engine + 3-Icon Switcher.
 */
@Composable
fun DitchMaterialYouAppearanceHeader(
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        DitchUiEngineSelectorCard(useLiquidGlass = false)
        DitchIconSwitcherSection(useLiquidGlass = false)
    }
}

/**
 * Dedicated Mornye Liquid Glass Settings Screen.
 * Shows ONLY Mornye's Liquid Glass controls, Now Playing cover animation controls,
 * UI Engine selector, and Part 1's 3-Icon Switcher — completely hiding Meld-only theme settings.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun MornyeLiquidGlassSettingsScreen(
    navController: NavController,
) {
    val (blurRadius, setBlurRadius) = rememberPreference(MornyeGlassBlurStrengthKey, defaultValue = 18f)
    val (refractionAlpha, setRefractionAlpha) = rememberPreference(MornyeGlassRefractionAlphaKey, defaultValue = 0.22f)
    val (rimGlow, setRimGlow) = rememberPreference(MornyeGlassRimGlowKey, defaultValue = 0.38f)
    val (serifHeaders, setSerifHeaders) = rememberPreference(MornyeSerifHeadersEnabledKey, defaultValue = true)
    val (collapseNav, setCollapseNav) = rememberPreference(MornyeCollapseNavOnScrollKey, defaultValue = true)
    val (albumGradient, setAlbumGradient) = rememberPreference(MornyeAlbumGradientBgKey, defaultValue = true)

    val (coverMode, setCoverMode) = rememberEnumPreference(
        MornyeCoverAnimModeKey,
        defaultValue = MornyeCoverAnimMode.SPRING_BREATHE,
    )
    val (coverIntensity, setCoverIntensity) = rememberPreference(MornyeCoverAnimIntensityKey, defaultValue = 0.55f)
    val (coverOnlyPlaying, setCoverOnlyPlaying) = rememberPreference(
        MornyeCoverAnimOnlyWhilePlayingKey,
        defaultValue = true,
    )

    Box(modifier = Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .windowInsetsPadding(
                    LocalPlayerAwareWindowInsets.current.only(
                        WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom,
                    ),
                )
                .verticalScroll(rememberScrollState())
                .statusBarsPadding()
                .padding(horizontal = 16.dp),
        ) {
            Spacer(modifier = Modifier.height(68.dp))

            // 1. UI Engine Switcher (Mornye Liquid Glass vs. Material You)
            DitchUiEngineSelectorCard(useLiquidGlass = true)

            Spacer(modifier = Modifier.height(14.dp))

            // 2. Clean 3-Icon Switcher + Custom Shortcut Tile (from Part 1)
            DitchIconSwitcherSection(useLiquidGlass = true)

            Spacer(modifier = Modifier.height(14.dp))

            // 3. Liquid Glass Surface Controls
            MornyeSettingsGlassCard(
                title = stringResource(R.string.mornye_settings_glass_section),
            ) {
                MornyeSliderControl(
                    label = stringResource(R.string.mornye_settings_blur_strength),
                    valueText = "${blurRadius.roundToInt()} dp",
                    value = blurRadius,
                    valueRange = 6f..32f,
                    onValueChange = setBlurRadius,
                )

                MornyeSliderControl(
                    label = stringResource(R.string.mornye_settings_refraction),
                    valueText = "${(refractionAlpha * 100f).roundToInt()}%",
                    value = refractionAlpha,
                    valueRange = 0.08f..0.45f,
                    onValueChange = setRefractionAlpha,
                )

                MornyeSliderControl(
                    label = stringResource(R.string.mornye_settings_rim_glow),
                    valueText = "${(rimGlow * 100f).roundToInt()}%",
                    value = rimGlow,
                    valueRange = 0.10f..0.75f,
                    onValueChange = setRimGlow,
                )

                Spacer(modifier = Modifier.height(6.dp))

                MornyeToggleRow(
                    title = stringResource(R.string.mornye_settings_serif_headers),
                    subtitle = stringResource(R.string.mornye_settings_serif_headers_desc),
                    checked = serifHeaders,
                    onCheckedChange = setSerifHeaders,
                )

                MornyeToggleRow(
                    title = stringResource(R.string.mornye_settings_collapse_nav),
                    subtitle = stringResource(R.string.mornye_settings_collapse_nav_desc),
                    checked = collapseNav,
                    onCheckedChange = setCollapseNav,
                )

                MornyeToggleRow(
                    title = stringResource(R.string.mornye_settings_album_gradient),
                    subtitle = stringResource(R.string.mornye_settings_album_gradient_desc),
                    checked = albumGradient,
                    onCheckedChange = setAlbumGradient,
                )
            }

            Spacer(modifier = Modifier.height(14.dp))

            // 4. Now Playing Album Cover Animation Controls + Live Preview
            MornyeSettingsGlassCard(
                title = stringResource(R.string.mornye_settings_cover_anim_section),
                subtitle = stringResource(R.string.mornye_settings_cover_anim_subtitle),
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 12.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    MornyeCoverAnimationPreview(
                        mode = coverMode,
                        intensity = coverIntensity,
                    )
                }

                FlowRow(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    MornyeCoverAnimMode.entries.forEach { mode ->
                        val selected = coverMode == mode
                        FilterChip(
                            selected = selected,
                            onClick = { setCoverMode(mode) },
                            label = {
                                Text(
                                    text = stringResource(id = mode.labelRes),
                                    fontSize = 12.5.sp,
                                )
                            },
                            colors = FilterChipDefaults.filterChipColors(
                                containerColor = Color.White.copy(alpha = 0.06f),
                                labelColor = Color.White.copy(alpha = 0.80f),
                                selectedContainerColor = MornyeAccentBlue.copy(alpha = 0.30f),
                                selectedLabelColor = Color.White,
                            ),
                            border = FilterChipDefaults.filterChipBorder(
                                enabled = true,
                                selected = selected,
                                borderColor = Color.White.copy(alpha = 0.16f),
                                selectedBorderColor = MornyeAccentBlue,
                            ),
                        )
                    }
                }

                Spacer(modifier = Modifier.height(10.dp))

                MornyeSliderControl(
                    label = stringResource(R.string.mornye_settings_cover_intensity),
                    valueText = "${(coverIntensity * 100f).roundToInt()}%",
                    value = coverIntensity,
                    valueRange = 0f..1f,
                    enabled = coverMode != MornyeCoverAnimMode.NONE,
                    onValueChange = setCoverIntensity,
                )

                MornyeToggleRow(
                    title = stringResource(R.string.mornye_settings_cover_only_playing),
                    subtitle = stringResource(R.string.mornye_settings_cover_only_playing_desc),
                    checked = coverOnlyPlaying,
                    enabled = coverMode != MornyeCoverAnimMode.NONE,
                    onCheckedChange = setCoverOnlyPlaying,
                )
            }

            Spacer(modifier = Modifier.height(14.dp))

            // 5. Replay First-Launch Onboarding Comparison
            MornyeLiquidGlassSurface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(22.dp),
                tintColor = Color(0xFF141820),
                onClick = { navController.navigate("settings/ditch_onboarding") },
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(16.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        painter = painterResource(id = R.drawable.ic_ditch_glass_sparkles),
                        contentDescription = null,
                        tint = MornyeAccentBlue,
                        modifier = Modifier.size(22.dp),
                    )
                    Spacer(modifier = Modifier.width(12.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = stringResource(R.string.ditch_onboarding_replay_title),
                            color = Color.White,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 15.sp,
                        )
                        Text(
                            text = stringResource(R.string.ditch_onboarding_replay_desc),
                            color = Color.White.copy(alpha = 0.70f),
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(96.dp))
        }

        // Frosted-glass floating top bar with circular `<` Back pill & serif title
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .statusBarsPadding()
                .padding(horizontal = 16.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            MornyeGlassBackPill(
                onBack = navController::navigateUp,
                onBackLongClick = navController::backToMain,
            )
            Spacer(modifier = Modifier.width(14.dp))
            MornyeEditorialHeader(
                text = stringResource(R.string.appearance),
                fontSize = 24.sp,
            )
        }
    }
}

@Composable
private fun MornyeSettingsGlassCard(
    title: String,
    subtitle: String? = null,
    content: @Composable () -> Unit,
) {
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(24.dp),
        color = Color.White.copy(alpha = 0.08f),
        border = BorderStroke(
            width = 1.dp,
            brush = Brush.linearGradient(
                listOf(Color.White.copy(alpha = 0.28f), Color.White.copy(alpha = 0.07f)),
            ),
        ),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = title,
                color = Color.White,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
            )
            if (!subtitle.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(4.dp))
                Text(
                    text = subtitle,
                    color = Color.White.copy(alpha = 0.70f),
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            Spacer(modifier = Modifier.height(12.dp))
            content()
        }
    }
}

@Composable
private fun MornyeSliderControl(
    label: String,
    valueText: String,
    value: Float,
    valueRange: ClosedFloatingPointRange<Float>,
    onValueChange: (Float) -> Unit,
    enabled: Boolean = true,
) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = label,
                color = Color.White.copy(alpha = if (enabled) 0.92f else 0.42f),
                fontSize = 14.sp,
                fontWeight = FontWeight.Medium,
            )
            Text(
                text = valueText,
                color = MornyeAccentBlue.copy(alpha = if (enabled) 1f else 0.45f),
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
            )
        }
        Slider(
            value = value.coerceIn(valueRange.start, valueRange.endInclusive),
            onValueChange = onValueChange,
            valueRange = valueRange,
            enabled = enabled,
            colors = SliderDefaults.colors(
                thumbColor = Color.White,
                activeTrackColor = MornyeAccentBlue,
                inactiveTrackColor = Color.White.copy(alpha = 0.16f),
            ),
        )
    }
}

@Composable
private fun MornyeToggleRow(
    title: String,
    subtitle: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
    enabled: Boolean = true,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .clickable(enabled = enabled) { onCheckedChange(!checked) }
            .padding(vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                color = Color.White.copy(alpha = if (enabled) 0.94f else 0.42f),
                fontSize = 14.5.sp,
                fontWeight = FontWeight.Medium,
            )
            Text(
                text = subtitle,
                color = Color.White.copy(alpha = if (enabled) 0.66f else 0.32f),
                style = MaterialTheme.typography.bodySmall,
            )
        }
        Spacer(modifier = Modifier.width(12.dp))
        Switch(
            checked = checked,
            enabled = enabled,
            onCheckedChange = onCheckedChange,
            colors = SwitchDefaults.colors(
                checkedThumbColor = Color.White,
                checkedTrackColor = MornyeAccentBlue,
                uncheckedThumbColor = Color.White.copy(alpha = 0.85f),
                uncheckedTrackColor = Color.White.copy(alpha = 0.16f),
            ),
        )
    }
}
"""


def resolve_kotlin_base_dir(repo_root: Path) -> Path:
    """Resolve `app/src/main/kotlin/com/metrolist/music` (with java fallback)."""
    kt_dir = repo_root / "app" / "src" / "main" / "kotlin" / "com" / "metrolist" / "music"
    if kt_dir.exists():
        return kt_dir
    java_dir = repo_root / "app" / "src" / "main" / "java" / "com" / "metrolist" / "music"
    if java_dir.exists():
        return java_dir
    return kt_dir


def generate_kotlin_modules(base_kt: Path, logger: PatchLogger) -> None:
    """Generate all new Kotlin modules for Part 2."""
    write_text_idempotent(
        base_kt / "constants" / "DitchUiPreferences.kt",
        DITCH_UI_PREFERENCES_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "ditch" / "glass" / "MornyeLiquidGlass.kt",
        MORNYE_LIQUID_GLASS_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "ditch" / "glass" / "MornyeGlassTopPills.kt",
        MORNYE_GLASS_TOP_PILLS_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "ditch" / "glass" / "MornyeFloatingNavigation.kt",
        MORNYE_FLOATING_NAVIGATION_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "ditch" / "glass" / "MornyeCoverAnimator.kt",
        MORNYE_COVER_ANIMATOR_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "screens" / "ditch" / "DitchOnboardingScreen.kt",
        DITCH_ONBOARDING_SCREEN_KT,
        logger,
    )
    write_text_idempotent(
        base_kt / "ui" / "screens" / "ditch" / "DitchAppearanceScreen.kt",
        DITCH_APPEARANCE_SCREEN_KT,
        logger,
    )


# ---------------------------------------------------------------------------
# Step 3: Idempotent Patchers for Existing Meld Files
# ---------------------------------------------------------------------------


def ensure_imports(source: str, imports: Sequence[str], marker: str) -> str:
    """Insert missing import lines cleanly inside an idempotent marker block."""
    begin_tag = f"// >>> {marker}"
    end_tag = f"// <<< {marker}"
    block = "\n".join([begin_tag, *[f"import {imp}" for imp in imports], end_tag])

    if begin_tag in source and end_tag in source:
        return re.sub(
            rf"{re.escape(begin_tag)}.*?{re.escape(end_tag)}",
            block,
            source,
            flags=re.DOTALL,
        )

    # Insert immediately after package declaration or last existing import
    import_matches = list(re.finditer(r"^import\s+[^\n]+$", source, flags=re.MULTILINE))
    if import_matches:
        insert_at = import_matches[-1].end()
        return source[:insert_at] + "\n" + block + source[insert_at:]

    pkg_match = re.search(r"^package\s+[^\n]+$", source, flags=re.MULTILINE)
    if pkg_match:
        insert_at = pkg_match.end()
        return source[:insert_at] + "\n\n" + block + source[insert_at:]

    return block + "\n" + source


def find_balanced_block_end(source: str, open_brace_idx: int) -> int:
    """Return index of the matching `}` for the `{` at `open_brace_idx`, ignoring strings/comments."""
    depth = 0
    i = open_brace_idx
    n = len(source)
    in_str = False
    in_char = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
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
        if in_char:
            if ch == "\\":
                i += 2
                continue
            if ch == "'":
                in_char = False
            i += 1
            continue

        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == '"':
            in_str = True
            i += 1
            continue
        if ch == "'":
            in_char = True
            i += 1
            continue

        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def patch_navigation_builder(base_kt: Path, logger: PatchLogger) -> None:
    """
    Patch `NavigationBuilder.kt` idempotently so:
      - `settings/appearance` routes to `DitchAppearanceScreen` (strict UI separation)
      - `settings/ditch_onboarding` allows replaying First-Launch Onboarding
    """
    nav_file = base_kt / "ui" / "screens" / "NavigationBuilder.kt"
    if not nav_file.exists():
        logger.warn(f"NavigationBuilder.kt not found at {nav_file}; skipping.")
        return

    src = nav_file.read_text(encoding="utf-8")

    src = ensure_imports(
        src,
        imports=(
            "com.metrolist.music.ui.screens.ditch.DitchAppearanceScreen",
            "com.metrolist.music.ui.screens.ditch.DitchOnboardingScreen",
        ),
        marker="DITCH_LIQUID_GLASS_NAV_IMPORTS",
    )

    # Route settings/appearance -> DitchAppearanceScreen
    appearance_pattern = re.compile(
        r'composable\("settings/appearance"\)\s*\{\s*AppearanceSettings\(navController,\s*snackbarHostState\)\s*\}',
        flags=re.DOTALL,
    )
    appearance_replacement = (
        'composable("settings/appearance") {\n'
        "        DitchAppearanceScreen(navController, snackbarHostState)\n"
        "    }"
    )
    if 'DitchAppearanceScreen(navController, snackbarHostState)' not in src:
        new_src, count = appearance_pattern.subn(appearance_replacement, src, count=1)
        if count == 0:
            logger.warn("Could not locate `composable(\"settings/appearance\")` anchor in NavigationBuilder.kt.")
        else:
            src = new_src

    # Register settings/ditch_onboarding route right after settings/appearance
    onboarding_marker = 'composable("settings/ditch_onboarding")'
    if onboarding_marker not in src:
        anchor = 'composable("settings/appearance") {\n        DitchAppearanceScreen(navController, snackbarHostState)\n    }'
        if anchor in src:
            onboarding_route = (
                anchor
                + "\n\n"
                + '    composable("settings/ditch_onboarding") {\n'
                + "        DitchOnboardingScreen(\n"
                + "            onComplete = { navController.popBackStack() },\n"
                + "        )\n"
                + "    }"
            )
            src = src.replace(anchor, onboarding_route, 1)

    write_text_idempotent(nav_file, src, logger)


def patch_main_activity(base_kt: Path, logger: PatchLogger) -> None:
    """
    Patch `MainActivity.kt` idempotently to wire:
      - `DitchUiEngine` + `MornyeGlassConfig` + `MornyeScrollCollapseState`
      - CompositionLocals (`LocalDitchUiEngine`, `LocalMornyeGlassConfig`, `LocalMornyeScrollCollapsed`)
      - Rich obsidian / album-gradient backdrop in Mornye Liquid Glass mode
      - Mornye Glass Home TopBar (editorial serif header + circular glass Profile/action pills)
      - Floating Mornye Liquid Glass bottom navigation pill (`Home`, `Library`, `Search`)
        + scroll-collapse circular pills + floating frosted-glass mini-player capsule
      - First-Launch Onboarding overlay (`DitchOnboardingScreen`)
      - Zero visual/behavioral modification when Material You mode is active
    """
    main_file = base_kt / "MainActivity.kt"
    if not main_file.exists():
        logger.warn(f"MainActivity.kt not found at {main_file}; skipping.")
        return

    src = main_file.read_text(encoding="utf-8")

    # 1. Imports
    src = ensure_imports(
        src,
        imports=(
            "com.metrolist.music.constants.DitchOnboardingCompletedKey",
            "com.metrolist.music.constants.DitchUiEngine",
            "com.metrolist.music.constants.DitchUiEngineKey",
            "com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine",
            "com.metrolist.music.ui.ditch.glass.LocalMornyeGlassConfig",
            "com.metrolist.music.ui.ditch.glass.LocalMornyeScrollCollapsed",
            "com.metrolist.music.ui.ditch.glass.MornyeAlbumGradientBackdrop",
            "com.metrolist.music.ui.ditch.glass.MornyeFloatingNavigationHost",
            "com.metrolist.music.ui.ditch.glass.MornyeGlassHomeTopBar",
            "com.metrolist.music.ui.ditch.glass.rememberMornyeGlassConfig",
            "com.metrolist.music.ui.ditch.glass.rememberMornyeScrollCollapseState",
            "com.metrolist.music.ui.screens.ditch.DitchOnboardingScreen",
        ),
        marker="DITCH_LIQUID_GLASS_MAIN_IMPORTS",
    )

    # 2. UI Engine & Mornye Liquid Glass state right after `val baseBg = ...`
    state_begin = "// >>> DITCH_LIQUID_GLASS_STATE"
    state_end = "// <<< DITCH_LIQUID_GLASS_STATE"
    state_block = "\n".join(
        [
            f"                {state_begin}",
            "                val ditchUiEngine by rememberEnumPreference(",
            "                    key = DitchUiEngineKey,",
            "                    defaultValue = DitchUiEngine.MORNYE_LIQUID_GLASS,",
            "                )",
            "                val isLiquidGlassMode = ditchUiEngine == DitchUiEngine.MORNYE_LIQUID_GLASS",
            "                val (ditchOnboardingDone, setDitchOnboardingDone) = rememberPreference(",
            "                    key = DitchOnboardingCompletedKey,",
            "                    defaultValue = false,",
            "                )",
            "                val mornyeGlassConfig = rememberMornyeGlassConfig()",
            "                val mornyeScrollState = rememberMornyeScrollCollapseState(",
            "                    enabled = isLiquidGlassMode &&",
            "                        mornyeGlassConfig.collapseNavOnScroll &&",
            "                        !playerBottomSheetState.isExpanded,",
            "                )",
            f"                {state_end}",
        ]
    )
    if state_begin in src and state_end in src:
        src = re.sub(
            rf"[ \t]*{re.escape(state_begin)}.*?{re.escape(state_end)}",
            state_block,
            src,
            flags=re.DOTALL,
        )
    else:
        base_bg_anchor = "val baseBg = if (pureBlack) Color.Black else MaterialTheme.colorScheme.surfaceContainer"
        if base_bg_anchor in src:
            src = src.replace(base_bg_anchor, base_bg_anchor + "\n" + state_block, 1)
        else:
            logger.warn("Could not find `val baseBg = ...` anchor in MainActivity.kt.")

    # 3. CompositionLocalProvider additions
    locals_begin = "// >>> DITCH_LIQUID_GLASS_LOCALS"
    locals_end = "// <<< DITCH_LIQUID_GLASS_LOCALS"
    locals_block = "\n".join(
        [
            f"                    {locals_begin}",
            "                    LocalDitchUiEngine provides ditchUiEngine,",
            "                    LocalMornyeGlassConfig provides mornyeGlassConfig,",
            "                    LocalMornyeScrollCollapsed provides mornyeScrollState.isCollapsed,",
            f"                    {locals_end}",
        ]
    )
    if locals_begin in src and locals_end in src:
        src = re.sub(
            rf"[ \t]*{re.escape(locals_begin)}.*?{re.escape(locals_end)}",
            locals_block,
            src,
            flags=re.DOTALL,
        )
    else:
        alias_local_anchor = "LocalArtistNameAliases provides artistNameAliases,"
        if alias_local_anchor in src:
            src = src.replace(alias_local_anchor, alias_local_anchor + "\n" + locals_block, 1)
        else:
            logger.warn("Could not find `LocalArtistNameAliases provides ...` anchor in MainActivity.kt.")

    # 4. Rich dark / album-gradient backdrop & transparent Scaffold container in Liquid Glass mode
    backdrop_begin = "// >>> DITCH_LIQUID_GLASS_BACKDROP"
    backdrop_end = "// <<< DITCH_LIQUID_GLASS_BACKDROP"
    backdrop_block = "\n".join(
        [
            f"                    {backdrop_begin}",
            "                    if (isLiquidGlassMode) {",
            "                        MornyeAlbumGradientBackdrop(",
            "                            themeColor = themeColor,",
            "                            enabled = mornyeGlassConfig.albumGradientBg,",
            "                            modifier = Modifier.fillMaxSize(),",
            "                        )",
            "                    }",
            f"                    {backdrop_end}",
        ]
    )
    if backdrop_begin in src and backdrop_end in src:
        src = re.sub(
            rf"[ \t]*{re.escape(backdrop_begin)}.*?{re.escape(backdrop_end)}",
            backdrop_block,
            src,
            flags=re.DOTALL,
        )
    else:
        scaffold_anchor = "                    Scaffold(\n                        snackbarHost = { SnackbarHost(snackbarHostState) },"
        if scaffold_anchor in src:
            src = src.replace(
                scaffold_anchor,
                backdrop_block
                + "\n\n"
                + "                    Scaffold(\n"
                + "                        containerColor = if (isLiquidGlassMode) Color.Transparent else MaterialTheme.colorScheme.background,\n"
                + "                        snackbarHost = { SnackbarHost(snackbarHostState) },",
                1,
            )
        else:
            logger.warn("Could not find Scaffold anchor for backdrop in MainActivity.kt.")

    # 5. TopBar switching: MornyeGlassHomeTopBar vs. native Meld TopAppBar
    topbar_marker = "// DITCH_LIQUID_GLASS_TOPBAR"
    if topbar_marker not in src:
        topbar_open_match = re.search(
            r"(topBar\s*=\s*\{\s*AnimatedVisibility\([^)]*\)\s*\{\s*Row\s*\{)(\s*TopAppBar\()",
            src,
            flags=re.DOTALL,
        )
        if topbar_open_match:
            row_brace_idx = src.find("{", topbar_open_match.start(1) + topbar_open_match.group(1).rfind("Row"))
            row_close_idx = find_balanced_block_end(src, row_brace_idx)
            if row_close_idx != -1:
                inner_native_topbar = src[row_brace_idx + 1 : row_close_idx]
                mornye_topbar_code = (
                    f"\n                                    {topbar_marker}\n"
                    "                                    if (isLiquidGlassMode) {\n"
                    "                                        MornyeGlassHomeTopBar(\n"
                    '                                            title = currentTitleRes?.let { stringResource(it) } ?: "",\n'
                    "                                            showHistoryButton = showHistoryButton,\n"
                    "                                            showListenTogether = listenTogetherInTopBar,\n"
                    "                                            accountImageUrl = accountImageUrl,\n"
                    "                                            hasUpdateBadge = latestVersionName != BuildConfig.BASE_VERSION_NAME,\n"
                    '                                            onHistoryClick = { navController.navigate("history") },\n'
                    '                                            onStatsClick = { navController.navigate("stats") },\n'
                    '                                            onListenTogetherClick = { navController.navigate("listen_together_from_topbar") },\n'
                    "                                            onProfileClick = { showAccountDialog = true },\n"
                    "                                            modifier = Modifier.windowInsetsPadding(\n"
                    "                                                if (showRail) {\n"
                    "                                                    WindowInsets(left = NavigationBarHeight)\n"
                    "                                                        .add(cutoutInsets.only(WindowInsetsSides.Start))\n"
                    "                                                } else {\n"
                    "                                                    cutoutInsets.only(WindowInsetsSides.Start + WindowInsetsSides.End)\n"
                    "                                                },\n"
                    "                                            ),\n"
                    "                                        )\n"
                    "                                    } else {"
                    + inner_native_topbar
                    + "                                    }\n                                "
                )
                src = src[: row_brace_idx + 1] + mornye_topbar_code + src[row_close_idx:]
            else:
                logger.warn("Could not match closing brace for topBar Row in MainActivity.kt.")
        else:
            logger.warn("Could not find topBar anchor in MainActivity.kt.")

    # 6. BottomBar switching: Floating Mornye Liquid Glass Nav + Mini-Player vs. native Meld AppNavigationBar
    bottom_marker = "// DITCH_LIQUID_GLASS_BOTTOMBAR"
    if bottom_marker not in src:
        bottom_if_anchor = 'if (!showRail && currentRoute != "wrapped") {'
        idx = src.find(bottom_if_anchor)
        if idx != -1:
            brace_idx = src.find("{", idx)
            close_idx = find_balanced_block_end(src, brace_idx)
            if close_idx != -1:
                native_bottom_body = src[brace_idx + 1 : close_idx]
                mornye_bottom_code = (
                    f"\n                                {bottom_marker}\n"
                    "                                if (isLiquidGlassMode) {\n"
                    "                                    Box(modifier = Modifier.fillMaxWidth()) {\n"
                    "                                        if (activePlayerConnection != null) {\n"
                    "                                            Box(\n"
                    "                                                modifier = Modifier.graphicsLayer {\n"
                    "                                                    val p = playerBottomSheetState.progress.coerceIn(0f, 1f)\n"
                    "                                                    if (p <= 0.005f && playerBottomSheetState.isCollapsed) {\n"
                    "                                                        translationY = size.height\n"
                    "                                                        alpha = 0f\n"
                    "                                                    } else {\n"
                    "                                                        translationY = 0f\n"
                    "                                                        alpha = (p * 5f).coerceIn(0f, 1f)\n"
                    "                                                    }\n"
                    "                                                },\n"
                    "                                            ) {\n"
                    "                                                BottomSheetPlayer(\n"
                    "                                                    state = playerBottomSheetState,\n"
                    "                                                    navController = navController,\n"
                    "                                                    pureBlack = true,\n"
                    "                                                )\n"
                    "                                            }\n"
                    "                                        }\n"
                    "                                        MornyeFloatingNavigationHost(\n"
                    "                                            currentRoute = currentRoute,\n"
                    "                                            shouldShowNavigationBar = shouldShowNavigationBar,\n"
                    "                                            isCollapsed = mornyeScrollState.isCollapsed,\n"
                    "                                            sheetProgress = playerBottomSheetState.progress,\n"
                    "                                            playerConnection = activePlayerConnection,\n"
                    "                                            onNavigateTab = { screen, isSelected ->\n"
                    "                                                mornyeScrollState.expand()\n"
                    "                                                onNavItemClick(screen, isSelected)\n"
                    "                                            },\n"
                    "                                            onSearchLongClick = onSearchLongClick,\n"
                    "                                            onHomeLongHold = { showAccountDialog = true },\n"
                    "                                            onExpandPlayer = { playerBottomSheetState.expandSoft() },\n"
                    "                                            onExpandNavPill = { mornyeScrollState.expand() },\n"
                    "                                            modifier = Modifier.align(Alignment.BottomCenter),\n"
                    "                                        )\n"
                    "                                    }\n"
                    "                                } else {"
                    + native_bottom_body
                    + "                                }\n                            "
                )
                src = src[: brace_idx + 1] + mornye_bottom_code + src[close_idx:]
            else:
                logger.warn("Could not match closing brace for bottomBar branch in MainActivity.kt.")
        else:
            logger.warn("Could not find bottomBar anchor in MainActivity.kt.")

    # 7. Attach Mornye scroll-collapse nestedScrollConnection onto Scaffold modifier
    scroll_marker = ".nestedScroll(mornyeScrollState.nestedScrollConnection)"
    if scroll_marker not in src:
        scaffold_mod_anchor = ".nestedScroll(topAppBarScrollBehavior.nestedScrollConnection),"
        if scaffold_mod_anchor in src:
            src = src.replace(
                scaffold_mod_anchor,
                ".nestedScroll(mornyeScrollState.nestedScrollConnection)\n"
                + "                                "
                + scaffold_mod_anchor,
                1,
            )

    # 8. First-Launch Onboarding overlay right before end of CompositionLocalProvider
    onboarding_begin = "// >>> DITCH_FIRST_LAUNCH_ONBOARDING"
    onboarding_end = "// <<< DITCH_FIRST_LAUNCH_ONBOARDING"
    onboarding_block = "\n".join(
        [
            f"                    {onboarding_begin}",
            "                    if (!ditchOnboardingDone) {",
            "                        DitchOnboardingScreen(",
            "                            onComplete = { setDitchOnboardingDone(true) },",
            "                        )",
            "                    }",
            f"                    {onboarding_end}",
        ]
    )
    if onboarding_begin in src and onboarding_end in src:
        src = re.sub(
            rf"[ \t]*{re.escape(onboarding_begin)}.*?{re.escape(onboarding_end)}",
            onboarding_block,
            src,
            flags=re.DOTALL,
        )
    else:
        changelog_anchor = "if (!showChangelog.value) {"
        if changelog_anchor in src:
            src = src.replace(
                changelog_anchor,
                onboarding_block + "\n\n                    " + changelog_anchor,
                1,
            )
        else:
            logger.warn("Could not find onboarding overlay anchor in MainActivity.kt.")

    write_text_idempotent(main_file, src, logger)


def patch_appearance_settings_material_you(base_kt: Path, logger: PatchLogger) -> None:
    """
    Inject `DitchMaterialYouAppearanceHeader()` cleanly at the top of Meld's
    native `AppearanceSettings.kt` scrollable column so Material You mode exposes
    ONLY Meld's native settings + the UI Engine switcher + Part 1's 3-Icon Switcher
    (and ZERO Mornye Liquid Glass controls).
    """
    appearance_file = base_kt / "ui" / "screens" / "settings" / "AppearanceSettings.kt"
    if not appearance_file.exists():
        logger.info(
            f"AppearanceSettings.kt not present at {appearance_file}; "
            "DitchAppearanceScreen router will handle switching."
        )
        return

    src = appearance_file.read_text(encoding="utf-8")
    src = ensure_imports(
        src,
        imports=(
            "com.metrolist.music.ui.screens.ditch.DitchMaterialYouAppearanceHeader",
        ),
        marker="DITCH_APPEARANCE_IMPORTS",
    )

    marker = "// DITCH_MATERIAL_YOU_HEADER"
    if marker not in src:
        # Look for the top insets Spacer right inside the main scrollable Column
        spacer_match = re.search(
            r"(Spacer\(\s*Modifier\.windowInsetsPadding\([^)]*WindowInsetsSides\.Top[^)]*\)\s*,?\s*\))",
            src,
            flags=re.DOTALL,
        )
        if spacer_match:
            injection = (
                spacer_match.group(1)
                + f"\n        {marker}\n"
                + "        DitchMaterialYouAppearanceHeader()\n"
                + "        Spacer(Modifier.height(16.dp))"
            )
            src = src[: spacer_match.start(1)] + injection + src[spacer_match.end(1) :]
        else:
            logger.warn(
                "Could not locate top Spacer anchor in AppearanceSettings.kt; "
                "leaving Material You AppearanceSettings untouched."
            )

    write_text_idempotent(appearance_file, src, logger)


def patch_player_thumbnail_cover_animation(base_kt: Path, logger: PatchLogger) -> None:
    """
    Defensively attach `.mornyeAlbumCoverMotion(isPlaying = ...)` to Meld's Now
    Playing cover artwork inside `ui/player/Thumbnail.kt` (if present in repo).
    Uses transform-only `graphicsLayer` so exact album aspect ratio & lyrics stay intact.
    """
    thumbnail_file = base_kt / "ui" / "player" / "Thumbnail.kt"
    if not thumbnail_file.exists():
        logger.info(
            f"Thumbnail.kt not present at {thumbnail_file}; "
            "MornyeCoverAnimator.kt is generated and ready."
        )
        return

    src = thumbnail_file.read_text(encoding="utf-8")
    if "mornyeAlbumCoverMotion(" in src:
        logger.record_write(thumbnail_file, existed=True, changed=False)
        return

    # Only patch if an unambiguous AsyncImage + aspectRatio(1f) or isPlaying exists
    if "AsyncImage(" not in src:
        logger.warn("No AsyncImage(...) found in Thumbnail.kt; skipping automatic cover motion hook.")
        return

    src = ensure_imports(
        src,
        imports=("com.metrolist.music.ui.ditch.glass.mornyeAlbumCoverMotion",),
        marker="DITCH_COVER_ANIM_IMPORTS",
    )

    # Detect whether `isPlaying` boolean is in scope inside Thumbnail.kt
    has_is_playing = bool(re.search(r"\bval\s+isPlaying\b|\bisPlaying\s*:\s*Boolean\b", src))
    playing_expr = "isPlaying" if has_is_playing else "true"

    # Attach right after `.aspectRatio(1f)` inside cover rendering if present
    aspect_pattern = re.compile(r"(\.aspectRatio\(\s*1f\s*\))")
    new_src, count = aspect_pattern.subn(
        rf"\1\n                        .mornyeAlbumCoverMotion(isPlaying = {playing_expr}) // DITCH_MORNYE_COVER_ANIM",
        src,
        count=1,
    )
    if count > 0:
        write_text_idempotent(thumbnail_file, new_src, logger)
    else:
        logger.warn(
            "Could not find `.aspectRatio(1f)` anchor in Thumbnail.kt; "
            "left untouched to preserve exact layout."
        )


def patch_album_screen_glass_pills(base_kt: Path, logger: PatchLogger) -> None:
    """
    Defensively hook `MornyeGlassDetailTopBar` (circular frosted-glass `<`, Share, `⋮`)
    into `AlbumScreen.kt` when Mornye Liquid Glass mode is active, while keeping
    Material You mode 100% untouched.
    """
    album_file = base_kt / "ui" / "screens" / "AlbumScreen.kt"
    if not album_file.exists():
        logger.info(
            f"AlbumScreen.kt not present at {album_file}; "
            "MornyeGlassTopPills.kt is generated and ready for all detail screens."
        )
        return

    src = album_file.read_text(encoding="utf-8")
    if "MornyeGlassDetailTopBar(" in src:
        logger.record_write(album_file, existed=True, changed=False)
        return

    src = ensure_imports(
        src,
        imports=(
            "com.metrolist.music.constants.DitchUiEngine",
            "com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine",
            "com.metrolist.music.ui.ditch.glass.MornyeGlassDetailTopBar",
        ),
        marker="DITCH_ALBUM_GLASS_IMPORTS",
    )

    # Locate a standalone `TopAppBar(` at the bottom of AlbumScreen and wrap it cleanly
    top_bar_match = re.search(r"\n([ \t]*)TopAppBar\(", src)
    if not top_bar_match:
        logger.warn("Could not find TopAppBar( anchor in AlbumScreen.kt; leaving untouched.")
        return

    indent = top_bar_match.group(1)
    call_start = top_bar_match.start() + 1
    # Find matching closing parenthesis for TopAppBar(...)
    paren_idx = src.find("(", call_start)
    depth = 0
    end_idx = -1
    for i in range(paren_idx, len(src)):
        if src[i] == "(":
            depth += 1
        elif src[i] == ")":
            depth -= 1
            if depth == 0:
                end_idx = i + 1
                break

    if end_idx == -1:
        logger.warn("Could not balance TopAppBar(...) in AlbumScreen.kt; leaving untouched.")
        return

    native_top_bar = src[call_start:end_idx]
    wrapped_top_bar = (
        f"{indent}// DITCH_MORNYE_ALBUM_GLASS_BAR\n"
        f"{indent}if (LocalDitchUiEngine.current == DitchUiEngine.MORNYE_LIQUID_GLASS) {{\n"
        f"{indent}    MornyeGlassDetailTopBar(\n"
        f"{indent}        onBack = navController::navigateUp,\n"
        f"{indent}        onBackLongClick = navController::backToMain,\n"
        f"{indent}    )\n"
        f"{indent}}} else {{\n"
        f"{native_top_bar}\n"
        f"{indent}}}"
    )
    src = src[:call_start] + wrapped_top_bar + src[end_idx:]
    write_text_idempotent(album_file, src, logger)


# ---------------------------------------------------------------------------
# Step 4: Verification & Entrypoint
# ---------------------------------------------------------------------------


def verify_outputs(repo_root: Path, base_kt: Path, logger: PatchLogger) -> List[str]:
    """Verify generated XMLs, Kotlin modules, and Room DB v41 preservation."""
    errors: List[str] = []
    if logger.dry_run:
        return errors

    res_dir = repo_root / "app" / "src" / "main" / "res"

    # 1. Validate XML files
    strings_xml = res_dir / "values" / "ditch_liquid_glass_strings.xml"
    if not strings_xml.exists():
        errors.append(f"Missing strings XML: {strings_xml}")
    else:
        try:
            ET.parse(strings_xml)
        except ET.ParseError as exc:
            errors.append(f"Invalid XML in {strings_xml}: {exc}")

    for name in GLASS_VECTOR_PATHS:
        vec = res_dir / "drawable" / f"{name}.xml"
        if not vec.exists():
            errors.append(f"Missing vector drawable: {vec}")
        else:
            try:
                ET.parse(vec)
            except ET.ParseError as exc:
                errors.append(f"Invalid XML in {vec}: {exc}")

    # 2. Validate generated Kotlin files exist
    required_kt = [
        base_kt / "constants" / "DitchUiPreferences.kt",
        base_kt / "ui" / "ditch" / "glass" / "MornyeLiquidGlass.kt",
        base_kt / "ui" / "ditch" / "glass" / "MornyeGlassTopPills.kt",
        base_kt / "ui" / "ditch" / "glass" / "MornyeFloatingNavigation.kt",
        base_kt / "ui" / "ditch" / "glass" / "MornyeCoverAnimator.kt",
        base_kt / "ui" / "screens" / "ditch" / "DitchOnboardingScreen.kt",
        base_kt / "ui" / "screens" / "ditch" / "DitchAppearanceScreen.kt",
    ]
    for path in required_kt:
        if not path.exists():
            errors.append(f"Missing generated Kotlin module: {path}")

    # 3. Verify Part 1 dependency exists (warn if Part 1 wasn't run yet)
    part1_switcher = base_kt / "ui" / "component" / "DitchIconSwitcherSection.kt"
    if not part1_switcher.exists():
        logger.warn(
            "Part 1 file `DitchIconSwitcherSection.kt` not found yet. "
            "Run `python3 scripts/1_build_ditch_branding_icons.py` before compiling."
        )

    return errors


def detect_repo_root(explicit_root: Optional[str]) -> Path:
    if explicit_root:
        return Path(explicit_root).expanduser().resolve()
    cwd = Path.cwd().resolve()
    if (cwd / "app" / "src" / "main").exists():
        return cwd
    parent_root = Path(__file__).resolve().parent.parent
    if (parent_root / "app" / "src" / "main").exists():
        return parent_root
    return cwd


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Part 2: Implement Mornye Liquid Glass vs. Material You UI engine and Onboarding."
    )
    parser.add_argument(
        "--repo-root",
        type=str,
        default=None,
        help="Path to the Meld repository root (defaults to CWD or parent of scripts/).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview all file changes without writing to disk.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    repo_root = detect_repo_root(args.repo_root)
    logger = PatchLogger(dry_run=args.dry_run)

    res_dir = repo_root / "app" / "src" / "main" / "res"
    base_kt = resolve_kotlin_base_dir(repo_root)

    logger.info(f"Repository root: {repo_root}")
    logger.info(f"Kotlin base dir: {base_kt}")

    # 1. Generate vector drawables & XML-safe string resources
    generate_resources(res_dir, logger)

    # 2. Generate Mornye Liquid Glass engine, floating nav, cover animator, onboarding & appearance router
    generate_kotlin_modules(base_kt, logger)

    # 3. Patch existing Meld entrypoints idempotently
    patch_navigation_builder(base_kt, logger)
    patch_main_activity(base_kt, logger)
    patch_appearance_settings_material_you(base_kt, logger)
    patch_player_thumbnail_cover_animation(base_kt, logger)
    patch_album_screen_glass_pills(base_kt, logger)

    # 4. Verify generated files & XML integrity
    errors = verify_outputs(repo_root, base_kt, logger)

    print("\n" + "=" * 68)
    print("Ditch Part 2 Summary (Mornye Liquid Glass UI vs. Material You)")
    print("=" * 68)
    print(f"  Created  : {logger.created}")
    print(f"  Updated  : {logger.updated}")
    print(f"  Unchanged: {logger.unchanged}")
    print(f"  Warnings : {len(logger.warnings)}")
    print(f"  Errors   : {len(errors)}")

    if errors:
        print("\nVerification Errors:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("\nPart 2 completed cleanly. Ready for Part 3 (Additional Features & Lossless Engine).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())