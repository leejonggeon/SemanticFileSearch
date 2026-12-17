[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Tag,          # 예: v0.2.0  (dist\SemanticFileSearch-0.2.0-*.zip 을 찾음)
    [string]$Repo = "leejonggeon/SemanticFileSearch",
    [switch]$DryRun                                      # API 호출 없이 대상 파일·체크섬·릴리스 노트만 출력
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$Version = $Tag.TrimStart("v")
$zips = @(Get-ChildItem "dist\SemanticFileSearch-$Version-*.zip" -ErrorAction SilentlyContinue)
if (-not $zips) { throw "dist\ 에 SemanticFileSearch-$Version-*.zip 이 없습니다. 먼저 build.ps1 -Zip / -BundleModel -Zip 을 실행하세요." }

# 체크섬 파일은 매번 새로 생성 (오래된 파일 업로드 방지)
$sums = "dist\SHA256SUMS.txt"
Get-FileHash $zips -Algorithm SHA256 | ForEach-Object { "$($_.Hash)  $(Split-Path $_.Path -Leaf)" } | Set-Content $sums -Encoding ascii
$assets = @($zips) + @(Get-Item $sums)

$withModel = $zips | Where-Object Name -like "*-with-model-*" | Select-Object -First 1
$plain = $zips | Where-Object { $_.Name -notlike "*-with-model-*" -and $_.Name -notlike "*-portable-*" } | Select-Object -First 1
$rows = @()
if ($withModel) { $rows += "| ``$($withModel.Name)`` | **권장.** 의미 검색 모델 포함 — 인터넷 없이 바로 동작 |" }
if ($plain) { $rows += "| ``$($plain.Name)`` | 모델 미포함 — 첫 실행 시 약 135MB 자동 다운로드 |" }
foreach ($z in $zips | Where-Object Name -like "*-portable-*") { $rows += "| ``$($z.Name)`` | 포터블 — 설정·색인을 프로그램 폴더\data 에 저장 |" }
$rows += "| ``SHA256SUMS.txt`` | 무결성 확인용 체크섬 |"

$body = @"
## 의미 기반 파일 검색 $Tag

Windows 10/11 x64 용 단독 실행 프로그램입니다. Python 설치가 필요 없습니다. 압축을 풀고 ``SemanticFileSearch.exe`` 를 실행하세요.
설치 절차·오프라인 PC 안내·문제 해결은 압축 안의 ``INSTALL.md`` 를 참고하세요.

| 파일 | 용도 |
|---|---|
$($rows -join "`n")

실행 파일은 코드 서명이 되어 있지 않아 SmartScreen 경고가 뜰 수 있습니다: **추가 정보 → 실행**.

변경 내역은 ``CHANGELOG.md`` 를 참고하세요.
"@

Write-Host "릴리스 대상 ($Tag):"
$assets | ForEach-Object { Write-Host ("  {0,-55} {1,8:N1} MB" -f $_.Name, ($_.Length / 1MB)) }
if ($DryRun) { Write-Host "`n--- 릴리스 노트 ---`n$body"; return }

$cred = "protocol=https`nhost=github.com`n`n" | git credential fill
$tok = ($cred | Select-String '^password=').Line.Substring(9)
$h = @{ Authorization = "Bearer $tok"; "User-Agent" = "sfs-release"; Accept = "application/vnd.github+json" }
$api = "https://api.github.com/repos/$Repo"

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
foreach ($f in $assets) {
    $dup = $rel.assets | Where-Object name -eq $f.Name
    if ($dup) { Invoke-RestMethod "$api/releases/assets/$($dup.id)" -Method Delete -Headers $h | Out-Null; Write-Host "기존 자산 삭제: $($f.Name)" }
    $ct = if ($f.Extension -eq ".zip") { "application/zip" } else { "text/plain" }
    Write-Host ("업로드 중: {0} ({1:N1} MB)" -f $f.Name, ($f.Length / 1MB))
    $t0 = Get-Date
    $asset = Invoke-RestMethod "$uploadBase`?name=$([uri]::EscapeDataString($f.Name))" -Method Post -Headers $h -InFile $f.FullName -ContentType $ct -TimeoutSec 1800
    Write-Host ("  완료: {0} bytes, {1:N0}초, {2}" -f $asset.size, ((Get-Date) - $t0).TotalSeconds, $asset.browser_download_url)
}
Write-Host "완료: $($rel.html_url)"
