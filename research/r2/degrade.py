"""R2 v2, part 2: phone-style copies of the rendered case images.

Each document image is turned into what a phone photo of the printed page might look like: a small rotation, a
perspective tilt, a light gradient (shadow from one side), slight blur, sensor noise and JPEG compression. Every
setting is drawn per image from a fixed seed, so the set is reproducible. The ground truth does not change.

Usage: python -m research.r2.degrade --src data_confirm --dst data_photo [--level phone|hard] [--seed 20261201]
Then:  R2_DATA=data_photo python -m research.r2.run --provider jetstream --conditions C,D
       R2_DATA=data_photo python -m research.r2.extraction
"""
import argparse
import io
import json
import pathlib
import random

from PIL import Image, ImageEnhance, ImageFilter

HERE = pathlib.Path(__file__).parent
LEVELS = {  # (max rotation degrees, max perspective shift as share of width, blur radius range, jpeg quality range)
    "phone": (4.0, 0.04, (0.4, 1.2), (55, 80)),
    "hard": (8.0, 0.08, (1.0, 2.0), (35, 55)),
}


def perspective(img: Image.Image, shift: float, rng: random.Random) -> Image.Image:
    w, h = img.size
    d = lambda: rng.uniform(0, shift) * w  # noqa: E731
    # target quad corners (top-left, bottom-left, bottom-right, top-right) mapped from the full rectangle
    quad = (d(), d(), d(), h - d(), w - d(), h - d(), w - d(), d())
    return img.transform((w, h), Image.Transform.QUAD, quad, resample=Image.Resampling.BICUBIC, fillcolor="white")


def shade(img: Image.Image, rng: random.Random) -> Image.Image:
    """Darken one side, as when the phone or a hand casts a shadow."""
    w, h = img.size
    grad = Image.linear_gradient("L").resize((w, h))
    if rng.random() < 0.5:
        grad = grad.rotate(90, expand=False).resize((w, h))
    strength = rng.uniform(0.15, 0.35)
    dark = ImageEnhance.Brightness(img).enhance(1 - strength)
    return Image.composite(img, dark, grad)


def degrade(data: bytes, level: str, rng: random.Random) -> bytes:
    rot, shift, (b0, b1), (q0, q1) = LEVELS[level]
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img = perspective(img, shift, rng)
    img = img.rotate(rng.uniform(-rot, rot), resample=Image.Resampling.BICUBIC, expand=True, fillcolor=(235, 235, 230))
    img = shade(img, rng)
    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(b0, b1)))
    img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.8, 1.0))
    noise = Image.effect_noise(img.size, rng.uniform(6, 14)).convert("RGB")
    img = Image.blend(img, noise, 0.06)
    jpg = io.BytesIO()
    img.save(jpg, format="JPEG", quality=rng.randint(q0, q1))      # JPEG artifacts, as from a phone camera
    out = io.BytesIO()
    Image.open(io.BytesIO(jpg.getvalue())).save(out, format="PNG")  # stored as PNG so file names and types match
    return out.getvalue()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="data_confirm")
    ap.add_argument("--dst", default="data_photo")
    ap.add_argument("--level", default="phone", choices=list(LEVELS))
    ap.add_argument("--seed", type=int, default=20261201)
    a = ap.parse_args()
    src, dst = HERE / a.src, HERE / a.dst
    (dst / "images").mkdir(parents=True, exist_ok=True)
    rng = random.Random(a.seed)
    cases = json.loads((src / "cases.json").read_text())
    cases["degraded"] = {"from": a.src, "level": a.level, "seed": a.seed}
    (dst / "cases.json").write_text(json.dumps(cases, indent=1))
    n = 0
    for p in sorted((src / "images").glob("*.png")):
        (dst / "images" / p.name).write_bytes(degrade(p.read_bytes(), a.level, rng))
        n += 1
    print(f"{n} images -> {dst / 'images'} ({a.level}, seed {a.seed})")


if __name__ == "__main__":
    main()
