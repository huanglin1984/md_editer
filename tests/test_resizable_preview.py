"""
阅读模式『定宽 + 拖拽调宽』的回归测试 —— offscreen 模式。

背景:
    原来阅读模式把 QTextEdit 直接铺满主窗口,主窗口一拉宽,正文行宽跟着拉宽,
    1920 宽的屏上一行能塞一百多个汉字,阅读体验直接崩掉。
    本文件锁住修复后的行为,防止以后重构时又退回『跟随主窗口』。

覆盖:
  - read_preview 被收进内容列,但仍是同一个 QTextEdit(旧测试依赖 win.read_preview)
  - **核心诉求**:主窗口变宽 / 变窄,用户设定的内容列宽度不变(只裁剪可见部分)
  - 拖拽把手把光标位移 1:1 翻译成宽度变化
  - 宽度夹在 [MIN, MAX] 之间,拖不出离谱值
  - 双击把手恢复默认宽度
  - 拖拽过程中不落盘(每像素 sync 会卡),拖完才写 QSettings
  - 宽度持久化:新实例能读回上次拖出来的值
"""
import os
import sys
import tempfile

# Windows PowerShell 默认 GBK 编码不支持 emoji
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
from PyQt5.QtCore import QCoreApplication, QEvent, QPointF, Qt, QSettings
from PyQt5.QtGui import QMouseEvent

from src import MarkdownEditor
from src.resizable_preview import (
    DEFAULT_CONTENT_WIDTH,
    MAX_CONTENT_WIDTH,
    MIN_CONTENT_WIDTH,
    ResizablePreview,
)

app = QApplication(sys.argv)

# 隔离测试的 QSettings 命名空间 —— 避免污染用户真实配置
TEST_ORG = "md_editor_resizable_test_org"
TEST_APP = "md_editor_resizable_test_app"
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


def pump():
    """跑一轮事件循环,让 resize / layout 真正生效。"""
    QCoreApplication.processEvents()


def drag(handle, from_x, to_x):
    """模拟一次真实的『按下 → 移动 → 释放』鼠标拖拽。"""
    press = QMouseEvent(
        QEvent.MouseButtonPress, QPointF(2, 20), QPointF(from_x, 20),
        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
    )
    handle.mousePressEvent(press)
    move = QMouseEvent(
        QEvent.MouseMove, QPointF(2, 20), QPointF(to_x, 20),
        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
    )
    handle.mouseMoveEvent(move)
    release = QMouseEvent(
        QEvent.MouseButtonRelease, QPointF(2, 20), QPointF(to_x, 20),
        Qt.LeftButton, Qt.NoButton, Qt.NoModifier,
    )
    handle.mouseReleaseEvent(release)
    pump()


win = MarkdownEditor()
win.showNormal()
win.resize(1400, 900)
pump()

column = win.read_column

# ================ 1. 结构:预览被收进内容列 ================
print("--- 1. 结构 ---")
check("存在 read_column 内容列", column is not None)
check("read_preview 是内容列的子控件", win.read_preview.parent() is column)
check("read_preview 仍是可用的 QTextEdit", win.read_preview.toPlainText() is not None)
check("内容列里有拖拽把手", column._handle is not None)
check("把手宽度固定", column._handle.width() > 0)

# ================ 2. 核心诉求:宽度与主窗口解耦 ================
print("--- 2. 宽度与主窗口解耦 ---")
column.set_content_width(900, persist=False)
pump()

win.resize(1900, 900)
pump()
check("主窗口拉宽后设定宽度不变",
      column.content_width() == 900, str(column.content_width()))
check("主窗口拉宽后可见宽度仍是 900",
      column.visible_width() == 900, str(column.visible_width()))

win.resize(700, 900)
pump()
check("主窗口压窄后设定宽度仍不变",
      column.content_width() == 900, str(column.content_width()))
check("主窗口压窄后可见宽度被裁到可用宽度",
      column.visible_width() < 900, str(column.visible_width()))
check("裁剪后仍不小于最小宽度",
      column.visible_width() >= min(MIN_CONTENT_WIDTH, win.width()))

win.resize(1900, 900)
pump()
check("窗口再拉宽,可见宽度恢复到设定宽度",
      column.visible_width() == 900, str(column.visible_width()))

# 内容列始终水平居中
content_x = win.read_preview.x()
container_w = column.width()
content_w = win.read_preview.width()
check("内容列水平居中",
      abs((content_x * 2 + content_w) - container_w) <= 1,
      f"x={content_x} w={content_w} container={container_w}")

# ================ 3. 拖拽调宽(1:1) ================
print("--- 3. 拖拽调宽 ---")
before = column.content_width()
drag(column._handle, 1000, 880)          # 光标向左 120px
after = column.content_width()
check("向左拖 120px → 宽度增加 120px",
      after == before + 120, f"{before} → {after}")

before = column.content_width()
drag(column._handle, 1000, 1120)         # 光标向右 120px
after = column.content_width()
check("向右拖 120px → 宽度减少 120px",
      after == before - 120, f"{before} → {after}")

# ================ 4. 宽度夹紧 ================
print("--- 4. 宽度夹紧 ---")
column.set_content_width(10, persist=False)
check("宽度不会低于下限", column.content_width() == MIN_CONTENT_WIDTH,
      str(column.content_width()))
column.set_content_width(99999, persist=False)
check("宽度不会超过上限", column.content_width() == MAX_CONTENT_WIDTH,
      str(column.content_width()))
column.set_content_width("不是数字", persist=False)
check("非法值回落到默认宽度", column.content_width() == DEFAULT_CONTENT_WIDTH,
      str(column.content_width()))

# ================ 4b. 窄窗口外拖不丢设定值 ================
print("--- 4b. 窄窗口外拖不丢设定值 ---")
win.resize(700, 900)
pump()
column.set_content_width(900, persist=False)
pump()
before = column.content_width()
drag(column._handle, 1000, 900)       # 向左拖 100px = 想变宽(窗口装不下,本来也看不出变化)
check("窗口装不下时外拖不会把设定值改小",
      column.content_width() == before,
      f"{before} → {column.content_width()}")
win.resize(1900, 900)
pump()

# ================ 5. 双击回默认 ================
print("--- 5. 双击回默认 ---")
column.set_content_width(1200, persist=False)
check("先设成 1200", column.content_width() == 1200)
column.reset_content_width()
check("双击把手 → 恢复默认宽度", column.content_width() == DEFAULT_CONTENT_WIDTH,
      str(column.content_width()))

# ================ 6. 持久化 ================
print("--- 6. 持久化 ---")
column.set_content_width(880, persist=False)
fresh = ResizablePreview(org=TEST_ORG, app=TEST_APP)
check("未落盘的宽度不会被新实例读到(拖拽中不写盘)",
      fresh.content_width() == DEFAULT_CONTENT_WIDTH,
      str(fresh.content_width()))

column.set_content_width(880, persist=True)
fresh2 = ResizablePreview(org=TEST_ORG, app=TEST_APP)
check("落盘后新实例能读回宽度", fresh2.content_width() == 880,
      str(fresh2.content_width()))

drag(column._handle, 1000, 940)          # 拖 60px 结束 → 拖完才落盘
stored = ResizablePreview(org=TEST_ORG, app=TEST_APP).content_width()
check("拖拽结束后宽度已落盘", stored == column.content_width(),
      f"{stored} vs {column.content_width()}")

# ================ 7. 收尾:内容列里仍然正常渲染 ================
print("--- 7. 内容列里仍然正常渲染 ---")
# 阅读模式是从磁盘读文件渲染的(不是从编辑器),所以这里造一个真实 .md 文件
fd, sample_md = tempfile.mkstemp(suffix=".md")
os.close(fd)
with open(sample_md, "w", encoding="utf-8") as f:
    f.write("# 定宽预览\n\n正文应该仍然能渲染出来。")
win.open_startup_files([sample_md])
pump()
check("内容列里渲染出文件内容",
      "定宽预览" in win.read_preview.toHtml())
check("内容列里渲染出正文",
      "正文应该仍然能渲染出来" in win.read_preview.toHtml())
os.remove(sample_md)

# 清理测试残留
QSettings(TEST_ORG, TEST_APP).clear()

print(f"\n{'=' * 50}")
print(f"结果: {passed}/{total} 通过")
sys.exit(0 if passed == total else 1)
