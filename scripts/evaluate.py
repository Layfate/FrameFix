"""Measure detection accuracy on generated scenes, or on your own labeled photos.

Generated scenes catch regressions. They do not prove accuracy on real photos; use
``--photos DIR`` with a ``labels.json`` for that. The file maps each filename to
``{"corners": [[x, y], ...]}`` in oriented source pixels (TL, TR, BR, BL), or to
``{"corners": null}`` when no page should be proposed.
"""

from __future__ import annotations

import argparse
import json
import math
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path

import cv2
import numpy as np

from framefix.domain import ImageDocument
from framefix.imaging.detection import analyze
from framefix.imaging.loader import load_image

ACCEPT = 0.8
WIDTH, HEIGHT = 1600, 1200
MAX_CORNER_ERROR = 12.0  # mean pixels, for an image 1600 pixels on its long edge
MAX_ANGLE_ERROR = 1.0


@dataclass(frozen=True)
class Scene:
    rgb: np.ndarray
    intent: str
    corners: np.ndarray | None = None
    angle: float | None = None  # the correction FrameFix should propose


@dataclass
class Score:
    scenes: int = 0
    found: int = 0
    wrong: int = 0
    mean_error: float | None = None
    worst_error: float | None = None


def as_document(rgb: np.ndarray, name: str = "scene.png") -> ImageDocument:
    alpha = np.full(rgb.shape[:2], 255, np.uint8)
    return ImageDocument(Path(name), np.dstack([rgb, alpha]).astype(np.uint8), "")


@cache
def text_page(variant: int, background: int = 245) -> np.ndarray:
    """An 850x1100 (US Letter) page of pseudo-text with ragged lines."""
    rng = np.random.default_rng(1000 + variant)
    page = np.full((1100, 850, 3), background, np.uint8)
    y = 90
    while y < 1010:
        x = 80
        end = 770 - (int(rng.integers(0, 300)) if rng.random() < 0.25 else 0)
        while x < end:
            word = int(rng.integers(15, 70))
            for column in range(x, min(x + word, end), 11):
                letter = chr(int(rng.integers(97, 123)))
                cv2.putText(
                    page, letter, (column, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (40,) * 3, 1, 16
                )
            x += word + 10
        y += 24 if rng.random() < 0.9 else 48
    return page


def desk(rng: np.random.Generator, kind: str) -> np.ndarray:
    if kind == "dark":
        return np.full((HEIGHT, WIDTH, 3), 50, np.uint8)
    if kind == "light":
        return np.full((HEIGHT, WIDTH, 3), 215, np.uint8)
    grain = rng.normal(0, 1, (HEIGHT, WIDTH)).astype(np.float32)
    grain = cv2.GaussianBlur(grain, (0, 0), sigmaX=80, sigmaY=1.5)
    base = np.array([150, 110, 75], np.float32) + grain[:, :, None] / grain.std() * 18
    wood = np.clip(base, 0, 255).astype(np.uint8)
    for y in range(0, HEIGHT, 170):
        cv2.line(wood, (0, y), (WIDTH, y + 10), (70, 50, 35), 4)
    return wood


def finish(
    rng: np.random.Generator, image: np.ndarray, noise: float, blur: float, shadow: bool
) -> np.ndarray:
    result = image.astype(np.float32)
    if shadow:
        result *= np.linspace(1, 0.35, image.shape[1], dtype=np.float32)[None, :, None]
    if blur:
        result = cv2.GaussianBlur(result, (0, 0), blur)
    result += rng.normal(0, noise, result.shape)
    return np.clip(result, 0, 255).astype(np.uint8)


def page_scene(
    rng: np.random.Generator,
    kind: str = "dark",
    *,
    noise: float = 6,
    blur: float = 0,
    shadow: bool = False,
    size: float = 1000,
    turn: tuple[float, float] = (-4, 4),
    warp: float = 0.05,
    shift: tuple[float, float] = (0, 0),
    corner_out: bool = False,
    picture: bool = False,
    cover: bool = False,
    objects: int = 0,
    expected: bool = True,
) -> Scene:
    page = text_page(int(rng.integers(0, 4)))
    height, width = page.shape[:2]
    if picture:
        page = page.copy()
        left, top = int(rng.integers(60, 130)), int(rng.integers(80, 500))
        color = tuple(int(v) for v in rng.integers(60, 215, 3))
        cv2.rectangle(page, (left, top), (850 - left, top + 450), color, -1)
    if cover:
        page = cv2.convertScaleAbs(255 - page, alpha=0.6, beta=40)
    scale = size / height
    quad = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * [width / 2, height / 2] * scale
    quad += rng.uniform(-warp, warp, (4, 2)) * [width * scale, height * scale]
    angle = math.radians(rng.uniform(*turn) * (1 if rng.random() < 0.5 else -1))
    rotation = np.array([[math.cos(angle), math.sin(angle)], [-math.sin(angle), math.cos(angle)]])
    quad = quad @ rotation + [WIDTH / 2 + shift[0], HEIGHT / 2 + shift[1]]
    if corner_out:
        # Slide the page until exactly its outermost corner is 20-60 pixels out of frame.
        overshoot = quad[:, 1].max() - (HEIGHT - 1)
        quad[:, 1] += rng.uniform(20, 60) - overshoot
    matrix = cv2.getPerspectiveTransform(
        np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32),
        quad.astype(np.float32),
    )
    image = desk(rng, kind)
    clutter(rng, image, objects)
    cv2.warpPerspective(page, matrix, (WIDTH, HEIGHT), dst=image, borderMode=cv2.BORDER_TRANSPARENT)
    return Scene(finish(rng, image, noise, blur, shadow), "document", quad if expected else None)


def clutter(rng: np.random.Generator, image: np.ndarray, count: int) -> None:
    for _ in range(count):
        center = (int(rng.integers(0, WIDTH)), int(rng.integers(0, HEIGHT)))
        color = tuple(int(v) for v in rng.integers(30, 230, 3))
        cv2.circle(image, center, int(rng.integers(40, 160)), color, -1, 16)
        end = (int(rng.integers(0, WIDTH)), int(rng.integers(0, HEIGHT)))
        cv2.line(image, center, end, color, int(rng.integers(4, 18)), 16)


def covered_scene(rng: np.random.Generator) -> Scene:
    """A thumb-sized object over one side and another over one corner."""
    scene = page_scene(rng, "wood", size=900)
    assert scene.corners is not None
    side = int(rng.integers(0, 4))
    a, b = scene.corners[side], scene.corners[(side + 1) % 4]
    middle = a + (b - a) * rng.uniform(0.35, 0.65)
    for point, radius in ((middle, 55), (scene.corners[(side + 2) % 4], 40)):
        center = (round(float(point[0])), round(float(point[1])))
        cv2.circle(scene.rgb, center, radius, (205, 150, 125), -1, 16)
    return scene


def curved_scene(rng: np.random.Generator) -> Scene:
    """Lens-like bowing: sides bend up to about 6 pixels while the corners stay put."""
    scene = page_scene(rng, "wood", size=900)
    assert scene.corners is not None
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    low, high = scene.corners.min(axis=0), scene.corners.max(axis=0)
    across = np.clip((x - low[0]) / (high[0] - low[0]), 0, 1)
    down = np.clip((y - low[1]) / (high[1] - low[1]), 0, 1)
    bow_x = 6 * np.sin(np.pi * down) * np.cos(np.pi * across)
    bow_y = 6 * np.sin(np.pi * across) * np.cos(np.pi * down)
    bent = cv2.remap(
        scene.rgb,
        (x + bow_x).astype(np.float32),
        (y + bow_y).astype(np.float32),
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return Scene(bent, "document", scene.corners)


def desk_scene(rng: np.random.Generator) -> Scene:
    """A desk with clutter but no page."""
    image = desk(rng, "wood" if rng.random() < 0.5 else "dark")
    clutter(rng, image, 6)
    return Scene(finish(rng, image, 6, 0, False), "document")


def text_scene(rng: np.random.Generator, low: float, high: float, noise: float) -> Scene:
    """A page filling the frame, so only its text shows how far it is tilted."""
    angle = rng.uniform(low, high) * (1 if rng.random() < 0.5 else -1)
    page = text_page(int(rng.integers(0, 4)))
    page = cv2.copyMakeBorder(page, 200, 200, 200, 200, cv2.BORDER_CONSTANT, value=(245,) * 3)
    height, width = page.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1)
    page = cv2.warpAffine(page, matrix, (width, height), borderValue=(245,) * 3)
    return Scene(finish(rng, page, noise, 0, False), "document", angle=-angle)


def converging_scene(rng: np.random.Generator) -> Scene:
    """A level room with strong perspective lines: photo mode must leave it alone."""
    image = np.full((900, 1200, 3), 170, np.uint8)
    vanishing = (int(rng.integers(-2500, -600)), int(rng.integers(300, 600)))
    for y in range(-200, 1200, 70):
        cv2.line(image, vanishing, (1200, y), (60, 60, 60), 3)
    for x in range(100, 1200, 150):
        cv2.line(image, (x, 0), (x, 900), (90, 90, 90), 3)
    return Scene(finish(rng, image, 6, 0, False), "photo")


def horizon_scene(rng: np.random.Generator) -> Scene:
    """A tilted street of windows, the case photo mode exists for."""
    angle = rng.uniform(-10, 10)
    image = np.full((1300, 1700, 3), 150, np.uint8)
    for y in range(120, 1200, 160):
        cv2.line(image, (0, y - 25), (1700, y - 25), (110, 105, 100), 4)
        for x in range(100, 1600, 140):
            cv2.rectangle(image, (x, y), (x + 80, y + 100), (60, 70, 90), -1)
    matrix = cv2.getRotationMatrix2D((850, 650), angle, 1)
    image = cv2.warpAffine(image, matrix, (1700, 1300), borderValue=(150,) * 3)[200:1100, 250:1450]
    return Scene(finish(rng, image, 6, 0, False), "photo", angle=-angle)


SCENES: dict[str, Callable[[np.random.Generator], Scene]] = {
    "page: dark desk": lambda r: page_scene(r, noise=2),
    "page: noisy": lambda r: page_scene(r, noise=14),
    "page: wood desk": lambda r: page_scene(r, "wood"),
    "page: light desk": lambda r: page_scene(r, "light"),
    "page: shadow": lambda r: page_scene(r, "wood", shadow=True),
    "page: blurred": lambda r: page_scene(r, blur=3),
    "page: with picture": lambda r: page_scene(r, "wood", picture=True),
    "page: among clutter": lambda r: page_scene(r, "wood", size=800, objects=8),
    "page: partly covered": covered_scene,
    "page: bowed sides": curved_scene,
    "page: small": lambda r: page_scene(
        r, "wood", size=640, shift=(float(r.uniform(-250, 250)), float(r.uniform(-120, 120)))
    ),
    "page: turned 15-40": lambda r: page_scene(r, size=760, turn=(15, 40), warp=0.03),
    "page: corner out": lambda r: page_scene(
        r, "wood", size=900, turn=(10, 25), warp=0.02, corner_out=True
    ),
    "page: corner out, picture": lambda r: page_scene(
        r, "wood", size=900, turn=(10, 25), warp=0.02, corner_out=True, picture=True
    ),
    "page: dark on light desk": lambda r: page_scene(r, "light", size=800, cover=True),
    "none: edge missing, picture": lambda r: page_scene(
        r, "wood", shift=(0, float(r.choice([-240, 240]))), picture=True, expected=False
    ),
    "none: edge missing": lambda r: page_scene(r, shift=(0, 220), expected=False),
    "none: cluttered desk": desk_scene,
    "text: tilt 0-2": lambda r: text_scene(r, 0, 2, 6),
    "text: tilt 2-14": lambda r: text_scene(r, 2, 14, 15),
    "text: tilt 16-40": lambda r: text_scene(r, 16, 40, 6),
    "photo: tilted": horizon_scene,
    "none: level photo": converging_scene,
}


def corner_error(found: np.ndarray, truth: np.ndarray) -> float:
    """Mean corner distance, ignoring which corner is called top-left."""
    return min(
        float(np.linalg.norm(np.roll(found, shift, axis=0) - truth, axis=1).mean())
        for shift in range(4)
    )


def judge(document: ImageDocument, scene: Scene) -> tuple[bool, bool, float | None]:
    """Return (correctly found, wrongly proposed, error of an accepted proposal)."""
    result = analyze(document, scene.intent)
    size = np.array([document.width - 1, document.height - 1])
    page = result.corners is not None and result.perspective_confidence >= ACCEPT
    turned = result.rotation_confidence >= ACCEPT
    if scene.corners is not None:
        if not page:
            return False, False, None
        scale = 1600 / max(document.width, document.height)
        error = corner_error(np.array(result.corners) * size, scene.corners) * scale
        return error <= MAX_CORNER_ERROR, error > MAX_CORNER_ERROR, error
    if scene.angle is not None:
        if page:
            return False, True, None
        if not turned:
            return False, False, None
        error = abs(result.angle_degrees - scene.angle)
        return error <= MAX_ANGLE_ERROR, error > MAX_ANGLE_ERROR, error
    # Rotation is still a fair suggestion when a partly visible page is tilted.
    wrong = page or (scene.intent == "photo" and turned and abs(result.angle_degrees) > 0.7)
    return not wrong, wrong, None


def tally(cases: Iterator[tuple[ImageDocument, Scene]]) -> Score:
    score, errors = Score(), []
    for document, scene in cases:
        found, wrong, error = judge(document, scene)
        score.scenes += 1
        score.found += found
        score.wrong += wrong
        if error is not None:
            errors.append(error)
    if errors:
        score.mean_error = round(float(np.mean(errors)), 2)
        score.worst_error = round(max(errors), 2)
    return score


def evaluate_type(name: str, count: int, seed: int) -> Score:
    cv2.setNumThreads(2)
    rng = np.random.default_rng([seed, *name.encode()])
    scenes = (SCENES[name](rng) for _ in range(count))
    return tally((as_document(scene.rgb), scene) for scene in scenes)


def evaluate(count: int = 10, seed: int = 1, workers: int = 1, only: str = "") -> dict[str, Score]:
    names = [name for name in SCENES if only in name]
    if workers == 1:
        return {name: evaluate_type(name, count, seed) for name in names}
    with ProcessPoolExecutor(workers) as pool:
        jobs = {name: pool.submit(evaluate_type, name, count, seed) for name in names}
        return {name: job.result() for name, job in jobs.items()}


def evaluate_photos(directory: Path) -> dict[str, Score]:
    labels = json.loads((directory / "labels.json").read_text(encoding="utf-8"))

    def cases() -> Iterator[tuple[ImageDocument, Scene]]:
        for name, label in labels.items():
            document = load_image(directory / name)
            corners = label["corners"]
            truth = None if corners is None else np.array(corners, np.float64)
            yield document, Scene(document.rgba, "document", truth)

    return {"your photos": tally(cases())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=10, help="generated scenes per type")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--workers", type=int, default=6, help="parallel processes")
    parser.add_argument("--only", default="", help="run scene types containing this text")
    parser.add_argument("--photos", type=Path, help="folder of labeled photos to use instead")
    parser.add_argument("--output", type=Path, help="also save the results as JSON")
    args = parser.parse_args()
    start = time.perf_counter()
    results = (
        evaluate_photos(args.photos)
        if args.photos
        else evaluate(args.count, args.seed, args.workers, args.only)
    )
    print(f"{'scene':28}{'correct':>9}{'wrong':>7}{'mean err':>10}{'worst':>8}")
    for name, score in results.items():
        mean = "-" if score.mean_error is None else f"{score.mean_error:.2f}"
        worst = "-" if score.worst_error is None else f"{score.worst_error:.2f}"
        correct = f"{score.found}/{score.scenes}"
        print(f"{name:28}{correct:>9}{score.wrong:>7}{mean:>10}{worst:>8}")
    print(
        f"Page errors are pixels at 1600 wide; tilt errors are degrees. "
        f"{time.perf_counter() - start:.0f} s"
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        encoded = json.dumps({name: asdict(score) for name, score in results.items()}, indent=2)
        args.output.write_text(encoded + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
