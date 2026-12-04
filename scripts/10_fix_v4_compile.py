```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 10: V4 Final Kotlin Compile Fixer
Resolves the 3 remaining Kotlin issues across MusicService.kt,
MornyeGlassUiExperience.kt, and SettingsScreen.kt cleanly.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Dict, Optional, Sequence


def save_if_changed(path: Path, text: str, dry_run: bool, stats: Dict[str, int]) -> None:
    norm = text.replace("\r\n", "\n")
    if path.exists() and path.read_text(encoding="utf-8") == norm:
        return
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(norm, encoding="utf-8", newline="\n")
    stats["fixed"] += 1
    print(f"{'[DRY] ' if dry_run else ''}[FIXED] {path}")


def hoist_and_dedupe_imports(src: str, extra_imports: Sequence[str] = ()) -> str:
    seen = set()
    hoisted = []
    body_lines = []
    pkg_line = None

    for line in src.splitlines():
        st = line.strip()
        if pkg_line is None and re.match(r"^package\s+[A-Za-z0-9_.]+$", st):
            pkg_line = st
            continue
        if re.match(r"^import\s+[^\s]+", st):
            if st not in seen:
                seen.add(st)
                hoisted.append(st)
            continue
        body_lines.append(line)

    for imp in extra_imports:
        full = f"import {imp}"
        if full not in seen:
            seen.add(full)
            hoisted.append(full)

    header_parts = []
    if pkg_line:
        header_parts.append(pkg_line)
    if hoisted:
        header_parts.append("\n".join(hoisted))

    body = "\n".join(body_lines).lstrip("\n")
    trailing = "\n" if src.endswith("\n") else ""
    return ("\n\n".join(header_parts) + ("\n\n" if header_parts else "") + body + trailing)


def fix_music_service(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    svc = base_kt / "playback/MusicService.kt"
    if not svc.exists():
        return
    src = svc.read_text(encoding="utf-8")
    fixed = hoist_and_dedupe_imports(
        src,
        extra_imports=("com.metrolist.music.ditch.playback.DitchLocalMediaSupport",),
    )
    save_if_changed(svc, fixed, dry_run, stats)


def fix_mornye_glass_ui(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    ui_file = base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt"
    if not ui_file.exists():
        return
    src = ui_file.read_text(encoding="utf-8")

    # Replace __MENU_ACTION__ placeholder cleanly with a real menu action
    menu_replacement = (
        "runCatching {\n"
        "                            menuState.show {\n"
        "                                MornyeLosslessDownloader.enqueueDownload(\n"
        "                                    ctx, song.id, song.title, artistStr, song.album?.title,\n"
        "                                )\n"
        "                            }\n"
        "                        }.onFailure {\n"
        "                            MornyeLosslessDownloader.enqueueDownload(\n"
        "                                ctx, song.id, song.title, artistStr, song.album?.title,\n"
        "                            )\n"
        "                        }"
    )
    src = src.replace("__MENU_ACTION__", menu_replacement)

    fixed = hoist_and_dedupe_imports(
        src,
        extra_imports=(
            "androidx.compose.material.icons.Icons",
            "androidx.compose.material.icons.automirrored.rounded.QueueMusic",
            "androidx.compose.material.icons.rounded.MoreVert",
            "androidx.compose.material.icons.rounded.SkipNext",
            "androidx.compose.material.icons.rounded.SkipPrevious",
            "com.metrolist.music.ui.component.BottomSheetState",
            "com.metrolist.music.ui.component.DitchAudioQualityBadge",
            "com.metrolist.music.ui.component.LocalDitchOfflineMode",
            "com.metrolist.music.ui.component.LocalMenuState",
        ),
    )
    save_if_changed(ui_file, fixed, dry_run, stats)


def fix_settings_screen(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    st_file = base_kt / "ui/screens/settings/SettingsScreen.kt"
    if not st_file.exists():
        return
    src = st_file.read_text(encoding="utf-8")

    # Repair any malformed or misplaced DitchUiEngineSelectorCard block in SettingsScreen
    top_b, top_e = "// >>> DITCH_V4_SETTINGS_TOP_PIN", "// <<< DITCH_V4_SETTINGS_TOP_PIN"
    clean_block = "\n".join([
        f"        {top_b}",
        "        DitchUiEngineSelectorCard(",
        "            useLiquidGlass = LocalDitchUiEngine.current.isGlassEnabled,",
        "            modifier = Modifier.fillMaxWidth(),",
        "        )",
        "        Spacer(modifier = Modifier.height(14.dp))",
        f"        {top_e}",
    ])

    if top_b in src and top_e in src:
        src = re.sub(rf"[ \t]*{re.escape(top_b)}.*?{re.escape(top_e)}", clean_block, src, flags=re.DOTALL)
    else:
        src = re.sub(
            r"(?m)^[ \t]*DitchUiEngineSelectorCard\s*\([^)]*\)\s*\n?",
            clean_block + "\n",
            src,
        )

    fixed = hoist_and_dedupe_imports(
        src,
        extra_imports=(
            "androidx.compose.foundation.layout.fillMaxWidth",
            "com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine",
            "com.metrolist.music.ui.screens.ditch.DitchUiEngineSelectorCard",
        ),
    )
    save_if_changed(st_file, fixed, dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 10: Fix final V4 Kotlin compile issues.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"fixed": 0}

    fix_music_service(base_kt, args.dry_run, stats)
    fix_mornye_glass_ui(base_kt, args.dry_run, stats)
    fix_settings_screen(base_kt, args.dry_run, stats)

    print(f"\nPart 10 Final Fixer Done — {stats['fixed']} file(s) updated.")
    print("Run: ./gradlew assembleFossRelease")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
