#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from select_expressions import load


def _environment():
    office = shutil.which("libreoffice") or shutil.which("soffice")
    pdftoppm = shutil.which("pdftoppm")
    try:
        from PIL import Image, ImageStat  # noqa: F401
        pillow = True
    except Exception:
        pillow = False
    missing = []
    if not office:
        missing.append("libreoffice/soffice")
    if not pdftoppm:
        missing.append("pdftoppm")
    if not pillow:
        missing.append("Pillow")
    return {
        "office": office,
        "pdftoppm": pdftoppm,
        "pillow": pillow,
        "missing": missing,
    }


def _rgb_distance(a, b):
    return math.sqrt(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)))


def _background_color(image):
    rgb = image.convert("RGB")
    width, height = rgb.size
    points = [
        (2, 2),
        (max(0, width - 3), 2),
        (2, max(0, height - 3)),
        (max(0, width - 3), max(0, height - 3)),
    ]
    colors = [rgb.getpixel(point) for point in points]
    return tuple(sorted(channel)[len(channel) // 2] for channel in zip(*colors))


def _edge_activity(image, background, margin_ratio=0.025):
    rgb = image.convert("RGB")
    width, height = rgb.size
    margin_x = max(1, int(width * margin_ratio))
    margin_y = max(1, int(height * margin_ratio))
    active = 0
    sampled = 0

    def inspect_box(x0, y0, x1, y1, stride=4):
        nonlocal active, sampled
        for y in range(y0, y1, stride):
            for x in range(x0, x1, stride):
                sampled += 1
                if _rgb_distance(rgb.getpixel((x, y)), background) > 35:
                    active += 1

    inspect_box(0, 0, width, margin_y)
    inspect_box(0, height - margin_y, width, height)
    inspect_box(0, margin_y, margin_x, height - margin_y)
    inspect_box(width - margin_x, margin_y, width, height - margin_y)
    return active / sampled if sampled else 0.0


def _activity_ratio(image, background, box=None, stride=4):
    rgb = image.convert("RGB")
    width, height = rgb.size
    if box:
        x0 = max(0, min(width - 1, int(box.get("x", 0) * width)))
        y0 = max(0, min(height - 1, int(box.get("y", 0) * height)))
        x1 = max(x0 + 1, min(width, int((box.get("x", 0) + box.get("w", 1)) * width)))
        y1 = max(y0 + 1, min(height, int((box.get("y", 0) + box.get("h", 1)) * height)))
    else:
        x0, y0, x1, y1 = 0, 0, width, height
    active = 0
    sampled = 0
    left_active = 0
    right_active = 0
    mid = (x0 + x1) / 2
    for y in range(y0, y1, stride):
        for x in range(x0, x1, stride):
            sampled += 1
            if _rgb_distance(rgb.getpixel((x, y)), background) > 35:
                active += 1
                if x < mid:
                    left_active += 1
                else:
                    right_active += 1
    ratio = active / sampled if sampled else 0.0
    balance = 0.0 if active == 0 else (right_active - left_active) / active
    return ratio, balance


def _luminance(rgb):
    r, g, b = [float(x) / 255.0 for x in rgb]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _average_hash(image, width=24, height=14):
    gray = image.convert("L").resize((width, height))
    pixels = list(gray.getdata())
    mean = sum(pixels) / max(1, len(pixels))
    return tuple(pixel >= mean for pixel in pixels)


def _hash_similarity(a, b):
    if len(a) != len(b) or not a:
        return 0.0
    same = sum(x == y for x, y in zip(a, b))
    return same / len(a)


def qa_pptx(pptx_path: Path, compiled_deck_path: Path | None = None):
    env = _environment()
    if env["missing"]:
        return {
            "status": "environment_blocked",
            "environment": env,
            "errors": [],
            "warnings": [],
            "slides": [],
        }

    expected_slides = None
    compositions = {}
    regions_by_slide = {}
    if compiled_deck_path:
        deck = load(compiled_deck_path)
        expected_slides = len(deck.get("slides", []))
        compositions = {
            slide["order"]: slide.get("expression", {}).get("composition_family")
            for slide in deck.get("slides", [])
        }
        regions_by_slide = {
            slide["order"]: slide.get("region_layout", {}).get("regions", {})
            for slide in deck.get("slides", [])
        }

    errors = []
    warnings = []
    slide_reports = []

    with tempfile.TemporaryDirectory(prefix="ppt-skills-rendered-qa-") as tmp:
        root = Path(tmp)
        pdf_dir = root / "pdf"
        image_dir = root / "images"
        pdf_dir.mkdir()
        image_dir.mkdir()

        proc = subprocess.run(
            [
                env["office"],
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(pdf_dir),
                str(pptx_path),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        pdf_path = pdf_dir / (pptx_path.stem + ".pdf")
        if proc.returncode != 0 or not pdf_path.exists() or pdf_path.stat().st_size == 0:
            return {
                "status": "failed",
                "environment": env,
                "errors": [
                    "Office renderer could not convert PPTX to PDF: "
                    + (proc.stderr.strip() or proc.stdout.strip())
                ],
                "warnings": [],
                "slides": [],
            }

        prefix = image_dir / "slide"
        proc = subprocess.run(
            [env["pdftoppm"], "-png", "-r", "120", str(pdf_path), str(prefix)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            return {
                "status": "failed",
                "environment": env,
                "errors": [
                    "pdftoppm could not render PDF pages: "
                    + (proc.stderr.strip() or proc.stdout.strip())
                ],
                "warnings": [],
                "slides": [],
            }

        pngs = sorted(image_dir.glob("slide-*.png"))
        if expected_slides is not None and len(pngs) != expected_slides:
            errors.append(
                f"Rendered page count mismatch expected={expected_slides} actual={len(pngs)}"
            )
        if not pngs:
            errors.append("Rendered output contains zero pages")

        from PIL import Image, ImageStat

        expected_size = None
        previous_hash = None
        previous_index = None
        for index, png in enumerate(pngs, 1):
            with Image.open(png) as image:
                image.load()
                if expected_size is None:
                    expected_size = image.size
                elif image.size != expected_size:
                    errors.append(
                        f"slide={index}: rendered image size differs from first page {image.size} vs {expected_size}"
                    )

                gray = image.convert("L")
                stats = ImageStat.Stat(gray)
                stddev = float(stats.stddev[0]) if stats.stddev else 0.0
                extrema = gray.getextrema()
                dynamic_range = int(extrema[1] - extrema[0]) if extrema else 0
                background = _background_color(image)
                edge_activity = _edge_activity(image, background)
                page_activity, visual_balance = _activity_ratio(image, background)
                region_activity = {}
                for region_name, region in regions_by_slide.get(index, {}).items():
                    activity, balance = _activity_ratio(image, background, region)
                    region_activity[region_name] = {
                        "activity": round(activity, 4),
                        "balance": round(balance, 4),
                    }
                ahash = _average_hash(image)
                similarity = (
                    _hash_similarity(previous_hash, ahash)
                    if previous_hash is not None
                    else None
                )
                composition = compositions.get(index)

                if stddev < 1.5 or dynamic_range < 8:
                    errors.append(
                        f"slide={index}: rendered page is effectively blank/flat "
                        f"stddev={stddev:.2f} range={dynamic_range}"
                    )

                if composition != "full_bleed" and edge_activity > 0.62:
                    warnings.append(
                        f"slide={index}: high edge activity={edge_activity:.2f} on non-full-bleed composition; inspect crop/overflow/background bands"
                    )

                if similarity is not None and similarity > 0.985:
                    warnings.append(
                        f"slides={previous_index},{index}: rendered thumbnails are extremely similar similarity={similarity:.3f}; inspect accidental repetition"
                    )

                slide_reports.append(
                    {
                        "slide": index,
                        "image_size": list(image.size),
                        "stddev": round(stddev, 3),
                        "dynamic_range": dynamic_range,
                        "edge_activity": round(edge_activity, 4),
                        "page_activity": round(page_activity, 4),
                        "visual_balance": round(visual_balance, 4),
                        "background_rgb": list(background),
                        "background_luminance": round(_luminance(background), 4),
                        "region_activity": region_activity,
                        "adjacent_similarity": round(similarity, 4) if similarity is not None else None,
                        "composition": composition,
                    }
                )
                previous_hash = ahash
                previous_index = index

    return {
        "status": "failed" if errors else "pass_with_warnings" if warnings else "pass",
        "environment": env,
        "errors": errors,
        "warnings": warnings,
        "slides": slide_reports,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pptx")
    parser.add_argument("--compiled-deck")
    args = parser.parse_args()
    pptx = Path(args.pptx).expanduser().resolve()
    compiled = Path(args.compiled_deck).expanduser().resolve() if args.compiled_deck else None
    result = qa_pptx(pptx, compiled)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
