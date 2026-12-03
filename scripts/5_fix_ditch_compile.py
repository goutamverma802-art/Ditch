```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 5: Kotlin Compile & Import Fixer
=====================================================================

Compact, idempotent Python 3 script that scans all generated Ditch/Mornye
Kotlin files under `app/src/main/kotlin/com/metrolist/music/` (plus
`MainActivity.kt`) and fixes:
  1. `MainActivity.kt`: resolves `ditchOfflineMode` (imports top-level symbol
     if defined in another package, reverts any premature usage inside
     `remember(listenTogetherInTopBar)`, and ensures `ditchOfflineMode` is
     declared with its `DitchOfflineModeKey` import before first use).
  2. `DitchIconPreferences.kt`: replaces invalid `@MipmapRes` + import with
     `@DrawableRes` (`androidx.annotation.DrawableRes`).
  3. Regex/escape repairs in `MornyeDuplicateFilter.kt`,
     `MornyeExtensionRepository.kt`, and `PixelPlayerImporter.kt` using raw
     Python strings (`r\"\"\"...\"\"\"`) so backslashes are never unescaped.
  4. Dynamic package discovery & import injection for `AudioQualityReport`,
     `HiResAudioAnalyzer`, `AudioAuthenticityVerdict`, and
     `DitchAudioQualityBadge` across `MornyeLosslessDownloader.kt`,
     `DitchOfflineHomeScreen.kt`, `DitchPixelPlayerSettingsScreens.kt`, and
     `MornyeDownloaderScreens.kt`.
  5. Icon resource ID alignment, `Circle` -> `CircleShape`, and missing
     Android/Java/Compose imports.

Usage:
    python3 scripts/5_fix_ditch_compile.py
    python3 scripts/5_fix_ditch_compile.py --dry-run
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple


# Symbol -> exact import statement (explicit imports avoid MediaMetadata clashes)
SYMBOL_IMPORTS: Dict[str, str] = {
    # Java NIO & IO
    "ByteBuffer": "java.nio.ByteBuffer",
    "ByteOrder": "java.nio.ByteOrder",
    "StandardCharsets": "java.nio.charset.StandardCharsets",
    "BufferedInputStream": "java.io.BufferedInputStream",
    "File": "java.io.File",
    "FileOutputStream": "java.io.FileOutputStream",
    "InputStream": "java.io.InputStream",
    "OutputStream": "java.io.OutputStream",
    # Android Media / Net / Provider / Content / OS
    "AudioAttributes": "android.media.AudioAttributes",
    "AudioDeviceInfo": "android.media.AudioDeviceInfo",
    "AudioFormat": "android.media.AudioFormat",
    "AudioManager": "android.media.AudioManager",
    "AudioTrack": "android.media.AudioTrack",
    "MediaCodec": "android.media.MediaCodec",
    "MediaCodecList": "android.media.MediaCodecList",
    "MediaExtractor": "android.media.MediaExtractor",
    "MediaFormat": "android.media.MediaFormat",
    "Uri": "android.net.Uri",
    "ConnectivityManager": "android.net.ConnectivityManager",
    "NetworkCapabilities": "android.net.NetworkCapabilities",
    "DocumentsContract": "android.provider.DocumentsContract",
    "MediaStore": "android.provider.MediaStore",
    "OpenableColumns": "android.provider.OpenableColumns",
    "ContentUris": "android.content.ContentUris",
    "ContentValues": "android.content.ContentValues",
    "Intent": "android.content.Intent",
    "ComponentName": "android.content.ComponentName",
    "PackageManager": "android.content.pm.PackageManager",
    "Build": "android.os.Build",
    "Environment": "android.os.Environment",
    # Compose Shapes, Geometry, Graphics & Draw
    "CircleShape": "androidx.compose.foundation.shape.CircleShape",
    "RoundedCornerShape": "androidx.compose.foundation.shape.RoundedCornerShape",
    "BorderStroke": "androidx.compose.foundation.BorderStroke",
    "Offset": "androidx.compose.ui.geometry.Offset",
    "Size": "androidx.compose.ui.geometry.Size",
    "CornerRadius": "androidx.compose.ui.geometry.CornerRadius",
    "Rect": "androidx.compose.ui.geometry.Rect",
    "Brush": "androidx.compose.ui.graphics.Brush",
    "Color": "androidx.compose.ui.graphics.Color",
    "Shape": "androidx.compose.ui.graphics.Shape",
    "StrokeCap": "androidx.compose.ui.graphics.StrokeCap",
    "graphicsLayer": "androidx.compose.ui.graphics.graphicsLayer",
    "lerp": "androidx.compose.ui.graphics.lerp",
    "drawBehind": "androidx.compose.ui.draw.drawBehind",
    "drawWithContent": "androidx.compose.ui.draw.drawWithContent",
    "drawWithCache": "androidx.compose.ui.draw.drawWithCache",
    "blur": "androidx.compose.ui.draw.blur",
    "BlurredEdgeTreatment": "androidx.compose.ui.draw.BlurredEdgeTreatment",
    "clip": "androidx.compose.ui.draw.clip",
    "Icons": "androidx.compose.material.icons.Icons",
}

# Qualified icon-pack prefix -> wildcard import
ICON_PACK_IMPORTS: Sequence[Tuple[str, str]] = (
    ("Icons.Rounded.", "androidx.compose.material.icons.rounded.*"),
    ("Icons.Outlined.", "androidx.compose.material.icons.outlined.*"),
    ("Icons.Filled.", "androidx.compose.material.icons.filled.*"),
    ("Icons.AutoMirrored.Rounded.", "androidx.compose.material.icons.automirrored.rounded.*"),
    ("Icons.Default.", "androidx.compose.material.icons.filled.*"),
)

# File-name keywords identifying Ditch/Mornye generated files to inspect
TARGET_NAME_RE = re.compile(r"(ditch|mornye|hires|pixelplayer)", re.IGNORECASE)

# Dynamic cross-module Kotlin symbols to locate across `app/src/main`
DYNAMIC_SYMBOLS: Tuple[str, ...] = (
    "AudioQualityReport",
    "HiResAudioAnalyzer",
    "AudioAuthenticityVerdict",
    "DitchAudioQualityBadge",
    "DitchOfflineModeKey",
    "LocalDitchOfflineMode",
    "LocalDitchOfflineToggle",
    "ditchOfflineMode",
)

# Clean Kotlin replacements stored in Python RAW strings so backslashes stay literal
CLEAN_NORMALIZE_KEY_KT = r"""    fun normalizeKey(raw: String): String = Normalizer.normalize(raw, Normalizer.Form.NFD)
        .replace(Regex(""" + '"""' + r"""\p{InCombiningDiacriticalMarks}+""" + '"""' + r"""), "")
        .replace(Regex(""" + '"""' + r"""\.(flac|wav|alac|m4a|mp3|opus|ogg|aac)$""" + '"""' + r""", RegexOption.IGNORE_CASE), "")
        .replace(
            Regex(
                """ + '"""' + r"""[\(\[\{].*?(official|audio|video|lyric|remaster|explicit|clean|hi-res|24-?bit|16-?bit|flac).*?[\)\]\}]""" + '"""' + r""",
                RegexOption.IGNORE_CASE,
            ),
            " ",
        )
        .replace(Regex(""" + '"""' + r"""[^a-zA-Z0-9\s]""" + '"""' + r"""), " ")
        .replace(Regex(""" + '"""' + r"""\s+""" + '"""' + r"""), " ")
        .trim()
        .lowercase()"""

CLEAN_SAFE_NAME_KT = r"""    private fun safeName(artist: String, title: String, ext: String): String {
        val raw = (if (artist.isNotBlank()) "$artist - $title" else title)
            .replace(Regex(""" + '"""' + r"""[\\/:*?"<>|]""" + '"""' + r"""), "_")
            .replace(Regex(""" + '"""' + r"""\s+""" + '"""' + r"""), " ")
            .trim()
            .take(120)
            .ifBlank { "Ditch_Lossless" }
        return "$raw.${ext.trim().trimStart('.').lowercase().ifBlank { "flac" }}"
    }"""

CLEAN_BUILD_SAFE_FILENAME_KT = r"""    fun buildSafeFileName(artist: String, title: String, extension: String): String {
        val raw = if (artist.isNotBlank()) "$artist - $title" else title
        val sanitized = raw
            .replace(Regex(""" + '"""' + r"""[\\/:*?"<>|]""" + '"""' + r"""), "_")
            .replace(Regex(""" + '"""' + r"""\s+""" + '"""' + r"""), " ")
            .trim()
            .take(120)
            .ifBlank { "Ditch_Lossless_Track" }
        val cleanExt = extension.trim().trimStart('.').lowercase().ifBlank { "flac" }
        return "$sanitized.$cleanExt"
    }"""


def detect_repo_root(explicit: Optional[str]) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    cwd = Path.cwd().resolve()
    if (cwd / "app" / "src" / "main").exists():
        return cwd
    parent = Path(__file__).resolve().parent.parent
    if (parent / "app" / "src" / "main").exists():
        return parent
    return cwd


def resolve_kotlin_base(repo_root: Path) -> Path:
    kt = repo_root / "app" / "src" / "main" / "kotlin" / "com" / "metrolist" / "music"
    if kt.exists():
        return kt
    java = repo_root / "app" / "src" / "main" / "java" / "com" / "metrolist" / "music"
    return java if java.exists() else kt


def discover_icon_resources(res_dir: Path) -> Tuple[Set[str], Set[str], Dict[str, str], Dict[str, str]]:
    """Inspect `res/drawable*` and `res/mipmap*` to find the exact Ditch icon IDs on disk."""
    drawable_stems: Set[str] = set()
    mipmap_stems: Set[str] = set()
    if res_dir.exists():
        for sub in res_dir.iterdir():
            if not sub.is_dir():
                continue
            if sub.name.startswith("drawable"):
                for f in sub.iterdir():
                    if f.is_file():
                        drawable_stems.add(f.stem)
            elif sub.name.startswith("mipmap"):
                for f in sub.iterdir():
                    if f.is_file():
                        mipmap_stems.add(f.stem)

    best_drawable: Dict[str, str] = {}
    best_mipmap: Dict[str, str] = {}
    for n in ("1", "2", "3"):
        for cand in (f"ditch_icon_{n}_preview", f"ic_ditch_{n}_preview", f"ic_ditch_icon_{n}", f"ditch_icon_{n}"):
            if cand in drawable_stems:
                best_drawable[n] = cand
                break
        for cand in (f"ic_launcher_ditch_{n}", f"ic_ditch_icon_{n}", f"ditch_icon_{n}"):
            if cand in mipmap_stems:
                best_mipmap[n] = cand
                break
    return drawable_stems, mipmap_stems, best_drawable, best_mipmap


def collect_target_kotlin_files(base_kt: Path) -> List[Path]:
    """Collect every generated Ditch/Mornye `.kt` file across `ditch/`, `ui/`, `constants/`."""
    found: List[Path] = []
    if not base_kt.exists():
        return found
    for path in sorted(base_kt.rglob("*.kt")):
        rel = path.relative_to(base_kt).as_posix()
        if (
            rel.startswith("ditch/")
            or "/ditch/" in rel
            or TARGET_NAME_RE.search(path.name)
        ):
            found.append(path)
    return found


def discover_kotlin_symbol_packages(base_kt: Path) -> Dict[str, str]:
    """
    Dynamically scan Kotlin files under `base_kt` to map each key Ditch/Mornye
    symbol (`AudioQualityReport`, `HiResAudioAnalyzer`, `DitchAudioQualityBadge`,
    `ditchOfflineMode`, etc.) to its exact `package.Symbol` FQN on disk.
    """
    symbol_to_fqn: Dict[str, str] = {}
    if not base_kt.exists():
        return symbol_to_fqn

    pkg_re = re.compile(r"^package\s+([A-Za-z0-9_.]+)", re.MULTILINE)
    decl_patterns = {
        sym: re.compile(
            rf"(?m)^(?:(?:public|internal|data|sealed|enum|open|abstract|inline|@Composable)\s+)*"
            rf"(?:class|object|interface|fun|val|var|typealias)\s+{re.escape(sym)}\b"
        )
        for sym in DYNAMIC_SYMBOLS
    }
    # For `ditchOfflineMode`, require top-level declaration at column 0
    decl_patterns["ditchOfflineMode"] = re.compile(
        r"(?m)^(?:(?:public|internal|const)\s+)*(?:val|var|fun)\s+ditchOfflineMode\b"
    )

    for kt_file in sorted(base_kt.rglob("*.kt")):
        try:
            text = kt_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        pkg_match = pkg_re.search(text)
        if not pkg_match:
            continue
        pkg = pkg_match.group(1)
        for sym, pat in decl_patterns.items():
            if sym not in symbol_to_fqn and pat.search(text):
                symbol_to_fqn[sym] = f"{pkg}.{sym}"

    return symbol_to_fqn


def insert_import_line(src: str, fqn: str) -> Tuple[str, bool]:
    """
    Insert `import <fqn>` cleanly, removing any stale import for the same simple
    name from a different package. No-op if the file already belongs to that
    package or already imports `<fqn>`.
    """
    pkg, simple = fqn.rsplit(".", 1)
    pkg_match = re.search(r"^package\s+([A-Za-z0-9_.]+)", src, flags=re.MULTILINE)
    if pkg_match and pkg_match.group(1) == pkg:
        return src, False

    existing_imports = set(re.findall(r"^import\s+([^\s]+)", src, flags=re.MULTILINE))
    if fqn in existing_imports or f"{pkg}.*" in existing_imports:
        return src, False

    # Remove stale wrong-package import for the same simple symbol name
    src = re.sub(
        rf"(?m)^import\s+[A-Za-z0-9_.]+\.{re.escape(simple)}\s*\n",
        "",
        src,
    )

    import_line = f"import {fqn}"
    existing_matches = list(re.finditer(r"^import\s+[^\n]+$", src, flags=re.MULTILINE))
    if existing_matches:
        insert_pos = existing_matches[-1].end()
        return src[:insert_pos] + "\n" + import_line + src[insert_pos:], True
    if pkg_match:
        insert_pos = pkg_match.end()
        return src[:insert_pos] + "\n\n" + import_line + src[insert_pos:], True
    return import_line + "\n" + src, True


def fix_mipmap_res(src: str) -> Tuple[str, bool]:
    """Replace invalid `androidx.annotation.MipmapRes` / `@MipmapRes` with `@DrawableRes`."""
    if "MipmapRes" not in src:
        return src, False
    patched = re.sub(r"(?m)^import\s+androidx\.annotation\.MipmapRes\s*\n", "", src)
    patched = patched.replace("@MipmapRes", "@DrawableRes")
    patched, _ = insert_import_line(patched, "androidx.annotation.DrawableRes")
    return patched, patched != src


def fix_regex_and_escapes(path: Path, src: str) -> Tuple[str, List[str]]:
    """
    Repair Python-unescaped backslashes & broken regex literals in:
      - `MornyeDuplicateFilter.kt` (`normalizeKey`)
      - `MornyeExtensionRepository.kt` (`safeName` / `buildSafeFileName`)
      - `PixelPlayerImporter.kt` (`substringAfterLast('\\')` in `parseM3uText`)
    """
    notes: List[str] = []
    name = path.name

    if name == "MornyeDuplicateFilter.kt":
        norm_pat = re.compile(
            r"[ \t]*fun\s+normalizeKey\s*\(\s*raw\s*:\s*String\s*\)\s*:\s*String.*?(?=\n\s*suspend\s+fun\s+scanTargetFolderAudioEntries)",
            flags=re.DOTALL,
        )
        new_src, count = norm_pat.subn(lambda _m: CLEAN_NORMALIZE_KEY_KT + "\n", src, count=1)
        if count > 0 and new_src != src:
            src = new_src
            notes.append("Repaired Kotlin raw-string regexes in normalizeKey()")

    elif name == "MornyeExtensionRepository.kt":
        safe_pat = re.compile(
            r"[ \t]*private\s+fun\s+safeName\s*\([^)]*\)\s*:\s*String\s*\{.*?\n[ \t]*\}",
            flags=re.DOTALL,
        )
        new_src, count = safe_pat.subn(lambda _m: CLEAN_SAFE_NAME_KT, src, count=1)
        if count > 0 and new_src != src:
            src = new_src
            notes.append("Repaired broken regex string in safeName()")

        build_safe_pat = re.compile(
            r"[ \t]*fun\s+buildSafeFileName\s*\([^)]*\)\s*:\s*String\s*\{.*?\n[ \t]*\}",
            flags=re.DOTALL,
        )
        new_src2, count2 = build_safe_pat.subn(lambda _m: CLEAN_BUILD_SAFE_FILENAME_KT, src, count=1)
        if count2 > 0 and new_src2 != src:
            src = new_src2
            notes.append("Repaired regex literals in buildSafeFileName()")

    elif name == "PixelPlayerImporter.kt":
        broken_char = r"'\'"
        fixed_char = r"'\\'"
        if broken_char in src:
            src = src.replace(broken_char, fixed_char)
            notes.append(r"Repaired broken backslash char literal `'\'` -> `'\\'`")

        # Safeguard for any unescaped `\s` inside Kotlin Regex("...") in this file
        new_src = src.replace(r'Regex("\s+")', 'Regex("""' + r'\s+' + '""")')
        if new_src != src:
            src = new_src
            notes.append("Repaired Regex whitespace escape in PixelPlayerImporter.kt")

    return src, notes


def fix_dynamic_symbol_imports(
    src: str,
    symbol_packages: Dict[str, str],
    symbols_to_check: Sequence[str],
) -> Tuple[str, List[str]]:
    """
    Inject dynamically discovered package imports for any referenced symbols in
    `symbols_to_check` (e.g., `AudioQualityReport`, `HiResAudioAnalyzer`,
    `DitchAudioQualityBadge`).
    """
    added: List[str] = []
    body_only = re.sub(r"^(?:package|import)\s+[^\n]+$", "", src, flags=re.MULTILINE)
    code_scan = strip_comments_and_strings(body_only)

    for sym in symbols_to_check:
        fqn = symbol_packages.get(sym)
        if not fqn:
            continue
        if re.search(rf"\b(?:class|object|interface|enum\s+class|fun|val|var)\s+{re.escape(sym)}\b", code_scan):
            continue
        if re.search(rf"(?<![.\w]){re.escape(sym)}(?!\w)", code_scan):
            src, did_add = insert_import_line(src, fqn)
            if did_add:
                added.append(fqn)

    return src, added


def fix_main_activity_offline_mode(
    main_kt: Path,
    symbol_packages: Dict[str, str],
    dry_run: bool,
) -> Tuple[bool, List[str]]:
    """
    Fix `MainActivity.kt` unresolved `ditchOfflineMode`:
      1. If `ditchOfflineMode` is defined as a top-level symbol in another
         package, inject its exact import.
      2. Revert any accidental premature replacement of `if (listenTogetherInTopBar)`
         inside `remember(listenTogetherInTopBar)` before `ditchOfflineMode` is in scope.
      3. Ensure `val (ditchOfflineMode, setDitchOfflineMode)` + `DitchOfflineModeKey`
         import exist in `MetrolistApp` before any remaining usage of `ditchOfflineMode`.
    """
    if not main_kt.exists():
        return False, []

    original = main_kt.read_text(encoding="utf-8")
    patched = original
    notes: List[str] = []

    if "ditchOfflineMode" not in patched:
        return False, []

    # 1. Revert premature `&& !ditchOfflineMode` inside `remember(listenTogetherInTopBar)`
    nav_items_pat = re.compile(
        r"(remember\(listenTogetherInTopBar\)\s*\{\s*if\s*\(listenTogetherInTopBar)\s*&&\s*!ditchOfflineMode(\)\s*\{)",
        flags=re.DOTALL,
    )
    new_patched, nav_reverted = nav_items_pat.subn(r"\1\2", patched)
    if nav_reverted > 0:
        patched = new_patched
        notes.append("Reverted premature `ditchOfflineMode` inside remember(listenTogetherInTopBar)")

    # 2. If another file defines top-level `ditchOfflineMode`, import it directly
    top_level_fqn = symbol_packages.get("ditchOfflineMode")
    if top_level_fqn:
        patched, did_imp = insert_import_line(patched, top_level_fqn)
        if did_imp:
            notes.append(f"Added import {top_level_fqn}")

    # 3. Otherwise ensure `val (ditchOfflineMode, setDitchOfflineMode)` is declared before first use
    has_local_decl = bool(
        re.search(r"\bval\s*\(\s*ditchOfflineMode\b|\bval\s+ditchOfflineMode\b", patched)
    )
    if not top_level_fqn and not has_local_decl:
        key_fqn = symbol_packages.get(
            "DitchOfflineModeKey",
            "com.metrolist.music.constants.DitchOfflineModeKey",
        )
        patched, did_key_imp = insert_import_line(patched, key_fqn)
        if did_key_imp:
            notes.append(f"Added import {key_fqn}")

        decl_block = (
            "\n                // >>> DITCH_OFFLINE_MODE_FIX_DECL\n"
            "                val (ditchOfflineMode, setDitchOfflineMode) = rememberPreference(\n"
            "                    key = DitchOfflineModeKey,\n"
            "                    defaultValue = false,\n"
            "                )\n"
            "                // <<< DITCH_OFFLINE_MODE_FIX_DECL\n"
        )
        anchors = (
            "val (listenTogetherInTopBar)",
            "val pauseListenHistory by",
            "val baseBg =",
            "CompositionLocalProvider(",
        )
        for anchor in anchors:
            idx = patched.find(anchor)
            if idx != -1:
                line_start = patched.rfind("\n", 0, idx)
                insert_at = line_start if line_start != -1 else idx
                patched = patched[:insert_at] + decl_block + patched[insert_at:]
                notes.append(f"Injected missing `ditchOfflineMode` state before `{anchor}`")
                break
    elif has_local_decl:
        # Ensure declaration appears BEFORE the first remaining usage of `ditchOfflineMode`
        decl_match = re.search(
            r"(?m)^([ \t]*val\s*\(\s*ditchOfflineMode\s*,\s*setDitchOfflineMode\s*\)\s*=\s*rememberPreference\([^)]*\))",
            patched,
            flags=re.DOTALL,
        )
        use_match = re.search(r"(?<![.\w])ditchOfflineMode(?!\w)", patched)
        if decl_match and use_match and use_match.start() < decl_match.start():
            # Hoist declaration before the earliest usage line
            decl_text = decl_match.group(1)
            patched_no_decl = patched[: decl_match.start()] + patched[decl_match.end() :]
            first_use = re.search(r"(?<![.\w])ditchOfflineMode(?!\w)", patched_no_decl)
            if first_use:
                line_start = patched_no_decl.rfind("\n", 0, first_use.start())
                insert_at = line_start if line_start != -1 else 0
                patched = (
                    patched_no_decl[:insert_at]
                    + "\n"
                    + decl_text
                    + "\n"
                    + patched_no_decl[insert_at:]
                )
                notes.append("Hoisted `ditchOfflineMode` declaration above its first reference")

    if patched != original:
        if not dry_run:
            main_kt.write_text(patched, encoding="utf-8", newline="\n")
        return True, notes
    return False, []


def fix_icon_references(
    src: str,
    drawable_stems: Set[str],
    mipmap_stems: Set[str],
    best_drawable: Dict[str, str],
    best_mipmap: Dict[str, str],
) -> Tuple[str, List[str]]:
    """Patch unresolved `R.drawable.ic_ditch_icon_1..3` / mipmap IDs to exact on-disk resources."""
    notes: List[str] = []

    def _replace_drawable(match: re.Match[str]) -> str:
        stem, idx = match.group(1), match.group(2)
        if stem in drawable_stems:
            return match.group(0)
        if idx in best_drawable:
            notes.append(f"R.drawable.{stem} -> R.drawable.{best_drawable[idx]}")
            return f"R.drawable.{best_drawable[idx]}"
        if idx in best_mipmap:
            notes.append(f"R.drawable.{stem} -> R.mipmap.{best_mipmap[idx]}")
            return f"R.mipmap.{best_mipmap[idx]}"
        return match.group(0)

    def _replace_mipmap(match: re.Match[str]) -> str:
        stem, idx = match.group(1), match.group(2)
        if stem in mipmap_stems:
            return match.group(0)
        if idx in best_mipmap:
            notes.append(f"R.mipmap.{stem} -> R.mipmap.{best_mipmap[idx]}")
            return f"R.mipmap.{best_mipmap[idx]}"
        return match.group(0)

    src = re.sub(
        r"\bR\.drawable\.((?:ic_)?ditch_(?:icon_)?([123])(?:_preview)?)\b",
        _replace_drawable,
        src,
    )
    src = re.sub(
        r"\bR\.mipmap\.((?:ic_(?:launcher_)?)?ditch_(?:icon_)?([123])(?:_round)?)\b",
        _replace_mipmap,
        src,
    )
    return src, notes


def strip_comments_and_strings(code: str) -> str:
    """Mask string literals and comments so symbol scanning never triggers false positives."""
    out = re.sub(r"/\*.*?\*/", " ", code, flags=re.DOTALL)
    out = re.sub(r"//[^\n]*", " ", out)
    out = re.sub(r'"""[\s\S]*?"""', '""', out)
    out = re.sub(r'"(?:\\.|[^"\\])*"', '""', out)
    return out


def fix_circle_to_circleshape(src: str) -> Tuple[str, bool]:
    """Replace unresolved standalone `Circle` shape references with `CircleShape`."""
    changed = False
    new_lines: List[str] = []
    circle_token = re.compile(r"(?<![.\w])Circle(?!\w)")

    for line in src.splitlines():
        stripped = line.lstrip()
        # Fix bogus `import ...Circle` (unless Material Icon)
        if stripped.startswith("import ") and stripped.endswith(".Circle") and "material.icons" not in stripped:
            new_lines.append("import androidx.compose.foundation.shape.CircleShape")
            changed = True
            continue

        if stripped.startswith("//") or stripped.startswith("*") or stripped.startswith("import ") or stripped.startswith("package "):
            new_lines.append(line)
            continue

        # Split inline comment so we only rewrite code part
        code_part, sep, comment_part = line.partition("//")
        if re.search(r"\b(class|object|interface|fun)\s+Circle\b", code_part):
            new_lines.append(line)
            continue

        # Replace standalone `Circle` outside double-quoted strings
        parts = re.split(r'("(?:\\.|[^"\\])*")', code_part)
        line_changed = False
        for i in range(0, len(parts), 2):
            replaced = circle_token.sub("CircleShape", parts[i])
            if replaced != parts[i]:
                parts[i] = replaced
                line_changed = True
        if line_changed:
            changed = True
            new_lines.append("".join(parts) + sep + comment_part)
        else:
            new_lines.append(line)

    result = "\n".join(new_lines) + ("\n" if src.endswith("\n") else "")
    return result, changed


def ensure_missing_imports(src: str) -> Tuple[str, List[str]]:
    """Add any missing Android/Java/Compose imports for symbols referenced in `src`."""
    existing_imports = set(re.findall(r"^import\s+([^\s]+)", src, flags=re.MULTILINE))
    existing_simple_names = {
        imp.rsplit(".", 1)[-1] for imp in existing_imports if not imp.endswith(".*")
    }
    wildcard_pkgs = {imp[:-2] for imp in existing_imports if imp.endswith(".*")}

    # Strip package/import lines, comments, and strings before scanning symbols
    body_only = re.sub(r"^(?:package|import)\s+[^\n]+$", "", src, flags=re.MULTILINE)
    code_scan = strip_comments_and_strings(body_only)

    to_add: List[str] = []

    for symbol, fqn in SYMBOL_IMPORTS.items():
        pkg, simple = fqn.rsplit(".", 1)
        if fqn in existing_imports or pkg in wildcard_pkgs or simple in existing_simple_names:
            continue
        # Skip if locally declared in this file
        if re.search(rf"\b(?:class|object|interface|enum\s+class|typealias|fun|val)\s+{re.escape(symbol)}\b", code_scan):
            continue
        # Match standalone symbol reference (not a member access like `.Size` or `.Color`)
        if re.search(rf"(?<![.\w]){re.escape(symbol)}(?!\w)", code_scan):
            to_add.append(fqn)
            existing_imports.add(fqn)
            existing_simple_names.add(simple)

    for prefix, wildcard_import in ICON_PACK_IMPORTS:
        if prefix in code_scan and wildcard_import not in existing_imports:
            to_add.append(wildcard_import)
            existing_imports.add(wildcard_import)

    if not to_add:
        return src, []

    import_lines = "\n".join(f"import {imp}" for imp in sorted(set(to_add)))
    existing_matches = list(re.finditer(r"^import\s+[^\n]+$", src, flags=re.MULTILINE))
    if existing_matches:
        insert_pos = existing_matches[-1].end()
        patched = src[:insert_pos] + "\n" + import_lines + src[insert_pos:]
    else:
        pkg_match = re.search(r"^package\s+[^\n]+$", src, flags=re.MULTILINE)
        insert_pos = pkg_match.end() if pkg_match else 0
        patched = src[:insert_pos] + "\n\n" + import_lines + src[insert_pos:]

    return patched, sorted(set(to_add))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Part 5: Fix Ditch/Mornye Kotlin resource & import errors.")
    parser.add_argument("--repo-root", type=str, default=None, help="Path to Meld repo root.")
    parser.add_argument("--dry-run", action="store_true", help="Preview patches without writing.")
    args = parser.parse_args(argv)

    repo_root = detect_repo_root(args.repo_root)
    res_dir = repo_root / "app" / "src" / "main" / "res"
    base_kt = resolve_kotlin_base(repo_root)

    drawable_stems, mipmap_stems, best_drawable, best_mipmap = discover_icon_resources(res_dir)
    symbol_packages = discover_kotlin_symbol_packages(base_kt)
    targets = collect_target_kotlin_files(base_kt)

    print(f"[INFO] Repo root      : {repo_root}")
    print(f"[INFO] Icon drawables : {best_drawable}")
    print(f"[INFO] Icon mipmaps   : {best_mipmap}")
    print(f"[INFO] Dynamic symbols: {symbol_packages}")
    print(f"[INFO] Scanning {len(targets)} Ditch/Mornye Kotlin file(s) + MainActivity.kt...\n")

    updated = 0

    # Fix 1: MainActivity.kt (`ditchOfflineMode` import / declaration scope)
    main_kt = base_kt / "MainActivity.kt"
    main_changed, main_notes = fix_main_activity_offline_mode(main_kt, symbol_packages, args.dry_run)
    if main_changed:
        updated += 1
        prefix = "[DRY-RUN] " if args.dry_run else ""
        print(f"{prefix}[FIXED] {main_kt.relative_to(repo_root)}")
        for note in main_notes:
            print(f"        - {note}")

    dynamic_check_list = (
        "AudioQualityReport",
        "HiResAudioAnalyzer",
        "AudioAuthenticityVerdict",
        "DitchAudioQualityBadge",
    )

    for kt_file in targets:
        original = kt_file.read_text(encoding="utf-8")
        patched = original
        changes: List[str] = []

        # Fix 2: `@MipmapRes` -> `@DrawableRes`
        patched, mipmap_fixed = fix_mipmap_res(patched)
        if mipmap_fixed:
            changes.append("@MipmapRes -> @DrawableRes")

        # Fix 3: Backslash & regex escapes in MornyeDuplicateFilter, MornyeExtensionRepository, PixelPlayerImporter
        patched, regex_notes = fix_regex_and_escapes(kt_file, patched)
        changes.extend(regex_notes)

        # Fix 4 & 5: Dynamic package discovery imports for AudioQualityReport, HiResAudioAnalyzer, DitchAudioQualityBadge
        patched, dyn_imports = fix_dynamic_symbol_imports(patched, symbol_packages, dynamic_check_list)
        if dyn_imports:
            changes.append(f"+{len(dyn_imports)} dynamic import(s): {', '.join(dyn_imports)}")

        patched, icon_notes = fix_icon_references(
            patched, drawable_stems, mipmap_stems, best_drawable, best_mipmap
        )
        changes.extend(icon_notes)

        patched, circle_fixed = fix_circle_to_circleshape(patched)
        if circle_fixed:
            changes.append("Circle -> CircleShape")

        patched, added_imports = ensure_missing_imports(patched)
        if added_imports:
            changes.append(f"+{len(added_imports)} import(s): {', '.join(added_imports)}")

        if patched != original:
            updated += 1
            rel = kt_file.relative_to(repo_root)
            prefix = "[DRY-RUN] " if args.dry_run else ""
            print(f"{prefix}[FIXED] {rel}")
            for note in changes:
                print(f"        - {note}")
            if not args.dry_run:
                kt_file.write_text(patched, encoding="utf-8", newline="\n")

    print("\n" + "=" * 60)
    print(f"Part 5 Compile Fixer Done — {updated} file(s) patched.")
    print("Run: ./gradlew assembleFossDebug")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
