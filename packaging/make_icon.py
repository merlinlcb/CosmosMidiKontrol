"""Draw the app icon (three faders, each with an LED) as build/icon.ico. Needs Pillow.

    python packaging/make_icon.py
"""
import os

from PIL import Image, ImageDraw

BG = (14, 22, 38)
TRACK = (52, 66, 92)
CAP = (226, 232, 240)
COOL = (56, 189, 248)
HOT = (251, 146, 60)

# (x, fader cap y, LED colour)
FADERS = ((72, 160, COOL), (128, 104, COOL), (184, 132, HOT))


def draw(size=256):
    s = size / 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([8 * s, 8 * s, 248 * s, 248 * s], radius=48 * s, fill=BG)
    for x, cap_y, led in FADERS:
        d.ellipse([(x - 10) * s, 34 * s, (x + 10) * s, 54 * s], fill=led)
        d.rounded_rectangle([(x - 6) * s, 72 * s, (x + 6) * s, 222 * s], radius=6 * s, fill=TRACK)
        d.rounded_rectangle([(x - 22) * s, (cap_y - 13) * s, (x + 22) * s, (cap_y + 13) * s],
                            radius=6 * s, fill=CAP)
    return img


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build", "icon.ico")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    draw(256).save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    draw(256).save(out[:-4] + ".png")
    print("wrote", os.path.abspath(out))
