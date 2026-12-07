"""Offline renderers for the findings returned by the rule engine."""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import asdict
from html import escape
import json
import os
from pathlib import Path
import tempfile

from .model import RULE_IDS, Finding


COLUMNS = (
    ("slide", "슬라이드"),
    ("shape_id", "도형 ID"),
    ("shape_name", "도형명"),
    ("text", "텍스트"),
    ("rule_id", "규칙"),
    ("severity", "심각도"),
    ("message", "설명"),
    ("related_ids", "관련 도형 ID"),
    ("part", "XML 파트"),
)


def counts_by_rule(findings: Iterable[Finding]) -> dict[str, int]:
    counts = Counter(dict.fromkeys(sorted(RULE_IDS), 0))
    counts.update(finding.rule_id for finding in findings)
    return dict(counts)


def json_report(source: str, findings: Sequence[Finding]) -> str:
    return json.dumps(
        {
            "source": source,
            "total": len(findings),
            "by_rule": counts_by_rule(findings),
            "findings": [asdict(finding) for finding in findings],
        },
        ensure_ascii=False,
        indent=2,
    ) + "\n"


def _cells(finding: Finding) -> Iterable[str]:
    for field, _ in COLUMNS:
        value = getattr(finding, field)
        if field == "related_ids":
            yield ", ".join(map(str, value))
        else:
            yield "" if value is None else str(value)


def html_report(source: str, findings: Sequence[Finding]) -> str:
    headers = "".join(f'<th scope="col">{label}</th>' for _, label in COLUMNS)
    rows = []
    for finding in findings:
        cells = "".join(f"<td>{escape(value)}</td>" for value in _cells(finding))
        rows.append(f"<tr>{cells}</tr>")
    if not rows:
        rows.append(f'<tr><td colspan="{len(COLUMNS)}">발견된 위반이 없습니다.</td></tr>')
    return f'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PPTX 규칙 검사 리포트</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: clamp(1rem, 4vw, 3rem); color: #20242b; }}
h1 {{ font-size: 1.6rem; }} .scroll {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; font-size: .92rem; }}
th, td {{ text-align: left; vertical-align: top; padding: .65rem; border-bottom: 1px solid #c8cdd1; }}
th {{ background: #eef1f2; white-space: nowrap; }}
td {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
</style></head><body>
<h1>PPTX 규칙 검사 리포트</h1>
<p>{escape(source)} · 위반 {len(findings)}건</p>
<div class="scroll"><table><thead><tr>{headers}</tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
</body></html>
'''


# Numeric entities keep content literal in a GFM table (including embedded
# HTML, pipes, emphasis, links and backticks). Emit our line breaks last.
_MD_ENTITIES = str.maketrans({char: f"&#{ord(char)};" for char in "\\|`*_~[]!#"})


def _md_cell(value: str) -> str:
    return "<br>".join(escape(value, quote=False).translate(_MD_ENTITIES).splitlines())


def markdown_report(source: str, findings: Sequence[Finding]) -> str:
    lines = ["# PPTX 규칙 검사 리포트", "", f"{_md_cell(source)} · 위반 {len(findings)}건", ""]
    if findings:
        lines.append("| " + " | ".join(label for _, label in COLUMNS) + " |")
        lines.append("| " + " | ".join("---" for _ in COLUMNS) + " |")
        for finding in findings:
            lines.append("| " + " | ".join(_md_cell(cell) for cell in _cells(finding)) + " |")
    else:
        lines.append("발견된 위반이 없습니다.")
    return "\n".join(lines) + "\n"


def write_reports(source: Path, findings: Sequence[Finding], targets: Mapping[str, Path]) -> None:
    render = {"json": json_report, "html": html_report, "md": markdown_report}
    # Stage all outputs beside their destinations before replacing any file.
    with ExitStack() as cleanup:
        staged = []
        for kind, destination in targets.items():
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n", dir=destination.parent, delete=False
            ) as temp:
                temporary_path = Path(temp.name)
                cleanup.callback(temporary_path.unlink, missing_ok=True)
                temp.write(render[kind](source.name, findings))
            staged.append((temporary_path, destination))
        for temporary_path, destination in staged:
            os.replace(temporary_path, destination)
