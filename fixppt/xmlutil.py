"""DrawingML names and shape metadata, scoped to a single shape."""
from lxml import etree


NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def q(name: str) -> str:
    prefix, local = name.split(":", 1)
    return f"{{{NS[prefix]}}}{local}"


def shape_info(shape) -> tuple[str, str]:
    props = shape.find("*/p:cNvPr", NS)
    return (props.get("id", ""), props.get("name", "")) if props is not None else ("", "")


def shape_text(shape) -> str:
    paragraphs = shape.findall("p:txBody/a:p", NS)
    if shape.tag == q("p:graphicFrame"):
        paragraphs = shape.findall(".//a:tc/a:txBody/a:p", NS)
    lines = []
    for para in paragraphs:
        lines.append("".join("\n" if node.tag == q("a:br") else (node.text or "")
                             for node in para.iter(q("a:t"), q("a:br"))))
    return "\n".join(lines)


def referenced_shape_ids(root) -> set[str]:
    """Collect connector, build/animation and extension shape references."""
    result = set()
    for element in root.iter():
        for attr, value in element.attrib.items():
            name = etree.QName(attr).localname.lower()
            if name in ("spid", "shapeid", "shapeidref"):
                result.add(value)
            elif name == "id" and element.tag in (q("a:stCxn"), q("a:endCxn")):
                result.add(value)
    return result


def parse_xml(data: bytes, part: str):
    try:
        element = etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False,
                                    load_dtd=False, no_network=True, recover=False))
    except etree.XMLSyntaxError as exc:
        raise ValueError(f"XML 오류 ({part}): {exc}") from exc
    if element.getroottree().docinfo.doctype:
        raise ValueError(f"DTD가 포함된 XML 파트는 처리할 수 없습니다: {part}")
    return element
