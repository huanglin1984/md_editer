"""
Markdown Editor 程序入口
运行方式: python main.py
"""

import sys
import os

# 添加项目目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 在 Windows 上隐藏控制台窗口
if os.name == 'nt':
    import ctypes
    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32
    hWnd = kernel32.GetConsoleWindow()
    if hWnd:
        user32.ShowWindow(hWnd, 0)
        user32.SetWindowPos(hWnd, 0, 0, 0, 0, 0, 0x0080 | 0x0001 | 0x0002)

from md_editor import main

if __name__ == '__main__':
    main()