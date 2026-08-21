#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import posixpath
import re
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
EP = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
XML = "http://www.w3.org/XML/1998/namespace"
NS = {"p": P, "a": A, "r": R, "rel": REL}

ET.register_namespace("a", A)
ET.register_namespace("p", P)
ET.register_namespace("r", R)


def _sha256(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _xml_bytes(raw: bytes):
    return ET.fromstring(raw)


def _serialize(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _rels_part(source_part: str):
    source = Path(source_part)
    return posixpath.join(str(source.parent), "_rels", source.name + ".rels")


def _part_target(source_part: str, target: str):
    return posixpath.normpath(posixpath.join(posixpath.dirname(source_part), target))


def _presentation_slide_parts(archive: zipfile.ZipFile):
    presentation = _xml_bytes(archive.read("ppt/presentation.xml"))
    rels_root = _xml_bytes(archive.read("ppt/_rels/presentation.xml.rels"))
    rels = {}
    for rel in rels_root.findall(f"{{{REL}}}Relationship"):
        rels[rel.get("Id")] = rel
    parts = []
    slide_ids = presentation.findall("p:sldIdLst/p:sldId", NS)
    if not slide_ids:
        raise ValueError("Template source has no presentation slide list")
    for slide_id in slide_ids:
        rel_id = slide_id.get(f"{{{R}}}id")
        rel = rels.get(rel_id)
        if rel is None or not (rel.get("Type") or "").endswith("/slide"):
            raise ValueError(f"Template source has invalid slide relationship r:id={rel_id}")
        parts.append(_part_target("ppt/presentation.xml", rel.get("Target")))
    return parts


def _reject_unsupported_presentation_features(presentation_root):
    unsupported = []
    for element in presentation_root.iter():
        local = element.tag.split("}")[-1]
        if local in {"custShowLst", "sectionLst"} and len(list(element)):
            unsupported.append(local)
    if unsupported:
        raise ValueError(
            "Text clone executor does not yet rewrite presentation structures: "
            + ", ".join(sorted(set(unsupported)))
        )


def _next_rel_ids(rels_root, count):
    used = set()
    for rel in rels_root.findall(f"{{{REL}}}Relationship"):
        match = re.fullmatch(r"rId(\d+)", rel.get("Id") or "")
        if match:
            used.add(int(match.group(1)))
    current = max(used or {0}) + 1
    out = []
    while len(out) < count:
        if current not in used:
            out.append(f"rId{current}")
        current += 1
    return out


def _set_shape_text(slide_root, shape_id: int, text: str):
    matches = []
    for shape in slide_root.findall(".//p:sp", NS):
        c_nv = shape.find("p:nvSpPr/p:cNvPr", NS)
        if c_nv is not None and c_nv.get("id") == str(shape_id):
            matches.append(shape)
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one text shape_id={shape_id}, found={len(matches)}")
    tx_body = matches[0].find("p:txBody", NS)
    if tx_body is None:
        raise ValueError(f"shape_id={shape_id} has no text body")

    paragraphs = tx_body.findall("a:p", NS)
    template_p = paragraphs[0] if paragraphs else None
    p_pr = copy.deepcopy(template_p.find("a:pPr", NS)) if template_p is not None and template_p.find("a:pPr", NS) is not None else None
    template_run = template_p.find("a:r", NS) if template_p is not None else None
    r_pr = copy.deepcopy(template_run.find("a:rPr", NS)) if template_run is not None and template_run.find("a:rPr", NS) is not None else None
    end_pr = copy.deepcopy(template_p.find("a:endParaRPr", NS)) if template_p is not None and template_p.find("a:endParaRPr", NS) is not None else None

    for paragraph in list(tx_body.findall("a:p", NS)):
        tx_body.remove(paragraph)

    lines = str(text).split("\n") or [""]
    for line in lines:
        paragraph = ET.Element(f"{{{A}}}p")
        if p_pr is not None:
            paragraph.append(copy.deepcopy(p_pr))
        run = ET.SubElement(paragraph, f"{{{A}}}r")
        if r_pr is not None:
            run.append(copy.deepcopy(r_pr))
        text_node = ET.SubElement(run, f"{{{A}}}t")
        if line.startswith(" ") or line.endswith(" "):
            text_node.set(f"{{{XML}}}space", "preserve")
        text_node.text = line
        if end_pr is not None:
            paragraph.append(copy.deepcopy(end_pr))
        tx_body.append(paragraph)


def _filtered_slide_rels(raw: bytes):
    root = _xml_bytes(raw)
    for rel in list(root.findall(f"{{{REL}}}Relationship")):
        rel_type = rel.get("Type") or ""
        if rel_type.endswith("/notesSlide") or rel_type.endswith("/comments") or rel_type.endswith("/comment"):
            root.remove(rel)
    return _serialize(root)


def _rewrite_content_types(raw: bytes, slide_count: int):
    root = _xml_bytes(raw)
    for override in list(root.findall(f"{{{CT}}}Override")):
        part_name = override.get("PartName") or ""
        if part_name.startswith("/ppt/slides/slide") or part_name.startswith("/ppt/notesSlides/notesSlide") or part_name.startswith("/ppt/comments/comment"):
            root.remove(override)
    for index in range(1, slide_count + 1):
        override = ET.SubElement(root, f"{{{CT}}}Override")
        override.set("PartName", f"/ppt/slides/slide{index}.xml")
        override.set(
            "ContentType",
            "application/vnd.openxmlformats-officedocument.presentationml.slide+xml",
        )
    return _serialize(root)


def _rewrite_app(raw: bytes, slide_count: int):
    root = _xml_bytes(raw)
    slides = root.find(f"{{{EP}}}Slides")
    if slides is not None:
        slides.text = str(slide_count)
    return _serialize(root)


def execute(plan: dict, output_path: Path):
    schema = load(ROOT / "schemas" / "template-execution-plan.schema.json")
    validation = [error.message for error in Draft202012Validator(schema).iter_errors(plan)]
    if validation:
        raise ValueError("Template Execution Plan schema invalid: " + "; ".join(validation))

    non_clone = [row for row in plan["slides"] if row["route"] != "template_clone_text"]
    if non_clone:
        summary = {route: sum(1 for row in non_clone if row["route"] == route) for route in {row["route"] for row in non_clone}}
        raise ValueError(
            "Text clone executor currently requires an all-template_clone_text plan; hybrid package merge is not implemented. "
            f"non_clone_routes={summary}"
        )

    source_path = Path(plan["template_source"]["deck_path"]).expanduser().resolve()
    if not source_path.exists():
        raise FileNotFoundError(source_path)
    actual_sha = _sha256(source_path)
    if actual_sha != plan["template_source"]["deck_sha256"]:
        raise ValueError(
            f"Template source hash drift expected={plan['template_source']['deck_sha256']} actual={actual_sha}"
        )

    output_path = Path(output_path).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(source_path, "r") as source:
        bad = source.testzip()
        if bad:
            raise ValueError(f"Template source ZIP CRC failure at {bad}")
        ordered_source_parts = _presentation_slide_parts(source)
        presentation = _xml_bytes(source.read("ppt/presentation.xml"))
        _reject_unsupported_presentation_features(presentation)
        presentation_rels = _xml_bytes(source.read("ppt/_rels/presentation.xml.rels"))

        # Remove old slide relationships and rebuild only the output slide list.
        for rel in list(presentation_rels.findall(f"{{{REL}}}Relationship")):
            if (rel.get("Type") or "").endswith("/slide"):
                presentation_rels.remove(rel)
        new_rel_ids = _next_rel_ids(presentation_rels, len(plan["slides"]))
        slide_id_list = presentation.find("p:sldIdLst", NS)
        if slide_id_list is None:
            raise ValueError("Template source presentation has no sldIdLst")
        for child in list(slide_id_list):
            slide_id_list.remove(child)

        generated = {}
        for index, (row, rel_id) in enumerate(zip(plan["slides"], new_rel_ids), 1):
            source_order = row["source_slide_order"]
            if source_order < 1 or source_order > len(ordered_source_parts):
                raise ValueError(f"source_slide_order={source_order} is outside template deck")
            source_slide_part = ordered_source_parts[source_order - 1]
            slide_root = _xml_bytes(source.read(source_slide_part))
            for fill in row["fills"]:
                if fill["operation"] != "set_text":
                    raise ValueError(f"Unsupported template fill operation={fill['operation']}")
                _set_shape_text(slide_root, fill["shape_id"], fill["text"])
            new_slide_part = f"ppt/slides/slide{index}.xml"
            generated[new_slide_part] = _serialize(slide_root)

            source_rels_part = _rels_part(source_slide_part)
            if source_rels_part in source.namelist():
                generated[f"ppt/slides/_rels/slide{index}.xml.rels"] = _filtered_slide_rels(
                    source.read(source_rels_part)
                )

            rel = ET.SubElement(presentation_rels, f"{{{REL}}}Relationship")
            rel.set("Id", rel_id)
            rel.set("Type", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide")
            rel.set("Target", f"slides/slide{index}.xml")
            slide_id = ET.SubElement(slide_id_list, f"{{{P}}}sldId")
            slide_id.set("id", str(255 + index))
            slide_id.set(f"{{{R}}}id", rel_id)

        generated["ppt/presentation.xml"] = _serialize(presentation)
        generated["ppt/_rels/presentation.xml.rels"] = _serialize(presentation_rels)
        generated["[Content_Types].xml"] = _rewrite_content_types(
            source.read("[Content_Types].xml"), len(plan["slides"])
        )
        if "docProps/app.xml" in source.namelist():
            generated["docProps/app.xml"] = _rewrite_app(
                source.read("docProps/app.xml"), len(plan["slides"])
            )

        skip_patterns = [
            re.compile(r"ppt/slides/slide\d+\.xml$"),
            re.compile(r"ppt/slides/_rels/slide\d+\.xml\.rels$"),
            re.compile(r"ppt/notesSlides/"),
            re.compile(r"ppt/comments/"),
        ]
        with tempfile.NamedTemporaryFile(prefix="ppt-template-clone-", suffix=".pptx", delete=False) as handle:
            temp_path = Path(handle.name)
        try:
            with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as out:
                written = set()
                for info in source.infolist():
                    name = info.filename
                    if name in generated:
                        continue
                    if any(pattern.search(name) for pattern in skip_patterns):
                        continue
                    out.writestr(info, source.read(name))
                    written.add(name)
                for name, data in generated.items():
                    out.writestr(name, data)
                    written.add(name)
            with zipfile.ZipFile(temp_path, "r") as check:
                bad = check.testzip()
                if bad:
                    raise ValueError(f"Generated template clone ZIP CRC failure at {bad}")
            temp_path.replace(output_path)
        finally:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)

    return {
        "output": str(output_path),
        "slides": len(plan["slides"]),
        "template_source_sha256": actual_sha,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("execution_plan")
    parser.add_argument("output_pptx")
    args = parser.parse_args()
    result = execute(
        load(Path(args.execution_plan).expanduser().resolve()),
        Path(args.output_pptx),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
