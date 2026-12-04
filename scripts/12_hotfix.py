```python
#!/usr/bin/env python3
"""
Ditch Music (com.ditch.music) — Part 12 Hotfix:
  1. Defines/imports `isFullGlassUi` cleanly across `DitchUiPreferences.kt`,
     `MainActivity.kt`, and `NavigationBuilder.kt`.
  2. Moves any misplaced `@file:OptIn(...)` in `MusicService.kt` above `package`.
  3. Hoists any misplaced `import` lines in `MornyeGlassUiExperience.kt` to the
     top import block and ensures `import androidx.compose.material.icons.Icons`.
  4. Fixes unresolved `.label` on `DitchIconOption` in `DitchAppearanceScreen.kt`
     and `DitchOnboardingScreen.kt` using the exact property declared in
     `DitchIconPreferences.kt` (or `stringResource(...)` / `.name` fallback).
  5. Repairs malformed `DitchUiEngineSelectorCard` / `useLiquidGlass` / `modifier`
     lines in `SettingsScreen.kt`.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence


def save_if_changed(path: Path, text: str, dry_run: bool, stats: Dict[str, int]) -> None:
    norm = text.replace("\r\n", "\n")
    if path.exists() and path.read_text(encoding="utf-8") == norm:
        return
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(norm, encoding="utf-8", newline="\n")
    stats["fixed"] += 1
    print(f"{'[DRY] ' if dry_run else ''}[FIXED] {path}")


def hoist_file_optin_and_imports(src: str, extra_imports: Sequence[str] = ()) -> str:
    file_optins: List[str] = []
    seen_imports = set()
    hoisted_imports: List[str] = []
    body_lines: List[str] = []
    pkg_line: Optional[str] = None

    for line in src.splitlines():
        st = line.strip()
        if st.startswith("@file:OptIn"):
            if st not in file_optins:
                file_optins.append(st)
            continue
        if pkg_line is None and re.match(r"^package\s+[A-Za-z0-9_.]+$", st):
            pkg_line = st
            continue
        if re.match(r"^import\s+[^\s]+", st):
            if st not in seen_imports:
                seen_imports.add(st)
                hoisted_imports.append(st)
            continue
        body_lines.append(line)

    for imp in extra_imports:
        full = f"import {imp}"
        if full not in seen_imports:
            seen_imports.add(full)
            hoisted_imports.append(full)

    top_parts: List[str] = []
    if file_optins:
        top_parts.append("\n".join(file_optins))
    if pkg_line:
        top_parts.append(pkg_line)
    if hoisted_imports:
        top_parts.append("\n".join(hoisted_imports))

    body = "\n".join(body_lines).lstrip("\n")
    trailing = "\n" if src.endswith("\n") else ""
    return ("\n\n".join(top_parts) + ("\n\n" if top_parts else "") + body + trailing)


def fix_ui_prefs_and_full_glass_flag(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    # 1. Ensure DitchUiEngine has `val isFullGlassUi: Boolean` and top-level helper if needed
    prefs_file = base_kt / "constants/DitchUiPreferences.kt"
    if prefs_file.exists():
        s = prefs_file.read_text(encoding="utf-8")
        if "isFullGlassUi" not in s:
            if "val isGlassEnabled: Boolean" in s:
                s = s.replace(
                    "val isGlassEnabled: Boolean get() = this != MATERIAL_YOU",
                    "val isGlassEnabled: Boolean get() = this != MATERIAL_YOU\n    val isFullGlassUi: Boolean get() = this == GLASS_UI",
                )
            elif "enum class DitchUiEngine" in s:
                s = re.sub(
                    r"(enum\s+class\s+DitchUiEngine\b[^{]*\{)",
                    r'\1\n    val isGlassEnabled: Boolean get() = this != MATERIAL_YOU\n    val isFullGlassUi: Boolean get() = name == "GLASS_UI" || name == "TOTAL_GLASS_EFFECT"',
                    s,
                    count=1,
                )
        if "fun DitchUiEngine?.isFullGlassUi()" not in s:
            s = s.rstrip() + "\n\nfun DitchUiEngine?.isFullGlassUi(): Boolean = this?.name == \"GLASS_UI\" || this?.name == \"TOTAL_GLASS_EFFECT\"\n"
        save_if_changed(prefs_file, s, dry_run, stats)

    # 2. MainActivity.kt: define local val isFullGlassUi = ditchUiEngine.isFullGlassUi
    main_kt = base_kt / "MainActivity.kt"
    if main_kt.exists():
        s = main_kt.read_text(encoding="utf-8")
        s = hoist_file_optin_and_imports(s, ("com.metrolist.music.constants.isFullGlassUi",))
        if "val isFullGlassUi" not in s and "val isLiquidGlassMode" in s:
            s = re.sub(
                r"(?m)^([ \t]*val\s+isLiquidGlassMode\b[^\n]*\n)",
                r"\1\g<1>".replace(r"\g<1>", "")
                if False
                else r"\1\1".replace(r"\1\1", "")
                if False
                else "",
            )
            m = re.search(r"(?m)^([ \t]*)val\s+isLiquidGlassMode\b([^\n]*)\n", s)
            if m:
                indent = m.group(1)
                decl = f"{indent}val isFullGlassUi = ditchUiEngine.name == \"GLASS_UI\" || ditchUiEngine.name == \"TOTAL_GLASS_EFFECT\"\n"
                s = s[: m.end()] + decl + s[m.end() :]
        s = re.sub(r"\bditchUiEngine\.isFullGlassUi\b", "isFullGlassUi", s)
        save_if_changed(main_kt, s, dry_run, stats)

    # 3. NavigationBuilder.kt: ensure isFullGlassUi resolves cleanly
    nav_kt = base_kt / "ui/screens/NavigationBuilder.kt"
    if nav_kt.exists():
        s = nav_kt.read_text(encoding="utf-8")
        s = hoist_file_optin_and_imports(
            s,
            (
                "com.metrolist.music.constants.DitchUiEngine",
                "com.metrolist.music.constants.isFullGlassUi",
                "com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine",
            ),
        )
        s = s.replace(
            "LocalDitchUiEngine.current.isFullGlassUi",
            "LocalDitchUiEngine.current.isFullGlassUi()",
        )
        save_if_changed(nav_kt, s, dry_run, stats)


def fix_icon_option_label_refs(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    icon_prefs = base_kt / "constants/DitchIconPreferences.kt"
    prop_type: Optional[str] = None
    prop_name: Optional[str] = None

    if icon_prefs.exists():
        txt = icon_prefs.read_text(encoding="utf-8")
        m = re.search(r"enum\s+class\s+DitchIconOption\s*\((.*?)\)", txt, flags=re.DOTALL)
        if m:
            header = m.group(1)
            for cand in ("label", "title", "nameRes", "titleRes", "labelRes"):
                pm = re.search(
                    rf"(?:@([A-Za-z0-9_]+)\s+)?val\s+{cand}\s*:\s*([A-Za-z0-9_?]+)",
                    header,
                )
                if pm:
                    prop_name = cand
                    prop_type = pm.group(2)
                    break

    for rel in ("ui/screens/ditch/DitchAppearanceScreen.kt", "ui/screens/ditch/DitchOnboardingScreen.kt"):
        p = base_kt / rel
        if not p.exists():
            continue
        s = p.read_text(encoding="utf-8")
        if ".label" in s:
            if prop_name == "label" and prop_type == "String":
                pass
            elif prop_name and prop_type == "Int":
                s = hoist_file_optin_and_imports(s, ("androidx.compose.ui.res.stringResource",))
                s = re.sub(r"\b([A-Za-z_][A-Za-z0-9_]*)\.label\b", rf"stringResource(\1.{prop_name})", s)
            elif prop_name and prop_name != "label":
                s = re.sub(r"\b([A-Za-z_][A-Za-z0-9_]*)\.label\b", rf"\1.{prop_name}", s)
            else:
                s = re.sub(r"\b([A-Za-z_][A-Za-z0-9_]*)\.label\b", r"\1.name", s)
        s = hoist_file_optin_and_imports(s)
        save_if_changed(p, s, dry_run, stats)


def fix_settings_screen_syntax(base_kt: Path, dry_run: bool, stats: Dict[str, int]) -> None:
    st_file = base_kt / "ui/screens/settings/SettingsScreen.kt"
    if not st_file.exists():
        return
    src = st_file.read_text(encoding="utf-8")

    # Remove orphaned lines like `useLiquidGlass = ...` or `modifier = ...` outside calls
    cleaned_lines: List[str] = []
    for line in src.splitlines():
        st = line.strip()
        if re.match(r"^(useLiquidGlass|modifier)\s*=\s*[^,]+,?\s*$", st):
            continue
        cleaned_lines.append(line)
    s = "\n".join(cleaned_lines) + ("\n" if src.endswith("\n") else "")

    top_b = "// >>> DITCH_V4_SETTINGS_TOP_PIN"
    top_e = "// <<< DITCH_V4_SETTINGS_TOP_PIN"
    clean_card = "\n".join([
        f"        {top_b}",
        "        DitchUiEngineSelectorCard(",
        "            useLiquidGlass = LocalDitchUiEngine.current.isGlassEnabled,",
        "            modifier = Modifier.fillMaxWidth(),",
        "        )",
        "        Spacer(modifier = Modifier.height(14.dp))",
        f"        {top_e}",
    ])

    if top_b in s and top_e in s:
        s = re.sub(rf"[ \t]*{re.escape(top_b)}.*?{re.escape(top_e)}", clean_card, s, flags=re.DOTALL)
    else:
        s = re.sub(
            r"(?m)^[ \t]*DitchUiEngineSelectorCard\s*\([^)]*\)\s*\n?",
            clean_card + "\n",
            s,
        )

    s = hoist_file_optin_and_imports(
        s,
        extra_imports=(
            "androidx.compose.foundation.layout.fillMaxWidth",
            "com.metrolist.music.ui.ditch.glass.LocalDitchUiEngine",
            "com.metrolist.music.ui.screens.ditch.DitchUiEngineSelectorCard",
        ),
    )
    save_if_changed(st_file, s, dry_run, stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Part 12 Hotfix: Resolve final 5 Kotlin compile errors.")
    ap.add_argument("--repo-root", type=str, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo_root).expanduser().resolve() if args.repo_root else (
        Path.cwd().resolve() if (Path.cwd() / "app/src/main").exists() else Path(__file__).resolve().parent.parent
    )
    base_kt = root / "app/src/main/kotlin/com/metrolist/music"
    stats = {"fixed": 0}

    fix_ui_prefs_and_full_glass_flag(base_kt, args.dry_run, stats)

    svc_file = base_kt / "playback/MusicService.kt"
    if svc_file.exists():
        save_if_changed(
            svc_file,
            hoist_file_optin_and_imports(
                svc_file.read_text(encoding="utf-8"),
                ("com.metrolist.music.ditch.playback.DitchLocalMediaSupport",),
            ),
            args.dry_run,
            stats,
        )

    ui_file = base_kt / "ui/ditch/glass/MornyeGlassUiExperience.kt"
    if ui_file.exists():
        save_if_changed(
            ui_file,
            hoist_file_optin_and_imports(
                ui_file.read_text(encoding="utf-8"),
                (
                    "androidx.compose.material.icons.Icons",
                    "androidx.compose.material.icons.automirrored.rounded.QueueMusic",
                    "androidx.compose.material.icons.rounded.MoreVert",
                    "androidx.compose.material.icons.rounded.SkipNext",
                    "androidx.compose.material.icons.rounded.SkipPrevious",
                ),
            ),
            args.dry_run,
            stats,
        )

    fix_icon_option_label_refs(base_kt, args.dry_run, stats)
    fix_settings_screen_syntax(base_kt, args.dry_run, stats)

    print(f"\nPart 12 Hotfix Done — {stats['fixed']} file(s) patched.")
    print("Run: ./gradlew assembleFossRelease")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
