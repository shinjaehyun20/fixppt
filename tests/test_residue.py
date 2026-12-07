from types import SimpleNamespace

from lxml import etree

from fixppt.residue import annotations, residue
from fixppt.xmlutil import NS, q


def shape(parent, number, *runs):
    node = etree.SubElement(parent, q("p:sp"))
    nv = etree.SubElement(node, q("p:nvSpPr"))
    etree.SubElement(nv, q("p:cNvPr"), id=str(number), name=f"도형 {number}")
    etree.SubElement(nv, q("p:cNvSpPr"), txBox="1")
    etree.SubElement(nv, q("p:nvPr"))
    etree.SubElement(node, q("p:spPr"))
    body = etree.SubElement(node, q("p:txBody"))
    paragraph(body, *runs)
    return node


def paragraph(body, *runs):
    para = etree.SubElement(body, q("a:p"))
    for index, text in enumerate(runs):
        run = etree.SubElement(para, q("a:r"))
        etree.SubElement(run, q("a:rPr"), sz=str(1200 + index * 100))
        etree.SubElement(run, q("a:t")).text = text
    return para


def texts(node):
    return [part.text or "" for part in node.iter(q("a:t"))]


def test_dictionary_edits_spanning_runs_and_removes_menu_only_shape():
    slide = etree.Element(q("p:sld"))
    tree = etree.SubElement(slide, q("p:spTree"))
    menu = shape(tree, 2, "환", "불내역")
    mixed = shape(tree, 3, "앞 환", "불내", "역 뒤 [확인] [확", "인] 끝")
    keep = shape(tree, 4, "배송조회")
    cfg = SimpleNamespace(terms=("환불내역", "[확인]"))
    original = etree.tostring(slide)
    found = residue(slide, 7, cfg, False)
    assert etree.tostring(slide) == original
    assert [(item.slide, item.shape_id, item.shape_name) for item in found] == [
        (7, "2", "도형 2"), (7, "3", "도형 3")
    ]
    assert found[1].text == "앞 환불내역 뒤 [확인] [확인] 끝"
    assert residue(slide, 7, cfg, True) == found
    assert menu.getparent() is None
    assert texts(mixed) == ["앞 ", "", " 뒤  ", " 끝"]
    assert [n.get("sz") for n in mixed.iter(q("a:rPr"))] == ["1200", "1300", "1400", "1500"]
    assert texts(keep) == ["배송조회"]
    assert residue(slide, 7, cfg, False) == []


def test_dictionary_retains_shape_targets_placeholders_and_media():
    slide = etree.Element(q("p:sld"))
    tree = etree.SubElement(slide, q("p:spTree"))
    affected = [shape(tree, n, "삭제") for n in range(2, 6)]
    etree.SubElement(tree, q("a:stCxn"), id="2", idx="0")
    etree.SubElement(slide, q("p:spTgt"), spid="3")
    etree.SubElement(affected[2].find("p:nvSpPr/p:nvPr", NS), q("p:ph"))
    etree.SubElement(affected[3].find(q("p:spPr")), q("a:blip"), {q("r:embed"): "rId1"})
    assert len(residue(slide, 1, SimpleNamespace(terms=("삭제",)), True)) == 4
    assert all(n.getparent() is tree and texts(n) == [""] for n in affected)


def test_dictionary_deletes_plain_menu_buttons_and_keeps_decorative_geometry():
    slide = etree.Element(q("p:sld"))
    buttons = []
    for index, preset in enumerate(("rect", "roundRect", "pie", "flowChartProcess")):
        node = shape(slide, index + 2, "삭제")
        node.find("p:nvSpPr/p:cNvSpPr", NS).set("txBox", "0")
        etree.SubElement(node.find(q("p:spPr")), q("a:prstGeom"), prst=preset)
        buttons.append(node)
    cfg = SimpleNamespace(terms=("삭제",))
    assert len(residue(slide, 1, cfg, True)) == 4
    assert [button.getparent() is slide for button in buttons] == [False, False, True, True]
    assert all(texts(button) == [""] for button in buttons)
    anchored = shape(slide, 6, "삭제")
    assert len(residue(slide, 1, cfg, True, preserve_shapes=True)) == 1
    assert anchored.getparent() is slide and texts(anchored) == [""]


def test_dictionary_treats_paragraph_breaks_and_table_cells_as_boundaries():
    slide = etree.Element(q("p:sld"))
    node = shape(slide, 2, "환불")
    body = node.find(q("p:txBody"))
    para = paragraph(body, "내역", "환불", "내역")
    para.insert(2, etree.Element(q("a:br")))
    table = etree.SubElement(slide, q("p:graphicFrame"))
    nv = etree.SubElement(table, q("p:nvGraphicFramePr"))
    etree.SubElement(nv, q("p:cNvPr"), id="3", name="표")
    graphic = etree.SubElement(table, q("a:graphic"))
    data = etree.SubElement(graphic, q("a:graphicData"))
    row = etree.SubElement(etree.SubElement(data, q("a:tbl")), q("a:tr"))
    for content in ("환불", "내역", "환불내역"):
        cell = etree.SubElement(row, q("a:tc"))
        paragraph(etree.SubElement(cell, q("a:txBody")), content)
    results = residue(slide, 1, SimpleNamespace(terms=("환불내역",)), True)
    assert len(results) == 1 and results[0].shape_id == "3"
    assert texts(table) == ["환불", "내역", ""]
    assert texts(node) == ["환불", "내역", "환불", "내역"]


def test_mentions_in_notes_preserve_text_and_run_styles():
    root = etree.Element(q("p:notes"))
    note = shape(root, 7, "리뷰 @a", "gy님, ", "name@agy.com @agy2 @AGY")
    part = "ppt/notesSlides/notesSlide1.xml"
    expected = annotations(root, part, 3, False)
    assert len(expected) == 1
    assert (expected[0].slide, expected[0].part, expected[0].shape_id) == (3, part, "7")
    assert annotations(root, part, 3, True) == expected
    assert texts(note) == ["리뷰 ", "님, ", "name@agy.com @agy2 @AGY"]
    assert len(list(note.iter(q("a:rPr")))) == 3
    assert annotations(root, part, 3, False) == []


def test_mentions_in_legacy_and_threaded_comments():
    legacy = etree.Element(q("p:cmLst"))
    comment = etree.SubElement(legacy, q("p:cm"), idx="4", authorId="1")
    node = etree.SubElement(comment, q("p:text"))
    node.text = "검토 (@agy)"
    findings = annotations(legacy, "ppt/comments/comment7.xml", 2, True)
    assert len(findings) == 1 and "4" in findings[0].shape_name
    assert node.text == "검토 ()"
    ns = "{http://schemas.microsoft.com/office/powerpoint/2018/8/main}"
    modern = etree.Element(ns + "cmLst")
    top = etree.SubElement(modern, ns + "cm", id="A", title="@agy 제목")
    reply = etree.SubElement(etree.SubElement(top, ns + "replyLst"), ns + "reply", id="B")
    for entry in (top, reply):
        paragraph(etree.SubElement(entry, ns + "txBody"), "@ag", "y 확인")
    findings = annotations(modern, "ppt/comments/modern.xml", 5, True)
    assert {f.shape_name for f in findings} == {"코멘트 A", "코멘트 B"}
    assert top.get("title") == " 제목"
    assert texts(modern) == ["", " 확인", "", " 확인"]
    assert len(list(modern.iter(q("a:rPr")))) == 4
    assert annotations(modern, "ppt/comments/modern.xml", 5, False) == []
