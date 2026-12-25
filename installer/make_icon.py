"""Draws the app icon (the mark from the title bar) into installer/icon.ico and clean_mic/icon.png."""
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent


def draw(size: int) -> Image.Image:
    big = 1024
    image = Image.new("RGBA", (big, big))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((32, 32, big - 32, big - 32), 220, fill="#1f1d1b", outline="#4d4841", width=12)
    accent = "#e8895f"
    pen.ellipse((332, 332, 692, 692), fill=accent)
    pen.pieslice((130, 392, 370, 632), 90, 270, fill=accent)
    pen.pieslice((654, 392, 894, 632), -90, 90, fill=accent)
    return image.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    sizes = [16, 20, 24, 32, 40, 48, 64, 256]
    images = [draw(s) for s in sizes]
    images[-1].save(HERE / "icon.ico", sizes=[(s, s) for s in sizes], append_images=images[:-1], bitmap_format="bmp")
    draw(256).save(HERE.parent / "clean_mic" / "icon.png")
