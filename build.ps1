# build.ps1 —— 一键打包 MD_editer(PyInstaller onedir)
#
#   .\build.ps1                     打包 → dist\MD_editer
#   .\build.ps1 -Clean              打包前先清掉 dist\MD_editer 与 build\MD_editer
#   .\build.ps1 -RunTests           打包前先跑一遍测试套件(慢,约 1~2 分钟)
#   .\build.ps1 -DistDir "D:\tmp"   打包到别的目录
#   .\build.ps1 -SkipVerify         跳过产物校验
#
# 与 deploy.ps1 的分工:
#   build.ps1  = 只打包,产物留在仓库的 dist\MD_editer —— 用于测试 / 手工分发
#   deploy.ps1 = 打包 + 部署到 D:\software\MD_editer —— 用于日常使用
#
# 完整的操作过程说明见 docs\BUILD.md
param(
    [switch]$Clean,
    [switch]$RunTests,
    [switch]$SkipVerify,
    [string]$DistDir = "",
    [string]$SpecFile = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

if ($SpecFile -eq "") { $SpecFile = Join-Path $ProjectRoot "MD_editer.spec" }
if ($DistDir -eq "") { $DistDir = Join-Path $ProjectRoot "dist" }

# PyInstaller 会把产物写进 <distpath>\MD_editer(spec 里的 DIST = DISTPATH/MD_editer)
$DistApp = Join-Path $DistDir "MD_editer"
$WorkPath = Join-Path $ProjectRoot "build\MD_editer"
$LogDir = Join-Path $ProjectRoot "build"
$LogPath = Join-Path $LogDir ("build_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".log")

function Say($msg) { Write-Host ("[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $msg) }

# ====================================================================
# 1. 环境自检 —— 先把「为什么构建失败」提前说清楚,而不是让 PyInstaller 报一堆天书
# ====================================================================
Say "环境自检..."

if (-not (Test-Path $SpecFile)) { throw "找不到 spec 文件: $SpecFile" }
if (-not (Test-Path (Join-Path $ProjectRoot "main.py"))) { throw "找不到入口文件 main.py" }

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "PATH 里找不到 python —— 请先激活 conda 环境(miniforge3)或安装 Python"
}

$pyVer = (& python -c "import sys;print(sys.version.split()[0])").Trim()
$pyExe = (& python -c "import sys;print(sys.executable)").Trim()
Say "Python $pyVer  ($pyExe)"

$piVer = (& python -m PyInstaller --version 2>&1)
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 不可用:python -m PyInstaller --version 失败" }
Say "PyInstaller $piVer"

# conda 根目录从 spec 里解析出来(spec 里写死了路径,换机器要改那里)
$condaRoot = ""
$specText = Get-Content $SpecFile -Raw -Encoding UTF8
if ($specText -match 'CONDA_ROOT\s*=\s*r"([^"]+)"') { $condaRoot = $Matches[1] }
if ($condaRoot -and -not (Test-Path $condaRoot)) {
    throw ("conda 根目录不存在: {0}`n请修改 {1} 里的 CONDA_ROOT" -f $condaRoot, (Split-Path -Leaf $SpecFile))
}
if ($condaRoot) { Say "conda 根目录: $condaRoot" }

# ====================================================================
# 2. 可选:打包前先跑测试 —— 半成品 exe 部署出去比晚半小时部署更糟
# ====================================================================
if ($RunTests) {
    Say "跑测试套件..."
    Push-Location $ProjectRoot
    try {
        foreach ($t in @("tests\test_table.py", "tests\test_e2e.py", "tests\test_startup.py",
                         "tests\test_menu.py", "tests\test_resizable_preview.py")) {
            & python $t
            if ($LASTEXITCODE -ne 0) { throw "测试未通过: $t" }
        }
    } finally {
        Pop-Location
    }
    Say "测试全部通过"
}

# ====================================================================
# 3. 清理旧产物
# ====================================================================
if ($Clean) {
    foreach ($d in @($DistApp, $WorkPath)) {
        if (Test-Path $d) {
            Say "清理 $d"
            Remove-Item -Path $d -Recurse -Force
        }
    }
}

# ====================================================================
# 4. 构建
# ====================================================================
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
Say "开始 PyInstaller 构建(首次可能几分钟)..."
Say "日志: $LogPath"

Push-Location $ProjectRoot
try {
    # 用 python -m PyInstaller 而不是裸 pyinstaller:保证用的是当前解释器
    # --noconfirm:直接覆盖已存在的输出目录,非交互环境下不会卡在确认提示上
    & python -m PyInstaller `
        --noconfirm `
        --distpath $DistDir `
        --workpath $WorkPath `
        --log-level WARN `
        $SpecFile 2>&1 | Tee-Object -FilePath $LogPath
    $buildExit = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($buildExit -ne 0) { throw "PyInstaller 构建失败 (exit=$buildExit),完整日志见 $LogPath" }

# ====================================================================
# 5. 产物校验 —— 打包成功 ≠ 能用
# ====================================================================
if (-not $SkipVerify) {
    Say "校验产物..."

    $exe = Join-Path $DistApp "MD_editer.exe"
    if (-not (Test-Path $exe)) { throw "产物缺失: $exe" }

    # spec 的 post-build 会把 UI 从 _internal 搬到顶层;没搬成功 = 运行时找不到 .ui
    $ui = Join-Path $DistApp "UI\md_edit.ui"
    if (-not (Test-Path $ui)) { throw "产物缺少 UI\md_edit.ui(spec 的 post-build 没生效)" }

    # 旧版本把日志写在 _internal\logs,残留目录会被当成用户数据,清掉
    $staleLogs = Join-Path $DistApp "_internal\logs"
    if (Test-Path $staleLogs) { Remove-Item -Path $staleLogs -Recurse -Force }

    # exe 同级的 logs\ 是运行时日志目录,不该混进发布产物
    $runtimeLogs = Join-Path $DistApp "logs"
    if (Test-Path $runtimeLogs) {
        Say "清理运行时残留日志 $runtimeLogs"
        Remove-Item -Path $runtimeLogs -Recurse -Force
    }

    $files = Get-ChildItem $DistApp -Recurse -File
    $sizeMB = [math]::Round(($files | Measure-Object Length -Sum).Sum / 1MB, 1)
    Say ("产物: {0} 个文件, {1} MB" -f $files.Count, $sizeMB)

    # 体积基线:PyQt5 的 Qt 运行时本身就 ~76MB(opengl32sw.dll 单独就 20MB),
    # 加上 python312.dll 与 conda 运行时 DLL,一个 PyQt5 应用在 100~120MB 属正常。
    # 超过 150MB 才说明出了问题(condaforge DLL 被整包收进来 / excludes 被改)。
    if ($sizeMB -gt 150) {
        Say "⚠ 体积异常(>150MB),通常是 conda 运行时 DLL 没走依赖闭包、或 excludes 被改动 —— 见 docs\BUILD.md"
    }
}

Say "打包完成: $DistApp"
Say "可执行文件: $(Join-Path $DistApp 'MD_editer.exe')"
