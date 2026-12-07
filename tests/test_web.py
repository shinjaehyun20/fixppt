import json
import threading
from http.client import HTTPConnection

import pytest

from fixppt.model import Config
from fixppt.web import MAX_UPLOAD, PPTX, WebServer, options
from scripts.make_sample import make_sample


@pytest.fixture(scope="module")
def server():
    with WebServer(("127.0.0.1", 0), Config()) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        yield httpd.server_address
        httpd.shutdown()
        thread.join(5)


def request(server, method, path, body=None, headers=None):
    client = HTTPConnection(*server, timeout=10)
    try:
        client.request(method, path, body=body, headers=headers or {})
        response = client.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        client.close()


def post(server, action, data):
    return request(server, "POST", "/api/" + action, data, {"Content-Type": PPTX})


def findings(server, options, pptx):
    status, _, data = post(server, "scan?" + options, pptx)
    assert status == 200, data
    return json.loads(data)["findings"]


def test_local_assets(server):
    status, _, page = request(server, "GET", "/")
    assert status == 200
    assert 'lang="ko"'.encode() in page
    assert b'href="/app.css"' in page and b'src="/app.js"' in page
    for path in ("/app.css", "/app.js"):
        assert request(server, "GET", path)[0] == 200
    assert request(server, "GET", "/../pyproject.toml")[0] == 404


def test_scan_and_download_with_selected_rules(server, tmp_path):
    source = tmp_path / "source.pptx"
    make_sample(source)
    original = source.read_bytes()
    all_rules = "rules=R1,R2,R3"
    assert {f["rule_id"] for f in findings(server, "rules=R2", original)} == {"R2"}
    all_findings = findings(server, all_rules, original)
    assert {f["slide"] for f in all_findings} == {1, 2}
    status, headers, partial = post(server, "fix?" + all_rules, original)
    assert status == 200
    assert headers["Content-Type"] == PPTX
    assert "attachment" in headers["Content-Disposition"]
    assert {f["rule_id"] for f in findings(server, all_rules, partial)} == {"R2", "R3"}
    status, _, corrected = post(server, "fix?" + all_rules + "&merge=1&purge=1", original)
    assert status == 200
    assert findings(server, all_rules, corrected) == []


def test_validation_errors_are_json(server):
    assert post(server, "scan?rules=R4", b"PPTX")[0] == 400
    assert post(server, "scan?rules=", b"PPTX")[0] == 400
    assert post(server, "fix?merge=maybe", b"PPTX")[0] == 400
    assert post(server, "scan", b"")[0] == 400
    assert request(server, "POST", "/api/scan", b"data", {"Content-Type": "text/plain"})[0] == 415
    status, _, data = post(server, "scan", b"invalid PPTX")
    assert status == 422 and json.loads(data)["error"]
    status, _, _ = request(server, "POST", "/api/scan", b"", {
        "Content-Type": PPTX, "Content-Length": str(MAX_UPLOAD + 1),
    })
    assert status == 413


def test_config_selection_preserves_dictionary_and_thresholds(server):
    status, _, payload = request(server, "GET", "/api/config")
    assert status == 200
    assert json.loads(payload)["enabled"] == ["R1", "R2", "R3"]
    base = Config(enabled=frozenset({"R2", "R3"}), terms=("오래된 메뉴",), merge_gap_pt=2)
    chosen, merge, purge = options("rules=R3&purge=1", base)
    assert chosen == Config(enabled=frozenset({"R3"}), terms=("오래된 메뉴",), merge_gap_pt=2)
    assert not merge and purge
    with pytest.raises(ValueError):
        options("rules=R1", base)
