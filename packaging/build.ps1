<#
.SYNOPSIS
  SemanticFileSearch 배포 패키지 빌드 스크립트 (Windows x64).

.DESCRIPTION
  1) 빌드용 가상환경 생성 및 의존성 설치
  2) 테스트 실행 (옵션)
  3) PyInstaller 로 onedir 빌드 -> dist\SemanticFileSearch\
  4) -BundleModel 지정 시 모델을 dist\SemanticFileSearch\models\ 에 포함 (오프라인 PC 배포용)
  5) -Portable 지정 시 portable.txt 포함 (설정/색인을 실행 폴더에 저장)
  6) dist\SemanticFileSearch-<version>-win64.zip 생성

.EXAMPLE
  .\packaging\build.ps1 -BundleModel -Zip
#>
[CmdletBinding()]
param(
    [switch]$BundleModel,
    [switch]$Portable,
    [switch]$Zip,
    [switch]$SkipTests,
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Venv = Join-Path $Root ".venv-build"
if (-not (Test-Path $Venv)) {
    Write-Host "[1/5] 빌드 가상환경 생성: $Venv"
    & $Python -m venv $Venv
}
$Py = Join-Path $Venv "Scripts\python.exe"
& $Py -m pip install --quiet --upgrade pip
& $Py -m pip install --quiet -r requirements.txt pyinstaller pytest

if (-not $SkipTests) {
    Write-Host "[2/5] 테스트 실행"
    & $Py -m pytest -q tests
    if ($LASTEXITCODE -ne 0) { throw "테스트 실패" }
}

Write-Host "[3/5] PyInstaller 빌드"
if (Test-Path "$Root\dist\SemanticFileSearch") { Remove-Item -Recurse -Force "$Root\dist\SemanticFileSearch" }
& $Py -m PyInstaller --noconfirm --clean --distpath "$Root\dist" --workpath "$Root\build" "$Root\packaging\SemanticFileSearch.spec"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 실패" }

$Dist = Join-Path $Root "dist\SemanticFileSearch"
Copy-Item "$Root\README.md", "$Root\INSTALL.md", "$Root\CHANGELOG.md", "$Root\THIRD_PARTY_NOTICES.md", "$Root\LICENSE" -Destination $Dist -Force

if ($BundleModel) {
    Write-Host "[4/5] 모델 번들링"
    $LocalModels = Join-Path $Root "models"
    if (Test-Path $LocalModels) {
        # 개발 폴더에 이미 받은 모델이 있으면 재다운로드 없이 복사 (누락분만 내려받음)
        Copy-Item -Recurse -Force $LocalModels (Join-Path $Dist "models")
    }
    & $Py -m semantic_file_search --download-model --model-dir (Join-Path $Dist "models")
    if ($LASTEXITCODE -ne 0) { throw "모델 다운로드 실패" }
} else {
    Write-Host "[4/5] 모델 번들링 건너뜀 (첫 실행 시 자동 다운로드)"
}

if ($Portable) { "portable" | Set-Content (Join-Path $Dist "portable.txt") }

$Version = (& $Py -c "import semantic_file_search as m; print(m.__version__)").Trim()
if ($Zip) {
    Write-Host "[5/5] ZIP 생성"
    $suffix = ($(if ($BundleModel) { "-with-model" } else { "" })) + ($(if ($Portable) { "-portable" } else { "" }))
    $ZipPath = Join-Path $Root "dist\SemanticFileSearch-$Version$suffix-win64.zip"
    if (Test-Path $ZipPath) { Remove-Item $ZipPath }
    # 방금 생성된 파일을 백신이 잠시 잠그는 경우가 있어 재시도한다
    $attempt = 0
    while ($true) {
        $attempt++
        try {
            Compress-Archive -Path "$Dist\*" -DestinationPath $ZipPath -CompressionLevel Optimal -ErrorAction Stop
            break
        } catch {
            if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
            if ($attempt -ge 3) { throw "ZIP 생성 실패 (3회 시도): $($_.Exception.Message)" }
            Write-Host "  ZIP 생성 재시도 ($attempt/3): $($_.Exception.Message)"
            Start-Sleep -Seconds 5
        }
    }
    Write-Host "완료: $ZipPath"
} else {
    Write-Host "완료: $Dist"
}
Write-Host "설치 프로그램을 만들려면: ISCC.exe /DAppVersion=$Version `"$Root\packaging\installer.iss`""
