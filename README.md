# PPTX 규격 자동수정

PPTX의 그림자·텍스트 분리·메뉴 잔재를 검사하고 원본을 보존한 교정본을 만듭니다.

![Windows](https://img.shields.io/badge/Windows-10%2F11-0078d4) ![Python](https://img.shields.io/badge/Python-3.10%2B-2563eb) ![Tests](https://img.shields.io/badge/tests-pytest-16a34a) [![MIT](https://img.shields.io/badge/License-MIT-0f172a)](LICENSE)

![PPTX 규격 자동수정](docs/screenshots/01-home.png)

## 1분 실행

1. 저장소를 내려받아 압축을 풀고 Python 3.10 이상을 설치합니다.
2. Windows에서 `run.bat`을 더블클릭합니다. 처음 실행할 때 프로젝트 `.venv`와 의존성을 준비합니다.
3. 브라우저가 자동으로 열리면 PPTX를 선택하고 규칙 검사를 실행합니다.

macOS·Linux에서는 `sh run.sh`를 실행합니다. 실행 기록은 `logs/`에서 확인합니다. 앱 창을 닫으면 서버가 종료됩니다. 기본 브라우저로 열린 경우 `run.bat --stop`으로 서버를 종료합니다.

바탕화면과 시작메뉴에 설치하려면 저장소에서 다음을 실행합니다.

```powershell
powershell -ExecutionPolicy Bypass -File setup\setup_desktop.ps1
```

제거는 `setup\remove_shortcuts.ps1`로 실행합니다. [구성과 데이터 흐름](docs/ARCHITECTURE.md)을 확인할 수 있습니다.

## AI 연결과 파일 형식

외부 AI 연결 없이 PPTX·YAML을 처리합니다. 현재 버전은 Ollama, Google AI Studio 또는 OpenAI 호환 API 연결을 제공하지 않으며 API 키 입력이 필요하지 않습니다.

## 사용법과 기능


PowerPoint(`.pptx`) 산출물의 글꼴·크기·색상·분리된 텍스트박스·잔재 표기 위반을 YAML 규칙(`rules.yaml`)으로 일괄 탐지하고, 원본 레이아웃을 보존한 교정본 PPTX와 감사 리포트(`JSON` · `HTML` · `Markdown`)를 생성하는 오프라인 도구입니다. CLI와 로컬 웹 UI(`fixppt serve`)를 모두 지원합니다.

![FixPPT Local Web UI](assets/web-ui.png)

## 핵심 기능

- **선언형 YAML 규칙 엔진 (`R1~R5`)**: 허용 폰트 패밀리, 최소 글자 크기, 브랜드·시맨틱 컬러 팔레트, 분리 텍스트박스 병합(`--apply-merge`), 초안 작업 마커 제거(`--purge`)를 코드 수정 없이 `rules.yaml`로 제어합니다.
- **원본 보호 교정**: 입력 PPTX와 출력 PPTX 경로 충돌을 원천 차단하고, OOXML 구조를 직접 교정해 도형·표·마스터 참조 손상을 방지합니다.
- **무상태 로컬 웹 UI (`fixppt serve`)**: 외부 서버 전송 없이 로컬 브라우저(`127.0.0.1`)에서 드래그앤드롭으로 위반 건수를 확인하고 즉시 교정본을 내려받습니다.

## 처리 파이프라인

```mermaid
flowchart LR
  A["원본 PPTX + rules.yaml"] --> B["OOXML 슬라이드·도형 스캐너"]
  B --> C["위반 리포트 (JSON / HTML / Markdown)"]
  B --> D["자동 교정 엔진 (폰트·색상·병합·정제)"]
  D --> E["교정 완료 PPTX (원본 보존)"]
```

## 빠른 시작

```bash
pip install -e .

# 1) 위반 내역 스캔 및 리포트 3종 생성
fixppt scan examples/sample.pptx --report out/report.json --html out/report.html --md out/report.md

# 2) 규칙 기반 자동 교정본 생성
fixppt fix examples/sample.pptx -o out/fixed.pptx --apply-merge --purge

# 3) 오프라인 로컬 웹 UI 실행
fixppt serve --host 127.0.0.1 --port 8080
```

## 테스트

```bash
pytest
```

## 라이선스

[MIT License](LICENSE)
