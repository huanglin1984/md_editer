# 📦 PyInstaller 打包说明(MD_editer)

本文档记录 **从源码到可运行的 `MD_editer.exe`** 的完整操作过程:前置条件、目录流向、
脚本每一步在干什么、spec 的关键配置、产物校验、部署回滚、以及踩过的坑。

> 打包脚本:[`build.ps1`](../build.ps1)(只打包) / [`deploy.ps1`](../deploy.ps1)(打包 + 部署)
> 打包配置:[`MD_editer.spec`](../MD_editer.spec)

---

## 1. 速查表

| 目的 | 命令 |
|---|---|
| 打包到 `dist\MD_editer` | `.\build.ps1` |
| 干净重打包(先清旧产物) | `.\build.ps1 -Clean` |
| 打包前先跑测试 | `.\build.ps1 -RunTests` |
| 打包 **并** 部署到 `D:\software\MD_editer` | `.\deploy.ps1` |
| 手工直接出到部署目录 | `python -m PyInstaller --noconfirm --distpath D:\software MD_editer.spec` |
| 只跑测试 | `python tests\test_menu.py`(各测试文件可单独跑) |

> `build.ps1` 与 `deploy.ps1` 的分工:
> **build** = 只打包,产物留在仓库的 `dist\MD_editer`,用于测试和手工分发;
> **deploy** = 打包 + 部署到实际使用路径 `D:\software\MD_editer`,并自动备份旧目录。

---

## 2. 前置条件

| 项 | 要求 | 本机实际情况 |
|---|---|---|
| 操作系统 | Windows 10/11 x64 | ✅ |
| Python | 3.8+(打包机需要,目标机不需要) | conda-forge 3.12.11,`D:\software\miniforge3\python.exe` |
| PyInstaller | 6.x | 6.22.3 |
| spec 里的 `CONDA_ROOT` | 指向真实的 conda 根目录 | `D:\software\miniforge3` |
| LaTeX | **可选**,只有要渲染公式才需要 | 目标机没装也不影响,公式会降级成源码显示 |

安装打包工具:

```powershell
python -m pip install pyinstaller
```

换机器时 **只需要改 spec 里的一行**:

```python
CONDA_ROOT = r"D:\software\miniforge3"   # ← 按你的机器改
```

`build.ps1` 会自动从 spec 里解析这个值并检查目录是否存在,不存在会直接报错并告诉你改哪里。

---

## 3. 目录与产物流向

```
md_editer\
├── main.py                 ← 打包入口(Analysis 扫的就是它)
├── MD_editer.spec          ← 打包配置(入口 / DLL 收集 / excludes / 打包后目录重组)
├── build.ps1               ← 一键打包脚本
├── deploy.ps1              ← 打包 + 部署脚本
├── UI\md_edit.ui           ← 界面文件(打包时按需搬进产物)
└── dist\MD_editer\         ← ★ 打包产物
    ├── MD_editer.exe       ←   双击运行
    ├── UI\md_edit.ui       ←   界面文件(spec 的 post-build 从 _internal 搬到顶层)
    └── _internal\          ←   Python 运行时 + 第三方依赖 + Pygments 样式数据
```

> **注意 `UI` 在顶层而不在 `_internal` 里** —— 这是 spec 的 post-build 段特意搬过去的。
> 早期版本把 `.ui` 留在 `_internal` 里,配合 `resource_path()` 的打包分支才找得到;
> 现在统一搬到 exe 同级,资源路径逻辑更简单,也不怕 `_internal` 被清理。

---

## 4. 打包流程分解(`build.ps1` 每一步在干什么)

1. **环境自检**
   - `main.py` / `MD_editer.spec` 是否存在
   - `python` 是否在 PATH、版本号
   - `python -m PyInstaller --version` 是否可用
   - 从 spec 里解析 `CONDA_ROOT` 并检查目录存在
   > 这一步的意义:把「为什么构建失败」提前说清楚,而不是让 PyInstaller 报一堆天书。

2. **可选跑测试**(`-RunTests`)
   跑 `test_table / test_e2e / test_startup / test_menu / test_resizable_preview`。
   半成品 exe 部署出去比晚半小时部署更糟,所以打包前跑一遍更稳。

3. **清理**(`-Clean`)
   删掉 `dist\MD_editer` 与 `build\MD_editer`(workpath)。
   不加 `-Clean` 时,PyInstaller 自己也会覆盖输出目录(`--noconfirm`),但 workpath 会残留缓存。

4. **构建**
   ```powershell
   python -m PyInstaller --noconfirm --distpath <dist> --workpath <build> --log-level WARN MD_editer.spec
   ```
   - 用 `python -m PyInstaller` 而不是裸 `pyinstaller`:保证用的是当前解释器
   - `--noconfirm`:直接覆盖已存在的输出目录,非交互环境下不会卡在确认提示上
   - 完整日志写到 `build\build_<时间戳>.log`

5. **产物校验**(可用 `-SkipVerify` 跳过)
   - `MD_editer.exe` 存在
   - `UI\md_edit.ui` 在顶层(spec 的 post-build 生效了)
   - 清掉旧版残留的 `_internal\logs` 与 exe 同级的运行时 `logs\`
   - 打印文件数 / 总体积;超过 150MB 会告警

### 产物体积基线(实测,2027-01-02)

```
总计:212 个文件, 111.3 MB
  PyQt5\Qt5\bin\opengl32sw.dll   20.0 MB   ← 软件 OpenGL 兜底(虚拟机/远程桌面要用,别删)
  python312.dll                    7.1 MB
  libcrypto-3-x64.dll              7.0 MB   ← conda 运行时依赖闭包
  Qt5Gui / Qt5Core / Qt5Widgets   17.6 MB
  MD_editer.exe                     4.7 MB
  PyQt5 合计                      75.9 MB
```

> **111MB 对 PyQt5 应用是正常水平**,不要看到体积就慌。
> 真正要盯的是:PyQt5 占 76MB 是 Qt 运行时本身;剩下的 python + conda 运行时 DLL 约 30MB。
> 如果体积涨到 150MB+,基本可以断定是 conda `Library\bin` 被整包收进来了(见 5.2)。
>
> 已知还能再瘦的地方(暂未做,因为要动 exe 依赖链、有 DLL load failed 风险):
> `Qt5Quick.dll` / `Qt5Qml.dll` / `libGLESv2.dll` 等本程序用不到的 Qt 模块约 15MB。

---

## 5. spec 关键配置逐条说明

### 5.1 Analysis:入口与依赖扫描

```python
a = Analysis(
    ['main.py'],
    pathex=[os.path.join(CONDA_ROOT, 'Library', 'bin'),
            os.path.join(CONDA_ROOT, 'Lib', 'site-packages')],
    datas=datas,
    excludes=EXCLUDES,
)
```

- `pathex` 让 PyInstaller 能从 conda 环境里找到包
- `datas` = 非 Python 资源(目前只有 `UI/md_edit.ui`)
- `excludes` 排掉 **本程序从不 import**、但会被别的包里的「可选 import」顺带拖进来的大件:
  `numpy / scipy / pandas / matplotlib / PIL / yaml`
  > 典型例子:pywin32 的 `win32com/test/testPippo.py` 里有一句 `try: import numpy`。
  > 一旦 numpy 进依赖图,PyInstaller 的 hook-numpy 会把整个 MKL/OpenBLAS 一起打包 ——
  > 与一个 Markdown 编辑器毫无关系,却能凭空多出上百 MB。

### 5.2 运行时 DLL:只收 python 的依赖闭包

```python
from PyInstaller.utils.hooks import conda as conda_support
RUNTIME_DLLS = conda_support.collect_dynamic_libs("python", dependencies=True)
```

**为什么不能把 `Library\bin` 下的 DLL 全 glob 一遍**:
旧写法把 numpy/MKL/krb5/libssh2/libcurl 等几十 MB 与本程序毫无关系的依赖一起塞进产物
(旧产物 195MB / 262 文件)。这些文件不只是占地方:

- 启动时 Windows Defender 要逐个扫描,直接拖慢启动
- 部署拷贝一次要搬 195MB
- 真出问题时排查面被放大几十倍

**正确做法**:收集 **python 发行版及其依赖闭包** 的 DLL
(libffi / openssl / zlib / xz / bzip2 / expat / sqlite ...)。
这几个正是 `python312.dll` / `_lzma.pyd` / `_bz2.pyd` / `pyexpat.pyd` 真正链接的,
少一个运行时就报 `DLL load failed`。

### 5.3 EXE:无控制台 + onedir

```python
exe = EXE(..., exclude_binaries=True, console=False, upx=True)
coll = COLLECT(exe, a.binaries, a.datas, ..., name='MD_editer')
```

- `console=False`(等价命令行 `-w`):GUI 程序不弹黑色控制台窗口
- 有 `COLLECT()` = **onedir** 模式,产物是 `dist\MD_editer\` 目录;
  去掉 `COLLECT`、改 `noarchive=True` 就是 `-F` 单文件模式(本项目不用,单文件每次启动都要自解压,慢)
- `upx=True`:装了 UPX 就压缩,没装 PyInstaller 会跳过并给一条 warning,不影响出包

### 5.4 post-build:目录重组(COLLECT 之后执行)

```python
shutil.move(os.path.join(DIST, '_internal', 'UI'), os.path.join(DIST, 'UI'))
shutil.rmtree(os.path.join(DIST, '_internal', 'logs'))   # 旧版残留
```

---

## 6. 产物校验清单

打包完逐条确认:

- [ ] `dist\MD_editer\MD_editer.exe` 存在
- [ ] `dist\MD_editer\UI\md_edit.ui` 在**顶层**(不在 `_internal` 里)
- [ ] 没有 `dist\MD_editer\_internal\logs` 与 exe 同级 `logs\` 残留
- [ ] 体积正常(基线 ~111MB / 212 文件;> 150MB 脚本会告警,见上文『产物体积基线』)
- [ ] 冒烟测试:双击 exe → 窗口正常出现 → 打开一个 .md → 正文能渲染
      → 切编辑模式 → 拖缩放条 → 拖阅读模式的内容列把手调宽
- [ ] 命令行方式:`MD_editer.exe "D:\notes\x.md"` 能直接打开指定文件
- [ ] 公式文档能出图(目标机装了 LaTeX 才有图,否则降级成源码,不崩)

### 自动化冒烟测试(不用手点)

打包版会把运行日志写在 **exe 同级 `logs\` 目录**,所以可以直接用日志判断有没有起来:

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'          # 离屏跑,不弹窗口
$p = Start-Process .\dist\MD_editer\MD_editer.exe -ArgumentList "`"D:\notes\x.md`"" -PassThru
Start-Sleep -Seconds 6
Get-Content .\dist\MD_editer\logs\*.log -Tail 10
Stop-Process -Id $p.Id -Force
```

看到这几行就算通过:

```
Python:   3.12.11
Qt:       5.15.2
启动参数打开文件成功: D:\notes\x.md
```

> 没有 `logs\` 目录 = exe 根本没起来(通常是 DLL 缺失);
> 有目录但日志里是报错 = 起来了但初始化炸了,按日志里的 traceback 排查。

---

## 7. 部署与回滚

`deploy.ps1` 的流程(先构建再切换,构建失败不会把正在用的部署目录搞坏):

```
1. 构建到 build\stage_<时间戳>\        ← 不直接出到部署目录
2. 校验 staging 里的 exe 存在
3. 停掉正在运行的 MD_editer 进程
4. 旧部署目录改名 → D:\software\MD_editer.bak_<时间戳>
5. 拷贝 staging 产物 → D:\software\MD_editer
```

**回滚**:

```powershell
# 把最新备份改回原名即可
Rename-Item "D:\software\MD_editer.bak_20270102_120000" "D:\software\MD_editer"
```

备份目录不会被自动清理,确认新版本没问题后可以自己删。

---

## 8. 常见问题排查

| 现象 | 原因 | 处理 |
|---|---|---|
| 双击 exe 一闪而过,报 `DLL load failed` | 运行时 DLL 没收集全 | 检查 spec 的 `collect_dynamic_libs` 是否生效;`build.ps1` 的日志里有 `[spec] conda python 依赖闭包: N 个 DLL`,N 太小就是没收集到 |
| 产物 190MB+ | conda DLL 退回旧写法 / `excludes` 被改动 | 确认 spec 里是 `collect_dynamic_libs` 而不是 glob 整个 `Library\bin`;确认 `EXCLUDES` 里 numpy/scipy 等还在 |
| 启动弹出黑色控制台窗口 | `console` 被改成 `True` | spec 的 EXE 段改回 `console=False` |
| 启动报「找不到 md_edit.ui」 | UI 没搬到顶层 | 检查 spec 的 post-build 段是否执行;`build.ps1` 的校验步骤会直接报这一条 |
| 日志目录位置不对 | 部署目录只读 | 程序会自动回退到 `%LOCALAPPDATA%\MD_editer\logs` |
| 公式不渲染,只显示源码 | 目标机没装 LaTeX | 预期行为(降级路径);需要公式图就装 MiTeX / TeX Live |
| 任务栏闪终端图标 | `latex.exe` / `dvipng.exe` 是控制台子系统程序 | 已修:子进程固定带 `CREATE_NO_WINDOW` + `SW_HIDE` |

---

## 9. 改了依赖之后要做什么

| 改动 | 必须做的事 |
|---|---|
| 改了 `requirements.txt` | 重装依赖 → 重新打包(否则 exe 里还是旧版本) |
| 新增了 UI 资源文件 | 在 spec 的 `datas` 里登记(`('UI/xxx.png', 'UI')`) |
| 新增了运行时才 import 的模块(`importlib` / `plugin` 式) | 在 spec 的 `hiddenimports` 里登记,否则打包后运行到那行才崩 |
| 新增了子进程调用 | 检查 `CREATE_NO_WINDOW` 那段,别让控制台闪出来 |

---

## 10. 发布前检查清单

```powershell
# 1. 全量测试
python tests\test_table.py
python tests\test_e2e.py
python tests\test_startup.py
python tests\test_menu.py
python tests\test_math.py
python tests\test_math_async.py
python tests\test_resizable_preview.py

# 2. 干净打包
.\build.ps1 -Clean

# 3. 冒烟测试产物(第 6 节清单)

# 4. 部署
.\deploy.ps1
```
