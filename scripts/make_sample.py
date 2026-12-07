"""Generate a small, offline example with all three fixppt rule violations."""

import argparse
from pathlib import Path

from pptx import Presentation
from pptx.opc.constants import CONTENT_TYPE as CT
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import XmlPart
from pptx.opc.packuri import PackURI
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls
from pptx.util import Pt


def textbox(slide, name, x, y, width, height, runs):
    box = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(width), Pt(height))
    box.name = name
    frame = box.text_frame
    frame.margin_left = frame.margin_right = Pt(0)
    frame.margin_top = frame.margin_bottom = Pt(0)
    paragraph = frame.paragraphs[0]
    for text, font, size in runs:
        run = paragraph.add_run()
        run.text = text
        run.font.name = font
        run.font.size = Pt(size)
    return box


def add_shadow(shape):
    shape._element.spPr.append(parse_xml(
        f'<a:effectLst {nsdecls("a")}><a:outerShdw blurRad="50800" dist="38100" '
        'dir="5400000"><a:srgbClr val="555555"><a:alpha val="55000"/>'
        '</a:srgbClr></a:outerShdw></a:effectLst>'
    ))
    style = parse_xml(
        f'<p:style {nsdecls("p", "a")}>'
        '<a:lnRef idx="0"><a:schemeClr val="accent1"/></a:lnRef>'
        '<a:fillRef idx="0"><a:schemeClr val="accent1"/></a:fillRef>'
        '<a:effectRef idx="2"><a:schemeClr val="accent1"/></a:effectRef>'
        '<a:fontRef idx="minor"><a:schemeClr val="tx1"/></a:fontRef>'
        '</p:style>'
    )
    shape._element.txBody.addprevious(style)


def add_review_comment(prs, slide):
    """Classic comments use implicit OPC relationships to the slide and author list."""
    authors = XmlPart(
        PackURI("/ppt/commentAuthors.xml"), CT.PML_COMMENT_AUTHORS, prs.part.package,
        parse_xml(f'<p:cmAuthorLst {nsdecls("p")}><p:cmAuthor id="0" '
                  'name="화면 검토" initials="QA" lastIdx="1" clrIdx="0"/></p:cmAuthorLst>'),
    )
    comments = XmlPart(
        PackURI("/ppt/comments/comment1.xml"), CT.PML_COMMENTS, prs.part.package,
        parse_xml(f'<p:cmLst {nsdecls("p")}><p:cm authorId="0" '
                  'dt="2025-01-01T09:00:00Z" idx="1"><p:pos x="200" y="150"/>'
                  '<p:text>버튼 문구 @agy 최종 점검</p:text></p:cm></p:cmLst>'),
    )
    prs.part.relate_to(authors, RT.COMMENT_AUTHORS)
    slide.part.relate_to(comments, RT.COMMENTS)


def make_sample(output: Path) -> None:
    prs = Presentation()
    prs.slide_width = Pt(960)
    prs.slide_height = Pt(540)
    blank = prs.slide_layouts[6]
    orders = prs.slides.add_slide(blank)
    title = textbox(orders, "주문 화면 제목", 72, 48, 650, 48,
                    [("주문 상세 화면", "Malgun Gothic", 30)])
    add_shadow(title)
    textbox(orders, "단어 1", 72, 150, 45, 24, [("주문", "Malgun Gothic", 16)])
    textbox(orders, "단어 2", 119, 150, 52, 24, [("상태", "Gulim", 14)])
    textbox(orders, "폐기 메뉴", 72, 310, 140, 32, [("환불내역", "Malgun Gothic", 18)])
    orders.notes_slide.notes_text_frame.text = "검토 담당 @agy 확인"

    confirmation = prs.slides.add_slide(blank)
    textbox(confirmation, "확인 화면 제목", 72, 48, 650, 48,
            [("주문 확인 화면", "Malgun Gothic", 30)])
    textbox(confirmation, "안내 문구", 72, 190, 550, 32,
            [("결제 요청을 접수했습니다.", "Malgun Gothic", 18)])
    add_review_comment(prs, confirmation)

    output.parent.mkdir(parents=True, exist_ok=True)
    prs.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path("out/sample.pptx"))
    args = parser.parse_args()
    make_sample(args.output)
    print(args.output)
