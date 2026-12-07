"""Remove dictionary matches and review mentions from PresentationML text."""

import re

from lxml import etree

from .model import Finding
from .xmlutil import NS, q, referenced_shape_ids, shape_info


# Accept Korean suffixes such as "@agy님" but exclude longer ASCII handles and emails.
MENTION = re.compile(r"(?<![A-Za-z0-9._%+\-])@agy(?![A-Za-z0-9_])")


def _lines(body):
    """Yield text runs on one physical text line, without crossing a break."""
    for paragraph in body.findall(q("a:p")):
        nodes = []
        for child in paragraph:
            if child.tag == q("a:br"):
                if nodes:
                    yield nodes
                nodes = []
            elif child.tag in (q("a:r"), q("a:fld")):
                text_node = child.find(q("a:t"))
                if text_node is not None:
                    nodes.append(text_node)
        if nodes:
            yield nodes


def _text(nodes):
    return "".join(node.text or "" for node in nodes)


def _match_lines(lines, pattern, purge):
    """Map matched character intervals back onto their original XML runs."""
    found = []
    for nodes in lines:
        matches = list(pattern.finditer(_text(nodes)))
        found.extend(match.group() for match in matches)
        if not matches or not purge:
            continue
        offset = 0
        index = 0
        for node in nodes:
            original = node.text or ""
            end = offset + len(original)
            pieces = []
            start = offset
            while index < len(matches) and matches[index].start() < end:
                match = matches[index]
                pieces.append(original[start - offset : max(start, match.start()) - offset])
                start = min(match.end(), end)
                if match.end() > end:
                    break
                index += 1
            if start > offset:
                node.text = "".join(pieces) + original[start - offset :]
            offset = end
    return found


def _shape_bodies(shape):
    if shape.tag == q("p:graphicFrame"):
        return shape.findall("a:graphic/a:graphicData/a:tbl/a:tr/a:tc/a:txBody", NS)
    return shape.findall(q("p:txBody"))


def _shape_texts(root):
    for shape in root.iter(q("p:sp"), q("p:graphicFrame")):
        lines = [line for body in _shape_bodies(shape) for line in _lines(body)]
        if lines:
            yield shape, lines


def _plain_shape(shape):
    if shape.tag != q("p:sp") or shape.find("p:nvSpPr/p:nvPr/p:ph", NS) is not None:
        return False
    geometry = shape.find("p:spPr/a:prstGeom", NS)
    if geometry is None:
        properties = shape.find("p:nvSpPr/p:cNvSpPr", NS)
        if properties is None or properties.get("txBox") not in ("1", "true"):
            return False
    elif geometry.get("prst") not in ("rect", "roundRect"):
        return False
    # Keep custom drawings, linked actions, media and embedded objects in place.
    for element in shape.iter():
        if element.tag in (q("a:blip"), q("a:custGeom")):
            return False
        if any(etree.QName(attr).namespace == NS["r"] for attr in element.attrib):
            return False
    return True


def residue(slide_root, slide_number, config, purge, *, preserve_shapes=False):
    """Report one finding per affected shape and optionally edit its text."""
    terms = sorted({term for term in config.terms if term}, key=lambda s: (-len(s), s))
    if not terms:
        return []
    pattern = re.compile("|".join(map(re.escape, terms)))
    referenced = referenced_shape_ids(slide_root) if purge else set()
    findings = []
    # Materialize before removing any lxml nodes from the shape tree.
    for shape, lines in list(_shape_texts(slide_root)):
        original = "\n".join(map(_text, lines))
        matches = _match_lines(lines, pattern, purge)
        if not matches:
            continue
        shape_id, name = shape_info(shape)
        matched_terms = ", ".join(dict.fromkeys(matches))
        findings.append(Finding("R3", "warning", slide_number, shape_id, name, original,
                                f"삭제 메뉴 사전과 일치합니다 ({matched_terms})."))
        if (purge and not preserve_shapes and shape_id not in referenced
                and not any(_text(line).strip() for line in lines) and _plain_shape(shape)):
            shape.getparent().remove(shape)
    return findings


def _annotation_locations(root):
    if root.tag == q("p:notes"):
        for shape, lines in _shape_texts(root):
            shape_id, name = shape_info(shape)
            yield shape_id, name, lines, None
        return
    modern = "{http://schemas.microsoft.com/office/powerpoint/2018/8/main}"
    for owner in root.iter(q("p:cm"), modern + "cm", modern + "reply"):
        if owner.tag == q("p:cm"):
            lines = [[node] for node in owner.findall(q("p:text"))]
            yield "", f"코멘트 {owner.get('idx', '')}".strip(), lines, None
        else:
            body = owner.find(modern + "txBody")
            lines = list(_lines(body)) if body is not None else []
            yield "", f"코멘트 {owner.get('id', '')}".strip(), lines, owner


def annotations(root, part_name, slide_number, purge):
    """Find @agy in notes and comment text, leaving surrounding XML intact."""
    findings = []
    for shape_id, name, lines, owner in _annotation_locations(root):
        title = owner.get("title", "") if owner is not None else ""
        original = "\n".join(([title] if title else []) + list(map(_text, lines)))
        found_title = MENTION.search(title)
        if found_title and purge:
            owner.set("title", MENTION.sub("", title))
        if _match_lines(lines, MENTION, purge) or found_title:
            findings.append(Finding("R3", "warning", slide_number, shape_id, name,
                                    original, "@agy 검토 표기가 있습니다.", part_name))
    return findings
