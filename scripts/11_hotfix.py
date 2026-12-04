import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KT = ROOT / "app/src/main/kotlin/com/metrolist/music"

def hoist_clean(text: str, extra_imports=None) -> str:
    lines = text.splitlines()
    file_annots = []
    pkg_line = ""
    imports = set(extra_imports or [])
    body = []

    for line in lines:
        s = line.strip()
        if s.startswith("@file:"):
            if s not in file_annots:
                file_annots.append(s)
        elif s.startswith("package ") and not pkg_line:
            pkg_line = line
        elif s.startswith("import "):
            imports.add(s)
        else:
            body.append(line)

    out = []
    if file_annots:
        out.extend(file_annots)
    if pkg_line:
        out.append(pkg_line)
        out.append("")
    if imports:
        out.extend(sorted(imports))
        out.append("")
    out.extend(body)
    return "\n".join(out) + "\n"

ms = KT / "playback/MusicService.kt"
if ms.exists():
    ms.write_text(hoist_clean(ms.read_text(encoding="utf-8")), encoding="utf-8")
    print("[FIXED] MusicService.kt")

mg = KT / "ui/ditch/glass/MornyeGlassUiExperience.kt"
if mg.exists():
    raw = mg.read_text(encoding="utf-8")
    # Remove any stray standalone ')' or broken import remnant lines at top-level
    fixed_lines = []
    for ln in raw.splitlines():
        st = ln.strip()
        if st in (")", "},", ");"):
            continue
        fixed_lines.append(ln)
    raw = "\n".join(fixed_lines)
    raw = hoist_clean(
        raw,
        extra_imports=[
            "import androidx.compose.material.icons.Icons",
            "import androidx.compose.material.icons.rounded.*",
            "import androidx.compose.material.icons.automirrored.rounded.*",
        ]
    )
    mg.write_text(raw, encoding="utf-8")
    print("[FIXED] MornyeGlassUiExperience.kt")

ss = KT / "ui/screens/settings/SettingsScreen.kt"
if ss.exists():
    src = ss.read_text(encoding="utf-8")
    # Strip any broken injected DitchUiEngineSelectorCard item block cleanly
    src = re.sub(
        r'item\s*\(\s*key\s*=\s*"ditch_ui_engine_top"\s*\)\s*\{.*?\n\s*\}',
        '',
        src,
        flags=re.DOTALL
    )
    cleaned = []
    skip = False
    for line in src.splitlines():
        if "DitchUiEngineSelectorCard(" in line:
            skip = True
            continue
        if skip:
            if ")" in line:
                skip = False
            continue
        if line.strip() == ")" and cleaned and "item(" in cleaned[-1]:
            continue
        cleaned.append(line)
    src = "\n".join(cleaned)
    src = hoist_clean(src)
    ss.write_text(src, encoding="utf-8")
    print("[FIXED] SettingsScreen.kt")
