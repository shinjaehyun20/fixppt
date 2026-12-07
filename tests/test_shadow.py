from lxml import etree

from fixppt.shadow import shadows
from fixppt.xmlutil import NS


def slide(shapes):
    return etree.fromstring(
        f'<p:sld xmlns:p="{NS["p"]}" xmlns:a="{NS["a"]}">'
        f'<p:cSld><p:spTree>{shapes}</p:spTree></p:cSld></p:sld>'
    )


def test_effects_and_style_report_once_and_repair_independently():
    root = slide('''
        <p:sp><p:nvSpPr><p:cNvPr id="5" name="도형 A"/></p:nvSpPr>
          <p:spPr><a:solidFill><a:srgbClr val="012345"/></a:solidFill>
            <a:effectLst><a:outerShdw/><a:reflection/></a:effectLst></p:spPr>
          <p:style><a:lnRef idx="1"/><a:fillRef idx="2"/>
            <a:effectRef idx="3"><a:schemeClr val="accent2"/></a:effectRef>
            <a:fontRef idx="major"/></p:style>
          <p:txBody><a:p><a:r><a:rPr sz="1200"><a:effectLst><a:glow/>
            <a:outerShdw/></a:effectLst></a:rPr><a:t>계정</a:t></a:r></a:p></p:txBody>
        </p:sp>''')
    before = etree.tostring(root)
    findings = shadows(root, 7, False)
    assert etree.tostring(root) == before
    assert len(findings) == 1
    entry = findings[0]
    assert (entry.rule_id, entry.slide, str(entry.shape_id), entry.shape_name, entry.text) == (
        'R1', 7, '5', '도형 A', '계정')
    assert shadows(root, 7, True) == findings
    assert root.find('.//p:spPr/a:effectLst', NS) is None
    assert root.find('.//a:outerShdw', NS) is None
    assert root.find('.//a:glow', NS) is not None
    assert root.find('.//a:rPr', NS).get('sz') == '1200'
    assert root.find('.//a:effectRef', NS).get('idx') == '0'
    assert root.find('.//a:effectRef/a:schemeClr', NS).get('val') == 'accent2'
    assert root.find('.//a:lnRef', NS).get('idx') == '1'
    assert root.find('.//a:fillRef', NS).get('idx') == '2'
    assert root.find('.//a:srgbClr', NS).get('val') == '012345'
    assert shadows(root, 7, True) == []


def test_group_effect_and_nested_shape_own_their_findings():
    root = slide('''
        <p:grpSp><p:nvGrpSpPr><p:cNvPr id="2" name="Group"/></p:nvGrpSpPr>
          <p:grpSpPr><a:effectLst><a:glow/></a:effectLst></p:grpSpPr>
          <p:sp><p:nvSpPr><p:cNvPr id="3" name="Note"/></p:nvSpPr>
            <p:spPr/><p:txBody><a:p><a:r><a:rPr><a:effectLst><a:outerShdw/>
            </a:effectLst></a:rPr><a:t>창</a:t></a:r></a:p></p:txBody></p:sp>
        </p:grpSp>
        <p:cxnSp><p:nvCxnSpPr><p:cNvPr id="4" name="Arrow"/></p:nvCxnSpPr>
          <p:spPr/><p:style><a:effectRef idx="1"/></p:style></p:cxnSp>''')
    hits = shadows(root, 1, True)
    assert [(str(hit.shape_id), hit.shape_name) for hit in hits] == [
        ('2', 'Group'), ('3', 'Note'), ('4', 'Arrow')]
    assert shadows(root, 1, False) == []


def test_zero_reference_and_empty_override_are_clean_and_picture_is_untouched():
    root = slide('''
        <p:sp><p:spPr><a:effectLst/></p:spPr><p:style><a:effectRef idx="0"/></p:style></p:sp>
        <p:pic><p:spPr><a:effectLst><a:outerShdw/></a:effectLst></p:spPr></p:pic>''')
    before = etree.tostring(root)
    assert shadows(root, 1, True) == []
    assert etree.tostring(root) == before


def test_placeholder_keeps_explicit_off_override_after_clearing_effects():
    root = slide('''
        <p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:nvPr><p:ph type="title"/>
          </p:nvPr></p:nvSpPr><p:spPr><a:effectLst><a:outerShdw/>
          </a:effectLst></p:spPr></p:sp>''')
    assert len(shadows(root, 1, True)) == 1
    assert list(root.find('.//p:spPr/a:effectLst', NS)) == []
    assert shadows(root, 1, False) == []
