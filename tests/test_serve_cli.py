import subprocess
import sys
from pathlib import Path

from fixppt.cli import _parser


def test_serve_subcommand_parses_host_and_port() -> None:
    args = _parser().parse_args(["serve", "--host", "127.0.0.1", "--port", "9090"])
    assert args.command == "serve"
    assert args.host == "127.0.0.1"
    assert args.port == 9090


def test_python_m_fixppt_help() -> None:
    root = Path(__file__).resolve().parents[1]
    res = subprocess.run([sys.executable, "-m", "fixppt", "--help"], cwd=root, capture_output=True, text=True, check=True)
    assert "serve" in res.stdout
