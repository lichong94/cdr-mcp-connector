# -*- coding: utf-8 -*-
"""CDR 连接器守护进程：无窗口常驻，服务异常退出后 5 秒自动重启"""
import io
import os
import subprocess
import sys
import time

根目录 = os.path.dirname(os.path.abspath(__file__))
日志目录 = os.path.join(根目录, "logs")
os.makedirs(日志目录, exist_ok=True)


def 记(文本):
    行 = time.strftime("[%Y-%m-%d %H:%M:%S] ") + 文本 + "\n"
    with io.open(os.path.join(日志目录, "guard.log"), "a", encoding="utf-8") as f:
        f.write(行)


if __name__ == "__main__":
    记("守护启动，解释器 %s" % sys.executable)
    while True:
        输出 = io.open(os.path.join(日志目录, "server.out.log"), "a", encoding="utf-8", errors="replace")
        进程 = subprocess.Popen(
            [sys.executable, os.path.join(根目录, "server.py")],
            cwd=根目录,
            stdout=输出,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        记("服务进程已拉起，PID %s" % 进程.pid)
        进程.wait()
        记("服务进程退出，退出码 %s，5 秒后重启" % 进程.returncode)
        输出.close()
        time.sleep(5)
