"""Remove local DrawingML shape effects without changing shared theme parts."""

from lxml import etree

from .model import Finding
from .xmlutil import NS, q, shape_info, shape_text


def shadows(slide_root: etree._Element, slide_number: int, apply: bool) -> list[Finding]:
    findings = []
    tree = slide_root.find('p:cSld/p:spTree', NS)
    if tree is None:
        return findings

    for shape in tree.iter(q('p:sp'), q('p:grpSp'), q('p:cxnSp')):
        # Traverse only this shape's property and text trees. Child shapes of a
        # group have their own identity, effects and report entries.
        props = shape.find('p:grpSpPr' if shape.tag == q('p:grpSp') else 'p:spPr', NS)
        effect_lists = [] if props is None else [node for node in props.findall('a:effectLst', NS) if len(node)]
        outer_shadows = []
        for subtree in (props, shape.find('p:txBody', NS)):
            if subtree is not None:
                outer_shadows.extend(subtree.iter(q('a:outerShdw')))
        local_refs = shape.findall('p:style/a:effectRef', NS)
        style_refs = []
        for ref in local_refs:
            try:
                neutral = int(ref.get('idx', '')) == 0
            except ValueError:
                neutral = False
            if not neutral:
                style_refs.append(ref)

        reasons = []
        if effect_lists:
            reasons.append('도형 효과 목록')
        if outer_shadows:
            reasons.append('바깥쪽 그림자')
        if style_refs:
            reasons.append('테마 효과 참조')
        if not reasons:
            continue

        shape_id, name = shape_info(shape)
        findings.append(Finding('R1', 'warning', slide_number, shape_id, name,
                                shape_text(shape), ', '.join(reasons)))
        if not apply:
            continue
        for node in outer_shadows:
            node.getparent().remove(node)
        for node in effect_lists:
            if not local_refs:
                # Without a local style, keep an explicit off override for
                # effects inherited through a layout or the document theme.
                for effect in list(node):
                    node.remove(effect)
            else:
                node.getparent().remove(node)
        for ref in style_refs:
            # Both effectRef and its unsigned idx are required in a shape style.
            ref.set('idx', '0')
    return findings
