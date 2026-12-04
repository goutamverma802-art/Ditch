import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KT = ROOT / "app/src/main/kotlin/com/metrolist/music"

def hoist_imports_and_file_annotations(text: str, extra_imports=None) -> str:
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
    ms.write_text(hoist_imports_and_file_annotations(ms.read_text(encoding="utf-8")), encoding="utf-8")
    print("[FIXED] MusicService.kt")

mg = KT / "ui/ditch/glass/MornyeGlassUiExperience.kt"
if mg.exists():
    mg.write_text(
        hoist_imports_and_file_annotations(
            mg.read_text(encoding="utf-8"),
            extra_imports=["import androidx.compose.material.icons.Icons"]
        ),
        encoding="utf-8"
    )
    print("[FIXED] MornyeGlassUiExperience.kt")

ss = KT / "ui/screens/settings/SettingsScreen.kt"
if ss.exists():
    src = ss.read_text(encoding="utf-8")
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
        cleaned.append(line)
    src = "\n".join(cleaned)
    src = hoist_imports_and_file_annotations(
        src,
        extra_imports=[
            "import androidx.compose.foundation.layout.fillMaxWidth",
            "import androidx.compose.ui.Modifier",
            "import com.metrolist.music.constants.LocalDitchUiEngine",
            "import com.metrolist.music.ui.screens.ditch.DitchUiEngineSelectorCard",
        ]
    )
    if "DitchUiEngineSelectorCard(" not in src:
        src = re.sub(
            r'(LazyColumn\s*\([^{]*\{)',
            r'\1\n        item(key = "ditch_ui_engine_top") {\n            DitchUiEngineSelectorCard(\n                useLiquidGlass = LocalDitchUiEngine.current.isGlassEnabled,\n                modifier = Modifier.fillMaxWidth()\n            )\n        }',
            src,
            count=1
        )
    ss.write_text(src, encoding="utf-8")
    print("[FIXED] SettingsScreen.kt")
