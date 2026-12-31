param(
    [string]$NsisCompiler,
    [switch]$BundleOnly,
    [switch]$ReleaseEngine
)

$ErrorActionPreference = 'Stop'
$SashaRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Push-Location $SashaRoot
try {
    $SashaBuild = (New-Item -ItemType Directory -Force -Path '.build').FullName
    $SashaDist = (New-Item -ItemType Directory -Force -Path 'dist').FullName
    $SashaWake = (New-Item -ItemType Directory -Force -Path '.build\wake').FullName
    $SashaBrand = (New-Item -ItemType Directory -Force -Path '.build\branding').FullName
    $FrameworkCompiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $SpeechAssembly = Join-Path $env:WINDIR 'Microsoft.NET\assembly\GAC_MSIL\System.Speech\v4.0_4.0.0.0__31bf3856ad364e35\System.Speech.dll'
    $WakeExe = Join-Path $SashaWake 'SashaWake.exe'
    & $FrameworkCompiler /nologo /target:exe /platform:x64 /optimize+ "/reference:$SpeechAssembly" "/out:$WakeExe" '.\packaging\wake\SashaWake.cs'
    if ($LASTEXITCODE -ne 0) { throw 'The local wake executable could not be compiled.' }

    Push-Location '.\wisperdive'
    try {
        if ($ReleaseEngine) {
            cargo build --locked --release -p wisperdive-app
            $EngineMode = 'release'
        } else {
            cargo build --locked -p wisperdive-app
            $EngineMode = 'debug'
        }
        if ($LASTEXITCODE -ne 0) { throw 'WisperDive could not be built.' }
        $env:SASHA_PACKAGE_DIVE = (Resolve-Path ".\target\$EngineMode\wisperdive.exe").Path
    } finally { Pop-Location }

    uv sync --locked --group build
    if ($LASTEXITCODE -ne 0) { throw 'The Windows packager dependencies could not be installed.' }
    $env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $SashaBuild 'browser'
    uv run --locked --group build playwright install --only-shell chromium
    if ($LASTEXITCODE -ne 0) { throw 'The bundled headless browser could not be downloaded.' }

    Copy-Item -LiteralPath '.\wisperdive\assets\logo.png' -Destination (Join-Path $SashaBrand 'sasha.png')
    uv run --locked --group build python -c "from PySide6.QtGui import QImage; assert QImage('.build/branding/sasha.png').save('.build/branding/sasha.ico', 'ICO')"
    if ($LASTEXITCODE -ne 0) { throw 'The Windows icon could not be generated.' }
    uv run --locked --group build pyinstaller --noconfirm --distpath $SashaDist --workpath (Join-Path $SashaBuild 'pyinstaller') '.\packaging\Sasha.spec'
    if ($LASTEXITCODE -ne 0) { throw 'The Sasha application bundle could not be created.' }
    if ($BundleOnly) { return }

    if (-not $NsisCompiler) {
        $LocalNsis = Join-Path $SashaBuild 'tools\nsis-3.13\Bin\makensis.exe'
        $NsisCompiler = if (Test-Path -LiteralPath $LocalNsis -PathType Leaf) { $LocalNsis } else { (Get-Command makensis.exe).Source }
    }
    $SashaVersion = uv run --locked python -c "from importlib.metadata import version; print(version('project-sasha'))"
    if ($LASTEXITCODE -ne 0) { throw 'The Sasha version could not be read.' }
    $Installer = Join-Path $SashaDist 'Sasha-Setup.exe'
    & $NsisCompiler "/DBUNDLE=$(Join-Path $SashaDist 'Sasha')" "/DOUTPUT=$Installer" "/DVERSION=$SashaVersion" "/DBRANDICON=$(Join-Path $SashaBrand 'sasha.ico')" '.\packaging\Sasha.nsi'
    if ($LASTEXITCODE -ne 0) { throw 'The Sasha Windows installer could not be compiled.' }
    Get-Item -LiteralPath $Installer
} finally {
    Pop-Location
}
