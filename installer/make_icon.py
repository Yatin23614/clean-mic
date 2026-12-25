"""Draws the app icon (the mark from the title bar) into installer/icon.ico and clean_mic/icon.png,
and the picture beside the installer's text into installer/side.bmp."""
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


def side() -> Image.Image:
    """164 x 314, drawn four times larger and scaled down."""
    image = Image.new("RGB", (656, 1256), "#1f1d1b")
    mark = draw(1024).crop((120, 320, 904, 704)).resize((392, 192), Image.LANCZOS)
    image.paste(mark, (132, 300), mark)
    pen = ImageDraw.Draw(image)
    for i, tall in enumerate((40, 90, 170, 250, 140, 210, 110, 60, 30)):
        x = 140 + i * 44
        pen.rounded_rectangle((x, 800 - tall // 2, x + 22, 800 + tall // 2), 11, fill="#e8895f" if i < 6 else "#4d4841")
    return image.resize((164, 314), Image.LANCZOS)


if __name__ == "__main__":
    sizes = [16, 20, 24, 32, 40, 48, 64, 256]
    images = [draw(s) for s in sizes]
    images[-1].save(HERE / "icon.ico", sizes=[(s, s) for s in sizes], append_images=images[:-1], bitmap_format="bmp")
    draw(256).save(HERE.parent / "clean_mic" / "icon.png")
    side().save(HERE / "side.bmp")
