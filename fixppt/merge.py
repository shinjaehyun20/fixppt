"""R2: join adjacent horizontal text fragments without flattening their runs."""

from copy import deepcopy
from dataclasses import dataclass

from lxml import etree

from .xmlutil import NS, q, referenced_shape_ids


EMU_PER_POINT = 12700


def _signature(node, omit=None):
    """Compare formatting across equivalent XML with different prefixes/indentation."""
    if node is None:
        return None
    children = tuple(_signature(child) for child in node if child.tag != omit)
    return node.tag, tuple(sorted(node.attrib.items())), children


def _paragraph_text(paragraph):
    return "".join(node.text or "" for node in paragraph.iter(q("a:t")))


def _word_paragraph(paragraph):
    # A field or manual line break has layout/semantics beyond an inline word.
    if any(child.tag not in {q("a:pPr"), q("a:r"), q("a:endParaRPr")} for child in paragraph):
        return False
    word = _paragraph_text(paragraph).strip()
    return bool(word and len(word.split()) == 1 and any(char.isalnum() for char in word))


@dataclass
class _Box:
    shape: etree._Element
    x: int
    y: int
    w: int
    h: int
    style: tuple

    @property
    def mid_y(self):
        return self.y + self.h / 2


def _box(shape, referenced_ids, remove_shadow):
    ident = shape.find("p:nvSpPr/p:cNvPr", NS)
    nv = shape.find("p:nvSpPr/p:cNvSpPr", NS)
    if ident is None or nv is None or nv.get("txBox") not in ("1", "true"):
        return None
    if (ident.get("id") in referenced_ids or ident.get("hidden") in ("1", "true")
            or ident.find("a:hlinkClick", NS) is not None
            or ident.find("a:hlinkHover", NS) is not None
            or shape.find("p:nvSpPr/p:nvPr/p:ph", NS) is not None):
        return None

    props = shape.find("p:spPr", NS)
    xfrm = shape.find("p:spPr/a:xfrm", NS)
    body = shape.find("p:txBody/a:bodyPr", NS)
    if props is None or xfrm is None or body is None:
        return None
    if (xfrm.get("rot", "0") != "0"
            or any(xfrm.get(key) in ("true", "1") for key in ("flipH", "flipV"))
            or body.get("rot", "0") != "0" or body.get("vert", "horz") != "horz"
            or body.get("numCol", "1") != "1" or body.get("fromWordArt") in ("true", "1")
            or body.find("a:prstTxWarp", NS) is not None):
        return None
    # Merging painted shapes would also remove the individual backgrounds/borders.
    permitted = {q("a:xfrm"), q("a:prstGeom"), q("a:noFill"), q("a:ln"), q("a:effectLst")}
    if any(child.tag not in permitted for child in props):
        return None
    geometry = props.find("a:prstGeom", NS)
    line = props.find("a:ln", NS)
    effects = props.find("a:effectLst", NS)
    if ((effects is not None and len(effects))
            or (geometry is not None and geometry.get("prst") != "rect")
            or (line is not None and line.find("a:noFill", NS) is None)):
        return None
    style = shape.find("p:style", NS)
    if style is not None:
        for name, override in (("a:fillRef", props.find("a:noFill", NS)), ("a:lnRef", line),
                               ("a:effectRef", effects)):
            reference = style.find(name, NS)
            if override is None and reference is not None and reference.get("idx", "0") != "0":
                return None
    for artwork in ("a:buChar", "a:buAutoNum", "a:buBlip"):
        if shape.find(".//" + artwork, NS) is not None:
            return None
    paragraphs = shape.findall("p:txBody/a:p", NS)
    if not paragraphs or not all(_word_paragraph(p) for p in paragraphs):
        return None
    for p in paragraphs:
        ppr = p.find("a:pPr", NS)
        if ppr is not None and (ppr.get("rtl") in ("1", "true") or ppr.get("algn", "l") != "l"):
            return None

    off, ext = xfrm.find("a:off", NS), xfrm.find("a:ext", NS)
    if off is None or ext is None:
        return None
    try:
        x, y = int(off.get("x")), int(off.get("y"))
        w, h = int(ext.get("cx")), int(ext.get("cy"))
    except (TypeError, ValueError):
        return None
    if w <= 0 or h <= 0:
        return None
    inherited_style = tuple(_signature(node) for node in (
        style, body, shape.find("p:txBody/a:lstStyle", NS), None if remove_shadow else effects
    ))
    return _Box(shape, x, y, w, h, inherited_style)


def _can_join(left, right, max_gap):
    gap = right.x - (left.x + left.w)
    if left.style != right.style or not 0 <= gap <= max_gap:
        return False
    last = left.shape.findall("p:txBody/a:p", NS)[-1]
    first = right.shape.find("p:txBody/a:p", NS)
    # A joined line has one paragraph layout (margins, bullets, spacing, etc).
    # Character defaults may differ: those are applied to runs on merge.
    def layout(paragraph):
        props = paragraph.find("a:pPr", NS)
        if props is None:
            return (), ()
        return _signature(props, omit=q("a:defRPr"))[1:]
    return layout(last) == layout(first)


def merge_groups(slide_root, config):
    """Return disjoint chains in reading order. Coordinates use ungrouped slide EMUs."""
    max_gap = config.merge_gap_pt * EMU_PER_POINT
    tolerance = config.merge_y_tolerance_pt * EMU_PER_POINT
    referenced = referenced_shape_ids(slide_root)

    boxes = []
    for shape in slide_root.findall("p:cSld/p:spTree/p:sp", NS):
        box = _box(shape, referenced, remove_shadow="R1" in config.enabled)
        if box is not None:
            boxes.append(box)
    rows = []
    for box in sorted(boxes, key=lambda b: (b.mid_y, b.x)):
        if not rows or box.mid_y - rows[-1][0].mid_y > tolerance:
            rows.append([])
        rows[-1].append(box)

    groups = []
    for row in rows:
        chain = []
        for box in sorted(row, key=lambda b: b.x):
            if chain:
                previous = chain[-1]
                overlap = min(previous.y + previous.h, box.y + box.h) - max(previous.y, box.y)
                if overlap <= 0 or not _can_join(previous, box, max_gap):
                    if len(chain) > 1:
                        groups.append([item.shape for item in chain])
                    chain = []
            chain.append(box)
        if len(chain) > 1:
            groups.append([item.shape for item in chain])
    return groups


# CT_TextCharacterProperties defines order and mutually exclusive child groups.
_CHARACTER_GROUPS = (
    "ln", "noFill solidFill gradFill blipFill pattFill grpFill", "effectLst effectDag",
    "highlight", "uLnTx uLn", "uFillTx uFill", "latin", "ea", "cs", "sym",
    "hlinkClick", "hlinkMouseOver", "rtl", "extLst",
)
_CHAR_ORDER = {q("a:" + name): index for index, group in enumerate(_CHARACTER_GROUPS)
               for name in group.split()}


def _apply_defaults(properties, defaults):
    for name, value in defaults.attrib.items():
        if name not in properties.attrib:
            properties.set(name, value)
    occupied = {_CHAR_ORDER.get(child.tag, child.tag) for child in properties}
    for child in defaults:
        order = _CHAR_ORDER.get(child.tag, len(_CHAR_ORDER))
        if _CHAR_ORDER.get(child.tag, child.tag) not in occupied:
            pos = next((i for i, local in enumerate(properties)
                        if _CHAR_ORDER.get(local.tag, len(_CHAR_ORDER)) > order), len(properties))
            properties.insert(pos, deepcopy(child))


def _flatten_paragraph_default(paragraph, defaults):
    if defaults is None:
        return
    for run in paragraph.findall("a:r", NS):
        properties = run.find("a:rPr", NS)
        if properties is None:
            properties = etree.Element(q("a:rPr"))
            run.insert(0, properties)
        _apply_defaults(properties, defaults)
    end = paragraph.find("a:endParaRPr", NS)
    if end is not None:
        _apply_defaults(end, defaults)
    defaults.getparent().remove(defaults)


def _edge_character(paragraph, end=False):
    """Find the original edge, including whitespace, of a nonblank paragraph."""
    edge = None
    for child in reversed(paragraph) if end else paragraph:
        if child.tag == q("a:r"):
            text = child.findtext("a:t", "", NS)
            if text and edge is None:
                edge = text[-1] if end else text[0]
            if text and text.strip():
                return edge
    return None


def _join_paragraphs(left, right):
    left_edge = _edge_character(left, end=True)
    right_edge = _edge_character(right)
    if left_edge is None or right_edge is None:
        # R3 may have emptied one boundary paragraph since the candidate scan.
        left.addnext(right)
        return right
    ldef = left.find("a:pPr/a:defRPr", NS)
    rdef = right.find("a:pPr/a:defRPr", NS)
    if _signature(ldef) != _signature(rdef):
        _flatten_paragraph_default(left, ldef)
        _flatten_paragraph_default(right, rdef)
    end = left.find("a:endParaRPr", NS)
    if end is not None:
        left.remove(end)
    if not left_edge.isspace() and not right_edge.isspace():
        spacer = etree.SubElement(left, q("a:r"))
        node = etree.SubElement(spacer, q("a:t"))
        node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        node.text = " "
    for child in list(right):
        if child.tag != q("a:pPr"):
            left.append(child)
    return left


def apply_group(group):
    """Join a group from merge_groups, retaining its leftmost shape and shape ID."""
    if len(group) < 2:
        return
    target = group[0]
    props = target.find("p:spPr", NS)
    effect_override = props.find("a:effectLst", NS)
    body = target.find("p:txBody", NS)
    rectangles = []
    for shape in group:
        transform = shape.find("p:spPr/a:xfrm", NS)
        off, ext = transform.find("a:off", NS), transform.find("a:ext", NS)
        x, y = int(off.get("x")), int(off.get("y"))
        rectangles.append((x, y, x + int(ext.get("cx")), y + int(ext.get("cy"))))
    last = body.findall("a:p", NS)[-1]
    for source in group[1:]:
        if effect_override is None:
            # A donor can explicitly suppress theme effects after R1 cleanup.
            effect_override = source.find("p:spPr/a:effectLst", NS)
            if effect_override is not None:
                props.append(effect_override)
        paragraphs = source.findall("p:txBody/a:p", NS)
        last = _join_paragraphs(last, paragraphs[0])
        for paragraph in paragraphs[1:]:
            body.append(paragraph)
            last = paragraph
        source.getparent().remove(source)
    x, y = min(r[0] for r in rectangles), min(r[1] for r in rectangles)
    off = target.find("p:spPr/a:xfrm/a:off", NS)
    ext = target.find("p:spPr/a:xfrm/a:ext", NS)
    off.set("x", str(x))
    off.set("y", str(y))
    ext.set("cx", str(max(r[2] for r in rectangles) - x))
    ext.set("cy", str(max(r[3] for r in rectangles) - y))
