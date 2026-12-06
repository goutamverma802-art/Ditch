import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
pm = ROOT / "app/src/main/kotlin/com/metrolist/music/ui/menu/PlayerMenu.kt"

if pm.exists():
    txt = pm.read_text(encoding="utf-8")
    # Fix line 130: pass playerConnection to DitchSleepTimerDialog if needed
    txt = txt.replace(
        "DitchSleepTimerDialog(onDismiss = { showDitchSleepPicker = false })",
        "DitchSleepTimerDialog(playerConnection = playerConnection, onDismiss = { showDitchSleepPicker = false })",
    )
    # Inject var showDitchSleepPicker right after fun PlayerMenu(...) {
    if "var showDitchSleepPicker" not in txt:
        txt = re.sub(
            r'(fun\s+PlayerMenu\s*\([^)]*\)\s*\{)',
            r'\1\n    var showDitchSleepPicker by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }\n'
            r'    if (showDitchSleepPicker) { com.metrolist.music.ui.ditch.glass.DitchSleepTimerDialog(playerConnection = playerConnection, onDismiss = { showDitchSleepPicker = false }) }',
            txt,
            count=1,
            flags=re.DOTALL,
        )
    pm.write_text(txt, encoding="utf-8")
    print("[FIXED] Declared showDitchSleepPicker & passed playerConnection in PlayerMenu.kt")
