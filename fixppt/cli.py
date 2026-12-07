"""Command line interface for scanning and fixing PPTX presentations."""

import argparse
from itertools import combinations
from pathlib import Path
import sys

from .engine import fix, scan
from .model import load_config
from .reports import counts_by_rule, write_reports


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fixppt", description="화면설계서 PPTX 규칙 검사 및 교정")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("scan", help="위반 탐지 및 리포트 생성")
    repair = commands.add_parser("fix", help="규칙에 따라 수정한 PPTX 생성")
    serve = commands.add_parser("serve", help="오프라인 브라우저 검사·교정 웹 UI 실행")
    serve.add_argument("--host", default="127.0.0.1", help="바인딩 호스트 (기본 127.0.0.1)")
    serve.add_argument("--port", default=8080, type=int, help="포트 번호 (기본 8080)")
    serve.add_argument("--rules", type=Path, help="규칙 설정 YAML 파일")
    for command in (check, repair):
        command.add_argument("pptx", type=Path, help="검사할 PPTX 파일")
        command.add_argument("--rules", type=Path, help="규칙 설정 YAML 파일")
    check.add_argument("--report", type=Path, help="JSON 리포트 경로")
    check.add_argument("--html", type=Path, help="HTML 리포트 경로")
    check.add_argument("--md", type=Path, help="Markdown 리포트 경로")
    repair.add_argument("-o", "--output", type=Path, required=True, help="수정본 PPTX 경로")
    repair.add_argument("--apply-merge", action="store_true", help="R2 분리 텍스트박스 병합")
    repair.add_argument("--purge", action="store_true", help="R3 잔재 단어 및 @agy 표기 제거")
    return parser


def _check_paths(inputs: list[Path], outputs: list[Path]) -> None:
    for target in outputs:
        if target.exists() and not target.is_file():
            raise ValueError(f"일반 파일 경로를 지정하세요 ({target})")
    paths = [p.resolve() for p in inputs + outputs]
    for first, second in combinations(paths, 2):
        if first == second or (first.exists() and second.exists() and first.samefile(second)):
            raise ValueError(f"입력, 설정 및 출력 파일 경로가 겹칩니다 ({second})")
        if first in second.parents or second in first.parents:
            raise ValueError(f"파일과 디렉터리 경로가 겹칩니다 ({first}, {second})")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == 'serve':
        from .web import main as web_main
        web_argv = ['--host', args.host, '--port', str(args.port)]
        if args.rules is not None:
            web_argv.extend(['--rules', str(args.rules)])
        web_main(web_argv)
        return 0
    inputs = [args.pptx] if args.rules is None else [args.pptx, args.rules]
    try:
        if args.command == "scan":
            requested = {"json": args.report, "html": args.html, "md": args.md}
            reports = {kind: path for kind, path in requested.items() if path is not None}
            _check_paths(inputs, list(reports.values()))
            findings = scan(args.pptx, load_config(args.rules))
            write_reports(args.pptx, findings, reports)
            counts = ", ".join(f"{rule} {n}건" for rule, n in counts_by_rule(findings).items())
            print(f"{args.pptx.name} · 위반 {len(findings)}건 ({counts})")
            for kind, path in reports.items():
                print(f"{kind.upper()}  {path}")
        else:
            _check_paths(inputs, [args.output])
            config = load_config(args.rules)
            fix(args.pptx, args.output, config, apply_merge=args.apply_merge, purge=args.purge)
            print(f"수정본 저장 완료 · {args.output}")
    except (ValueError, OSError) as exc:
        print(f"fixppt 오류 · {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
