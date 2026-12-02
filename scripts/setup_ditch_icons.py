```python
#!/usr/bin/env python3
"""
Generates all 34 adaptive launcher icons (ic_ditch_icon_01 .. ic_ditch_icon_34)
for Ditch so AndroidManifest.xml compiles cleanly on the very first build.

Usage:
  1. Create a folder named `ditch_icons/` at the repo root.
  2. Drop up to 34 images named `01.jpg`, `02.jpg`, `03.jpg`, ... `34.png`
     (PNG, JPG, JPEG, or WEBP).
     - Recommended mapping for your 3 initial artworks:
         ditch_icons/01.jpg  <- 1000043029.jpg (Iridescent Rainbow Vinyl)
         ditch_icons/02.jpg  <- 1000043027.jpg (Vintage Indigo Turntable - white bg)
         ditch_icons/03.jpg  <- 1000043026.jpg (Camera Lens Graffiti Tunnel)
  3. Run:
         python3 scripts/setup_ditch_icons.py --light-bg 02
  4. Any slot without an image automatically receives a crisp vector vinyl
     placeholder so Gradle builds with zero missing resource errors.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

TOTAL_SLOTS = 34
SUPPORTED_EXTS = (".png", ".jpg", ".jpeg", ".webp")

PLACEHOLDER_VINYL_VECTOR = """<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp"
    android:height="108dp"
    android:viewportWidth="108"
    android:viewportHeight="108">
    <!-- Outer vinyl disc -->
    <path
        android:fillColor="#18181B"
        android:pathData="M54,18 A36,36 0 1,0 54,90 A36,36 0 1,0 54,18 Z" />
    <!-- Groove rings -->
    <path
        android:strokeColor="#3F3F46"
        android:strokeWidth="1.2"
        android:fillColor="#00000000"
        android:pathData="M54,24 A30,30 0 1,0 54,84 A30,30 0 1,0 54,24 Z" />
    <path
        android:strokeColor="#3F3F46"
        android:strokeWidth="1.0"
        android:fillColor="#00000000"
        android:pathData="M54,30 A24,24 0 1,0 54,78 A24,24 0 1,0 54,30 Z" />
    <!-- Center label -->
    <path
        android:fillColor="#E11D48"
        android:pathData="M54,42 A12,12 0 1,0 54,66 A12,12 0 1,0 54,42 Z" />
    <!-- Spindle hole -->
    <path
        android:fillColor="#09090B"
        android:pathData="M54,51 A3,3 0 1,0 54,57 A3,3 0 1,0 54,51 Z" />
</vector>
"""


def find_source_image(source_dir: Path, slot: int) -> Path | None:
    prefixes = [f"{slot:02d}", f"ditch_icon_{slot:02d}", str(slot)]
    for prefix in prefixes:
        for ext in SUPPORTED_EXTS:
            candidate = source_dir / f"{prefix}{ext}"
            if candidate.is_file():
                return candidate
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Ditch 34-slot adaptive launcher icons.")
    parser.add_argument(
        "--source",
        default="ditch_icons",
        help="Directory containing slot artwork files (01.jpg .. 34.png).",
    )
    parser.add_argument(
        "--light-bg",
        nargs="*",
        default=["02"],
        help="Slot numbers (e.g. 02 07) that use a white adaptive background instead of black.",
    )
    parser.add_argument(
        "--inset",
        default="14%",
        help="Adaptive icon safe-zone inset for raster images (default: 14%%).",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    source_dir = (repo_root / args.source).resolve()
    res_dir = repo_root / "app" / "src" / "main" / "res"
    drawable_dir = res_dir / "drawable"
    nodpi_dir = res_dir / "drawable-nodpi"
    mipmap_dir = res_dir / "mipmap-anydpi-v26"

    drawable_dir.mkdir(parents=True, exist_ok=True)
    nodpi_dir.mkdir(parents=True, exist_ok=True)
    mipmap_dir.mkdir(parents=True, exist_ok=True)

    light_slots = {int(s) for s in args.light_bg}

    # 1. Write the clean vector vinyl fallback drawable
    placeholder_path = drawable_dir / "ic_ditch_placeholder_vinyl.xml"
    placeholder_path.write_text(PLACEHOLDER_VINYL_VECTOR, encoding="utf-8")

    custom_count = 0
    for slot in range(1, TOTAL_SLOTS + 1):
        slot_str = f"{slot:02d}"
        bg_color = "@color/ditch_icon_bg_light" if slot in light_slots else "@color/ditch_icon_bg_dark"

        # Clean any previously copied raster asset for this slot to prevent duplicate resource names
        for ext in (".png", ".jpg", ".webp"):
            old_file = nodpi_dir / f"ditch_icon_{slot_str}{ext}"
            if old_file.exists():
                old_file.unlink()

        src_img = find_source_image(source_dir, slot) if source_dir.is_dir() else None
        fg_drawable_xml = drawable_dir / f"ic_ditch_fg_{slot_str}.xml"

        if src_img is not None:
            out_ext = ".jpg" if src_img.suffix.lower() == ".jpeg" else src_img.suffix.lower()
            dest_img = nodpi_dir / f"ditch_icon_{slot_str}{out_ext}"
            shutil.copy2(src_img, dest_img)
            custom_count += 1

            # Wrap raster image inside an <inset> so Android's launcher mask doesn't clip vinyl edges
            fg_drawable_xml.write_text(
                f"""<?xml version="1.0" encoding="utf-8"?>
<inset xmlns:android="http://schemas.android.com/apk/res/android"
    android:drawable="@drawable/ditch_icon_{slot_str}"
    android:inset="{args.inset}" />
""",
                encoding="utf-8",
            )
            fg_ref = f"@drawable/ic_ditch_fg_{slot_str}"
        else:
            if fg_drawable_xml.exists():
                fg_drawable_xml.unlink()
            fg_ref = "@drawable/ic_ditch_placeholder_vinyl"

        adaptive_xml = mipmap_dir / f"ic_ditch_icon_{slot_str}.xml"
        adaptive_xml.write_text(
            f"""<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="{bg_color}" />
    <foreground android:drawable="{fg_ref}" />
</adaptive-icon>
""",
            encoding="utf-8",
        )

    print(
        f"Done! Generated {TOTAL_SLOTS} adaptive launcher icons "
        f"({custom_count} custom artworks from '{source_dir.name}/', "
        f"{TOTAL_SLOTS - custom_count} vector vinyl placeholders)."
    )


if __name__ == "__main__":
    main()
```
