from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
pm = ROOT / "app/src/main/kotlin/com/metrolist/music/ui/menu/PlayerMenu.kt"

if pm.exists():
    txt = pm.read_text(encoding="utf-8")
    # Fix line 130 playerConnection param if present
    txt = txt.replace(
        "DitchSleepTimerDialog(onDismiss = { showDitchSleepPicker = false })",
        "DitchSleepTimerDialog(playerConnection = playerConnection, onDismiss = { showDitchSleepPicker = false })",
    )
    # Replace openPicker cleanly on line 488
    txt = txt.replace("openPicker()", "showDitchSleepPicker = true")
    txt = txt.replace("openPicker", "{ showDitchSleepPicker = true }")
    # Inject var showDitchSleepPicker right after the opening '{' of fun PlayerMenu(...)
    idx = txt.find("fun PlayerMenu(")
    if idx != -1 and "var showDitchSleepPicker" not in txt:
        brace = txt.find(") {", idx)
        if brace != -1:
            insert_pos = brace + 3
            inject = (
                "\n    var showDitchSleepPicker by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }\n"
                "    if (showDitchSleepPicker) { com.metrolist.music.ui.ditch.glass.DitchSleepTimerDialog(playerConnection = playerConnection, onDismiss = { showDitchSleepPicker = false }) }\n"
            )
            txt = txt[:insert_pos] + inject + txt[insert_pos:]
    pm.write_text(txt, encoding="utf-8")
    print("[FIXED] PlayerMenu openPicker & showDitchSleepPicker")

