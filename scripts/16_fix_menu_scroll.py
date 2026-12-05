import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KT = ROOT / "app/src/main/kotlin/com/metrolist/music"

for kt_file in KT.rglob("*.kt"):
    txt = kt_file.read_text(encoding="utf-8", errors="ignore")
    if "PlayerMenu" in txt and ".verticalScroll(" in txt:
        new_txt = re.sub(r'\.verticalScroll\s*\(\s*rememberScrollState\s*\(\s*\)\s*\)', '', txt)
        if new_txt != txt:
            kt_file.write_text(new_txt, encoding="utf-8")
            print(f"[FIXED] Removed nested verticalScroll in {kt_file.name}")
