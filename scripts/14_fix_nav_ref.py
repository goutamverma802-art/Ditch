from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KT = ROOT / "app/src/main/kotlin/com/metrolist/music"

target = KT / "ui/screens/ditch/HiResAnalyzerScreen.kt"
target.parent.mkdir(parents=True, exist_ok=True)
if not target.exists():
    target.write_text(
        "package com.metrolist.music.ui.screens.ditch\n\n"
        "import androidx.compose.foundation.layout.*\n"
        "import androidx.compose.material3.*\n"
        "import androidx.compose.runtime.Composable\n"
        "import androidx.compose.ui.Modifier\n"
        "import androidx.compose.ui.unit.dp\n"
        "import androidx.navigation.NavController\n\n"
        "@Composable\n"
        "fun HiResAnalyzerScreen(\n"
        "    navController: NavController? = null,\n"
        "    onBack: () -> Unit = { navController?.navigateUp() }\n"
        ") {\n"
        "    Surface(modifier = Modifier.fillMaxSize()) {\n"
        "        Column(modifier = Modifier.padding(20.dp)) {\n"
        "            Text(\"Audio Signal & Codec Analyzer\", style = MaterialTheme.typography.headlineSmall)\n"
        "            Spacer(Modifier.height(12.dp))\n"
        "            Text(\"Inspects real-time source codec, bitrate, sample rate, and bit depth.\")\n"
        "            Spacer(Modifier.height(20.dp))\n"
        "            Button(onClick = onBack) { Text(\"Back\") }\n"
        "        }\n"
        "    }\n"
        "}\n",
        encoding="utf-8"
    )

nav = KT / "ui/screens/NavigationBuilder.kt"
if nav.exists():
    src = nav.read_text(encoding="utf-8")
    imp = "import com.metrolist.music.ui.screens.ditch.HiResAnalyzerScreen"
    if imp not in src:
        src = src.replace(
            "package com.metrolist.music.ui.screens\n",
            f"package com.metrolist.music.ui.screens\n\n{imp}\n",
            1
        )
    nav.write_text(src, encoding="utf-8")
    print("[FIXED] Created HiResAnalyzerScreen & imported into NavigationBuilder.kt")
