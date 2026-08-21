#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import posixpath
import re
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from jsonschema import Draft202012Validator

from analyze_reference_deck import _slide_size
from execute_template_clone_text import (
    CT,
    P,
    R,
    REL,
    NS,
    _part_target,
    _presentation_slide_parts,
    _rels_part,
    _serialize,
    _set_shape_text,
    _sha256,
    _xml_bytes,
)
from select_expressions import ROOT, load

SAFE_DEPENDENCY_SUFFIXES = {"slideLayout", "slideMaster", "theme", "image"}
BLOCKED_SLIDE_REL_SUFFIXES = {"chart", "oleObject", "package", "audio", "video", "slide"}


class TemplatePartImporter:
    def __init__(self, template: zipfile.ZipFile, base: zipfile.ZipFile, base_content_types, source_sha: str):
        self.template = template
        self.base = base
        self.base_names = set(base.namelist())
        self.source_sha = source_sha
        self.prefix = f"tpl_{source_sha[:8]}_"
        self.mapping = {}
        self.generated = {}
        self.base_content_types = base_content_types
        self.base_override_names = {
            node.get("PartName") for node in base_content_types.findall(f"{{{CT}}}Override")
        }
        self.base_defaults = {
            node.get("Extension"): node.get("ContentType")
            for node in base_content_types.findall(f"{{{CT}}}Default")
        }
        source_ct = _xml_bytes(template.read("[Content_Types].xml"))
        self.source_overrides = {
            (node.get("PartName") or "").lstrip("/"): node.get("ContentType")
            for node in source_ct.findall(f"{{{CT}}}Override")
        }
        self.source_defaults = {
            node.get("Extension"): node.get("ContentType")
            for node in source_ct.findall(f"{{{CT}}}Default")
        }

    def _destination(self, source_part: str):
        if source_part in self.mapping:
            return self.mapping[source_part]
        allowed_roots = (
            "ppt/slideLayouts/",
            "ppt/slideMasters/",
            "ppt/theme/",
            "ppt/media/",
        )
        if not source_part.startswith(allowed_roots):
            raise ValueError(f"Hybrid importer refuses unsupported template dependency part={source_part}")
        directory = posixpath.dirname(source_part)
        basename = posixpath.basename(source_part)
        candidate = posixpath.join(directory, self.prefix + basename)
        counter = 2
        while candidate in self.base_names or candidate in self.generated:
            stem, ext = posixpath.splitext(basename)
            candidate = posixpath.join(directory, f"{self.prefix}{stem}_{counter}{ext}")
            counter += 1
        self.mapping[source_part] = candidate
        return candidate

    def _ensure_content_type(self, source_part: str, dest_part: str):
        override_type = self.source_overrides.get(source_part)
        if override_type:
            part_name = "/" + dest_part
            if part_name not in self.base_override_names:
                node = ET.SubElement(self.base_content_types, f"{{{CT}}}Override")
                node.set("PartName", part_name)
                node.set("ContentType", override_type)
                self.base_override_names.add(part_name)
            return
        extension = posixpath.splitext(source_part)[1].lstrip(".")
        content_type = self.source_defaults.get(extension)
        if content_type and extension not in self.base_defaults:
            node = ET.SubElement(self.base_content_types, f"{{{CT}}}Default")
            node.set("Extension", extension)
            node.set("ContentType", content_type)
            self.base_defaults[extension] = content_type

    @staticmethod
    def _relative_target(source_part: str, target_part: str):
        return posixpath.relpath(target_part, start=posixpath.dirname(source_part))

    def import_part(self, source_part: str):
        if source_part in self.mapping and self.mapping[source_part] in self.generated:
            return self.mapping[source_part]
        if source_part not in self.template.namelist():
            raise ValueError(f"Template dependency part is missing: {source_part}")
        dest_part = self._destination(source_part)
        # Mark early so slideLayout↔slideMaster cycles resolve.
        self.mapping[source_part] = dest_part
        self._ensure_content_type(source_part, dest_part)

        raw = self.template.read(source_part)
        rels_name = _rels_part(source_part)
        if rels_name in self.template.namelist():
            rels_root = _xml_bytes(self.template.read(rels_name))
            for rel in list(rels_root.findall(f"{{{REL}}}Relationship")):
                if rel.get("TargetMode") == "External":
                    continue
                rel_type = rel.get("Type") or ""
                suffix = rel_type.rsplit("/", 1)[-1]
                if suffix in {"notesSlide", "comments", "comment"}:
                    rels_root.remove(rel)
                    continue
                if suffix not in SAFE_DEPENDENCY_SUFFIXES:
                    raise ValueError(
                        f"Hybrid importer refuses dependency relationship type={suffix} from part={source_part}"
                    )
                target_src = _part_target(source_part, rel.get("Target"))
                target_dest = self.import_part(target_src)
                rel.set("Target", self._relative_target(dest_part, target_dest))
            self.generated[_rels_part(dest_part)] = _serialize(rels_root)
        self.generated[dest_part] = raw
        return dest_part


def _validate_plan(plan: dict):
    schema = load(ROOT / "schemas" / "template-execution-plan.schema.json")
    errors = []
    for error in Draft202012Validator(schema).iter_errors(plan):
        where = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{where}: {error.message}")
    if errors:
        raise ValueError("Template Execution Plan schema invalid: " + "; ".join(errors))


def _rewrite_slide_relationships(
    template: zipfile.ZipFile,
    source_slide_part: str,
    dest_slide_part: str,
    importer: TemplatePartImporter,
    *,
    allow_slide_media: bool,
):
    source_rels = _rels_part(source_slide_part)
    if source_rels not in template.namelist():
        raise ValueError(f"Template source slide has no relationships part={source_rels}")
    root = _xml_bytes(template.read(source_rels))
    layout_seen = False
    for rel in list(root.findall(f"{{{REL}}}Relationship")):
        if rel.get("TargetMode") == "External":
            continue
        rel_type = rel.get("Type") or ""
        suffix = rel_type.rsplit("/", 1)[-1]
        if suffix in {"notesSlide", "comments", "comment"}:
            root.remove(rel)
            continue
        if suffix in BLOCKED_SLIDE_REL_SUFFIXES:
            raise ValueError(
                f"Hybrid text clone refuses source slide relationship type={suffix}; stale factual/interactive content must not be retained"
            )
        if suffix == "image" and not allow_slide_media:
            raise ValueError("Template source slide contains image relationship without brand_decorative_only approval")
        if suffix not in {"slideLayout", "image"}:
            raise ValueError(f"Hybrid text clone refuses unsupported source slide relationship type={suffix}")
        target_src = _part_target(source_slide_part, rel.get("Target"))
        target_dest = importer.import_part(target_src)
        rel.set("Target", posixpath.relpath(target_dest, start=posixpath.dirname(dest_slide_part)))
        if suffix == "slideLayout":
            layout_seen = True
    if not layout_seen:
        raise ValueError("Template source slide has no slideLayout relationship")
    return _serialize(root)


def _register_imported_masters(presentation, presentation_rels, imported_master_parts):
    if not imported_master_parts:
        return
    master_list = presentation.find("p:sldMasterIdLst", NS)
    if master_list is None:
        master_list = ET.Element(f"{{{P}}}sldMasterIdLst")
        slide_list = presentation.find("p:sldIdLst", NS)
        children = list(presentation)
        index = children.index(slide_list) if slide_list is not None else 0
        presentation.insert(index, master_list)

    existing_targets = set()
    used_rel_numbers = []
    for rel in presentation_rels.findall(f"{{{REL}}}Relationship"):
        if (rel.get("Type") or "").endswith("/slideMaster"):
            existing_targets.add(_part_target("ppt/presentation.xml", rel.get("Target")))
        match = re.fullmatch(r"rId(\d+)", rel.get("Id") or "")
        if match:
            used_rel_numbers.append(int(match.group(1)))
    next_rel = max(used_rel_numbers or [0]) + 1

    existing_master_ids = []
    for node in master_list.findall("p:sldMasterId", NS):
        try:
            existing_master_ids.append(int(node.get("id")))
        except Exception:
            pass
    next_master_id = max(existing_master_ids or [2147483647]) + 1

    for master_part in sorted(set(imported_master_parts)):
        if master_part in existing_targets:
            continue
        while any(rel.get("Id") == f"rId{next_rel}" for rel in presentation_rels.findall(f"{{{REL}}}Relationship")):
            next_rel += 1
        rel_id = f"rId{next_rel}"
        next_rel += 1
        rel = ET.SubElement(presentation_rels, f"{{{REL}}}Relationship")
        rel.set("Id", rel_id)
        rel.set("Type", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster")
        rel.set("Target", posixpath.relpath(master_part, start="ppt"))

        node = ET.SubElement(master_list, f"{{{P}}}sldMasterId")
        node.set("id", str(next_master_id))
        node.set(f"{{{R}}}id", rel_id)
        next_master_id += 1


def render_hybrid(semantic_pptx: Path, plan: dict, output_pptx: Path):
    _validate_plan(plan)
    if any(row["route"] == "selection_required" for row in plan["slides"]):
        raise ValueError("Hybrid rendering is blocked while template selection_required slides remain")

    semantic_pptx = Path(semantic_pptx).expanduser().resolve()
    template_pptx = Path(plan["template_source"]["deck_path"]).expanduser().resolve()
    output_pptx = Path(output_pptx).expanduser().resolve()
    if not semantic_pptx.exists():
        raise FileNotFoundError(semantic_pptx)
    if not template_pptx.exists():
        raise FileNotFoundError(template_pptx)
    actual_template_sha = _sha256(template_pptx)
    if actual_template_sha != plan["template_source"]["deck_sha256"]:
        raise ValueError(
            f"Template source hash drift expected={plan['template_source']['deck_sha256']} actual={actual_template_sha}"
        )

    output_pptx.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(semantic_pptx, "r") as base, zipfile.ZipFile(template_pptx, "r") as template:
        if base.testzip():
            raise ValueError("Semantic PPTX ZIP CRC failure")
        if template.testzip():
            raise ValueError("Template PPTX ZIP CRC failure")
        base_size = _slide_size(base)
        template_size = _slide_size(template)
        if base_size != template_size:
            raise ValueError(
                f"Hybrid renderer requires identical slide size; semantic={base_size} template={template_size}"
            )
        base_slides = _presentation_slide_parts(base)
        template_slides = _presentation_slide_parts(template)
        if len(base_slides) != len(plan["slides"]):
            raise ValueError(
                f"Semantic PPTX slide count={len(base_slides)} does not match execution plan slides={len(plan['slides'])}"
            )

        base_content_types = _xml_bytes(base.read("[Content_Types].xml"))
        importer = TemplatePartImporter(template, base, base_content_types, actual_template_sha)
        generated = {}
        template_clone_count = 0
        semantic_count = 0

        for index, row in enumerate(plan["slides"]):
            if row["route"] != "template_clone_text":
                semantic_count += 1
                continue
            template_clone_count += 1
            source_order = row["source_slide_order"]
            if source_order < 1 or source_order > len(template_slides):
                raise ValueError(f"source_slide_order={source_order} is outside template source")
            source_slide_part = template_slides[source_order - 1]
            dest_slide_part = base_slides[index]
            slide_root = _xml_bytes(template.read(source_slide_part))
            for fill in row["fills"]:
                if fill["operation"] != "set_text":
                    raise ValueError(f"Hybrid text clone does not support operation={fill['operation']}")
                _set_shape_text(slide_root, fill["shape_id"], fill["text"])
            generated[dest_slide_part] = _serialize(slide_root)
            media_policy = row.get("preservation", {}).get("existing_media_policy", "forbid")
            generated[_rels_part(dest_slide_part)] = _rewrite_slide_relationships(
                template,
                source_slide_part,
                dest_slide_part,
                importer,
                allow_slide_media=media_policy == "brand_decorative_only",
            )

        presentation = _xml_bytes(base.read("ppt/presentation.xml"))
        presentation_rels = _xml_bytes(base.read("ppt/_rels/presentation.xml.rels"))
        imported_masters = [
            dest for source, dest in importer.mapping.items()
            if source.startswith("ppt/slideMasters/")
        ]
        _register_imported_masters(presentation, presentation_rels, imported_masters)
        generated["ppt/presentation.xml"] = _serialize(presentation)
        generated["ppt/_rels/presentation.xml.rels"] = _serialize(presentation_rels)
        generated["[Content_Types].xml"] = _serialize(base_content_types)
        generated.update(importer.generated)

        with tempfile.NamedTemporaryFile(prefix="ppt-hybrid-", suffix=".pptx", delete=False) as handle:
            temp_path = Path(handle.name)
        try:
            with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as out:
                for info in base.infolist():
                    if info.filename in generated:
                        continue
                    out.writestr(info, base.read(info.filename))
                for name, raw in generated.items():
                    out.writestr(name, raw)
            with zipfile.ZipFile(temp_path, "r") as check:
                bad = check.testzip()
                if bad:
                    raise ValueError(f"Hybrid PPTX ZIP CRC failure at {bad}")
                logical_slides = _presentation_slide_parts(check)
                if len(logical_slides) != len(plan["slides"]):
                    raise ValueError("Hybrid PPTX logical slide count changed unexpectedly")
            temp_path.replace(output_pptx)
        finally:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)

    return {
        "output": str(output_pptx),
        "slides": len(plan["slides"]),
        "template_clone_text": template_clone_count,
        "semantic_fallback": semantic_count,
        "imported_template_parts": len(importer.generated),
        "template_sha256": actual_template_sha,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("semantic_pptx")
    parser.add_argument("template_execution_plan")
    parser.add_argument("output_pptx")
    args = parser.parse_args()
    result = render_hybrid(
        Path(args.semantic_pptx),
        load(Path(args.template_execution_plan).expanduser().resolve()),
        Path(args.output_pptx),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
