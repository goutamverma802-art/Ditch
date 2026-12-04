from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KT = ROOT / "app/src/main/kotlin/com/metrolist/music"

nav = KT / "ui/screens/NavigationBuilder.kt"
if nav.exists():
    src = nav.read_text(encoding="utf-8")
    # Locate which file defines HiResAnalyzerScreen so we import its exact package
    target_pkg = "com.metrolist.music.ui.screens.ditch"
    for p in KT.rglob("*.kt"):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if "fun HiResAnalyzerScreen" in txt:
            for ln in txt.splitlines():
                if ln.startswith("package "):
                    target_pkg = ln.replace("package ", "").strip()
                    break
            break
    imp = f"import {target_pkg}.HiResAnalyzerScreen"
    if imp not in src:
        src = src.replace(
            "package com.metrolist.music.ui.screens\n",
            f"package com.metrolist.music.ui.screens\n\n{imp}\n",
            1
        )
    nav.write_text(src, encoding="utf-8")
    print(f"[FIXED] Added {imp} to NavigationBuilder.kt")
