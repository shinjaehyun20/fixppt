import json

from lxml import html
import pytest

from fixppt import cli
from fixppt.model import Finding


@pytest.fixture
def finding():
    return Finding(
        rule_id="R2", severity="warning", slide=2, shape_id="14", shape_name="A | B",
        text="첫째 | <script>alert(1)</script>\n`둘째`", message="인접 도형 병합 후보",
        part="ppt/slides/slide5.xml", related_ids=("14", "9"),
    )


def test_scan_writes_all_formats(tmp_path, monkeypatch, finding):
    source = tmp_path / "input & sample.pptx"
    source.touch()
    monkeypatch.setattr(cli, "scan", lambda source, config: [finding])
    report = tmp_path / "new" / "report.json"
    html_path, md_path = report.with_suffix(".html"), report.with_suffix(".md")
    assert cli.main(["scan", str(source), "--report", str(report), "--html", str(html_path),
                     "--md", str(md_path)]) == 0

    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["total"] == 1
    assert data["by_rule"] == {"R1": 0, "R2": 1, "R3": 0}
    assert data["findings"][0] == {
        "rule_id": "R2", "severity": "warning", "slide": 2, "shape_id": "14",
        "shape_name": "A | B", "text": finding.text, "message": finding.message,
        "part": "ppt/slides/slide5.xml", "related_ids": ["14", "9"],
    }
    document = html.fromstring(html_path.read_bytes().decode("utf-8"))
    assert not document.xpath("//script | //input | //*[@src]")
    assert finding.text in document.xpath("//td/text()")
    assert source.name in document.text_content()
    md = md_path.read_text(encoding="utf-8")
    assert "<script>" not in md and "<input>" not in md
    row = md.splitlines()[-1]
    assert row.count("|") == 10
    assert "&lt;script&gt;" in row and "<br>" in row


@pytest.mark.parametrize("collision", ["source", "rules", "duplicate", "hardlink", "symlink", "nested"])
def test_scan_rejects_colliding_paths(tmp_path, capsys, collision):
    source = tmp_path / "input.pptx"
    rules = tmp_path / "rules.yaml"
    source.write_bytes(b"original")
    rules.write_text("original rules", encoding="utf-8")
    dest = tmp_path / "result"
    aliases = {"source": source, "rules": rules, "duplicate": dest, "nested": dest / "child"}
    if collision == "hardlink":
        dest.hardlink_to(source)
    elif collision == "symlink":
        try:
            dest.symlink_to(rules)
        except OSError as exc:
            if getattr(exc, "winerror", None) == 1314:
                pytest.skip("Windows does not permit symlinks for this account")
            raise
    second = aliases.get(collision, tmp_path / "unrelated")
    args = ["scan", str(source), "--rules", str(rules), "--report", str(dest), "--md", str(second)]
    assert cli.main(args) == 2
    assert "겹칩니다" in capsys.readouterr().err
    assert source.read_bytes() == b"original"
    assert rules.read_text(encoding="utf-8") == "original rules"


def test_fix_passes_options_to_engine(tmp_path, monkeypatch):
    source, output = tmp_path / "in.pptx", tmp_path / "out" / "fixed.pptx"
    calls = []
    monkeypatch.setattr(cli, "fix", lambda source, output, config, **opts: calls.append((source, output, opts)))
    assert cli.main(["fix", str(source), "-o", str(output), "--apply-merge", "--purge"]) == 0
    assert calls == [(source, output, {"apply_merge": True, "purge": True})]


def test_fix_rejects_in_place(tmp_path, capsys):
    path = tmp_path / "input.pptx"
    path.write_bytes(b"original")
    assert cli.main(["fix", str(path), "-o", str(path)]) == 2
    assert path.read_bytes() == b"original"
    assert "겹칩니다" in capsys.readouterr().err


def test_scan_error_leaves_report_untouched(tmp_path, monkeypatch, capsys):
    def reject(source, config):
        raise ValueError("손상된 PPTX")

    monkeypatch.setattr(cli, "scan", reject)
    report = tmp_path / "report.html"
    report.write_text("기존 리포트", encoding="utf-8")
    assert cli.main(["scan", str(tmp_path / "in.pptx"), "--html", str(report)]) == 2
    assert report.read_text(encoding="utf-8") == "기존 리포트"
    assert "손상된 PPTX" in capsys.readouterr().err
