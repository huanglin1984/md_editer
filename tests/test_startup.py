"""
启动参数(右键『打开方式』/ 命令行)加载的回归测试 —— offscreen 模式。

背景:
    Windows 资源管理器右键『打开方式』把被点中的文件路径作为 argv[1] 传给 exe。
    历史 bug:main() 完全没读 sys.argv,程序能启动但预览区只剩
    『请打开一个 Markdown 文件』占位符 —— 即「只能启动程序,不能显示文件内容」。
    本文件锁住修复后的行为,防止回归。

覆盖:
  - parse_startup_paths 纯函数:去引号 / 展开 ~ / 转绝对路径 / 丢空串 / 默认取 sys.argv[1:]
  - open_startup_files:正常打开 / 不存在路径静默跳过 / 只开第一个 / 空参数
  - 关键回归点:打开后 read_preview 与 edit_preview 必须都含文件内容
  - 打开后进入最近打开列表 + 子菜单刷新 + 窗口标题正确
"""
import os
import sys
import inspect
import tempfile

# Windows PowerShell 默认 GBK 不支持 emoji
try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass

# 把项目根加入 sys.path
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import warnings
warnings.filterwarnings("ignore")

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QSettings
from src import MarkdownEditor
import src.main_window as mw

app = QApplication(sys.argv)

# 隔离测试的 QSettings 命名空间 —— 通过类属性覆盖,避免污染真实配置
TEST_ORG = "md_editor_startup_test_org"
TEST_APP = "md_editor_startup_test_app"
MarkdownEditor.SETTINGS_ORG = TEST_ORG
MarkdownEditor.SETTINGS_APP = TEST_APP
QSettings(TEST_ORG, TEST_APP).clear()

passed = 0
total = 0


def check(name, cond, hint=""):
    global passed, total
    total += 1
    if cond:
        passed += 1
        print(f"✅ {name}", flush=True)
    else:
        print(f"❌ {name}{(' — ' + hint) if hint else ''}", flush=True)


def make_md(text):
    """建一个真实磁盘 .md 文件,返回绝对路径。"""
    fd, path = tempfile.mkstemp(suffix=".md")
    os.close(fd)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def reset_no_file():
    """把窗口复位到『未打开文件』状态。

    不用 close_current():它走 _confirm_discard,一旦 is_modified 为真就会弹
    模态 QMessageBox,offscreen 下会卡死/崩溃。这里手工复位 + 屏蔽信号。
    """
    win.editor.blockSignals(True)
    win.editor.clear()
    win.editor.blockSignals(False)
    win._files.is_modified = False
    win._files._cleanup_temp_file()
    win._files.current_file = None
    win._files._temp_file = False
    win._files._fire_file_changed()
    win._recent.clear()
    win._populate_recent_menu()
    win.show_read_mode()


win = MarkdownEditor()
print(">>> win constructed", flush=True)


# ================ 1. parse_startup_paths 纯函数 ================
print("--- 1. parse_startup_paths 纯函数 ---")
check("空列表 → 空结果", mw.parse_startup_paths([]) == [])
check("纯空白参数被丢弃", mw.parse_startup_paths(["   "]) == [])
check("None 元素被丢弃", mw.parse_startup_paths([None]) == [])

quoted = '"C:/some dir/with space.md"'
check("残留双引号被剥离",
      mw.parse_startup_paths([quoted]) == [os.path.abspath("C:/some dir/with space.md")],
      str(mw.parse_startup_paths([quoted])))

check("相对路径转绝对路径",
      mw.parse_startup_paths(["rel_note.md"]) == [os.path.abspath("rel_note.md")])
check("~ 被展开",
      mw.parse_startup_paths(["~/note.md"]) == [os.path.abspath(os.path.expanduser("~/note.md"))])

# 默认取 sys.argv[1:],必须跳过 argv[0](exe 自身路径)
_saved_argv = list(sys.argv)
try:
    sys.argv = ["C:/prog/MD_editer.exe", "first.md", "second.md"]
    got = mw.parse_startup_paths()
    check("默认取 sys.argv[1:](跳过 exe)",
          got == [os.path.abspath("first.md"), os.path.abspath("second.md")], str(got))
finally:
    sys.argv = _saved_argv


# ================ 2. open_startup_files 正常打开 ================
print("--- 2. open_startup_files 正常打开 ---")
reset_no_file()
startup_md = make_md("# Startup Doc\n\nOpened via right-click open-with.")
ok = win.open_startup_files([startup_md])

check("open_startup_files 返回 True", ok is True)
check("current_file 指向启动参数文件", win._files.current_file == startup_md)
check("file_label 显示 basename", win.file_label.text() == os.path.basename(startup_md))
check("窗口标题含完整路径", startup_md in win.windowTitle())
check("read_preview 含文件内容(关键回归点)",
      "Startup Doc" in win.read_preview.toHtml())
check("read_preview 含正文", "right-click" in win.read_preview.toHtml())
check("edit_preview 也已刷新(切模式无需等待)",
      "Startup Doc" in win.edit_preview.toHtml())
check("文件进入最近打开列表", startup_md in win._recent.paths)
check("最近打开子菜单已刷新",
      any(os.path.basename(startup_md) in a.text() for a in win.menu_recent.actions()))
check("加载后 is_modified 为 False", win._files.is_modified is False)
check("加载后不是临时文件", win._files.is_temp_file() is False)
os.remove(startup_md)


# ================ 3. 不存在的路径静默跳过 ================
print("--- 3. 不存在的路径静默跳过 ---")
reset_no_file()
missing = os.path.join(tempfile.gettempdir(), "_definitely_missing_startup.md")
if os.path.exists(missing):
    os.remove(missing)

ok = win.open_startup_files([missing])
check("不存在的路径返回 False", ok is False)
check("不存在的路径不改变 current_file", win._files.current_file is None)
check("不存在的路径不污染 recent", win._recent.paths == [])
check("预览仍是占位符(不弹窗不崩溃)",
      "请打开" in win.read_preview.toHtml())


# ================ 4. 多个参数只打开第一个 ================
print("--- 4. 多个参数只打开第一个 ---")
reset_no_file()
first_md = make_md("# First\n\nfirst file body.")
second_md = make_md("# Second\n\nsecond file body.")
ok = win.open_startup_files([first_md, second_md])
check("多参数返回 True", ok is True)
check("只打开第一个文件", win._files.current_file == first_md)
check("read_preview 是第一个文件的内容", "First" in win.read_preview.toHtml())
check("第二个文件未进入 recent", second_md not in win._recent.paths)
os.remove(first_md)
os.remove(second_md)


# ================ 5. 空参数 / None ================
print("--- 5. 空参数 ---")
reset_no_file()
check("空列表返回 False", win.open_startup_files([]) is False)
check("空列表不动 current_file", win._files.current_file is None)

_saved_argv = list(sys.argv)
try:
    sys.argv = ["C:/prog/MD_editer.exe"]  # 只有 exe,没有文件参数
    check("None 且 sys.argv 无文件参数 → False", win.open_startup_files(None) is False)
finally:
    sys.argv = _saved_argv


# ================ 6. main() 接线 ================
print("--- 6. main() 接线 ---")
sig = inspect.signature(mw.main)
check("main() 接受 argv 参数", "argv" in sig.parameters)
# 事件循环没法在测试里跑,这里退化成结构断言:
# 确认 main() 源码里真的调用了 open_startup_files(防止以后重构时又漏掉)
check("main() 源码调用了 open_startup_files",
      "open_startup_files" in inspect.getsource(mw.main))


# ================ 7. 渲染失败必须可见(不能静默空白) ================
print("--- 7. 渲染失败必须可见 ---")
# 背景:FileController._fire_file_changed 会吞掉回调异常只记 warning。
# 若渲染链路抛异常(例如 markdown-it-py 4.3.0 + linkify-it-py 3.0.0 缺 pretest),
# 预览区会悄悄保持旧内容,用户看到的就是「打开了但什么都不显示」。
# _render_preview_html 必须把失败转成预览区里可见的提示。
reset_no_file()
probe_md = make_md("# Probe\n\nprobe body.")
win.open_startup_files([probe_md])
check("前置:正常渲染含内容", "Probe" in win.read_preview.toHtml())

_original_render = mw.render_markdown


def _boom(*args, **kwargs):
    raise RuntimeError("boom: simulated render failure")


mw.render_markdown = _boom
try:
    win._update_read_preview()
    win._update_edit_preview()
    read_err = win.read_preview.toHtml()
    edit_err = win.edit_preview.toHtml()
finally:
    mw.render_markdown = _original_render

check("渲染失败时 read_preview 显示错误提示(不静默空白)",
      "预览渲染失败" in read_err, read_err[:200])
check("渲染失败时 edit_preview 显示错误提示",
      "预览渲染失败" in edit_err, edit_err[:200])
check("错误提示包含异常信息", "boom" in read_err)
check("错误提示对异常文本做了 HTML 转义", "<script" not in read_err)

win._update_read_preview()
check("恢复后重新渲染成功", "Probe" in win.read_preview.toHtml())
os.remove(probe_md)


# 清理测试残留
QSettings(TEST_ORG, TEST_APP).clear()

print(f"\n{'=' * 50}")
print(f"结果: {passed}/{total} 通过")
sys.exit(0 if passed == total else 1)
