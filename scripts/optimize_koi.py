"""Resize the animated koi for its display size and encode it as WebP."""
import sys
from pathlib import Path

from PIL import Image, ImageSequence


def optimize(source, destination):
    with Image.open(source) as image:
        loop = image.info.get("loop", 0)
        frames = []
        durations = []
        size = (320, 320)
        for frame in ImageSequence.Iterator(image):
            rgba = frame.convert("RGBA")
            resized = rgba.convert("RGB").resize(size, Image.Resampling.LANCZOS)
            # Keep the GIF's binary transparency without a larger soft alpha mask.
            resized.putalpha(rgba.getchannel("A").resize(size, Image.Resampling.NEAREST))
            frames.append(resized)
            durations.append(frame.info.get("duration", 100))

    frames[0].save(destination, format="WEBP", save_all=True, append_images=frames[1:],
                   duration=durations, loop=loop, quality=74, method=4)


if __name__ == "__main__":
    optimize(Path(sys.argv[1]), Path(sys.argv[2]))
