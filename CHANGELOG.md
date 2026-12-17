# 변경 이력

## 0.3.0 — 2026-12-17

### 변경
- 의미 검색에 어휘 보정(hybrid re-rank) 추가: 임베딩이 거의 구분하지 못하는 연도·숫자 토큰이 경로에 있으면 가점(+0.03/+0.02), 질의 연도 대신 다른 연도만 있으면 감점(−0.02), 질의 단어가 파일명에 포함되면 소폭 가점. 보정은 상위 후보군에만 ±0.06 이내로 적용. (`2024년 … 매출` 검색 시 2025 폴더가 앞서던 현상 수정)
- 키워드 일치: `년·월·일·용` 등 숫자·명사 뒤 1글자 접미 토큰을 선택 토큰으로 처리 (`2024년` → `2024` 필수, `년` 선택).
- CLI `--search … --explain`: 의미 결과별 파일명/내용 유사도, 어휘 보정값, 색인 텍스트 출력 (순위 진단용).

## 0.2.1 — 2026-12-17

### 수정
- 결과 목록 행 높이가 Tk 기본 20px 로 고정되어 한글 글꼴 아랫부분이 잘리던 문제. 글꼴 줄 간격 기준으로 계산(96 DPI 기준 24px, +20%)하고 고해상도에서 비례 확대. `settings.json` 의 `row_height_scale` 로 배율 조정 가능.

## 0.2.0 — 2026-12-17

### 추가
- GUI 1차 개선: 실행 파일(exe/bat/ps1 등) 열기 전 확인창, 관련도 막대(결과 내 상대값)·폴더 열·열 정렬, 진행률 막대는 작업 중에만 표시, 첫 실행 온보딩 패널, 단축키(Ctrl+F/Esc/F5/Ctrl+Enter/Ctrl+C/F1), 검색창 placeholder, 선택 행 전체 경로 표시.
- 설정 대화상자 재구성(탭 3개): 제외 폴더·확장자를 목록으로 편집, 기본값 복원, 저장 전 변경 요약 확인창.
- 색인 제외 확장자 설정(exclude_exts, 기본 exe/dll/msi/tmp/pyc 등) 및 CLI `--add-exclude-ext` / `--remove-exclude-ext`.
- 데이터 폴더(설정·색인 DB) 위치 변경: `--data-dir`, 환경변수 `SFS_DATA_DIR`, `portable.txt` 경로 지정, GUI *파일 → 데이터 폴더 변경…* / `--set-data-dir DIR [--move]`.
- **파일 내용 색인 (옵트인)**: 텍스트·코드, docx/xlsx/pptx/hwpx, pdf, hwp 본문 앞부분을 벡터화해 의미 검색에 반영.
  평문은 저장하지 않고 벡터와 상태만 기록. 암호화·DRM·접근 거부 파일은 복호화 시도 없이 파일명 색인으로 폴백.
- 결과 표 "근거" 열(`내용 ✔` / `파일명` / `🔒 암호화`), 설정 대화상자 "파일 내용 색인" 섹션.
- CLI: `--remove-root`, `--list-roots`, `--add-exclude`, `--remove-exclude`, `--status`,
  `--content on|off`, `--add-content-root`, `--remove-content-root`.
- `INSTALL.md`(최종 사용자 설치 가이드), `THIRD_PARTY_NOTICES.md`, `CHANGELOG.md` 를 배포 ZIP 에 포함.

### 변경
- 앱 아이콘 추가(exe 리소스·창·설치 프로그램). `packaging/make_icon.py` 로 3가지 시안 생성/교체 가능.
- 색인 텍스트에 상위 폴더 4단계 반영(연속 중복·`Users` 등 제외). 규칙 버전을 DB 에 기록해 변경 시 자동 전체 재색인.
- `--index` 가 색인 폴더 없이 실행되면 모델 로딩 전에 안내 후 종료 코드 2.
- 색인 DB 스키마: `content_status`, `cemb` 컬럼 자동 추가(기존 DB 호환).

### 수정
- `build.ps1 -Portable` ZIP 이름에 `-portable` 접미사 추가(비포터블 ZIP 과 덮어쓰기 방지). `publish_release.ps1` 이 태그에서 버전을 유도하고 SHA256SUMS.txt 를 직접 생성, `-DryRun` 추가.
- GUI 를 닫거나 설정 대화상자를 저장할 때 메모리의 옛 설정으로 파일을 덮어써, 그 사이 CLI 로 바꾼 설정(제외 폴더·내용 색인)이 사라지던 문제. 이제 최신 파일 위에 해당 화면이 다루는 항목만 병합 저장.
- 네임스페이스 접두사(`<x:t>`)를 쓰는 xlsx 에서 텍스트가 추출되지 않던 문제.
- Office/PDF/HWP 는 파일 전체를 메모리에 올리지 않고 지연 읽기.

## 0.1.0 — 2026-12-17
- 최초 공개: 파일명·경로 의미 검색(정확/키워드/의미 3그룹), ONNX Runtime 기반 `multilingual-e5-small`,
  SQLite 증분 색인, tkinter GUI, PyInstaller 배포 스크립트.
