# 의미 기반 파일 검색 (Semantic File Search)

로컬 디스크의 파일을 **파일명·경로의 의미**를 기준으로 찾아 주는 단독 실행 Windows 프로그램입니다.
Copilot 등 외부 AI 서비스 없이 PC 안에서만 동작합니다. 기본은 파일명/폴더명 메타데이터만 색인하며,
**파일 내용 색인은 옵트인**으로 켤 수 있습니다(아래 "파일 내용 색인" 절).

## 다운로드 (빌드 불필요)

[**Releases 페이지**](https://github.com/leejonggeon/SemanticFileSearch/releases/latest)에서 ZIP을 내려받아 압축을 풀고 `SemanticFileSearch.exe`를 실행하세요. Windows 10/11 x64, Python 설치 불필요.

| 파일 | 설명 |
|---|---|
| `SemanticFileSearch-<버전>-with-model-win64.zip` | **권장.** 의미 검색 모델 포함(약 130MB) — 인터넷 없이 바로 동작 |
| `SemanticFileSearch-<버전>-win64.zip` | 모델 미포함(약 46MB) — 첫 실행 시 약 135MB 자동 다운로드 |
| `SHA256SUMS.txt` | 체크섬 |

설치 절차, SmartScreen 경고 대처, 오프라인 PC, 문제 해결은 [INSTALL.md](./INSTALL.md)를 참고하세요.

검색 결과는 세 그룹으로 표시됩니다.

| 탭 | 기준 |
|---|---|
| **정확 일치** | 파일명(확장자 포함/제외)이 검색어와 정확히 같은 파일 |
| **키워드 일치** | 검색어의 모든 토큰이 파일명 또는 경로에 포함된 파일 (파일명 포함 토큰 가중) |
| **의미 유사 후보** | 다국어 문장 임베딩 코사인 유사도 상위 N개 (예: `휴가 규정` → `employee_vacation_policy.pdf`, `beach photo` → `제주도_해변.jpg`). 내용 색인이 켜져 있으면 파일명 벡터와 내용 벡터 중 더 유사한 쪽을 쓰고 "근거" 열에 표시. 임베딩이 구분하지 못하는 **연도·숫자**는 경로 포함 여부로 소폭 보정(±0.06 이내) |

## 아키텍처

```
semantic_file_search/
├─ app.py        진입점 (GUI 기본, --index/--search CLI)
├─ gui.py        tkinter 윈도우 UI (검색창, 3개 결과 탭, 색인 진행률, 폴더 설정)
├─ indexer.py    os.scandir 스캔 → SQLite(index.sqlite3) 증분 색인 (신규/변경/삭제만 반영)
├─ search.py     정확 / 키워드 / 의미(행렬 내적) 검색
├─ extract.py    (옵트인) 파일 내용 추출: 텍스트·코드, docx/xlsx/pptx/hwpx, pdf, hwp — 암호화/DRM 판별
├─ model.py      ONNX Runtime 임베더 + 모델 자동 다운로드 (PyTorch 불필요)
├─ textnorm.py   파일명 토큰화 (구분자, camelCase, 한글/영문 경계)
└─ config.py     설정·데이터 경로 (%LOCALAPPDATA% 또는 포터블 모드)
```

* **임베딩 모델**: `intfloat/multilingual-e5-small` ONNX int8 (약 118MB, 384차원, 100개 언어).
  파일명 수준의 짧은 한국어/영어 질의에서 MiniLM 계열보다 정확도가 높아 기본값으로 채택했습니다
  (내부 벤치 Top‑1 9/12 vs 5/12). `settings.json` 의 `"model"` 값을 `paraphrase-multilingual-MiniLM-L12-v2` 로 바꾸면 전환됩니다(자동 재색인).
* **색인 텍스트**: `파일명 토큰 + 확장자 + 상위 4단계 폴더명(가까운 순, 연속 중복·Users 등 무의미 폴더 제외)` 예) `market py / collector apt info workspace`.
  규칙 버전(`textnorm.TEXT_VERSION`)을 DB에 기록하므로 규칙이 바뀌면 다음 실행 때 자동으로 전체 재색인됩니다.
* **저장소**: SQLite 1개 파일. 임베딩은 float16 BLOB 으로 저장, 검색 시 메모리에 float32 행렬로 로드 (10만 파일 ≈ 150MB RAM).
* **성능**: 첫 색인 약 200 파일/초(파일명만, CPU 4코어 기준). 내용 색인을 켜면 추출·장문 임베딩 때문에 형식에 따라 초당 10~50 파일 수준으로 느려지므로 적용 폴더를 제한하는 것이 좋습니다. 이후 실행은 변경분만 처리하여 수 초 내 완료.

## 파일 내용 색인 (옵트인)

파일명에 의미가 없는 파일(`data.json`, `2026-12-10.js`, `config.json` …)을 찾기 위해 **파일 본문의 앞부분**을 추가로 임베딩할 수 있습니다.
기본값은 꺼짐이며, GUI *색인 폴더 설정 → 파일 내용 색인* 또는 CLI `--content on` 으로 켭니다. 적용 폴더를 지정하지 않으면 색인 폴더 전체에 적용됩니다.

| 항목 | 내용 |
|---|---|
| 지원 형식 | 텍스트·코드·마크다운·JSON/CSV/XML/HTML 등, `docx` `xlsx` `pptx` `hwpx`(OOXML/HWPX zip), `pdf`(pypdf), `hwp`(HWP 5.x, olefile) |
| 읽는 범위 | 텍스트 계열은 앞 64KB, 그 외는 본문 앞 1,500자(설정 `content_max_chars`) / PDF 최대 8쪽 |
| 저장 | **평문은 저장하지 않음.** 내용 벡터(`cemb`)와 상태(`content_status`)만 DB에 기록 |
| 검색 | 파일명 벡터와 내용 벡터 유사도 중 큰 값 사용. 결과의 "근거" 열에 `내용 ✔` / `파일명` / `🔒 암호화` 표시 |
| 증분 | 내용 색인 범위에 새로 들어온 기존 파일은 한 번 처리하고, 이후엔 변경된 파일만 다시 읽음 |

**암호화·DRM 파일 처리** — 복호화나 우회를 시도하지 않고 아래 판별 결과에 따라 **파일명 색인으로만** 남깁니다.

| 상태 | 판별 기준 |
|---|---|
| `encrypted` | 확장자와 실제 컨테이너 불일치(DRM 래핑 — docx인데 zip 아님, pdf인데 `%PDF-` 없음 등), Office 암호 문서(OLE `EncryptedPackage`), PDF 사용자 암호(빈 암호로 열리지 않음), HWP 암호/배포용 플래그 |
| `denied` | 열기/읽기 권한 거부 (DRM 필터 드라이버가 미인가 프로세스를 차단하는 경우 포함) |
| `unreadable` | 파서 오류, 또는 추출 결과가 제어문자·치환문자 5% 이상(암호문/바이너리) |
| `empty` | 추출 텍스트 없음 (스캔 이미지 PDF 등) |
| `unsupported` / `too_large` | 미지원 확장자 / 512MB 초과 |

`sfs-cli.exe --status` 로 상태별 집계를 확인할 수 있습니다. DLP·DRM 에이전트가 있는 PC에서는 색인 프로세스의 대량 파일 열람이 보안 로그에 남을 수 있으므로 적용 폴더를 업무 폴더로 제한하고 보안 담당자에게 사전 공지하세요.

## 실행 (개발 환경)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m semantic_file_search              # GUI
.\.venv\Scripts\python -m semantic_file_search --add-root D:\Docs --index
.\.venv\Scripts\python -m semantic_file_search --search "지난 분기 매출 보고서" --ext pdf,xlsx -k 20
.\.venv\Scripts\python -m pytest -q                         # 테스트
```

첫 실행 시 모델이 없으면 Hugging Face 에서 자동 다운로드합니다(1회, 약 135MB).

### CLI 옵션 (`python -m semantic_file_search` / 배포판 `sfs-cli.exe`)

| 옵션 | 설명 |
|---|---|
| `--add-root DIR` / `--remove-root DIR` | 색인 폴더 추가 / 제거 (여러 번 지정 가능, 제거된 폴더의 파일은 다음 색인 때 삭제) |
| `--list-roots` | 색인 폴더·제외 폴더 목록과 설정 파일 경로 출력 (`[!]` = 현재 접근 불가 폴더) |
| `--add-exclude NAME` / `--remove-exclude NAME` | 제외할 폴더 이름 추가 / 해제 (대소문자 무시) |
| `--add-exclude-ext EXT` / `--remove-exclude-ext EXT` | 색인에서 제외할 확장자 추가 / 해제 (기본: exe dll sys msi tmp pyc pdb 등 실행·바이너리). 제외된 기존 항목은 다음 색인 때 정리 |
| `--content on|off` | 파일 내용 색인 켜기/끄기 (옵트인) |
| `--add-content-root DIR` / `--remove-content-root DIR` | 내용 색인 적용 폴더 추가 / 제거 (없으면 색인 폴더 전체) |
| `--index` | 증분 색인 실행 |
| `--status` | 모델 위치, 색인 DB 경로/크기, 색인 파일 수, 마지막 색인 시각, 내용 색인 상태별 집계 |
| `--search QUERY [--ext pdf,xlsx] [-k N] [--explain]` | 콘솔 검색. `--explain` 은 의미 결과별 파일명/내용 유사도·어휘 보정·색인 텍스트를 출력(순위 진단) |
| `--download-model [--model-dir DIR]` | 모델만 다운로드 (배포 번들 준비) |
| `--data-dir DIR` | 이번 실행에만 쓸 데이터 폴더(설정·색인 DB). GUI 실행에도 적용 |
| `--set-data-dir DIR [--move]` / `--reset-data-dir [--move]` | 데이터 폴더 영구 변경 / 기본 위치 복귀. `--move` 시 기존 설정·색인·모델 캐시 이동 |

옵션은 조합 가능하며 설정 변경 → 색인 → 검색 순으로 처리됩니다. 종료 코드: 0 정상, 1 지정 항목 없음(제거 실패), 2 색인 불가(폴더 없음/모델 없음).

## 사용법 (GUI)

1. 색인이 없으면 결과 영역에 **온보딩 패널**(① 색인 폴더 설정 → ② 색인 갱신 → ③ 검색)이 표시됩니다.
   **색인 폴더 설정**은 탭 3개(색인 폴더 / 제외 규칙 / 파일 내용 색인)로 구성되며, 제외 폴더·확장자는 목록 단위로 추가·제거하고 **기본값 복원**이 가능합니다.
   저장 시 **변경 요약 확인창**이 떠 실수로 설정이 지워지는 것을 막습니다.
2. 검색어 입력 후 Enter. 확장자 필터는 `pdf,xlsx` 처럼 쉼표 구분. 첫 결과 행이 자동 선택되어 ↑↓·Enter 로 바로 탐색할 수 있습니다.
3. 결과 표: **관련도**는 결과 집합 내 상대값(█ 1~5칸, 의미 탭만), **근거**는 `파일명`/`내용 ✔`/`🔒 암호화`, **폴더** 열은 파일명을 제외한 경로.
   열 머리글 클릭으로 정렬, 행 선택 시 상태 표시줄에 전체 경로와 원점수 표시.
4. 더블클릭/Enter → 파일 열기. **실행 파일(exe, bat, ps1, msi …)은 확인창**이 먼저 뜨며 기본 선택은 "탐색기에서 위치만 보기"입니다.
   우클릭 → 탐색기에서 보기, 경로 복사, 폴더 경로 복사.
5. 단축키: `Ctrl+F`/`Ctrl+L` 검색창, `Esc` 지우기, `F5` 색인 갱신, `Ctrl+Enter` 탐색기에서 보기, `Ctrl+C` 경로 복사, `F1` 도움말.
6. 진행률 막대는 모델 준비·색인 중에만 표시되고 완료 후 사라집니다. 프로그램 시작 시 자동 증분 색인은 설정에서 끌 수 있습니다.
7. 결과 목록 행 높이는 글꼴 줄 간격에 맞춰 자동 계산됩니다(96 DPI 기준 24px). 더 넓게/좁게 보려면 `settings.json` 의 `row_height_scale`(기본 1.0)을 조정하세요.

## 배포

> 배포 파일을 **받아서 다른 PC에 설치하는 절차**(요구 사항, SmartScreen 경고, 오프라인 모델 배치, 일괄 배포, 제거, 문제 해결)는
> [INSTALL.md](./INSTALL.md)를 참고하세요. 이 파일은 빌드 시 배포 ZIP에 자동 포함됩니다.

### 1) PyInstaller 폴더 배포 (권장)

```powershell
.\packaging\build.ps1 -BundleModel -Zip        # 모델 포함: ZIP 약 130MB, 압축 해제 약 240MB → 오프라인 PC에서도 바로 실행
.\packaging\build.ps1 -Zip                     # 모델 미포함: ZIP 약 46MB, 압축 해제 약 112MB → 첫 실행 시 다운로드
.\packaging\build.ps1 -BundleModel -Portable -Zip   # USB 등 포터블: 설정/색인을 실행 폴더\data 에 저장
```

| 옵션 | 동작 |
|---|---|
| `-BundleModel` | 모델을 `models\`에 포함 (개발 폴더 `models\`가 있으면 복사, 없으면 다운로드). ZIP 이름에 `-with-model` |
| `-Portable` | `portable.txt` 포함 → 실행 폴더에 데이터 저장. ZIP 이름에 `-portable` |
| `-Zip` | `dist\SemanticFileSearch-<버전>[-with-model][-portable]-win64.zip` 생성. 백신이 산출물을 잠그면 최대 3회 재시도 |
| `-SkipTests` | pytest 생략 (기본은 테스트 통과 후 빌드) |
| `-Python <exe>` | 빌드용 가상환경(`.venv-build`)을 만들 파이썬 지정 (기본 `python`) |

한 번 실행에 ZIP 하나가 생성되므로 모델 포함/미포함 두 가지를 배포하려면 두 번 실행합니다.
결과물을 다른 PC에 풀고 `SemanticFileSearch.exe`를 실행하면 됩니다. Python 설치가 필요 없고, VC++ 런타임 DLL(`msvcp140.dll`, `vcruntime140.dll` 등)도 `_internal\`에 번들되어 별도 설치가 필요 없습니다. (요구 사항: Windows 10/11 x64)

압축 해제 후 폴더 구성:

```
SemanticFileSearch\
├─ SemanticFileSearch.exe   GUI
├─ sfs-cli.exe              콘솔용 (스크립트/작업 스케줄러에서 --index 등 사용)
├─ _internal\               런타임 (app.ico 창 아이콘 포함)
├─ README.md                개발자 문서
├─ INSTALL.md               최종 사용자 설치 가이드
├─ CHANGELOG.md             변경 이력
├─ LICENSE                  MIT
├─ THIRD_PARTY_NOTICES.md   오픈소스·모델 라이선스 고지
├─ models\multilingual-e5-small\{model.onnx, tokenizer.json}   (-BundleModel 시)
└─ portable.txt             (-Portable 시)
```

### 2) GitHub Release 로 게시

```powershell
.\packaging\publish_release.ps1 -Tag v0.2.0 -DryRun   # 대상 파일·체크섬·릴리스 노트만 확인
.\packaging\publish_release.ps1 -Tag v0.2.0           # 릴리스 생성(태그는 main 에 자동 생성) + 자산 업로드
```

`dist\SemanticFileSearch-<버전>-*.zip`을 찾아 `SHA256SUMS.txt`를 새로 만들고, 같은 태그의 릴리스가 이미 있으면 자산만 교체합니다.
인증은 Git Credential Manager에 저장된 GitHub 자격 증명(`git credential fill`)을 사용하므로 `git push`가 되는 환경이면 대개 그대로 동작합니다
(릴리스 생성에는 토큰에 `repo` 범위 또는 fine-grained 토큰의 *Contents: write* 권한이 필요합니다).
ZIP은 git 트리가 아닌 Release 자산으로 올립니다 (GitHub는 저장소 내 100MB 초과 파일을 거부, Release 자산은 2GB까지 허용).

### 3) 사내 배포 시 모델 오프라인 제공

인터넷이 차단된 PC에는 `-BundleModel`로 빌드하거나, 모델 2개 파일을 아래 경로 중 하나에 복사하세요.

* `<실행 폴더>\models\multilingual-e5-small\`
* `<데이터 폴더>\models\multilingual-e5-small\` — 기본 `%LOCALAPPDATA%\SemanticFileSearch\`, 데이터 폴더를 변경했다면 그 폴더 (`sfs-cli.exe --status` 첫 줄 참고)

### 4) 설치 프로그램 (선택)

ZIP 배포로 충분하지만 시작 메뉴 등록·앱 목록 표시가 필요하면 [Inno Setup 6](https://jrsoftware.org/isinfo.php)로 setup.exe를 만들 수 있습니다
(빌드 스크립트가 마지막 줄에 정확한 명령을 출력합니다):

```powershell
.\packaging\build.ps1 -BundleModel
ISCC.exe /DAppVersion=0.2.0 .\packaging\installer.iss     # → dist\SemanticFileSearch-0.2.0-setup.exe
```

### 주기적 색인 (선택)

Windows 작업 스케줄러에 `sfs-cli.exe --index`를 등록하면 GUI를 띄우지 않아도 색인이 최신으로 유지됩니다.

### 아이콘

앱 아이콘은 외부 이미지 없이 도형만으로 그린 자체 제작물이며 `packaging/app.ico`(16~256px 다중 크기)에 있습니다.
[packaging/make_icon.py](./packaging/make_icon.py)가 3가지 시안(A 문서+돋보기+의미 노드 / B 렌즈 속 '가A' / C 폴더+유사 물결)을 렌더링해
`packaging/icon_preview.png`로 비교 시트를 만들고, `--select A|B|C`로 `app.ico`를 교체합니다(생성 시에만 Pillow 필요).
`app.ico`는 PyInstaller 빌드에서 exe 리소스 아이콘과 `_internal\app.ico`(창 아이콘)로 포함되고, Inno Setup 설치 프로그램 아이콘에도 쓰입니다.

### 릴리스 체크리스트

1. `semantic_file_search\__init__.py`와 `pyproject.toml`의 버전을 올리고 `CHANGELOG.md`에 항목 추가, 커밋·push
2. `.\packaging\build.ps1 -Zip` (테스트 포함) → 모델 미포함 ZIP, 이어서 `.\packaging\build.ps1 -BundleModel -Zip -SkipTests` → 모델 포함 ZIP
3. 임시 폴더에 ZIP을 풀어 `sfs-cli.exe --version`, `--add-root`, `--index`, `--search` 확인 (가능하면 깨끗한 PC에서 GUI 실행까지)
4. `.\packaging\publish_release.ps1 -Tag v<버전> -DryRun`으로 대상 확인 후 `-DryRun` 없이 실행 → Release 생성 + ZIP·SHA256SUMS.txt 업로드
5. Release 페이지에서 익명 다운로드 → 체크섬 일치 → 실행 확인
6. (선택) setup.exe 생성, 코드 서명이 가능하면 exe 서명

## 데이터 위치

설정(`settings.json`)·색인 DB(`index.sqlite3`)·자동 다운로드 모델(`models\`)이 저장되는 **데이터 폴더**는 아래 우선순위로 결정됩니다
(`--status` 첫 줄에 현재 폴더와 결정 근거가 표시됩니다).

| 우선순위 | 지정 방법 | 용도 |
|---|---|---|
| 1 | `--data-dir DIR` (CLI/GUI 공통 인자) | 일회성, 스크립트·테스트 |
| 2 | 환경 변수 `SFS_DATA_DIR` | 그룹 정책·로그인 스크립트로 일괄 지정 |
| 3 | 실행 폴더의 `portable.txt` — 내용이 경로(절대 또는 `.\`로 시작)면 그 경로, 비어 있으면 `<실행 폴더>\data` | USB 포터블 |
| 4 | `%LOCALAPPDATA%\SemanticFileSearch\datadir.txt` 리다이렉트 — GUI *파일 → 데이터 폴더 변경…* 또는 `--set-data-dir DIR [--move]` 로 기록 | 사용자가 D: 등 대용량 디스크로 옮길 때 |
| 5 | `%LOCALAPPDATA%\SemanticFileSearch\` | 기본 |

GUI 의 "데이터 폴더 변경…"은 기존 설정·색인을 옮길지 물어본 뒤 프로그램을 종료하며, 다음 실행부터 새 위치가 적용됩니다.
네트워크 드라이브는 SQLite 잠금 문제가 있을 수 있어 권장하지 않습니다.

## 제한 사항 / 향후 확장

* 내용 색인은 본문 앞부분만 반영하므로 긴 문서의 뒷부분 주제는 검색되지 않을 수 있습니다. 레거시 `doc/xls/ppt`, 이미지 전용(스캔) PDF, OCR 은 지원하지 않습니다.
* 의미 유사도 점수(e5 모델)는 0.75~0.9 범위에 몰려 있으므로 절대값보다 순위를 참고하세요.
* 수십만 파일 이상이면 첫 색인에 수십 분이 걸릴 수 있습니다. 제외 폴더 설정과 `max_file_count` 로 범위를 제한하세요.

## 라이선스

MIT License — [LICENSE](./LICENSE). 포함된 오픈소스 구성 요소와 모델의 라이선스는 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)를 참고하세요.
