# 설치 가이드 — 의미 기반 파일 검색 (SemanticFileSearch)

이 문서는 배포 파일(ZIP 또는 setup.exe)을 **받아서 다른 PC에 설치·사용하는 분**을 위한 안내입니다.
프로그램을 직접 빌드하려면 `README.md`의 "배포" 절을 참고하세요.

---

## 1. 시스템 요구 사항

| 항목 | 요구 사항 |
|---|---|
| 운영체제 | Windows 10 (1809 이상) / Windows 11, **64비트** |
| CPU / 메모리 | x64 CPU, RAM 4GB 이상 (색인 10만 파일 기준 약 600MB 사용) |
| 디스크 | 프로그램 약 250MB (모델 포함) + 색인 DB (파일 10만 개당 약 100MB) |
| 인터넷 | **모델 포함 버전(`-with-model`)은 불필요.** 모델 미포함 버전은 첫 실행 시 1회 약 135MB 다운로드 |
| 기타 | Python 설치 **불필요**. Microsoft Visual C++ 2015–2022 재배포 패키지 (대부분 이미 설치됨, 없으면 [여기서 다운로드](https://aka.ms/vs/17/release/vc_redist.x64.exe)) |

관리자 권한은 필요 없습니다. (설치 프로그램으로 `Program Files`에 설치할 때만 관리자 승인 창이 뜹니다.)

---

## 2. 설치 방법

### 방법 A. ZIP 파일 (권장, 설치 프로그램 없음)

1. 전달받은 `SemanticFileSearch-<버전>[-with-model]-win64.zip`을 원하는 위치에 압축 해제합니다.
   예: `C:\Tools\SemanticFileSearch\` 또는 `D:\Apps\SemanticFileSearch\`
   > `Program Files` 아래에 넣으면 쓰기 권한 문제가 생길 수 있으므로 사용자 폴더나 별도 폴더를 권장합니다.
2. 압축 해제한 폴더 안의 **`SemanticFileSearch.exe`**를 실행합니다.
3. 바탕 화면이나 작업 표시줄에 두고 쓰려면 `SemanticFileSearch.exe`를 우클릭 → **바로 가기 만들기** 또는 **작업 표시줄에 고정**.

압축 해제 후 폴더 구성:

```
SemanticFileSearch\
├─ SemanticFileSearch.exe   ← 실행 파일 (GUI)
├─ sfs-cli.exe              ← 명령줄 도구 (선택 사용)
├─ _internal\               ← 런타임 (삭제·이동 금지)
├─ models\                  ← 의미 검색 모델 (-with-model 버전에만 포함)
├─ INSTALL.md / README.md / CHANGELOG.md / THIRD_PARTY_NOTICES.md
└─ portable.txt             ← 포터블 버전에만 포함
```

### 방법 B. 설치 프로그램 (`SemanticFileSearch-<버전>-setup.exe`)

1. `setup.exe`를 실행하고 안내에 따라 설치합니다. (기본 위치: `C:\Program Files\SemanticFileSearch`)
2. 시작 메뉴 또는 바탕 화면의 **의미 기반 파일 검색** 아이콘으로 실행합니다.

### 방법 C. USB 등 포터블 사용

`-Portable` 옵션으로 빌드된 ZIP(폴더 안에 `portable.txt`가 있음)은 설정과 색인 DB를 **실행 폴더의 `data\`**에 저장합니다.
USB에 풀어서 여러 PC에서 꽂아 쓸 수 있습니다. 일반 ZIP도 폴더에 빈 `portable.txt` 파일을 하나 만들면 포터블 모드가 됩니다.

---

## 3. "Windows의 PC 보호" (SmartScreen) 경고가 뜰 때

실행 파일에 코드 서명이 되어 있지 않으므로 첫 실행 시 파란 경고 창이 나타날 수 있습니다.

1. **추가 정보**를 클릭
2. **실행**을 클릭

또는 ZIP 파일을 우클릭 → 속성 → 하단 **"차단 해제"** 체크 → 확인 후 압축을 해제하면 경고 없이 실행됩니다.
사내 PC에서 백신/EDR이 차단하는 경우 IT 담당자에게 `SemanticFileSearch.exe`, `sfs-cli.exe` 예외 등록을 요청하세요.

---

## 4. 처음 실행하기

1. 프로그램이 뜨면 하단 진행률 표시줄에 **"의미 검색 모델 확인 중"** → **"준비 완료"**가 표시됩니다.
   - 모델 미포함 버전은 이 단계에서 다운로드가 진행됩니다 (1회, 약 135MB).
   - 다운로드가 실패하면(인터넷 차단 등) 아래 **5. 오프라인 PC** 절을 따르세요. 모델이 없어도 정확/키워드 검색은 동작합니다.
2. 색인이 아직 없으면 화면 가운데 **① 색인 폴더 설정 → ② 색인 갱신 → ③ 검색** 안내 패널이 보입니다. 기본 색인 폴더는 **문서 / 바탕 화면 / 다운로드**입니다.
   바꾸려면 **색인 폴더 설정** → "색인 폴더" 탭에서 추가/제거 → **저장 후 색인 갱신**. 저장 전에 무엇이 바뀌는지 확인창이 표시됩니다.
   - "제외 규칙" 탭: 건너뛸 폴더 이름과 확장자(기본값에 exe, dll, msi 등 실행·바이너리 파일 포함). 잘못 지웠으면 **기본값 복원**.
3. 첫 색인은 파일 수에 따라 시간이 걸립니다 (약 200파일/초, 5만 파일 ≈ 4분). 이후 실행부터는 변경된 파일만 처리하므로 수 초 내 끝납니다.
4. 검색창에 자연어로 입력하고 Enter: 예) `지난 분기 매출 보고서`, `meeting notes`, `휴가 규정`
   - **정확 일치 / 키워드 일치 / 의미 유사 후보** 세 탭에서 결과를 확인. "관련도" 막대는 결과 안에서의 상대 순위입니다.
   - 더블클릭 또는 Enter: 파일 열기 / 우클릭: 탐색기에서 보기, 경로 복사 / 열 머리글 클릭: 정렬
   - **실행 파일(exe, bat, ps1 등)은 열기 전에 확인창**이 뜨며, 기본 선택은 "탐색기에서 위치만 보기"입니다.
   - 확장자 칸에 `pdf,xlsx`처럼 입력하면 해당 형식만 검색
   - 단축키: `Ctrl+F` 검색창, `Esc` 지우기, `F5` 색인 갱신, `F1` 도움말

### 4-1. 파일 내용까지 검색하기 (선택)

기본 설정은 **파일명·폴더명만** 색인합니다. `data.json`, `보고서_최종.docx` 처럼 이름만으로 내용을 알기 어려운 파일을 찾으려면
**색인 폴더 설정 → "파일 내용도 색인"** 을 켜고, 적용할 폴더를 지정한 뒤 **저장 후 색인 갱신**을 누르세요.
(CLI: `sfs-cli.exe --content on --add-content-root "D:\업무문서" --index`)

- 지원 형식: 텍스트/코드/마크다운, Word·Excel·PowerPoint(`docx/xlsx/pptx`), PDF, 한글(`hwp/hwpx`)
- 각 파일의 **앞부분 일부**만 읽어 벡터로 바꾸며, **본문 텍스트는 저장하지 않습니다.**
- 결과의 "근거" 열에 `내용 ✔`(본문이 일치) / `파일명` / `🔒 암호화` 가 표시됩니다.

**DRM·암호 문서는 어떻게 되나요?**
문서보안(DRM) 으로 보호되었거나 열기 암호가 걸린 파일은 **복호화를 시도하지 않고 자동으로 건너뛰며**, 지금처럼 파일명으로만 검색됩니다.
`sfs-cli.exe --status` 에서 `암호화/DRM n건`, `접근 거부 n건` 으로 집계를 볼 수 있습니다.

> **보안 담당자 확인 권장**: DLP·DRM 에이전트가 설치된 PC에서는 색인 프로그램이 짧은 시간에 많은 파일을 여는 것이 보안 로그에 남거나
> 경고로 분류될 수 있습니다. 내용 색인은 개인 업무 폴더 등 꼭 필요한 폴더로 제한하고, 필요하면 프로세스명
> (`SemanticFileSearch.exe`, `sfs-cli.exe`)을 보안팀에 사전 공지하세요.

---

## 5. 인터넷이 차단된(오프라인) PC에 설치하기

모델 파일 2개를 인터넷이 되는 PC에서 받아 옮기면 됩니다.

**가장 쉬운 방법**: 배포자에게 `-with-model` ZIP을 요청합니다 (모델이 이미 들어 있음).

**직접 옮기는 방법**:

1. 인터넷이 되는 PC에서 아래 두 파일을 내려받습니다.
   - https://huggingface.co/Xenova/multilingual-e5-small/resolve/main/onnx/model_quantized.onnx → 파일명을 **`model.onnx`**로 변경
   - https://huggingface.co/Xenova/multilingual-e5-small/resolve/main/tokenizer.json → **`tokenizer.json`**
2. 대상 PC의 다음 폴더에 복사합니다 (폴더가 없으면 생성).
   ```
   <프로그램 폴더>\models\multilingual-e5-small\model.onnx
   <프로그램 폴더>\models\multilingual-e5-small\tokenizer.json
   ```
   (또는 `%LOCALAPPDATA%\SemanticFileSearch\models\multilingual-e5-small\`)
3. 프로그램을 다시 실행하면 "준비 완료"로 바뀝니다.

---

## 6. 여러 PC에 일괄 배포 (IT 관리자용)

- **파일 복사 방식**: `-with-model` ZIP을 공유 폴더에 두고 각 PC에서 압축 해제. 설정/색인은 PC별 `%LOCALAPPDATA%\SemanticFileSearch`에 생성되므로 프로그램 폴더는 읽기 전용이어도 됩니다.
- **무인 설치**: `SemanticFileSearch-<버전>-setup.exe /VERYSILENT /NORESTART`
- **색인 자동 갱신**: 작업 스케줄러에 로그온 시 또는 매일 실행으로 등록
  ```
  프로그램: <프로그램 폴더>\sfs-cli.exe
  인수:     --index
  ```
- **초기 색인 폴더 지정**: 첫 실행 전에 아래 명령으로 설정 파일을 미리 만들 수 있습니다.
  ```
  sfs-cli.exe --add-root "D:\업무문서" --add-root "\\fileserver\share\팀폴더"
  sfs-cli.exe --remove-root "%USERPROFILE%\Downloads"      기본 폴더 중 불필요한 것 제거
  sfs-cli.exe --add-exclude "Temp" --add-exclude "백업"      제외할 폴더 이름 추가
  sfs-cli.exe --list-roots                                  현재 설정 확인
  sfs-cli.exe --status                                      색인 파일 수·마지막 색인 시각 확인
  ```

---

## 7. 데이터 저장 위치

| 모드 | 위치 | 내용 |
|---|---|---|
| 일반 | `%LOCALAPPDATA%\SemanticFileSearch\` | `settings.json`(설정), `index.sqlite3`(색인), `models\`(자동 다운로드 모델) |
| 포터블 | `<프로그램 폴더>\data\` | 동일 |

### 저장 위치 바꾸기 (예: C: 용량 부족 → D: 드라이브)

- **GUI**: 메뉴 *파일 → 데이터 폴더 변경…* → 새 폴더 선택 → "기존 설정과 색인을 옮길까요?"에서 **예**를 누르면 재색인 없이 그대로 이어서 사용됩니다. 프로그램이 종료되며 다음 실행부터 새 위치가 적용됩니다.
- **명령줄**: `sfs-cli.exe --set-data-dir "D:\SemanticFileSearch" --move` (되돌리기: `sfs-cli.exe --reset-data-dir --move`)
- **IT 일괄 지정**: 환경 변수 `SFS_DATA_DIR` 을 설정하면 모든 사용자/PC 에 같은 규칙을 적용할 수 있습니다 (예: `D:\Apps\SFS\%USERNAME%`).
- 현재 어디를 쓰고 있는지는 `sfs-cli.exe --status` 첫 줄에서 확인됩니다.
- 네트워크 드라이브(UNC)는 DB 잠금 문제가 생길 수 있어 로컬 디스크를 권장합니다.

색인을 처음부터 다시 만들려면 프로그램을 종료한 뒤 `index.sqlite3`를 삭제하고 다시 실행하면 됩니다.
파일 본문 텍스트는 저장하지 않으며, 파일명·경로·크기·수정일과 벡터(내용 색인을 켠 경우 본문 벡터 포함)만 보관합니다. 외부로 전송되는 데이터는 없습니다.

---

## 8. 업그레이드

1. 프로그램을 종료합니다.
2. 새 ZIP을 **같은 폴더에 덮어쓰기**하거나, 새 setup.exe를 실행합니다.
3. 설정과 색인(`%LOCALAPPDATA%\SemanticFileSearch`)은 그대로 유지됩니다. 모델이 바뀐 버전이면 첫 실행 시 자동으로 전체 재색인합니다.

---

## 9. 제거

- **ZIP 설치**: 프로그램 폴더를 삭제하고, 필요하면 `%LOCALAPPDATA%\SemanticFileSearch` 폴더도 삭제합니다.
- **설치 프로그램**: Windows 설정 → 앱 → **SemanticFileSearch** → 제거. 이후 `%LOCALAPPDATA%\SemanticFileSearch`를 수동 삭제합니다.

---

## 10. 문제 해결

| 증상 | 조치 |
|---|---|
| 실행해도 아무 창이 안 뜸 | `sfs-cli.exe --version`을 명령 프롬프트에서 실행해 오류 메시지 확인. `VCRUNTIME140.dll` 오류면 VC++ 재배포 패키지 설치 |
| "의미 검색 모델 준비 실패" 경고 | 인터넷/프록시 차단. **5. 오프라인 PC** 절대로 모델 수동 배치 |
| 모델 다운로드가 너무 느림 | 다운로드 중단 후 **5. 오프라인 PC** 절의 수동 배치 |
| 색인이 너무 오래 걸림 | 색인 폴더 설정에서 범위를 좁히거나, `node_modules`, `.git` 등 제외 폴더 추가 |
| 네트워크 드라이브 파일이 삭제된 것으로 처리됨 | 드라이브가 연결되지 않은 상태에서는 기존 항목을 보존하므로 실제 삭제되지 않음. 연결 후 "색인 갱신" 재실행 |
| 검색 결과에 원하는 파일이 없음 | 해당 폴더가 색인 폴더에 포함됐는지, 숨김 파일이면 "숨김 파일 포함" 옵션을 확인. 파일명에 단서가 없는 파일은 **4-1. 파일 내용 색인**을 켜야 찾을 수 있음 |
| 내용 색인을 켰는데 특정 문서가 `🔒 암호화`로 표시됨 | DRM·열기 암호가 걸린 문서. 프로그램은 복호화를 시도하지 않으므로 정상 동작이며 파일명으로는 계속 검색됨 |
| 설정을 초기화하고 싶음 | 종료 후 `%LOCALAPPDATA%\SemanticFileSearch\settings.json` 삭제 |

CLI로 상태를 빠르게 점검할 수 있습니다.

```
sfs-cli.exe --version
sfs-cli.exe --index
sfs-cli.exe --search "회의록" -k 10
```
