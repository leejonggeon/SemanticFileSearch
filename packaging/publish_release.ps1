[CmdletBinding()]
param([string]$Tag = "v0.2.0", [string]$Repo = "leejonggeon/SemanticFileSearch")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..

$cred = "protocol=https`nhost=github.com`n`n" | git credential fill
$tok = ($cred | Select-String '^password=').Line.Substring(9)
$h = @{ Authorization = "Bearer $tok"; "User-Agent" = "sfs-release"; Accept = "application/vnd.github+json" }
$api = "https://api.github.com/repos/$Repo"

$body = @"
## 의미 기반 파일 검색 $Tag

Windows 10/11 x64 용 단독 실행 프로그램입니다. Python 설치가 필요 없습니다. 압축을 풀고 ``SemanticFileSearch.exe`` 를 실행하세요.
설치 절차·오프라인 PC 안내·문제 해결은 압축 안의 ``INSTALL.md`` 를 참고하세요.

| 파일 | 용도 |
|---|---|
| ``SemanticFileSearch-0.2.0-with-model-win64.zip`` | **권장.** 의미 검색 모델 포함 — 인터넷 없이 바로 동작 |
| ``SemanticFileSearch-0.2.0-win64.zip`` | 모델 미포함 — 첫 실행 시 약 135MB 자동 다운로드 |
| ``SHA256SUMS.txt`` | 무결성 확인용 체크섬 |

실행 파일은 코드 서명이 되어 있지 않아 SmartScreen 경고가 뜰 수 있습니다: **추가 정보 → 실행**.

### 주요 기능
- 파일명·경로의 **의미** 기준 검색 (한국어·영어 혼용), 정확 일치 / 키워드 일치 / 의미 유사 후보 3그룹
- 옵트인 **파일 내용 색인** (텍스트·코드, docx/xlsx/pptx/hwpx, pdf, hwp) — 암호화·DRM 파일은 복호화 시도 없이 건너뜀, 평문 미저장
- 증분 색인, 데이터 폴더 위치 변경, 제외 폴더·확장자, CLI(``sfs-cli.exe``) 지원
- 모든 처리는 PC 안에서만 수행 (외부 전송 없음)

전체 변경 내역: ``CHANGELOG.md``
"@

$existing = try { Invoke-RestMethod "$api/releases/tags/$Tag" -Headers $h } catch { $null }
if ($existing) {
    Write-Host "릴리스 $Tag 이미 존재 (id=$($existing.id)) - 자산만 갱신"
    $rel = $existing
} else {
    $payload = @{ tag_name = $Tag; target_commitish = "main"; name = "SemanticFileSearch $Tag"; body = $body; draft = $false; prerelease = $false } | ConvertTo-Json
    $rel = Invoke-RestMethod "$api/releases" -Method Post -Headers $h -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -ContentType "application/json; charset=utf-8"
    Write-Host "릴리스 생성: $($rel.html_url)"
}

$uploadBase = $rel.upload_url -replace "\{\?name,label\}", ""
foreach ($f in Get-ChildItem dist\SemanticFileSearch-0.2.0-*.zip, dist\SHA256SUMS.txt) {
    $dup = $rel.assets | Where-Object name -eq $f.Name
    if ($dup) { Invoke-RestMethod "$api/releases/assets/$($dup.id)" -Method Delete -Headers $h | Out-Null; Write-Host "기존 자산 삭제: $($f.Name)" }
    $ct = if ($f.Extension -eq ".zip") { "application/zip" } else { "text/plain" }
    Write-Host ("업로드 중: {0} ({1:N1} MB)" -f $f.Name, ($f.Length / 1MB))
    $t0 = Get-Date
    $asset = Invoke-RestMethod "$uploadBase`?name=$([uri]::EscapeDataString($f.Name))" -Method Post -Headers $h -InFile $f.FullName -ContentType $ct -TimeoutSec 1800
    Write-Host ("  완료: {0} bytes, {1:N0}초, {2}" -f $asset.size, ((Get-Date) - $t0).TotalSeconds, $asset.browser_download_url)
}
