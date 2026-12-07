import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from lxml import etree
from pptx import Presentation
from pptx.util import Pt
import pytest


ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "rules.yaml"


def run(*args):
    completed = subprocess.run([sys.executable, *map(str, args)], cwd=ROOT,
                               capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr + completed.stdout


@pytest.fixture
def sample(tmp_path):
    source = tmp_path / "original.pptx"
    run("scripts/make_sample.py", source)
    return source


def scan(source, report, *extra):
    run("-m", "fixppt", "scan", source, "--rules", RULES, "--report", report, *extra)
    return json.loads(report.read_text(encoding="utf-8"))


def shape_ids(prs):
    return [[shape.shape_id for shape in slide.shapes] for slide in prs.slides]


def test_sample_scan_fix_rescan(sample, tmp_path):
    source_bytes = sample.read_bytes()
    original = Presentation(sample)
    assert shape_ids(original) == [[2, 3, 4, 5], [2, 3]]

    html = tmp_path / "report.html"
    md = tmp_path / "report.md"
    before = scan(sample, tmp_path / "before.json", "--html", html, "--md", md)
    findings = before["findings"]
    assert {item["rule_id"] for item in findings} == {"R1", "R2", "R3"}
    required = {"slide", "shape_id", "shape_name", "text", "rule_id", "severity"}
    assert all(required <= item.keys() for item in findings)
    mentions = [item for item in findings if "@agy" in item["text"]]
    assert sorted(item["slide"] for item in mentions) == [1, 2]
    assert any(item["rule_id"] == "R3" and item["shape_name"] == "폐기 메뉴"
               and "환불내역" in item["text"] for item in findings)
    for report in [html, md]:
        content = report.read_text(encoding="utf-8")
        assert all(marker in content for marker in ("R1", "R2", "R3", "환불내역"))

    fixed = tmp_path / "fixed.pptx"
    run("-m", "fixppt", "fix", sample, "-o", fixed, "--rules", RULES,
        "--apply-merge", "--purge")
    after = scan(fixed, tmp_path / "after.json")
    assert after["findings"] == []
    assert after["total"] == 0
    assert sample.read_bytes() == source_bytes

    reopened = Presentation(fixed)
    assert shape_ids(reopened) == [[2, 3], [2, 3]]
    merged = reopened.slides[0].shapes[1]
    assert merged.text.split() == ["주문", "상태"]
    styled_runs = [(run.text.strip(), run.font.name, run.font.size)
                   for para in merged.text_frame.paragraphs for run in para.runs
                   if run.text.strip()]
    assert styled_runs == [("주문", "Malgun Gothic", Pt(16)), ("상태", "Gulim", Pt(14))]
    assert reopened.slides[0].notes_slide.notes_text_frame.text.split() == ["검토", "담당", "확인"]

    with ZipFile(fixed) as new, ZipFile(sample) as old:
        assert new.testzip() is None
        assert set(new.namelist()) == set(old.namelist())
        changed_parts = {name for name in old.namelist() if old.read(name) != new.read(name)}
        assert changed_parts == {"ppt/slides/slide1.xml", "ppt/notesSlides/notesSlide1.xml",
                                 "ppt/comments/comment1.xml"}
        comments = etree.fromstring(new.read("ppt/comments/comment1.xml"))
        assert comments.findtext(".//{*}text").split() == ["버튼", "문구", "최종", "점검"]


@pytest.mark.parametrize(("flags", "remaining"), [
    ([], {"R2", "R3"}),
    (["--apply-merge"], {"R3"}),
    (["--purge"], {"R2"}),
])
def test_sample_opt_in_actions(sample, tmp_path, flags, remaining):
    fixed = tmp_path / "selected.pptx"
    run("-m", "fixppt", "fix", sample, "-o", fixed, "--rules", RULES, *flags)
    report = scan(fixed, tmp_path / "selected.json")
    assert {item["rule_id"] for item in report["findings"]} == remaining


def test_report_slide_numbers_follow_presentation_order(sample, tmp_path):
    prs = Presentation(sample)
    slide_ids = prs.slides._sldIdLst
    # Reorder slide IDs while keeping the original slide and comment part names.
    slide_ids.insert(0, slide_ids[-1])
    reordered = tmp_path / "reordered.pptx"
    prs.save(reordered)
    findings = scan(reordered, tmp_path / "reordered.json")["findings"]
    assert {item["slide"] for item in findings if item["rule_id"] in ("R1", "R2")} == {2}
    r3_locations = {(item["slide"], item["text"]) for item in findings if item["rule_id"] == "R3"}
    assert r3_locations == {(1, "버튼 문구 @agy 최종 점검"), (2, "검토 담당 @agy 확인"), (2, "환불내역")}
