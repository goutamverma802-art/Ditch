```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 5: Kotlin Compile & Import Fixer
=====================================================================

Compact, idempotent Python 3 script that scans all generated Ditch/Mornye
Kotlin files under `app/src/main/kotlin/com/metrolist/music/` and fixes:
  1. Unresolved icon resource references (`ic_ditch_icon_1..3` / preview names)
     by resolving them directly against the real drawables & mipmaps on disk.
  2. Unresolved `Circle` references in Mornye Liquid Glass files -> `CircleShape`
     plus `import androidx.compose.foundation.shape.CircleShape`.
  3. Missing standard Android, Java NIO, Compose geometry/graphics, and
     Material Rounded Icon imports across `HiResAudioAnalyzer.kt`,
     `DitchStorageManager.kt`, `DitchPixelPlayerSettings*.kt`, and all other
     Ditch/Mornye Kotlin modules without introducing ambiguous wildcards.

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
    targets = collect_target_kotlin_files(base_kt)

    print(f"[INFO] Repo root     : {repo_root}")
    print(f"[INFO] Icon drawables: {best_drawable}")
    print(f"[INFO] Icon mipmaps  : {best_mipmap}")
    print(f"[INFO] Scanning {len(targets)} Ditch/Mornye Kotlin file(s)...\n")

    updated = 0
    for kt_file in targets:
        original = kt_file.read_text(encoding="utf-8")
        patched = original
        changes: List[str] = []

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
