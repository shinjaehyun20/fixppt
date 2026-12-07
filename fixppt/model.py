"""Configuration and findings shared by the scanner, CLI and local UI."""
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

import yaml


RULE_IDS = frozenset({"R1", "R2", "R3"})


@dataclass(frozen=True)
class Config:
    enabled: frozenset[str] = RULE_IDS
    merge_gap_pt: float = 8.0
    merge_y_tolerance_pt: float = 3.0
    terms: tuple[str, ...] = ("환불내역", "취소내역", "배송조회")


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    slide: int
    shape_id: str
    shape_name: str
    text: str
    message: str
    part: str = ""
    related_ids: tuple[str, ...] = ()


def _mapping(value, allowed, location):
    if not isinstance(value, dict):
        raise ValueError(f"{location}에는 YAML 매핑이 필요합니다.")
    unexpected = [str(key) for key in value if key not in allowed]
    if unexpected:
        raise ValueError(f"{location}에 알 수 없는 항목이 있습니다: {', '.join(unexpected)}")
    return value


def _points(options, key, default):
    value = options.get(key, default)
    if type(value) not in (int, float) or not 0 <= value <= 10000 or not isfinite(value):
        raise ValueError(f"R2.{key}는 0~10000 사이의 유한한 포인트 값이어야 합니다.")
    return float(value)


def load_config(path: str | Path | None = None) -> Config:
    defaults = Config()
    if path is None:
        return defaults
    try:
        document = yaml.safe_load(Path(path).read_text(encoding="utf-8-sig"))
    except yaml.YAMLError as exc:
        raise ValueError(f"YAML 설정을 읽을 수 없습니다: {exc}") from exc
    document = _mapping(document, {"rules"}, "설정")
    rules = _mapping(document.get("rules", {}), RULE_IDS, "rules")
    allowed = {"R1": set(), "R2": {"gap_pt", "y_tolerance_pt"}, "R3": {"terms"}}
    enabled = set(RULE_IDS)
    for rule, options in rules.items():
        _mapping(options, {"enabled"} | allowed[rule], rule)
        flag = options.get("enabled", True)
        if type(flag) is not bool:
            raise ValueError(f"{rule}.enabled에는 true 또는 false가 필요합니다.")
        if not flag:
            enabled.remove(rule)
    merge = rules.get("R2", {})
    terms = rules.get("R3", {}).get("terms", list(defaults.terms))
    if not isinstance(terms, list) or any(not isinstance(t, str) or not t.strip() for t in terms):
        raise ValueError("R3.terms에는 비어 있지 않은 문자열 목록이 필요합니다.")
    return Config(frozenset(enabled), _points(merge, "gap_pt", defaults.merge_gap_pt),
                  _points(merge, "y_tolerance_pt", defaults.merge_y_tolerance_pt),
                  tuple(dict.fromkeys(terms)))
