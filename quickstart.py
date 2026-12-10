# -*- coding: utf-8 -*-
"""Redis 聊天室一键启动脚本。

双击桌面快捷方式即可：启动 Flask 服务 + 自动打开浏览器。
关闭弹出的控制台窗口（或按 Ctrl+C）即停止服务。
"""
import ctypes
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser

PORT = 5000
URL = "http://127.0.0.1:%d/login" % PORT
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

# 设置控制台标题，方便辨识
try:
    ctypes.windll.kernel32.SetConsoleTitleW("Redis 聊天室服务 - 关闭窗口即停止")
except Exception:
    pass


def port_open(host="127.0.0.1", port=PORT, timeout=0.4):
    """检测服务端口是否已有进程监听。"""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def wait_then_open_browser():
    """等服务真正就绪后再打开浏览器，避免出现"无法连接"。"""
    for _ in range(40):  # 最多等 20 秒
        if port_open():
            webbrowser.open(URL)
            print("[OK] 浏览器已打开: " + URL, flush=True)
            return
        time.sleep(0.5)
    print("[WARN] 服务启动超时，请手动访问 " + URL, flush=True)


def main():
    print("=" * 58)
    print("  Redis 聊天室 - 快捷启动")
    print("=" * 58, flush=True)

    if port_open():
        print("[INFO] 服务已在运行，直接打开浏览器。", flush=True)
        webbrowser.open(URL)
        time.sleep(2)
        return

    print("[1/2] 正在启动 Flask 服务（端口 %d）..." % PORT, flush=True)
    threading.Thread(target=wait_then_open_browser, daemon=True).start()
    print("[2/2] 服务就绪后会自动打开浏览器。", flush=True)
    print("-" * 58)
    print("保持此窗口开启；关闭窗口或按 Ctrl+C 即停止服务。")
    print("-" * 58, flush=True)

    try:
        subprocess.run([PY, "-m", "src.app"], cwd=BASE_DIR, check=False)
    except KeyboardInterrupt:
        print("\n服务已停止。")


if __name__ == "__main__":
    main()
