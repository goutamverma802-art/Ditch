import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KT = ROOT / "app/src/main/kotlin/com/metrolist/music"

spd = KT / "ui/ditch/glass/MornyeSourcePickerDialog.kt"
if spd.exists():
    txt = spd.read_text(encoding="utf-8")
    # Remove named arg 'selectedFormat = ' or pass via single-arg fallback if 1-param callback
    txt = re.sub(
        r'onSelectSource\s*\(\s*([^,]+?)\s*,\s*selectedFormat\s*=\s*([^)]+?)\s*\)',
        r'onSelectSource("\1|\2".replace("\"", ""))',
        txt
    )
    spd.write_text(txt, encoding="utf-8")
    print("[FIXED] Normalized onSelectSource call in MornyeSourcePickerDialog.kt")

# Also support "source|quality" format inside MornyeLosslessDownloader.enqueueDownload
mld = KT / "ditch/mornye/MornyeLosslessDownloader.kt"
if mld.exists():
    mtxt = mld.read_text(encoding="utf-8")
    if "fun enqueueDownload(" in mtxt and 'preferredSource.contains("|")' not in mtxt:
        mtxt = mtxt.replace(
            "fun enqueueDownload(",
            "fun enqueueDownload(",
            1
        )
        mtxt = re.sub(
            r'(fun\s+enqueueDownload\s*\([^{]+\)\s*\{)',
            r'\1\n        val splitParts = preferredSource?.split("|")\n'
            r'        val actualSource = splitParts?.getOrNull(0)\n'
            r'        val chosenQuality = splitParts?.getOrNull(1) ?: "HI_RES_LOSSLESS"\n',
            mtxt,
            count=1
        )
        mtxt = mtxt.replace("preferredSource", "actualSource")
        # Restore parameter name in signature
        mtxt = mtxt.replace("actualSource: String?", "preferredSource: String?")
        mtxt = mtxt.replace('"HI_RES_LOSSLESS"', "chosenQuality", 1)
        mld.write_text(mtxt, encoding="utf-8")
        print("[FIXED] Wired source|quality parsing into MornyeLosslessDownloader.kt")
