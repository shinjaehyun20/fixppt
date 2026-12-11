# PPTX 규격 자동수정 구성

```mermaid
flowchart LR
    A[run.bat / run.sh] --> B[launch.py]
    B --> C[프로젝트 .venv와 의존성 확인]
    C --> D[fixppt 루프백 HTTP 서버]
    D --> E[브라우저 화면과 로컬 저장]
```

examples/sample.pptx → fixppt.engine.scan/fix → JSON·HTML 리포트 및 PPTX 다운로드

## 처리와 저장

브라우저는 동일 PC의 루프백 서버와 통신합니다. 서버는 운영체제에 포트 0을 요청해 빈 포트에 바인딩합니다. 런처가 HTTP 200을 확인한 뒤 브라우저를 엽니다.

문서 검사 서버는 업로드를 임시 폴더에서 처리하고 요청 종료 시 정리합니다. 규칙과 교정 옵션은 사용자가 선택합니다.

## AI 연결

현재 기능은 로컬 규칙 검사으로 처리합니다. BYOR/BYOK 어댑터와 외부 AI 요청 경로는 제공하지 않습니다. Ollama, Google AI Studio 및 OpenAI API 키 설정은 필요하지 않습니다.

## 디렉터리와 진입점

- `fixppt/`은 업무 엔진과 HTTP·정적 화면를 담습니다.
- `examples/`은 합성 예제 파일를 담습니다.
- `run.bat`, `run.sh`, `launch.py`, `desktop.json`은 실행 환경 준비와 앱 실행을 담당합니다.
- `setup/`은 바탕화면·시작메뉴 링크 생성 및 제거를 담당합니다.
- `tests/`는 코어 동작을 검사합니다.
- `logs/`는 실행 기록과 임시 파일을 저장하며 Git에서 제외합니다.

Chrome·Edge 전용 앱 창을 닫으면 소유한 서버 프로세스도 종료합니다. 기본 브라우저 폴백에서는 `run.bat --stop`이 저장한 프로세스 생성 시각을 대조해 해당 런처와 자식 프로세스를 종료합니다.
