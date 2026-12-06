from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KT = ROOT / "app/src/main/kotlin/com/metrolist/music"
pm = KT / "ui/menu/PlayerMenu.kt"

if pm.exists():
    txt = pm.read_text(encoding="utf-8")
    picker_call = ""
    for p in KT.rglob("*.kt"):
        s = p.read_text(encoding="utf-8", errors="ignore")
        if "fun DitchSleepTimerDialog(" in s:
            picker_call = "com.metrolist.music.ui.ditch.glass.DitchSleepTimerDialog(onDismiss = { showDitchSleepPicker = false })"
            break
    if not picker_call:
        picker_call = (
            "androidx.compose.material3.AlertDialog("
            "onDismissRequest = { showDitchSleepPicker = false }, "
            "title = { androidx.compose.material3.Text(\"Sleep Timer\") }, "
            "text = { androidx.compose.foundation.layout.Column { "
            "listOf(15, 30, 45, 60).forEach { mins -> "
            "androidx.compose.material3.TextButton(onClick = { "
            "com.metrolist.music.ditch.playback.DitchSleepTimerManager.start(mins); "
            "showDitchSleepPicker = false "
            "}) { androidx.compose.material3.Text(\"$mins minutes\") } } } }, "
            "confirmButton = { androidx.compose.material3.TextButton(onClick = { showDitchSleepPicker = false }) { androidx.compose.material3.Text(\"Close\") } })"
        )

    if "openPicker" in txt:
        txt = txt.replace("onClick = openPicker", "onClick = { showDitchSleepPicker = true }")
        txt = txt.replace("openPicker()", "showDitchSleepPicker = true")
        if "var showDitchSleepPicker" not in txt:
            txt = txt.replace(
                "val playerConnection = LocalPlayerConnection.current ?: return",
                "val playerConnection = LocalPlayerConnection.current ?: return\n"
                "    var showDitchSleepPicker by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }\n"
                f"    if (showDitchSleepPicker) {{ {picker_call} }}",
                1
            )
    pm.write_text(txt, encoding="utf-8")
    print("[FIXED] Wired openPicker to SleepTimer dialog in PlayerMenu.kt")
