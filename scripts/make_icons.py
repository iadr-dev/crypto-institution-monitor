# /// script
# requires-python = ">=3.12"
# dependencies = ["pillow>=11"]
# ///
"""Generate every app icon from the single master logo, assets/brand/logo.png.

Run from the repo root:  uv run scripts/make_icons.py

The master is 1024x1024 with the mark in the middle ~45%. Small icons need a tighter crop to stay
legible, while Android's maskable icon needs a looser one so circle/squircle masks never clip it.
"""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
MASTER = ROOT / "assets" / "brand" / "logo.png"

# Fraction of the master's width kept around the centre, per use.
TIGHT = 0.62  # mark fills ~75%: header mark, favicon (rendered at 16-36 px)
MEDIUM = 0.74  # mark fills ~65%: launcher icons that the OS shows unmasked or lightly rounded
LOOSE = 0.86  # mark inside the maskable safe zone (centre circle, 80% diameter)

OUTPUTS: list[tuple[Path, int, float]] = [
    (ROOT / "web" / "logo-mark.png", 128, TIGHT),  # header, 36 px CSS at up to 3x DPR
    (ROOT / "web" / "favicon.png", 64, TIGHT),
    (ROOT / "mobile" / "icons" / "icon-192.png", 192, MEDIUM),
    (ROOT / "mobile" / "icons" / "icon-512.png", 512, MEDIUM),
    (ROOT / "mobile" / "icons" / "icon-maskable-512.png", 512, LOOSE),
    (ROOT / "mobile" / "icons" / "apple-touch-icon.png", 180, MEDIUM),
]


def centre_crop(image: Image.Image, fraction: float) -> Image.Image:
    side = round(min(image.size) * fraction)
    left = (image.width - side) // 2
    top = (image.height - side) // 2
    return image.crop((left, top, left + side, top + side))


def main() -> None:
    master = Image.open(MASTER).convert("RGBA")
    if master.width != master.height or master.width < 512:
        raise SystemExit(f"{MASTER} must be square and at least 512 px (got {master.size})")
    for path, size, fraction in OUTPUTS:
        icon = centre_crop(master, fraction).resize((size, size), Image.Resampling.LANCZOS)
        # iOS and some launchers render transparency as black or white; flatten onto the logo's own background.
        background = Image.new("RGBA", icon.size, master.getpixel((4, 4)))
        flat = Image.alpha_composite(background, icon).convert("RGB")
        path.parent.mkdir(parents=True, exist_ok=True)
        flat.save(path, optimize=True)
        print(f"wrote {path.relative_to(ROOT)} ({size}x{size}, {path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
