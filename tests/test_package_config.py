from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree
from pptx import Presentation
from pptx.util import Pt
import pytest

from fixppt.engine import fix, scan
from fixppt.model import Config, load_config
from fixppt.package import PACKAGE_RELS
from fixppt.xmlutil import NS, q
from scripts.make_sample import make_sample


def rewrite(source, target, replacements):
    with ZipFile(source) as old, ZipFile(target, "w", ZIP_DEFLATED) as new:
        for member in old.namelist():
            new.writestr(member, replacements.pop(member, None) or old.read(member))
        for name, data in replacements.items():
            new.writestr(name, data)


def test_config_dictionary_replacement_and_disabled_rules(tmp_path):
    config_path = tmp_path / "settings.yaml"
    config_path.write_text("rules: {R1: {enabled: false}, R2: {enabled: false}, "
                           "R3: {terms: [주문 상세]}}", encoding="utf-8")
    config = load_config(config_path)
    source = tmp_path / "sample.pptx"
    make_sample(source)
    findings = scan(source, config)
    assert [f.rule_id for f in findings] == ["R3"] * 3
    assert set(f.slide for f in findings) == {1, 2}
    assert not any("환불내역" in f.text for f in findings)
    assert sum("주문 상세" in f.text for f in findings) == 1


@pytest.mark.parametrize("settings", ["rules: {R0: {}}", "rules: {R2: {gap_pt: .nan}}",
                                     'rules: {R1: {enabled: "false"}}', "rules: {R3: {terms: aaa}}"])
def test_invalid_settings(tmp_path, settings):
    path = tmp_path / "rules.yaml"
    path.write_text(settings)
    with pytest.raises(ValueError):
        load_config(path)


def test_noop_copy_is_byte_identical(tmp_path):
    source = tmp_path / "original.pptx"
    result = tmp_path / "fixed.pptx"
    make_sample(source)
    fix(source, result, Config(enabled=frozenset()), apply_merge=True, purge=True)
    assert source.read_bytes() == result.read_bytes()


def test_invalid_slide_keeps_existing_output(tmp_path):
    valid, corrupt, previous = (tmp_path / n for n in ("valid.pptx", "bad.pptx", "previous.pptx"))
    make_sample(valid)
    rewrite(valid, corrupt, {"ppt/slides/slide2.xml": b"<broken>"})
    previous.write_bytes(b"previous output")
    with pytest.raises(ValueError, match="slide2"):
        fix(corrupt, previous, apply_merge=True, purge=True)
    assert previous.read_bytes() == b"previous output"


def test_modern_anchored_comment_preserves_slide_shape_ids(tmp_path):
    valid, anchored, fixed = (tmp_path / n for n in ("valid.pptx", "anchored.pptx", "fixed.pptx"))
    make_sample(valid)
    part = "ppt/slides/_rels/slide1.xml.rels"
    with ZipFile(valid) as old:
        rels = etree.fromstring(old.read(part))
        types = etree.fromstring(old.read("[Content_Types].xml"))
    etree.SubElement(rels, f"{{{PACKAGE_RELS}}}Relationship", Id="modern",
                     Type="http://schemas.microsoft.com/office/2018/10/relationships/comments",
                     Target="../comments/modern.xml")
    etree.SubElement(types, etree.QName(types.nsmap[None], "Override"),
                     PartName="/ppt/comments/modern.xml", ContentType="application/vnd.ms-powerpoint.comments+xml")
    modern = f'''<p188:cmLst xmlns:p188="http://schemas.microsoft.com/office/powerpoint/2018/8/main"
                     xmlns:a="{NS["a"]}"><p188:cm id="{{D583CD60-F895-4A5A-99C1-7D0805CDDF81}}">
        <p188:unknownAnchor/><p188:txBody><a:bodyPr/><a:p>
        <a:r><a:t>@agy 검토</a:t></a:r></a:p></p188:txBody></p188:cm></p188:cmLst>'''
    rewrite(valid, anchored, {part: etree.tostring(rels), "[Content_Types].xml": etree.tostring(types),
                              "ppt/comments/modern.xml": modern.encode()})
    findings = scan(anchored)
    assert not any(f.rule_id == "R2" for f in findings)
    assert any(f.part == "ppt/comments/modern.xml" and f.slide == 1 for f in findings)
    fix(anchored, fixed, apply_merge=True, purge=True)
    assert scan(fixed) == []
    assert [s.shape_id for s in Presentation(fixed).slides[0].shapes] == [2, 3, 4, 5]


def test_shadowed_word_box_appears_in_merge_preview_and_is_fixed_once(tmp_path):
    original, fixed = (tmp_path / name for name in ("words.pptx", "fixed.pptx"))
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for x, word in ((0, "주문"), (32, "조회")):
        box = slide.shapes.add_textbox(Pt(x), Pt(5), Pt(30), Pt(18))
        box.text = word
    effects = etree.SubElement(box._element.spPr, q("a:effectLst"))
    shadow = etree.SubElement(effects, q("a:outerShdw"))
    etree.SubElement(shadow, q("a:srgbClr"), val="404040")
    deck.save(original)
    original_bytes = original.read_bytes()
    assert [f.rule_id for f in scan(original)] == ["R1", "R2"]
    assert original.read_bytes() == original_bytes
    fix(original, fixed, apply_merge=True)
    assert scan(fixed) == []
    assert [shape.text for shape in Presentation(fixed).slides[0].shapes] == ["주문 조회"]
