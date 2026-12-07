"""Offline, stateless web interface. Start with python -m fixppt.web."""
import argparse
import json
import shutil
from dataclasses import asdict, replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from zipfile import BadZipFile

from lxml import etree

from .engine import fix, scan
from .model import load_config

PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
MAX_UPLOAD = 32 * 1024 * 1024
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


class RequestError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def options(query, config):
    try:
        fields = parse_qs(query, strict_parsing=True, keep_blank_values=True, max_num_fields=3)
    except ValueError as exc:
        raise RequestError(400, "규칙 또는 교정 옵션을 확인해 주세요.") from exc
    if fields.keys() - {"rules", "merge", "purge"} or any(len(v) != 1 for v in fields.values()):
        raise RequestError(400, "규칙 또는 교정 옵션을 확인해 주세요.")
    enabled = frozenset(fields["rules"][0].split(",")) if "rules" in fields else config.enabled
    if not enabled or not enabled <= config.enabled:
        raise RequestError(400, "설정 파일에서 활성화된 규칙 중 하나 이상을 선택해 주세요.")
    flags = [fields.get(flag, ["0"])[0] for flag in ("merge", "purge")]
    if any(flag not in ("0", "1") for flag in flags):
        raise RequestError(400, "교정 옵션 값을 확인해 주세요.")
    return replace(config, enabled=enabled), flags[0] == "1", flags[1] == "1"


class WebServer(ThreadingHTTPServer):
    def __init__(self, address, config):
        self.config = config
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    def headers_for(self, status, mime, size, *, attachment=False):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        if attachment:
            self.send_header("Content-Disposition", 'attachment; filename="fixed.pptx"')
        self.end_headers()

    def json(self, status, data):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.headers_for(status, "application/json; charset=utf-8", len(payload))
        self.wfile.write(payload)

    def do_GET(self):
        route = urlsplit(self.path).path
        if route == "/api/config":
            self.json(200, {"enabled": sorted(self.server.config.enabled)})
            return
        asset = ASSETS.get(route)
        if asset is None:
            self.json(404, {"error": "요청한 페이지를 찾을 수 없습니다."})
            return
        name, mime = asset
        data = files("fixppt").joinpath("static", name).read_bytes()
        self.headers_for(200, mime, len(data))
        self.wfile.write(data)

    def save_upload(self, path):
        if self.headers.get_content_type() != PPTX:
            raise RequestError(415, ".pptx 파일을 업로드해 주세요.")
        raw_size = self.headers.get("Content-Length", "")
        if not raw_size.isascii() or not raw_size.isdecimal() or len(raw_size) > 15:
            raise RequestError(411, "파일 크기를 확인할 수 없습니다.")
        size = int(raw_size)
        if size > MAX_UPLOAD:
            raise RequestError(413, "32 MiB 이하의 PPTX 파일을 선택해 주세요.")
        if size == 0:
            raise RequestError(400, "빈 파일은 검사할 수 없습니다.")
        self.connection.settimeout(30)
        with path.open("wb") as stream:
            remaining = size
            while remaining:
                chunk = self.rfile.read(min(remaining, 256 * 1024))
                if not chunk:
                    raise RequestError(400, "파일 업로드가 중단되었습니다.")
                stream.write(chunk)
                remaining -= len(chunk)

    def do_POST(self):
        route = urlsplit(self.path)
        if route.path not in {"/api/scan", "/api/fix"}:
            self.json(404, {"error": "요청한 작업을 찾을 수 없습니다."})
            return
        try:
            config, merge, purge = options(route.query, self.server.config)
            with TemporaryDirectory(prefix="fixppt-") as directory:
                source = Path(directory, "source.pptx")
                self.save_upload(source)
                if route.path == "/api/scan":
                    self.json(200, {"findings": [asdict(f) for f in scan(source, config)]})
                    return
                output = Path(directory, "fixed.pptx")
                fix(source, output, config, apply_merge=merge, purge=purge)
                with output.open("rb") as stream:
                    self.headers_for(200, PPTX, output.stat().st_size, attachment=True)
                    shutil.copyfileobj(stream, self.wfile)
        except RequestError as exc:
            self.json(exc.status, {"error": str(exc)})
        except (BadZipFile, ValueError, etree.XMLSyntaxError):
            self.json(422, {"error": "PPTX 구조를 읽을 수 없습니다. PowerPoint에서 열리는 파일인지 확인해 주세요."})
        except TimeoutError:
            self.json(HTTPStatus.REQUEST_TIMEOUT, {"error": "업로드 시간이 초과되었습니다."})
        except (BrokenPipeError, ConnectionResetError):
            return


def main(argv=None):
    parser = argparse.ArgumentParser(description="FixPPT 로컬 웹 UI")
    parser.add_argument("--host", default="127.0.0.1", help="바인딩 호스트 주소 (기본 127.0.0.1)")
    parser.add_argument("--port", default=8080, type=int, help="바인딩 포트 (기본 8080)")
    parser.add_argument("--rules", type=Path, help="규칙 YAML 설정 파일")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.rules)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    with WebServer((args.host, args.port), config) as server:
        print(f"FixPPT  http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
