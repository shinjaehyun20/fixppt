"""Shared scan/fix implementation for the CLI and web UI."""
from dataclasses import replace
from itertools import groupby
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from lxml import etree

from .merge import apply_group, merge_groups
from .model import Config, Finding
from .package import OFFICE_RELS, PresentationPackage
from .residue import annotations, residue
from .shadow import shadows
from .xmlutil import q, shape_info, shape_text


MODERN_COMMENTS = "http://schemas.microsoft.com/office/2018/10/relationships/comments"
ANNOTATIONS = {OFFICE_RELS + "/notesSlide", OFFICE_RELS + "/comments", MODERN_COMMENTS}


def _annotation_parts(package, slide_path, include_text):
    parts = {}
    anchored = False
    for rel in package.relationships(slide_path).values():
        if rel.kind not in ANNOTATIONS or (not include_text and rel.kind != MODERN_COMMENTS):
            continue
        root = package.xml(rel.target)
        if include_text:
            parts[rel.target] = root
        if rel.kind.endswith("/comments") and root.tag != q("p:cmLst"):
            # Modern comments can identify a shape using a persistent creation ID.
            # Preserve shape identities on slides with non-slide anchor monikers.
            for element in root.iter():
                if not isinstance(element.tag, str):
                    continue
                name = etree.QName(element).localname
                if (name in {"unknownAnchor", "deMkLst", "txBodyMkLst", "txMkLst",
                             "tcMkLst", "trMkLst", "gridColMkLst"}
                        or (name.endswith("Mk") and name not in {"docMk", "sldMk",
                                                                  "sldMasterMk", "sldLayoutMk"})):
                    anchored = True
                    break
    return parts, anchored


def _has_visible_text(shape):
    return shape.getparent() is not None and bool(shape_text(shape).strip())


def _analyze_slide(package, part, number, config, writing, apply_merge, purge):
    slide = package.xml(part)
    if slide.tag != q("p:sld"):
        raise ValueError(f"슬라이드 XML 루트가 올바르지 않습니다: {part}")
    parts, anchored = {}, False
    if config.enabled.intersection({"R2", "R3"}):
        parts, anchored = _annotation_parts(package, part, include_text="R3" in config.enabled)

    results = []
    dirty = False
    if "R1" in config.enabled:
        # This is a private XML tree. Preview merges against the same neutralized
        # effects as fix, including when adjacent word boxes themselves cast shadows.
        found = shadows(slide, number, apply=True)
        results.extend(found)
        dirty = writing and bool(found)

    groups = merge_groups(slide, config) if "R2" in config.enabled and not anchored else []
    for group in groups:
        shape_id, name = shape_info(group[0])
        results.append(Finding("R2", "warning", number, shape_id, name,
                               " ".join(shape_text(shape) for shape in group),
                               f"인접한 텍스트박스 {len(group)}개를 병합할 수 있습니다.",
                               related_ids=tuple(shape_info(shape)[0] for shape in group)))

    if "R3" in config.enabled:
        found = residue(slide, number, config, purge, preserve_shapes=anchored)
        results.extend(found)
        dirty |= purge and bool(found)

    if apply_merge:
        for group in groups:
            # A whole-menu box removed by R3 must not be folded into a nearby label.
            # Only apply chains the initial scan actually proposed.
            for alive, members in groupby(group, _has_visible_text):
                remaining = list(members)
                if alive and len(remaining) > 1:
                    apply_group(remaining)
                    dirty = True

    if dirty:
        package.update(part, slide)
    results = [replace(f, part=part) for f in results]
    if "R3" in config.enabled:
        for path, root in parts.items():
            found = annotations(root, path, number, purge)
            results.extend(found)
            if found and purge:
                package.update(path, root)
    return results


def _process(source, output, config, apply_merge, purge):
    try:
        with ZipFile(source) as archive:
            package = PresentationPackage(archive)
            results = []
            for number, part in enumerate(package.slide_paths(), 1):
                results.extend(_analyze_slide(package, part, number, config,
                                              output is not None, apply_merge, purge))
            if output is not None:
                package.save(output)
            return results
    except (BadZipFile, NotImplementedError) as exc:
        raise ValueError("파일이 손상되었거나 지원되지 않는 PPTX 압축 형식입니다.") from exc


def scan(source, config: Config = Config()) -> list[Finding]:
    return _process(source, None, config, False, False)


def fix(source, output, config: Config = Config(), *, apply_merge=False, purge=False) -> list[Finding]:
    source, output = Path(source), Path(output)
    if source.resolve() == output.resolve() or (output.exists() and source.samefile(output)):
        raise ValueError("원본과 수정본에 서로 다른 경로를 지정하세요.")
    return _process(source, output, config, apply_merge, purge)
