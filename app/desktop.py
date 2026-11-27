# -*- coding: utf-8 -*-
"""桌面模式入口：原生窗口（pywebview / WebView2），不再打开浏览器。

稳健性三件套：
  1. 后台服务 + WebView2 均有日志落到 data/app.log，白屏可查原因；
  2. 等服务端口真正可连之后才创建窗口（避免窗口先于服务加载出白屏）；
  3. WebView2 强制不走系统代理（--no-proxy-server），防止本机请求被代理拦截。
失败兜底：桌面窗口不可用时自动回退浏览器模式。
"""
import os, sys, socket, time, threading, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import server as srvmod
import analyzer


class _Tee(object):
    """同时写控制台与日志文件（打包环境 print 缓冲也不丢）。"""

    def __init__(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.file = open(path, "a", encoding="utf-8", buffering=1)
        try:
            self.console = sys.stdout or sys.stderr
        except Exception:
            self.console = None

    def write(self, s):
        try:
            self.file.write(s)
        except Exception:
            pass
        if self.console:
            try:
                self.console.write(s)
            except Exception:
                pass

    def flush(self):
        try:
            self.file.flush()
        except Exception:
            pass


def wait_port(port, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def main():
    srvmod.ensure_dirs()
    srvmod.load_default_model()
    log_path = os.path.join(srvmod.DATA, "app.log")
    sys.stdout = _Tee(log_path)
    sys.stderr = sys.stdout

    port = srvmod.pick_port(srvmod.PORT_START)
    analyzer.BASE_URL = "http://127.0.0.1:%d" % port
    analyzer.DESKTOP = True
    srv = srvmod.make_server(port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print("== 启动 %s（桌面窗口模式）" % analyzer.BASE_URL, flush=True)

    if not wait_port(port):
        print("!! 服务端口未就绪，回退浏览器模式", flush=True)
        srvmod.main()
        return

    # WebView2：不走系统代理（防止 127.0.0.1 被代理拦截成白屏），数据目录放本文件夹
    args = "--no-proxy-server --disable-gpu"     # 软件渲染兜底：部分显卡 WebView2 硬件渲染会白屏
    if os.environ.get("WV_DEBUG"):          # 设 WV_DEBUG=1 可用 9222 端口远程排查窗口
        args += " --remote-debugging-port=9222"
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = args
    os.environ["WEBVIEW2_USER_DATA_FOLDER"] = os.path.join(srvmod.DATA, "webview2")

    try:
        import webview
        webview.create_window(
            "数学卷错题层次定位",
            analyzer.BASE_URL,
            width=1120, height=880, min_size=(900, 640),
        )
        webview.start()          # 阻塞直到窗口关闭
        print("== 主窗口已关闭，退出", flush=True)
    except Exception:
        traceback.print_exc()
        print("!! 桌面窗口不可用，回退浏览器模式", flush=True)
        try:
            import webbrowser
            webbrowser.open(analyzer.BASE_URL)
        except Exception:
            pass
        srv.serve_forever()


if __name__ == "__main__":
    main()
