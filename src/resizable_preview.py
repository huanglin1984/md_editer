"""
阅读模式预览的『定宽 + 拖拽调宽』容器。

问题:
    原来阅读模式把 QTextEdit 直接铺满主窗口,主窗口一拉宽,正文行宽也跟着拉宽 ——
    1920 宽的屏上一行能塞一百多个汉字,眼睛从行首扫到行尾非常难受,
    这是 Markdown 阅读器最典型的排版问题(也叫『行长失控』)。

方案:
    ResizablePreview 把预览控件装进一个「内容列」:
      - 内容列宽度 content_width 由容器自己维护,**与主窗口宽度解耦**
      - 主窗口变宽 → 两侧留白变大,内容列宽度不变
      - 主窗口变窄到装不下 → 内容列被裁到可用宽度,但**记住用户设的宽度**,
        窗口再变宽就自动恢复(宽度是真的独立于主窗口,不是临时算出来的)
      - 内容列左边缘有一条竖向把手,鼠标按住左右拖即可实时调宽
      - 宽度写 QSettings 持久化,下次启动还是用户拖出来的那个值

为什么不用 QSplitter:
    QSplitter 的分隔条语义是「两栏互相抢空间」,中栏放大时只会往一侧长,
    没法保持内容列居中;而且默认分隔条没有抓手提示,用户不知道那里能拖。
    这里手动画把手:固定贴在内容列左边缘、悬停变双向箭头、双击回默认值,
    交互意图更明确,也不会把已有的 edit 模式分栏行为搅乱。

坐标约定:
    把手在内容列左边缘,按住往左拖 = 变宽、往右拖 = 变窄(与分栏条的手感一致)。
    拖拽过程中内容列始终保持居中,宽度变化量 = 光标横向位移量(1:1),
    唯一的小妥协是:因为重新居中,内容列左边缘只移动位移量的一半,
    把手看起来比光标『慢半拍』,但用户真正在意的『变宽了多少』是精确 1:1 的。
"""

from PyQt5.QtCore import Qt, QSettings, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import QSizePolicy, QWidget


# ================ 内容列宽度约束(像素) ================

# 默认宽度:约 45 个汉字一行,符合中文长文的舒适阅读区间
DEFAULT_CONTENT_WIDTH = 900
# 再窄就没法读了(约 18 个汉字一行)
MIN_CONTENT_WIDTH = 360
# 再宽眼睛就容易串行了
MAX_CONTENT_WIDTH = 1800

# 把手宽度(像素)
HANDLE_WIDTH = 12

# QSettings 中存放宽度的键
WIDTH_SETTINGS_KEY = "read_preview_width"


class DragHandle(QWidget):
    """内容列左边缘的竖向把手(内部实现,不对外承诺 API)。

    职责只有三件事:
      1. 把鼠标按下 / 移动 / 释放翻译成『拖拽位移量』信号
      2. 画出一条竖线 + 三个抓手点,让用户看得出这里能拖
      3. 双击 → 通知容器恢复默认宽度

    为什么用 globalPos() 而不是 event.pos():
        globalPos 是屏幕绝对坐标,拖到容器外面也照样能收到后续 move 事件
        (Qt 按下鼠标时会隐式抓取鼠标),不会在指针滑出把手的一瞬间断掉。
    """

    drag_started = pyqtSignal()
    dragged = pyqtSignal(int)   # 相对按下点的横向位移(px,向左为负)
    drag_finished = pyqtSignal()
    double_clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(HANDLE_WIDTH)
        self.setCursor(Qt.SplitHCursor)
        self.setMouseTracking(True)
        self.setToolTip("拖动调整显示宽度(双击恢复默认宽度)")
        self._origin_x = 0
        self._dragging = False
        self._hover = False

    # ---------- 鼠标事件 ----------

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._origin_x = event.globalPos().x()
            self._dragging = True
            self.drag_started.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self.dragged.emit(event.globalPos().x() - self._origin_x)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._dragging and event.button() == Qt.LeftButton:
            self._dragging = False
            self.drag_finished.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    # ---------- 绘制 ----------

    def enterEvent(self, event):
        """鼠标悬停 —— 把手高亮,提示这里可以拖。"""
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        """画一条竖线 + 三个抓手点(浅灰,和 #fafafa 背景不打架;悬停时加深)。"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        mid = self.width() // 2
        if self._hover or self._dragging:
            line_color, dot_color = QColor(150, 150, 150), QColor(110, 110, 110)
        else:
            line_color, dot_color = QColor(198, 198, 198), QColor(160, 160, 160)

        painter.setPen(QPen(line_color, 1))
        painter.drawLine(mid, 6, mid, max(6, self.height() - 6))

        painter.setPen(Qt.NoPen)
        painter.setBrush(dot_color)
        center = self.height() // 2
        for dy in (-9, 0, 9):
            painter.drawEllipse(mid - 2, center + dy - 2, 4, 4)


class ResizablePreview(QWidget):
    """定宽预览容器 —— 承载内容列 + 拖拽把手。

    用法::

        column = ResizablePreview(org="md_editor", app="md_editor")
        column.set_content(some_qtextedit)      # 把预览控件装进来
        column.content_width_changed.connect(on_width_changed)
    """

    # 宽度变化(拖拽过程中实时发,单位 px)
    content_width_changed = pyqtSignal(int)
    # 拖拽结束(主窗口可以借此恢复状态栏文案)
    drag_finished = pyqtSignal()

    def __init__(
        self,
        parent=None,
        org: str = "md_editor",
        app: str = "md_editor",
        default_width: int = DEFAULT_CONTENT_WIDTH,
        min_width: int = MIN_CONTENT_WIDTH,
        max_width: int = MAX_CONTENT_WIDTH,
    ):
        super().__init__(parent)

        self._settings = QSettings(org, app)
        self._default_width = int(default_width)
        self._min_width = int(min_width)
        self._max_width = int(max_width)

        self._content = None
        self._content_width = self._default_width
        self._drag_base = self._default_width

        self._handle = DragHandle(self)
        self._handle.drag_started.connect(self._on_drag_started)
        self._handle.dragged.connect(self._on_dragged)
        self._handle.drag_finished.connect(self._on_drag_finished)
        self._handle.double_clicked.connect(self.reset_content_width)

        self._load_width()

    # ==================== 公开 API ====================

    def set_content(self, widget):
        """把预览控件装进内容列。

        注意:Qt 的 setParent 会把控件置为隐藏,所以必须显式 show() 一次,
        否则会出现『窗口里预览区空白』的假象。
        """
        if widget is None:
            return
        self._content = widget
        widget.setParent(self)
        widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        widget.show()
        self._layout_content()

    @property
    def content(self):
        """当前承载的预览控件(可能为 None)。"""
        return self._content

    def content_width(self) -> int:
        """用户设定的内容列宽度(与主窗口宽度无关)。"""
        return self._content_width

    def visible_width(self) -> int:
        """当前真正显示出来的宽度(窗口不够宽时会被裁到可用宽度)。"""
        if self._content is None:
            return 0
        return self._content.width()

    def set_content_width(self, width, persist: bool = True):
        """设置内容列宽度。

        Args:
            width: 期望宽度(px),会被夹到 [min_width, max_width]。
            persist: 是否立刻写 QSettings。拖拽过程中传 False,
                     否则每移动一个像素都 sync 一次磁盘,会卡。
        """
        width = self._clamp(width)
        changed = width != self._content_width
        self._content_width = width
        # 即使宽度没变也要重排:窗口可能刚刚变窄,可见宽度需要跟着更新
        self._layout_content()
        if changed:
            self.content_width_changed.emit(width)
        if persist:
            self._save_width()

    def reset_content_width(self):
        """恢复默认宽度(把手双击触发)。"""
        self.set_content_width(self._default_width, persist=True)

    # ==================== 内部实现 ====================

    def _clamp(self, width) -> int:
        """把宽度夹到 [min_width, max_width]。"""
        try:
            width = int(width)
        except (TypeError, ValueError):
            width = self._default_width
        return max(self._min_width, min(width, self._max_width))

    def _available_width(self) -> int:
        """容器当前能放下的最大宽度(主窗口再宽也不会突破它)。"""
        return max(0, self.width())

    def _layout_content(self):
        """按当前宽度摆好内容列 + 把手。

        规则:
          实际显示宽度 = min(用户设定宽度, 容器可用宽度)
          内容列水平居中;把手贴在内容列左边缘(盖在内容之上,画一条细线 + 抓手点)。
        """
        if self._content is None:
            return

        width = max(0, min(self._content_width, self._available_width()))
        height = max(0, self.height())
        x = (self.width() - width) // 2

        self._content.setGeometry(x, 0, width, height)
        self._handle.setGeometry(x, 0, HANDLE_WIDTH, height)
        # 把手必须盖在内容列之上,否则点不到
        self._handle.raise_()

    def resizeEvent(self, event):
        """主窗口尺寸变化 —— 内容列宽度不变,只是重新居中 + 重新裁剪。"""
        super().resizeEvent(event)
        self._layout_content()

    def showEvent(self, event):
        """重新显示时重排一次。

        为什么需要:编辑模式下 read_widget 是隐藏的,主窗口在隐藏期间改大小,
        隐藏状态的控件拿不到 resize 事件;切回阅读模式时必须重排,
        否则内容列会停在上一次的宽度上。
        """
        super().showEvent(event)
        self._layout_content()

    # ---------- 拖拽 ----------

    def _on_drag_started(self):
        """开始拖拽 —— 以『当前看到的宽度』为基准。

        用可见宽度而不是设定宽度做基准:窗口太窄时可见宽度被裁过,
        以裁剪后的值为基准,拖拽才会立刻有肉眼可见的反馈。
        """
        self._drag_base = self.visible_width() or self._content_width

    def _on_dragged(self, delta):
        """拖拽中 —— 宽度变化量 = 光标位移量(1:1)。

        delta 是『光标横向位移』,向左为负。把手贴在内容列**左边缘**,
        往左拖 = 把左边缘往外拉 = 变宽,所以这里取反。

        窗口装不下目标宽度时(窄窗口里往宽拖)有个坑:
            可见宽度已经顶到窗口宽度了,再拖也看不出变化,
            但如果照搬『可见宽度 + 位移』,会把用户原来设好的更大值悄悄改小,
            等窗口再变宽时正文宽度就莫名其妙窄了。
            所以这时保留原来的设定值,只把「更大」的方向算进去。
        """
        target = self._drag_base - delta
        if target <= self._available_width():
            self.set_content_width(target, persist=False)
        else:
            self.set_content_width(
                max(self._content_width, target), persist=False
            )

    def _on_drag_finished(self):
        """拖拽结束 —— 此时才落盘(拖拽过程中每像素写盘会卡)。"""
        self._save_width()
        self.drag_finished.emit()

    # ---------- 持久化 ----------

    def _load_width(self):
        """从 QSettings 读回上次拖出来的宽度(读不到就用默认值)。"""
        raw = self._settings.value(WIDTH_SETTINGS_KEY)
        self._content_width = self._clamp(raw)

    def _save_width(self):
        """把当前宽度写回 QSettings。"""
        self._settings.setValue(WIDTH_SETTINGS_KEY, int(self._content_width))
        self._settings.sync()
