from io import BytesIO

from lxml import etree
from pptx import Presentation
from pptx.util import Pt
import pytest

from fixppt.merge import apply_group, merge_groups
from fixppt.model import Config
from fixppt.xmlutil import NS, q, shape_text


def new_slide():
    presentation = Presentation()
    return presentation, presentation.slides.add_slide(presentation.slide_layouts[6])


def add_box(slide, x, y, text):
    box = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(30), Pt(18))
    box.text = text
    return box


def test_reading_order_union_bounds_and_idempotence():
    _, slide = new_slide()
    # XML z-order is independent of the horizontal reading order.
    right = add_box(slide, 75, 32, "확인")
    other_row = add_box(slide, 10, 65, "대기")
    left = add_box(slide, 10, 30, "주문")
    middle = add_box(slide, 42, 31, "정보")
    groups = merge_groups(slide._element, Config())
    assert groups == [[left._element, middle._element, right._element]]
    apply_group(groups[0])
    assert [s.shape_id for s in slide.shapes] == [other_row.shape_id, left.shape_id]
    assert shape_text(left._element) == "주문 정보 확인"
    assert (left.left, left.top, left.width, left.height) == (Pt(10), Pt(30), Pt(95), Pt(20))
    assert merge_groups(slide._element, Config()) == []


def test_paragraph_order_and_run_formatting_survive_roundtrip():
    prs, slide = new_slide()
    left = add_box(slide, 0, 0, "검토\n주")
    right = add_box(slide, 32, 0, "상태\n완료")
    last = left.text_frame.paragraphs[-1]
    last.font.name = "Malgun Gothic"
    last.font.size = Pt(20)
    last.add_run().text = "문"
    last.runs[1].font.bold = True
    right.text_frame.paragraphs[0].font.name = "Gulim"
    right.text_frame.paragraphs[0].font.size = Pt(14)
    right.text_frame.paragraphs[0].runs[0].font.size = Pt(13)
    right.text_frame.paragraphs[0].runs[0].hyperlink.address = "https://example.org/order"

    (group,) = merge_groups(slide._element, Config())
    apply_group(group)
    stream = BytesIO()
    prs.save(stream)
    stream.seek(0)
    box = Presentation(stream).slides[0].shapes[0]
    assert box.text == "검토\n주문 상태\n완료"
    runs = box.text_frame.paragraphs[1].runs
    assert [r.text for r in runs] == ["주", "문", " ", "상태"]
    assert [(r.font.name, r.font.size) for r in (runs[0], runs[1], runs[3])] == [
        ("Malgun Gothic", Pt(20)), ("Malgun Gothic", Pt(20)), ("Gulim", Pt(13))
    ]
    assert runs[1].font.bold
    assert runs[3].hyperlink.address == "https://example.org/order"


def test_gap_and_row_tolerance_are_configurable():
    _, slide = new_slide()
    left = add_box(slide, 0, 0, "주문")
    right = add_box(slide, 39, 4, "취소")
    assert not merge_groups(slide._element, Config())
    assert not merge_groups(slide._element, Config(merge_y_tolerance_pt=4))
    assert not merge_groups(slide._element, Config(merge_gap_pt=9))
    assert merge_groups(slide._element, Config(merge_gap_pt=9, merge_y_tolerance_pt=4)) == [
        [left._element, right._element]
    ]


@pytest.mark.parametrize("case", ["rotated", "animation", "connector", "multiple words", "filled",
                                  "style", "placeholder", "overlap", "group"])
def test_excludes_incompatible_shapes(case):
    _, slide = new_slide()
    add_box(slide, 0, 0, "주문")
    right = add_box(slide, 32, 0, "조회")
    if case == "rotated":
        right.rotation = 90
    elif case == "animation":
        timing = etree.SubElement(slide._element, q("p:timing"))
        etree.SubElement(timing, q("p:spTgt"), spid=str(right.shape_id))
    elif case == "connector":
        connector = etree.SubElement(slide.shapes._spTree, q("p:cxnSp"))
        etree.SubElement(connector, q("a:endCxn"), id=str(right.shape_id), idx="0")
    elif case == "multiple words":
        right.text = "결제 내역"
    elif case == "filled":
        right.fill.solid()
    elif case == "style":
        right.text_frame.margin_left = Pt(20)
    elif case == "placeholder":
        etree.SubElement(right._element.find("p:nvSpPr/p:nvPr", NS), q("p:ph"))
    elif case == "overlap":
        right.left = Pt(28)
    elif case == "group":
        slide.shapes.add_group_shape([right])
    assert merge_groups(slide._element, Config()) == []


def test_matching_explicit_no_effects_boxes_can_merge():
    _, slide = new_slide()
    left = add_box(slide, 1, 0, "고객")
    right = add_box(slide, 33, 0, "정보")
    for shape in (left, right):
        etree.SubElement(shape._element.find("p:spPr", NS), q("a:effectLst"))
    (group,) = merge_groups(slide._element, Config())
    apply_group(group)
    assert left._element.find("p:spPr/a:effectLst", NS) is not None
    assert shape_text(left._element) == "고객 정보"


def test_purged_boundary_paragraph_keeps_its_place():
    from fixppt.residue import residue

    _, slide = new_slide()
    left = add_box(slide, 1, 0, "고객\n환불내역")
    add_box(slide, 33, 0, "정보")
    (group,) = merge_groups(slide._element, Config())
    residue(slide._element, 1, Config(), purge=True)
    apply_group(group)
    assert shape_text(left._element) == "고객\n\n정보"


def test_only_r1_may_combine_missing_and_explicit_no_effects():
    _, slide = new_slide()
    left = add_box(slide, 1, 0, "고객")
    right = add_box(slide, 33, 0, "정보")
    etree.SubElement(right._element.find("p:spPr", NS), q("a:effectLst"))
    assert merge_groups(slide._element, Config(enabled=frozenset({"R2"}))) == []
    (group,) = merge_groups(slide._element, Config())
    apply_group(group)
    assert left._element.find("p:spPr/a:effectLst", NS) is not None
    assert shape_text(left._element) == "고객 정보"


def test_r2_only_excludes_active_theme_effects_without_an_override():
    _, slide = new_slide()
    left = add_box(slide, 1, 0, "고객")
    right = add_box(slide, 33, 0, "정보")
    for box in (left, right):
        style = etree.Element(q("p:style"))
        for name in ("a:lnRef", "a:fillRef", "a:effectRef", "a:fontRef"):
            idx = {"a:effectRef": "2", "a:fontRef": "minor"}.get(name, "0")
            etree.SubElement(style, q(name), idx=idx)
        box._element.find("p:spPr", NS).addnext(style)
    only_merge = Config(enabled=frozenset({"R2"}))
    assert merge_groups(slide._element, only_merge) == []
    for box in (left, right):
        etree.SubElement(box._element.find("p:spPr", NS), q("a:effectLst"))
    assert merge_groups(slide._element, only_merge) == [[left._element, right._element]]
