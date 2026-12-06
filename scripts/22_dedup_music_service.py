from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ms = ROOT / "app/src/main/kotlin/com/metrolist/music/playback/MusicService.kt"
if ms.exists():
    lines = ms.read_text(encoding="utf-8").splitlines()
    seen = set()
    out = []
    for ln in lines:
        if "DitchLocalMediaSupport" in ln and ln.strip().startswith("import "):
            if "DitchLocalMediaSupport" in seen:
                continue
            seen.add("DitchLocalMediaSupport")
        out.append(ln)
    ms.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("[FIXED] Deduplicated DitchLocalMediaSupport import in MusicService.kt")
