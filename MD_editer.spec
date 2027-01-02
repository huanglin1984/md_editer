# MD_editer.spec
# -*- mode: python ; coding: utf-8 -*-
#
# PyInstaller onedir 打包配置(conda-forge 兼容)
#
# 常用命令:
#   pyinstaller MD_editer.spec                            -> <项目>\dist\MD_editer
#   pyinstaller --distpath D:\software MD_editer.spec      -> D:\software\MD_editer(部署路径)
#   .\deploy.ps1                                           -> 打包 + 部署到 D:\software\MD_editer
#
import sys, os, glob
import shutil

# ===================== 1. conda-forge 布局适配 =====================
CONDA_ROOT = r"D:\software\miniforge3"  # 按你机器改

# ---------- 产物输出目录 ----------
# DISTPATH 由 PyInstaller 注入,跟随 --distpath 参数走,
# 这样同一份 spec 既能出本地 dist 包,也能直接出到部署目录。
DIST = os.path.join(DISTPATH, "MD_editer")

# ---------- conda 运行时 DLL ----------
# 为什么要改:旧写法把 miniforge3\Library\bin 下 **所有** DLL 都 glob 一遍,
# 结果把 numpy/MKL/krb5/libssh2/libcurl 等几十 MB 与本程序毫无关系的依赖
# 一起塞进产物(旧产物 195MB / 262 文件)。
# 这些文件不只是占地方:
#   - 启动时 Windows Defender 要逐个扫描,直接拖慢启动
#   - 部署拷贝一次要搬 195MB
#   - 真出问题时排查面被放大几十倍
#
# 正确做法:用 PyInstaller 自带的 conda 支持,精确收集 **python 发行版及其依赖
# 闭包** 的 DLL(libffi / openssl / zlib / xz / bzip2 / expat / sqlite ...)。
# 这几 个正是 python312.dll / _lzma.pyd / _bz2.pyd / pyexpat.pyd 真正链接的,
# 少一个运行时就报 "DLL load failed"。
RUNTIME_DLLS = []
try:
    from PyInstaller.utils.hooks import conda as conda_support
    RUNTIME_DLLS = conda_support.collect_dynamic_libs(
        "python", dependencies=True,
    )
    print(f"[spec] conda python 依赖闭包: {len(RUNTIME_DLLS)} 个 DLL")
except Exception as e:  # pragma: no cover - 非 conda 环境兜底
    print(f"[spec] conda_support 不可用({e}),回退到硬编码白名单")
    RUNTIME_DLLS = [
        os.path.join(CONDA_ROOT, "Library", "bin", name)
        for name in (
            "ffi-8.dll", "libcrypto-3-x64.dll", "libssl-3-x64.dll",
            "zlib1.dll", "liblzma.dll", "libbz2.dll", "libexpat.dll",
            "sqlite3.dll",
        )
    ]

binaries = []
for entry in RUNTIME_DLLS:
    dll = entry[0] if isinstance(entry, (tuple, list)) else entry
    if os.path.isfile(dll):
        binaries.append((dll, "."))
    else:
        print(f"[spec] 跳过(不存在): {dll}")


# ---------- 资源文件 datas ----------
# 源路径相对 spec 文件;目标路径相对 _internal/
datas = [
    # 单文件:UI/md_edit.ui → _internal/UI/md_edit.ui
    ('UI/md_edit.ui', 'UI'),       # 单个文件： (源文件， 目标目录)
    # 整个目录:UI/icons/ → _internal/UI/icons/
    # ('UI/icons', 'UI/icons'),         # 整个子目录(递归拷)： （源目录， 目标目录）
]

# ---------- 明确排除的大件依赖 ----------
# 这些包在本程序里从未被 import,但会被别的包里的「可选 import」顺带拖进来
# (典型例子:pywin32 的 win32com/test/testPippo.py 里有一句 try: import numpy)。
# 一旦 numpy 进依赖图,PyInstaller 的 hook-numpy.py 会把整个 MKL/OpenBLAS
# 一起打包 —— 与一个 Markdown 编辑器毫无关系。
EXCLUDES = [
    "numpy", "scipy", "pandas", "matplotlib",
    "PIL", "yaml",
]

# ===================== 2. Analysis 阶段(扫描依赖) =====================
a = Analysis(
    ['main.py'],  # ← 入口文件
    binaries=binaries, # 显式带上 conda 运行时 DLL
    # 让 PyInstaller 去 conda 找包
    pathex=[os.path.join(CONDA_ROOT, 'Library', 'bin'),
            os.path.join(CONDA_ROOT, 'Lib', 'site-packages')],
    datas=datas, # 添加资源路径
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
# ===================== 3. EXE 阶段 —— 对应命令行参数 -w 不弹黑框(GUI 程序)=====================
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,  # 必须 True,才能走 COLLECT 拆目录
    name='MD_editer',  # ← --name MD_editers
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,  # ← -w  (无控制台窗口)
                    # True  ← -c  (保留命令行,跟 -w 反义)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,       # 想换图标写 icon='path\\to.ico'
)
# ===================== 4. COLLECT 阶段 —— 对应 -D =====================
# 有 COLLECT() = onedir 模式,产物是 dist\MD_editer\ 目录
# 没有 COLLECT,只用 EXE() + noarchive=True,就是 -F 模式(单文件)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='MD_editer', # 输出目录名
)

# ---------- 5. 打包后目录重组 ----------
# 这一段是 spec 的 Python 代码,COLLECT 跑完才执行
SRC_INTERNAL = os.path.join(DIST, '_internal')
SRC_UI_IN_INTERNAL = os.path.join(DIST, '_internal', 'UI')
DST_UI_TOP = os.path.join(DIST, 'UI')


def safe_rmtree(p):
    if os.path.exists(p):
        shutil.rmtree(p)


if os.path.isdir(SRC_INTERNAL):
    # 把 UI 目录从 _internal 里搬到顶层
    if os.path.isdir(SRC_UI_IN_INTERNAL):
        safe_rmtree(DST_UI_TOP)
        shutil.move(SRC_UI_IN_INTERNAL, DST_UI_TOP)
        print(f'[post] moved UI → {DST_UI_TOP}')
    # 旧的日志目录可能残留在 _internal 里(旧版本把日志写在那儿),清掉
    stale_logs = os.path.join(SRC_INTERNAL, 'logs')
    if os.path.isdir(stale_logs):
        safe_rmtree(stale_logs)
        print(f'[post] removed stale logs → {stale_logs}')
else:
    print('[post] _internal not found,skip')
