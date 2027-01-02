"""
公式异步渲染 / 无控制台窗口 / 磁盘缓存的回归测试。

覆盖三个「启动慢 + 任务栏闪 terminal」的修复点:

1. 子进程必须带 CREATE_NO_WINDOW
   —— 否则 latex.exe / dvipng.exe 会各自新建一个控制台,
      连带拉起 conhost.exe,任务栏上就会闪终端图标。

2. 未缓存的公式走后台线程
   —— 命中缓存时直接返回成品(不阻塞 GUI);未命中时先给占位符,
      编译完再回调通知主窗口重渲染。

3. 公式 PNG 落盘缓存
   —— 同一个公式第二次渲染不再调用 latex(省几秒)。

运行: python tests/test_math_async.py
"""
import base64
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from src import math_renderer as mr  # noqa: E402
from src import markdown_parser as mp  # noqa: E402
from src.math_renderer import MathRenderer  # noqa: E402
from src.markdown_parser import markdown_to_html  # noqa: E402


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


class FakeRenderer(MathRenderer):
    """把 latex 编译替换成假的,让测试不依赖真实 TeX 环境。"""

    def __init__(self, cache_dir=""):
        super().__init__(tex_bin_dir="/fake/tex/bin", cache_dir=cache_dir)
        self.calls = []

    def is_available(self):
        return True

    def _compile_to_png_b64(self, formula, mode):
        self.calls.append((formula, mode))
        time.sleep(0.05)          # 模拟几秒级编译
        return base64.b64encode(b"\x89PNG-fake").decode("ascii")


# ================ 1. 子进程无控制台窗口 ================
print("--- 1. CREATE_NO_WINDOW ---", flush=True)

captured = {}


def fake_run(cmd, **kwargs):
    captured.clear()
    captured["cmd"] = cmd
    captured.update(kwargs)

    class _Result:
        returncode = 0
        stdout = ""
        stderr = ""
    return _Result()


real_run = mr.subprocess.run
mr.subprocess.run = fake_run
try:
    r = MathRenderer(tex_bin_dir="/fake/tex/bin")
    r._exe_path = lambda name: f"C:/fake/tex/bin/{name}.exe"
    r._run_exe("latex", ["-interaction=nonstopmode"], cwd=".", timeout=5)
finally:
    mr.subprocess.run = real_run

if os.name == "nt":
    expected = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    check("子进程带 CREATE_NO_WINDOW(不新建控制台 → 任务栏不闪)",
          captured.get("creationflags") == expected,
          f"creationflags={captured.get('creationflags')}")
    check("子进程带 STARTUPINFO + SW_HIDE(双保险)",
          captured.get("startupinfo") is not None)
else:
    check("非 Windows 平台不强制 creationflags(留给系统默认)",
          captured.get("creationflags", 0) == 0)


# ================ 2. 异步渲染 ================
print("--- 2. 异步渲染 ---", flush=True)

r = FakeRenderer()
done = threading.Event()
result = {}


def _cb(html):
    result["html"] = html
    done.set()


placeholder = r.render_async("E = mc^2", "inline", _cb)
check("未缓存时立即返回占位符(不阻塞调用方)",
      "math-pending" in placeholder and "data:image/png" not in placeholder)
check("占位符里保留公式源码", "E = mc^2" in placeholder)

done.wait(5)
check("后台线程完成后回调通知", done.is_set())
final = result.get("html", "")
check("回调拿到的是最终图片 HTML",
      "data:image/png;base64," in final and "math-inline" in final)

# 再来一次:命中内存缓存 -> 直接给成品,不触发回调
cb2_called = []
r.render_async("E = mc^2", "inline", lambda h: cb2_called.append(h))
check("命中缓存时直接返回成品", "data:image/png;base64," in r._cache[("E = mc^2", "inline")])
check("命中缓存时不触发回调(不会自激循环)", cb2_called == [])
check("同一个公式只编译一次", len(r.calls) == 1, f"calls={r.calls}")


# ================ 3. 解析器异步通路 ================
print("--- 3. 解析器异步通路 ---", flush=True)

real_default = mp.get_default_renderer
mp.get_default_renderer = lambda: r
try:
    notified = []
    html = markdown_to_html(
        "行内 $x = 1$ 与块级 $$y = 2$$",
        on_math_ready=lambda h: notified.append(h),
    )
    check("解析器异步模式返回占位符", "math-pending" in html)
    time.sleep(0.4)
    check("解析器异步模式最终回调", len(notified) >= 1)

    html2 = markdown_to_html(
        "行内 $x = 1$ 与块级 $$y = 2$$",
        on_math_ready=lambda h: notified.append(h),
    )
    check("二次渲染直接命中缓存(无占位符)", "math-pending" not in html2)
    check("二次渲染拿到真实图片", "data:image/png;base64," in html2)
finally:
    mp.get_default_renderer = real_default


# ================ 4. 磁盘缓存 ================
print("--- 4. 磁盘缓存 ---", flush=True)

tmp_cache = tempfile.mkdtemp(prefix="md_math_cache_test_")
try:
    rd = FakeRenderer(cache_dir=tmp_cache)
    h1 = rd.render_inline("z = 3")
    check("首次渲染返回图片", "data:image/png;base64," in h1)
    check("首次渲染真的调用了编译", len(rd.calls) == 1)

    files = [f for f in os.listdir(tmp_cache) if f.endswith(".png")]
    check("PNG 已落盘到缓存目录", len(files) == 1, f"files={files}")

    rd.clear_cache()
    h2 = rd.render_inline("z = 3")
    check("清空内存缓存后仍命中磁盘缓存", "data:image/png;base64," in h2)
    check("命中磁盘缓存不再调用 latex", len(rd.calls) == 1, f"calls={rd.calls}")
    check("磁盘缓存返回的图与首次一致", h1 == h2)
finally:
    shutil.rmtree(tmp_cache, ignore_errors=True)


# ================ 5. 引擎不可用时行为不变 ================
print("--- 5. 降级路径不变 ---", flush=True)

r_off = MathRenderer(tex_bin_dir="")
check("引擎不可用时 is_available 为 False", r_off.is_available() is False)
html = r_off.render_inline("E = mc^2")
check("引擎不可用返回 math-error 占位", "math-error" in html)
check("引擎不可用时 render_async 也不排队编译",
      "math-pending" not in r_off.render_async("E = mc^2", "inline", lambda h: None))


# ================ 6. GUI 信号桥 ================
print("--- 6. GUI 信号桥 ---", flush=True)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PyQt5.QtWidgets import QApplication
    from src.main_window import _MathBridge

    app = QApplication.instance() or QApplication([])
    bridge = _MathBridge()
    fired = []
    bridge.ready.connect(lambda: fired.append(1))
    # MathRenderer 的回调约定是 cb(html):桥必须能接住这个参数
    bridge.notify("<img src='data:image/png;base64,xxx'>")
    app.processEvents()
    check("notify(html) 能接住回调参数并触发信号", len(fired) == 1)
except Exception as e:
    check("GUI 信号桥可用", False, str(e))


print(f"\n{'=' * 50}")
print(f"结果: {passed}/{total} 通过")
sys.exit(0 if passed == total else 1)
