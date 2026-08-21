#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import math
import posixpath
import re
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"p": P, "a": A, "rel": REL, "r": R}
EMU_PER_INCH = 914400


def _xml(archive: zipfile.ZipFile, name: str):
    try:
        return ET.fromstring(archive.read(name))
    except KeyError:
        return None


def _sha256(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _part_target(source_part: str, target: str):
    return posixpath.normpath(posixpath.join(posixpath.dirname(source_part), target))


def _rels(archive: zipfile.ZipFile, source_part: str):
    source = Path(source_part)
    rels_part = posixpath.join(str(source.parent), "_rels", source.name + ".rels")
    root = _xml(archive, rels_part)
    out = []
    if root is None:
        return out
    for rel in root.findall(f"{{{REL}}}Relationship"):
        target = rel.get("Target")
        if not target or rel.get("TargetMode") == "External":
            continue
        out.append({
            "id": rel.get("Id", ""),
            "type": rel.get("Type", ""),
            "target": _part_target(source_part, target),
        })
    return out


def _slide_parts_in_presentation_order(archive: zipfile.ZipFile):
    presentation = _xml(archive, "ppt/presentation.xml")
    if presentation is None:
        raise ValueError("ppt/presentation.xml is missing")
    rels = {rel["id"]: rel for rel in _rels(archive, "ppt/presentation.xml")}
    slide_ids = presentation.findall("p:sldIdLst/p:sldId", NS)
    if not slide_ids:
        raise ValueError("presentation slide id list is missing")
    parts = []
    for slide_id in slide_ids:
        rel_id = slide_id.get(f"{{{R}}}id")
        relationship = rels.get(rel_id)
        if relationship is None or not relationship["type"].endswith("/slide"):
            raise ValueError(f"presentation slide relationship is missing/invalid r:id={rel_id}")
        target = relationship["target"]
        if not re.fullmatch(r"ppt/slides/slide\d+\.xml", target):
            raise ValueError(f"presentation slide relationship points to unexpected target={target}")
        parts.append(target)
    if len(parts) != len(set(parts)):
        raise ValueError("presentation slide list contains duplicate slide parts")
    return parts


def _slide_size(archive: zipfile.ZipFile):
    root = _xml(archive, "ppt/presentation.xml")
    if root is None:
        raise ValueError("ppt/presentation.xml is missing")
    size = root.find("p:sldSz", NS)
    if size is None:
        raise ValueError("presentation slide size is missing")
    cx = int(size.get("cx"))
    cy = int(size.get("cy"))
    return cx, cy


def _theme(archive: zipfile.ZipFile):
    theme_parts = sorted(name for name in archive.namelist() if re.fullmatch(r"ppt/theme/theme\d+\.xml", name))
    if not theme_parts:
        return {}, 0
    root = _xml(archive, theme_parts[0])
    if root is None:
        return {}, len(theme_parts)
    major = root.find(".//a:themeElements/a:fontScheme/a:majorFont/a:latin", NS)
    minor = root.find(".//a:themeElements/a:fontScheme/a:minorFont/a:latin", NS)
    colors = {}
    clr_scheme = root.find(".//a:themeElements/a:clrScheme", NS)
    if clr_scheme is not None:
        for child in list(clr_scheme):
            key = child.tag.split("}")[-1]
            srgb = child.find("a:srgbClr", NS)
            sysclr = child.find("a:sysClr", NS)
            value = None
            if srgb is not None:
                value = srgb.get("val")
            elif sysclr is not None:
                value = sysclr.get("lastClr") or sysclr.get("val")
            if value and re.fullmatch(r"[0-9A-Fa-f]{6}", value):
                colors[key] = value.upper()
    result = {
        **({"major_font": major.get("typeface")} if major is not None and major.get("typeface") else {}),
        **({"minor_font": minor.get("typeface")} if minor is not None and minor.get("typeface") else {}),
        **({"colors": colors} if colors else {}),
    }
    return result, len(theme_parts)


def _xfrm_box(element, slide_cx, slide_cy):
    xfrm = (
        element.find("p:spPr/a:xfrm", NS)
        or element.find("p:spPr/a:xfrm", NS)
        or element.find("p:xfrm", NS)
    )
    if xfrm is None:
        return None
    off = xfrm.find("a:off", NS)
    ext = xfrm.find("a:ext", NS)
    if off is None or ext is None:
        return None
    try:
        x = int(off.get("x", 0)); y = int(off.get("y", 0))
        w = int(ext.get("cx", 0)); h = int(ext.get("cy", 0))
    except Exception:
        return None
    if w <= 0 or h <= 0:
        return None
    return {
        "x": max(0.0, min(1.0, x / slide_cx)),
        "y": max(0.0, min(1.0, y / slide_cy)),
        "w": max(0.0, min(1.0, w / slide_cx)),
        "h": max(0.0, min(1.0, h / slide_cy)),
    }


def _geometry_signature(items):
    tokens = []
    for kind, box in items:
        if not box:
            continue
        q = tuple(int(round(box[key] * 12)) for key in ("x", "y", "w", "h"))
        tokens.append(f"{kind}:{q[0]},{q[1]},{q[2]},{q[3]}")
    raw = "|".join(sorted(tokens)) or "empty"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _editable_target(element, element_kind, slide_cx, slide_cy):
    if element_kind == "sp":
        c_nv = element.find("p:nvSpPr/p:cNvPr", NS)
        placeholder = element.find("p:nvSpPr/p:nvPr/p:ph", NS)
        kind = "text_shape" if element.find("p:txBody", NS) is not None else "shape"
    elif element_kind == "pic":
        c_nv = element.find("p:nvPicPr/p:cNvPr", NS)
        placeholder = None
        kind = "picture"
    elif element_kind == "frame":
        c_nv = element.find("p:nvGraphicFramePr/p:cNvPr", NS)
        placeholder = None
        data = element.find("a:graphic/a:graphicData", NS)
        uri = data.get("uri", "") if data is not None else ""
        if "drawingml/2006/table" in uri:
            kind = "table"
        elif "drawingml/2006/chart" in uri:
            kind = "chart"
        else:
            kind = "graphic_frame"
    else:
        c_nv = element.find("p:nvCxnSpPr/p:cNvPr", NS)
        placeholder = None
        kind = "connector"

    if c_nv is None or not c_nv.get("id"):
        return None
    try:
        shape_id = int(c_nv.get("id"))
    except Exception:
        return None
    target = {
        "shape_id": shape_id,
        "name": c_nv.get("name", ""),
        "kind": kind,
        "has_text": element.find("p:txBody", NS) is not None,
    }
    if placeholder is not None:
        if placeholder.get("type"):
            target["placeholder_type"] = placeholder.get("type")
        if placeholder.get("idx") is not None:
            try:
                target["placeholder_idx"] = int(placeholder.get("idx"))
            except Exception:
                pass
    box = _xfrm_box(element, slide_cx, slide_cy)
    if box:
        target["box"] = {key: round(float(box[key]), 6) for key in ("x", "y", "w", "h")}
    return target


def _density(shape_count, text_chars, pictures, charts, tables):
    score = shape_count + text_chars / 90.0 + pictures * 2 + charts * 3 + tables * 3
    if score < 3:
        return "very_low"
    if score < 6:
        return "low"
    if score < 10:
        return "medium"
    if score < 16:
        return "high"
    return "very_high"


def _slide_profile(archive, slide_part, order, slide_cx, slide_cy):
    root = _xml(archive, slide_part)
    if root is None:
        raise ValueError(f"missing slide part={slide_part}")
    rels = _rels(archive, slide_part)
    layout_targets = [r["target"] for r in rels if r["type"].endswith("/slideLayout")]
    layout = layout_targets[0] if layout_targets else "unknown"
    chart_count = sum(1 for r in rels if r["type"].endswith("/chart"))

    shapes = root.findall(".//p:sp", NS)
    pictures = root.findall(".//p:pic", NS)
    frames = root.findall(".//p:graphicFrame", NS)
    connectors = root.findall(".//p:cxnSp", NS)
    table_count = 0
    for frame in frames:
        data = frame.find("a:graphic/a:graphicData", NS)
        uri = data.get("uri", "") if data is not None else ""
        if "drawingml/2006/table" in uri:
            table_count += 1

    texts = [node.text or "" for node in root.findall(".//a:t", NS)]
    text_chars = sum(len(text) for text in texts)
    fonts = []
    for node in root.findall(".//a:latin", NS) + root.findall(".//a:ea", NS):
        face = node.get("typeface")
        if face and not face.startswith("+"):
            fonts.append(face)
    sizes = []
    for tag in ("a:rPr", "a:defRPr", "a:endParaRPr"):
        for node in root.findall(f".//{tag}", NS):
            raw = node.get("sz")
            if raw:
                try:
                    sizes.append(round(int(raw) / 100.0, 2))
                except Exception:
                    pass
    colors = []
    for node in root.findall(".//a:srgbClr", NS):
        value = node.get("val")
        if value and re.fullmatch(r"[0-9A-Fa-f]{6}", value):
            colors.append(value.upper())
    background_color = None
    bg = root.find(".//p:bg/p:bgPr/a:solidFill/a:srgbClr", NS)
    if bg is not None:
        value = bg.get("val")
        if value and re.fullmatch(r"[0-9A-Fa-f]{6}", value):
            background_color = value.upper()

    geometry = []
    editable_targets = []
    occupied = 0.0
    for kind, elements in (("sp", shapes), ("pic", pictures), ("frame", frames), ("cxn", connectors)):
        for element in elements:
            box = _xfrm_box(element, slide_cx, slide_cy)
            geometry.append((kind, box))
            target = _editable_target(element, kind, slide_cx, slide_cy)
            if target:
                editable_targets.append(target)
            if box:
                occupied += box["w"] * box["h"]
    occupied = min(1.0, occupied)
    signature = _geometry_signature(geometry)
    shape_count = len(shapes) + len(pictures) + len(frames) + len(connectors)

    return {
        "order": order,
        "layout": layout,
        "shape_count": shape_count,
        "text_chars": text_chars,
        "picture_count": len(pictures),
        "chart_count": chart_count,
        "table_count": table_count,
        "connector_count": len(connectors),
        "geometry_signature": signature,
        "density": _density(shape_count, text_chars, len(pictures), chart_count, table_count),
        **({"explicit_fonts": sorted(set(fonts))} if fonts else {}),
        **({"font_sizes": sorted(set(sizes))} if sizes else {}),
        **({"colors": sorted(set(colors))} if colors else {}),
        **({"background_color": background_color} if background_color else {}),
        "occupied_area_estimate": round(occupied, 4),
        "editable_targets": sorted(editable_targets, key=lambda item: item["shape_id"]),
        "_fonts": fonts,
        "_sizes": sizes,
        "_colors": colors,
        "_background": background_color,
    }


def _count_items(counter: Counter, limit=20):
    return [{"value": value, "count": count} for value, count in counter.most_common(limit)]


def analyze(path: Path):
    path = path.expanduser().resolve()
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(path)
    if path.suffix.lower() != ".pptx":
        raise ValueError("Reference Deck Analyzer currently supports .pptx only")

    with zipfile.ZipFile(path) as archive:
        bad = archive.testzip()
        if bad:
            raise ValueError(f"PPTX ZIP CRC failure at {bad}")
        names = archive.namelist()
        slide_parts = _slide_parts_in_presentation_order(archive)
        if not slide_parts:
            raise ValueError("PPTX contains no presentation-ordered slide parts")
        slide_cx, slide_cy = _slide_size(archive)
        theme, theme_count = _theme(archive)
        slides = [
            _slide_profile(archive, part, i, slide_cx, slide_cy)
            for i, part in enumerate(slide_parts, 1)
        ]
        masters = len([name for name in names if re.fullmatch(r"ppt/slideMasters/slideMaster\d+\.xml", name)])
        layouts = len([name for name in names if re.fullmatch(r"ppt/slideLayouts/slideLayout\d+\.xml", name)])
        media = len([name for name in names if name.startswith("ppt/media/") and not name.endswith("/")])
        charts = len([name for name in names if re.fullmatch(r"ppt/charts/chart\d+\.xml", name)])

    font_counter = Counter()
    size_counter = Counter()
    color_counter = Counter()
    background_counter = Counter()
    layout_counter = Counter()
    signature_counter = Counter()
    for slide in slides:
        font_counter.update(slide.pop("_fonts"))
        size_counter.update(slide.pop("_sizes"))
        color_counter.update(slide.pop("_colors"))
        background = slide.pop("_background")
        if background:
            background_counter[background] += 1
        layout_counter[slide["layout"]] += 1
        signature_counter[slide["geometry_signature"]] += 1

    n = len(slides)
    profile = {
        "schema_version": "0.1.0",
        "source": {
            "path": str(path),
            "sha256": _sha256(path),
            "size_bytes": path.stat().st_size,
        },
        "slide_size": {
            "cx": slide_cx,
            "cy": slide_cy,
            "aspect_ratio": round(slide_cx / slide_cy, 5),
        },
        "package": {
            "slides": n,
            "masters": masters,
            "layouts": layouts,
            "themes": theme_count,
            "media": media,
            "charts": charts,
        },
        "theme": theme,
        "observed": {
            "fonts": _count_items(font_counter),
            "font_sizes": [{"value": float(value), "count": count} for value, count in size_counter.most_common(20)],
            "colors": _count_items(color_counter),
            "background_colors": _count_items(background_counter),
            "layout_usage": _count_items(layout_counter),
            "geometry_signatures": _count_items(signature_counter),
        },
        "slides": slides,
        "rhythm": {
            "layout_diversity": round(len(layout_counter) / n, 4),
            "geometry_diversity": round(len(signature_counter) / n, 4),
            "picture_frequency": round(sum(1 for s in slides if s["picture_count"] > 0) / n, 4),
            "chart_frequency": round(sum(1 for s in slides if s["chart_count"] > 0) / n, 4),
            "average_shapes": round(sum(s["shape_count"] for s in slides) / n, 3),
            "average_text_chars": round(sum(s["text_chars"] for s in slides) / n, 3),
        },
        "confidence": {
            "theme": "high" if theme_count and theme else "low",
            "typography": "high" if theme.get("major_font") and theme.get("minor_font") else "medium" if font_counter else "low",
            "color": "high" if len(theme.get("colors", {})) >= 6 else "medium" if color_counter else "low",
            "layout": "high" if all(s["layout"] != "unknown" for s in slides) else "medium",
        },
    }
    schema = load(ROOT / "schemas" / "reference-deck-profile.schema.json")
    errors = [error.message for error in Draft202012Validator(schema).iter_errors(profile)]
    if errors:
        raise ValueError("reference deck profile schema invalid: " + "; ".join(errors))
    return profile


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pptx")
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    profile = analyze(Path(args.pptx))
    text = json.dumps(profile, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
