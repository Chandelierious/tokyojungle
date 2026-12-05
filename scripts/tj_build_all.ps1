# Tokyo Jungle Recompiled -- full automatic build (called by BUILD.bat).
#
# Needs only, in -Root:
#   * the extracted game folder (any name; it must contain USRDIR\EBOOT.BIN and PARAM.SFO)
#   * the license file UP9000-NPUA80523_00-TOKYOJUNGLE00001.rap
# Produces, in -Root:
#   * TokyoJungle.exe        launcher (resolution / full screen screen)
#   * engine\                recompiled game, ffmpeg.exe, decrypted EBOOT.ELF
#   * launcher.ini           points the launcher at the game folder
# Work files go to -Root\.build (safe to delete after a successful build).
#
# Steps: tools (winget) -> ps3recomp + patches -> decrypt with RPCS3 ->
# generate PPU/SPU code -> compile -> launcher -> assemble.
#
# RecompLauncher (TokyoJungle.exe --prepare) adds -Game <folder> (the game folder,
# anywhere; the .rap may also sit in it or next to it) and -Progress (prints
# "progress <0..1> <text>" lines for its setup screen).
param(
    [Parameter(Mandatory = $true)][string]$Root,
    [string]$Rpcs3 = '',        # existing rpcs3.exe; empty = auto-detect or download
    [switch]$Rebuild,           # regenerate and recompile even if the game is built
    [Alias('Game')][string]$GameFolder = '',  # the extracted game folder; empty = found in -Root
    [switch]$Progress           # print progress lines for RecompLauncher
)
$ErrorActionPreference = 'Continue'
$Root = (Resolve-Path -LiteralPath $Root).ProviderPath
$Repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath
$Work = Join-Path $Root '.build'
$Log = Join-Path $Root 'build.log'
$PinnedRecomp = 'd7fff845aca42b5083791801a01d150f5f0ec18c'
$ElfSha = '0929CFA2730B75200553BBB9B352D182E96FF87F2488479C71159BDF3DD6FF16'
New-Item -ItemType Directory -Force -Path $Work | Out-Null

$script:At = 0.0
function Say-Progress([double]$at, $text) {
    if (-not $Progress) { return }
    if ($at -ge 0) { $script:At = $at }
    Write-Host ('progress {0} {1}' -f $script:At.ToString('0.###', [Globalization.CultureInfo]::InvariantCulture), $text)
}
function Say($text, [double]$at = -1) {
    Write-Host ''
    Write-Host "==> $text" -ForegroundColor Cyan
    Add-Content -LiteralPath $Log -Value "==> $text"
    Say-Progress $at $text
}
function Fail($text) {
    Write-Host ''
    Write-Host "ERROR: $text" -ForegroundColor Red
    Write-Host "Details in: $Log"
    Add-Content -LiteralPath $Log -Value "ERROR: $text"
    Say-Progress -1 "ERROR: $text"
    exit 1
}
# Validate cached inputs as well as fresh RPCS3 output: the generated hooks
# and an existing executable are specific to this exact original ELF.
function Assert-ExpectedElf([string]$Path, [string]$ExpectedSha) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        Fail 'EBOOT.ELF is missing or invalid; prepare your copy of the game again'
    }
    try { $actual = (Get-FileHash -LiteralPath $Path -Algorithm SHA256 -ErrorAction Stop).Hash }
    catch { Fail 'could not verify EBOOT.ELF'; return }
    if ($actual -ne $ExpectedSha) {
        Fail 'the decrypted EBOOT is not the expected one: this build needs Tokyo Jungle NPUA80523 with update v1.01 (other game version, or a corrupted file?)'
    }
}
# Run a native command, log everything, stop on failure.
function Run($what, [scriptblock]$cmd) {
    & $cmd *>&1 | ForEach-Object { "$_" } | Add-Content -LiteralPath $Log
    if ($LASTEXITCODE) { Fail "$what (exit code $LASTEXITCODE)" }
}
function Refresh-Path {
    $env:PATH = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
                [Environment]::GetEnvironmentVariable('Path', 'User')
}
function Winget-Install($id, $extra) {
    Say "Installing $id (winget)"
    $wargs = @('install', '-e', '--id', $id, '--silent', '--accept-package-agreements',
              '--accept-source-agreements', '--disable-interactivity') + $extra
    & winget @wargs *>&1 | ForEach-Object { "$_" } | Add-Content -LiteralPath $Log
    Refresh-Path
}
function Find-7Zip {
    foreach ($c in @("$env:ProgramFiles\7-Zip\7z.exe", "${env:ProgramFiles(x86)}\7-Zip\7z.exe")) {
        if (Test-Path $c) { return $c }
    }
    $cmd = Get-Command 7z.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}
function Find-WingetExe($pattern, $exe) {
    $pkgs = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
    Get-ChildItem -Path $pkgs -Directory -Filter $pattern -ErrorAction SilentlyContinue |
        ForEach-Object { Get-ChildItem -Path $_.FullName -Recurse -Filter $exe -ErrorAction SilentlyContinue } |
        Select-Object -First 1 -ExpandProperty FullName
}

"Tokyo Jungle build $(Get-Date -Format s)" | Set-Content -LiteralPath $Log

# --- 0. Inputs ------------------------------------------------------------------
Say 'Looking for the game folder and the .rap file' 0.01
if ($GameFolder) {
    $game = Get-Item -LiteralPath $GameFolder -ErrorAction SilentlyContinue
    if (-not $game -or -not (Test-Path -LiteralPath (Join-Path $game.FullName 'USRDIR\EBOOT.BIN')) -or
        -not (Test-Path -LiteralPath (Join-Path $game.FullName 'PARAM.SFO'))) {
        Fail "the folder $GameFolder has no USRDIR\EBOOT.BIN and PARAM.SFO"
    }
} else {
    $game = Get-ChildItem -LiteralPath $Root -Directory |
        Where-Object { (Test-Path (Join-Path $_.FullName 'USRDIR\EBOOT.BIN')) -and
                       (Test-Path (Join-Path $_.FullName 'PARAM.SFO')) } | Select-Object -First 1
    if (-not $game) { Fail "no folder with USRDIR\EBOOT.BIN and PARAM.SFO in $Root" }
}
$sfo = [IO.File]::ReadAllBytes((Join-Path $game.FullName 'PARAM.SFO'))
if (-not ([Text.Encoding]::ASCII.GetString($sfo)).Contains('NPUA80523')) {
    Fail "the folder $($game.Name) is not Tokyo Jungle NPUA80523"
}
# The license: next to BUILD.bat, else in the game folder or next to it.
$rap = @($Root, $game.FullName, (Split-Path $game.FullName)) | Select-Object -Unique |
    ForEach-Object { Get-ChildItem -LiteralPath $_ -Filter '*.rap' -ErrorAction SilentlyContinue } |
    Select-Object -First 1
if (-not $rap) { Fail "the .rap file is missing from $Root and from the game folder (UP9000-NPUA80523_00-TOKYOJUNGLE00001.rap)" }
Write-Host "    game: $($game.Name)   license: $($rap.Name)"

# --- 1. Tools ---------------------------------------------------------------------
Say 'Checking tools (Python, CMake, Ninja, LLVM, Visual Studio Build Tools, FFmpeg)' 0.03
Refresh-Path
$py = $null
foreach ($c in @("$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
                 "$env:ProgramFiles\Python311\python.exe")) { if (Test-Path $c) { $py = $c; break } }
if (-not $py) {
    Winget-Install 'Python.Python.3.11' @()
    $py = "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe"
    if (-not (Test-Path $py)) { Fail 'Python 3.11 was not installed' }
}
# Recent winget releases of CMake are a portable zip under WinGet\Packages,
# not an MSI under Program Files: accept either.
function Find-CMake {
    $c = "$env:ProgramFiles\CMake\bin\cmake.exe"
    if (Test-Path $c) { return $c }
    return Find-WingetExe 'Kitware.CMake*' 'cmake.exe'
}
$cmake = Find-CMake
if (-not $cmake) { Winget-Install 'Kitware.CMake' @(); $cmake = Find-CMake }
if (-not (Test-Path "$env:ProgramFiles\LLVM\bin\clang-cl.exe")) { Winget-Install 'LLVM.LLVM' @() }
$ninja = Find-WingetExe 'Ninja-build.Ninja*' 'ninja.exe'
if (-not $ninja) { Winget-Install 'Ninja-build.Ninja' @(); $ninja = Find-WingetExe 'Ninja-build.Ninja*' 'ninja.exe' }
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = $null
if (Test-Path $vswhere) {
    $vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
}
if (-not $vs) {
    Write-Host '    Visual Studio Build Tools: the installer may ask for administrator permission.'
    Winget-Install 'Microsoft.VisualStudio.2022.BuildTools' @('--override',
        '--quiet --wait --norestart --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended')
    $vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (-not $vs) { Fail 'Visual Studio Build Tools (C++) was not installed' }
}
$ffmpeg = Find-WingetExe 'Gyan.FFmpeg*' 'ffmpeg.exe'
if (-not $ffmpeg) { Winget-Install 'Gyan.FFmpeg' @(); $ffmpeg = Find-WingetExe 'Gyan.FFmpeg*' 'ffmpeg.exe' }
foreach ($t in @($cmake, "$env:ProgramFiles\LLVM\bin\clang-cl.exe", $ninja, $ffmpeg)) {
    if (-not $t -or -not (Test-Path $t)) { Fail "missing tool: $t" }
}
$env:PATH = "$(Split-Path $ninja);$(Split-Path $cmake);$env:ProgramFiles\LLVM\bin;" +
            "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer;$env:PATH"
# MSVC headers/libs for clang-cl
cmd /c "`"$vs\VC\Auxiliary\Build\vcvars64.bat`" >nul && set" | ForEach-Object {
    if ($_ -match '^(.*?)=(.*)$') { Set-Item "env:$($matches[1])" $matches[2] }
}
Run 'pip install' { & $py -m pip install -q --disable-pip-version-check -r (Join-Path $Repo 'requirements.txt') }

# --- 2. ps3recomp + patches --------------------------------------------------------
# Stamps record what a build came from, so running BUILD.bat again after
# `git pull` re-patches and recompiles instead of keeping the old game.
# Builds made before the stamps existed have none and are redone once.
function Read-Stamp($path) {
    if (-not (Test-Path -LiteralPath $path)) { return '' }
    $text = Get-Content -LiteralPath $path -Raw
    if (-not $text) { return '' }     # old builds left an empty .tj-patched
    return $text.Trim()
}
$Patches = @('ps3recomp-tokyojungle-2026-10-17.patch', 'tj-build-fixes.patch', 'lajungla-gamepads.patch', 'lajungla-trophies.patch', 'tj-savedata-atomic.patch', 'tj-trophy-popup.patch', 'tj-trophy-menu.patch', 'lajungla-language.patch', 'tj-101-addresses.patch', 'tj-vblank-hz.patch', 'tj-hud-squeeze.patch', 'tj-hud-squeeze-fix.patch')
$PatchStamp = ($Patches | ForEach-Object {
    (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $Repo "patches\ps3recomp\$_")).Hash
}) -join ' '
$Recomp = Join-Path (Split-Path $Repo) 'ps3recomp'
$PatchedMark = Join-Path $Recomp '.tj-patched'
# Check the exact allowed patch prefix in an isolated reference checkout.
# Never reset/clean a user's runtime checkout to make an update apply.
Run 'verify and prepare runtime' { & $py (Join-Path $Repo 'scripts\build_support.py') --runtime-only }
Set-Content -LiteralPath $PatchedMark -Value $PatchStamp -Encoding ASCII

# --- 3. Decrypt (RPCS3) -------------------------------------------------------------
$InDir = Join-Path $Repo 'input'
$Dec = Join-Path $Work 'decrypt'
New-Item -ItemType Directory -Force -Path $InDir, $Dec | Out-Null
$edat = Join-Path $game.FullName 'USRDIR\data\tj.edat'
$edatBackup = "$edat.original"
$cachedElf = Join-Path $InDir 'EBOOT.ELF'
$needElf = (-not (Test-Path -LiteralPath $cachedElf)) -or
    ((Get-FileHash -LiteralPath $cachedElf -Algorithm SHA256).Hash -ne $ElfSha)
$needEdat = (Get-Item -LiteralPath $edat).Length -ne 22   # the decrypted tj.edat is 22 bytes
if ($needElf -or $needEdat) {
    Say 'Decrypting the game with your license (RPCS3)' 0.15
    if (-not $Rpcs3) {
        foreach ($c in @('C:\Emulator\PS3\rpcs3.exe', "$env:ProgramFiles\RPCS3\rpcs3.exe",
                         (Join-Path $Work 'rpcs3\rpcs3.exe'))) { if (Test-Path $c) { $Rpcs3 = $c; break } }
    }
    if (-not $Rpcs3) {
        Write-Host '    Downloading portable RPCS3 (github.com/RPCS3/rpcs3-binaries-win)'
        $rel = curl.exe -sL https://api.github.com/repos/RPCS3/rpcs3-binaries-win/releases/latest | ConvertFrom-Json
        $asset = $rel.assets | Where-Object { $_.name -like '*_win64_msvc.7z' } | Select-Object -First 1
        $hash = $rel.assets | Where-Object { $_.name -like '*_win64_msvc.7z.sha256' } | Select-Object -First 1
        if (-not $asset) { Fail 'could not find the RPCS3 download' }
        $archive = Join-Path $Work 'rpcs3.7z'
        Run 'download RPCS3' { curl.exe -sL -o $archive $asset.browser_download_url }
        if ($hash) {
            $want = ((curl.exe -sL $hash.browser_download_url) -split '\s+')[0].ToUpper()
            if ((Get-FileHash $archive -Algorithm SHA256).Hash -ne $want) { Fail 'the RPCS3 download is corrupted (SHA-256)' }
        }
        $dir = Join-Path $Work 'rpcs3'
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        # Windows' own tar opens this .7z only on recent builds; older Windows 10
        # fails with "LZMA codec is unsupported". Then use 7-Zip (installed if missing).
        & tar.exe -xf $archive -C $dir *>&1 | ForEach-Object { "$_" } | Add-Content -LiteralPath $Log
        if ($LASTEXITCODE -or -not (Test-Path (Join-Path $dir 'rpcs3.exe'))) {
            $sevenZip = Find-7Zip
            if (-not $sevenZip) { Winget-Install '7zip.7zip' @(); $sevenZip = Find-7Zip }
            if (-not $sevenZip) { Fail 'could not extract RPCS3: install 7-Zip (https://7-zip.org) and run BUILD.bat again' }
            Run 'extract RPCS3 (7-Zip)' { & $sevenZip x -y "-o$dir" $archive }
        }
        $Rpcs3 = Join-Path $dir 'rpcs3.exe'
    }
    $exdata = Join-Path (Split-Path $Rpcs3) 'dev_hdd0\home\00000001\exdata'
    New-Item -ItemType Directory -Force -Path $exdata | Out-Null
    Copy-Item -LiteralPath $rap.FullName -Destination $exdata -Force
    Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Dec '*')
    Copy-Item -LiteralPath (Join-Path $game.FullName 'USRDIR\EBOOT.BIN') -Destination $Dec
    if (Test-Path -LiteralPath $edatBackup) { Copy-Item -LiteralPath $edatBackup (Join-Path $Dec 'tj.edat') } else { Copy-Item -LiteralPath $edat $Dec }
    # One file per call: RPCS3 decrypts only the first path it is given.
    foreach ($f in @('EBOOT.BIN', 'tj.edat')) {
        Start-Process -FilePath $Rpcs3 -WorkingDirectory (Split-Path $Rpcs3) -Wait -WindowStyle Hidden `
            -ArgumentList @('--headless', '--decrypt', "`"$Dec\$f`"") | Out-Null
    }
    $elf = Join-Path $Dec 'EBOOT.elf'
    if (-not (Test-Path $elf)) { Fail 'RPCS3 did not decrypt the EBOOT (is the .rap for this game?)' }
    Assert-ExpectedElf $elf $ElfSha
    Copy-Item $elf (Join-Path $InDir 'EBOOT.ELF') -Force
    $plain = Join-Path $Dec 'tj.edat.unedat'
    if (-not (Test-Path $plain)) { Fail 'RPCS3 did not decrypt tj.edat' }
    if (-not (Test-Path -LiteralPath $edatBackup)) { Copy-Item -LiteralPath $edat $edatBackup }
    Copy-Item $plain -Destination $edat -Force   # the runtime reads a plain tj.edat directly
}
Assert-ExpectedElf (Join-Path $InDir 'EBOOT.ELF') $ElfSha
Copy-Item -LiteralPath (Join-Path $game.FullName 'PARAM.SFO') (Join-Path $InDir 'PARAM.SFO') -Force
$trophy = Join-Path $game.FullName 'TROPDIR\NPWR01344_00\TROPHY.TRP'
if (Test-Path -LiteralPath $trophy -PathType Leaf) {
    foreach ($locale in @(@('en',1), @('es',3), @('fr',2), @('pt',17))) {
        $catalogOut = Join-Path $game.FullName ('.lajungla\trophies\' + $locale[0])
        Run 'prepare private trophy catalog' { & $py (Join-Path $Repo 'scripts\lajungla_trophy_catalog.py') $trophy --output $catalogOut --language $locale[1] }
    }
}


# --- 4. Generate code and compile --------------------------------------------------------
$Exe = Join-Path $Repo 'build-clang\tokyojungle.exe'
$BuiltMark = Join-Path $Repo 'build-clang\.tj-built'
$Head = [string](git -C $Repo rev-parse HEAD 2>$null)
$BuildStamp = "$($Head.Trim()) $PatchStamp $ElfSha"
$stale = (Read-Stamp $BuiltMark) -ne $BuildStamp
Push-Location $Repo
if ($Rebuild -or $stale -or -not (Test-Path $Exe)) {
    if ($stale -and (Test-Path $Exe)) { Say 'New code downloaded: the game will be recompiled' }
    # A failed build must not leave the old exe to be copied as if it were new.
    if (Test-Path $BuiltMark) { Remove-Item -Force $BuiltMark }
    if (Test-Path $Exe) { Remove-Item -Force $Exe }
    Say 'Converting the PS3 code (PPU) -- a few minutes' 0.25
    if (Test-Path 'generated') { Remove-Item -Recurse -Force 'generated' }
    Run 'analyze.py' { & $py scripts\analyze.py }
    Run 'fix_import_slots.py' { & $py scripts\fix_import_slots.py }
    Run 'tj_split_fixups.py' { & $py scripts\tj_split_fixups.py }
    Say 'Converting the 18 SPU programs' 0.35
    Run 'tj_extract_spu_images.py' { & $py scripts\tj_extract_spu_images.py }
    Run 'tj_lift_spu.py' { & $py scripts\tj_lift_spu.py }
    Run 'fuse_spu_loops.py' { & $py -I scripts\fuse_spu_loops.py --apply }
    Say 'Compiling the game -- this can take 20 to 60 minutes' 0.4
    Run 'cmake configure' { cmake -B build-clang -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang-cl -DCMAKE_CXX_COMPILER=clang-cl }
    if ($Progress) {
        # Ninja's "[n/total]" lines become progress from 0.4 to 0.95.
        & cmake --build build-clang *>&1 | ForEach-Object {
            $line = "$_"
            if ($line -match '^\[(\d+)/(\d+)\]') {
                $p = [Math]::Round(0.4 + 0.55 * [int]$matches[1] / [int]$matches[2], 2)
                if ($p -gt $script:At) { Say-Progress $p "Compiling the game ($($matches[1])/$($matches[2]))" }
            }
            $line
        } | Add-Content -LiteralPath $Log
        if ($LASTEXITCODE) { Fail "cmake build (exit code $LASTEXITCODE)" }
    } else {
        Run 'cmake build' { cmake --build build-clang }
    }
}
if (-not (Test-Path $Exe)) { Fail 'the build did not produce tokyojungle.exe' }
Set-Content -LiteralPath $BuiltMark -Value $BuildStamp -Encoding ASCII

Say 'Compiling the launcher' 0.96
$launcherSrc = Join-Path $Repo 'tools\launcher\launcher.c'
$launcherExe = Join-Path $Work 'TokyoJungle.exe'
$launcherRc = Join-Path $Work 'launcher-icon.rc'
$launcherRes = Join-Path $Work 'launcher-icon.res'
('1 ICON "' + (Join-Path $Repo 'assets\community\tokyojungle.ico').Replace('\','/') + '"') | Set-Content -LiteralPath $launcherRc -Encoding ASCII
Run 'launcher icon' { rc /nologo "/fo$launcherRes" $launcherRc }
$launcherObj = Join-Path $Work 'launcher.obj'
$viewerObj = Join-Path $Work 'trophy-view.obj'
$jsonObj = Join-Path $Work 'cjson.obj'
Run 'launcher source' { clang-cl /c /O2 /nologo /MT /utf-8 -D_CRT_SECURE_NO_WARNINGS $launcherSrc "/Fo:$launcherObj" }
Run 'trophy viewer' { clang-cl /c /O2 /nologo /MT /utf-8 -D_CRT_SECURE_NO_WARNINGS (Join-Path $Repo 'tools\launcher\trophy_view.c') "/Fo:$viewerObj" }
Run 'trophy JSON reader' { clang-cl /c /O2 /nologo /MT -DCJSON_HIDE_SYMBOLS (Join-Path $Repo 'third_party\cjson\cJSON.c') "/Fo:$jsonObj" }
Run 'launcher link' { clang-cl /nologo /MT $launcherObj $viewerObj $jsonObj $launcherRes "/Fe:$launcherExe" /link /SUBSYSTEM:WINDOWS user32.lib gdi32.lib comdlg32.lib shell32.lib ole32.lib uuid.lib comctl32.lib }

Pop-Location

# --- 5. Assemble ---------------------------------------------------------------------------
Say 'Assembling the final folder' 0.98
$Engine = Join-Path $Root 'engine'
New-Item -ItemType Directory -Force -Path (Join-Path $Engine 'input') | Out-Null
Copy-Item $Exe $Engine -Force
Copy-Item $ffmpeg $Engine -Force
$contentTools = Join-Path $Root 'tools\content'
New-Item -ItemType Directory -Force -Path $contentTools | Out-Null
foreach ($module in @('lajungla_setup.py', 'lajungla_content.py', 'lajungla_self.py', 'lajungla_trophy_catalog.py', 'tj_prepare_content.ps1')) {
    Copy-Item -LiteralPath (Join-Path $Repo ('scripts\' + $module)) -Destination $contentTools -Force
}
Copy-Item -LiteralPath (Join-Path $Repo 'third_party\recompachievements\LICENSE') -Destination (Join-Path $Engine 'RecompAchievements-LICENSE.txt') -Force

# Native PlayStation/Switch pads use SDL2; keyboard/F1 and XInput fallback stay available.
. (Join-Path $PSScriptRoot 'tj_bundle_sdl2.ps1')
try { Install-TjSdlRuntime -CacheDirectory (Join-Path $Work 'sdl2') -Destination $Engine }
catch { Fail "SDL2: $($_.Exception.Message)" }
Copy-Item (Join-Path $InDir 'EBOOT.ELF'), (Join-Path $InDir 'PARAM.SFO') (Join-Path $Engine 'input') -Force
if (-not (Test-Path (Join-Path $Engine 'controls.ini'))) { Copy-Item (Join-Path $Repo 'controls.ini') $Engine }
$launcherDest = Join-Path $Root 'TokyoJungle.exe'
try { Copy-Item $launcherExe $launcherDest -Force -ErrorAction Stop }
catch {
    # TokyoJungle.exe --prepare is running this build: a running exe can be renamed, not replaced.
    Move-Item -LiteralPath $launcherDest "$launcherDest.old" -Force
    Copy-Item $launcherExe $launcherDest -Force
}
$ini = Join-Path $Root 'launcher.ini'
if ($GameFolder) {
    # A folder picked anywhere: the launcher reads a full path in game=.
    if (-not (Test-Path $ini)) { "[paths]`r`ngame=$($game.FullName)`r`n" | Set-Content -LiteralPath $ini -Encoding Default }
    else {
        $text = Get-Content -LiteralPath $ini -Raw
        if ($text -notmatch '(?m)^game=') { Add-Content -LiteralPath $ini -Value "`r`n[paths]`r`ngame=$($game.FullName)" -Encoding Default }
        else {
            $text = $text -replace '(?m)^game=[^\r\n]*', ('game=' + $game.FullName.Replace('$', '$$'))
            Set-Content -LiteralPath $ini -Value $text -NoNewline -Encoding Default
        }
    }
} elseif (-not (Test-Path $ini)) { "[paths]`r`ngame=$($game.Name)`r`n" | Set-Content -LiteralPath $ini -Encoding ASCII }
else {
    $text = Get-Content -LiteralPath $ini -Raw
    if ($text -notmatch '(?m)^game=') { Add-Content -LiteralPath $ini -Value "`r`n[paths]`r`ngame=$($game.Name)" }
}

Write-Host ''
Write-Host 'DONE! Open TokyoJungle.exe to play.' -ForegroundColor Green
Write-Host "The folder $Work can be deleted (it takes space; it is only needed to recompile)."
Say-Progress 1 'Done'
exit 0
