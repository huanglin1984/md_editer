# deploy.ps1 —— 打包并部署 MD_editer 到实际使用路径
#
#   .\deploy.ps1                     打包 + 部署到 D:\software\MD_editer
#   .\deploy.ps1 -DeployDir "D:\tools\MD_editer"   部署到别处
#   .\deploy.ps1 -SkipBuild          跳过打包,用上次 staging 目录的产物
#   .\deploy.ps1 -StagingDir "build\stage_x"       指定已构建好的 staging 目录
#
# 流程:先构建到仓库内的 staging 目录 → 验证 exe → 旧部署目录改名备份 → 拷贝到位
# (先构建再切换,构建失败不会把正在用的部署目录搞坏)
param(
    [string]$DeployDir = "D:\software\MD_editer",
    [switch]$SkipBuild,
    [string]$StagingDir = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
# staging 目录带时间戳:不删旧目录(避免误删),旧的在 build/ 下可自行清理
# 显式传了 -StagingDir 就直接用现成产物;没传则新建一个并按需构建
if ($StagingDir -eq "") {
    $StagingDir = Join-Path $ProjectRoot ("build\stage_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
    $NeedBuild = -not $SkipBuild
} else {
    $NeedBuild = $false
}

function Say($msg) { Write-Host ("[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $msg) }

# ---------- 1. 构建 ----------
if ($NeedBuild) {
    Say "staging 目录: $StagingDir"
    New-Item -ItemType Directory -Path $StagingDir -Force | Out-Null

    Say "开始 PyInstaller 构建(首次可能几分钟)..."
    Push-Location $ProjectRoot
    try {
        pyinstaller --distpath $StagingDir --workpath (Join-Path $ProjectRoot "build\MD_editer") MD_editer.spec
        if ($LASTEXITCODE -ne 0) { throw "PyInstaller 构建失败 (exit=$LASTEXITCODE)" }
    } finally {
        Pop-Location
    }
}

$StagedApp = Join-Path $StagingDir "MD_editer"
$StagedExe = Join-Path $StagedApp "MD_editer.exe"
if (-not (Test-Path $StagedExe)) { throw "构建产物缺失: $StagedExe" }

$files = Get-ChildItem $StagedApp -Recurse -File
$sizeMB = [math]::Round(($files | Measure-Object Length -Sum).Sum / 1MB, 1)
Say ("构建产物: {0} 个文件, {1} MB" -f $files.Count, $sizeMB)

# ---------- 2. 停掉正在运行的实例 ----------
$running = Get-Process -Name "MD_editer" -ErrorAction SilentlyContinue
if ($running) {
    Say "关闭正在运行的 MD_editer($($running.Count) 个进程)"
    $running | Stop-Process -Force
    Start-Sleep -Milliseconds 800
}

# ---------- 3. 旧部署目录改名备份 ----------
if (Test-Path $DeployDir) {
    $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $backup = "$DeployDir.bak_$stamp"
    Say "备份旧部署目录 → $backup"
    Move-Item -Path $DeployDir -Destination $backup -Force
}

# ---------- 4. 拷贝到位 ----------
Say "部署 → $DeployDir"
New-Item -ItemType Directory -Path $DeployDir -Force | Out-Null
Copy-Item -Path (Join-Path $StagedApp "*") -Destination $DeployDir -Recurse -Force

$deployed = Get-ChildItem $DeployDir -Recurse -File
Say ("部署完成: {0} 个文件, {1} MB" -f $deployed.Count, [math]::Round(($deployed | Measure-Object Length -Sum).Sum / 1MB, 1))
Say "可执行文件: $(Join-Path $DeployDir 'MD_editer.exe')"
