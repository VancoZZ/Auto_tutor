# -*- coding: utf-8 -*-
"""本地服务：静态页 + 上传 + 分析进度 + Excel 报告导出。纯标准库。"""
import json, os, re, socket, sys, threading, urllib.parse, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import analyzer
import tree as Tree
from paths import DATA, UI, KNOW, ensure_dirs

STATIC = UI
PORT_START = 8765

FIELDS = ("grade", "student", "wrong", "model")


def parse_multipart(body, boundary):
    fields, files = {}, []
    for chunk in body.split(b"--" + boundary):
        head, sep, data = chunk.partition(b"\r\n\r\n")
        if not sep:
            continue
        if data.endswith(b"\r\n"):
            data = data[:-2]
        text = head.decode("utf-8", "replace")
        fm = re.search(r'filename="([^"]*)"', text)
        nm = re.search(r'name="([^"]*)"', text)
        if fm and fm.group(1):
            files.append((nm.group(1) if nm else "file", fm.group(1), data))
        elif nm:
            fields[nm.group(1)] = data.decode("utf-8", "replace")
    return fields, files


def build_excel(rows):
    """rows: [session dict...] -> xlsx path。"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "逐题层次"
    headers = ["学生", "卷子", "年级", "题号", "页码", "考点", "层次定位（学期›单元›节›题型）",
               "是否错题", "题干摘要", "可练素材（题库文件）", "分析时间"]
    hfill = PatternFill("solid", fgColor="2F5597")
    wfill = PatternFill("solid", fgColor="FFC7CE")
    hfont = Font(bold=True, color="FFFFFF", size=11)
    ws.append(headers)
    for c in ws[1]:
        c.fill = hfill
        c.font = hfont
        c.alignment = Alignment(horizontal="center", vertical="center")
    for sess in rows:
        res = sess.get("result") or sess
        for q in res.get("题目", []):
            entries = q.get("归属") or []
            if not entries:
                ws.append([res.get("学生"), res.get("文件"), res.get("年级"), q.get("题号"),
                           q.get("页"), q.get("考点"), "（未定位到题库结构）",
                           "错题" if q.get("错题") else "",
                           q.get("摘要"), "", res.get("时间")])
                continue
            for j, e in enumerate(entries):
                srcs = "、".join(os.path.basename(s) for s in (e.get("来源") or [])[:3]) if q.get("错题") else ""
                ws.append([res.get("学生"), res.get("文件"), res.get("年级"), q.get("题号"),
                           q.get("页"), q.get("考点"), Tree.path_of(e),
                           ("错题" if q.get("错题") else "") if j == 0 else "",
                           q.get("摘要") if j == 0 else "", srcs, res.get("时间")])
            row_idx0 = ws.max_row - len(entries)
            if q.get("错题"):
                for r in range(row_idx0 + 1, ws.max_row + 1):
                    for c in ws[r]:
                        c.fill = wfill
    widths = [10, 18, 10, 8, 6, 16, 46, 8, 40, 42, 16]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    out = os.path.join(DATA, "错题层次报告.xlsx")
    wb.save(out)
    return out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write("[srv] " + (fmt % args) + "\n")

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path
        if path == "/" or path == "/index.html":
            fp = os.path.join(STATIC, "index.html")
            with open(fp, "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif path == "/api/grades":
            trees = Tree.load_trees()
            status = {}
            for g in Tree.GRADE_ORDER:
                n = len(Tree.flatten_entries(trees, Tree.GRADE_MAP[g]))
                src = Tree.TREE_SOURCE.get(Tree.GRADE_MAP[g][0], "") if Tree.GRADE_MAP[g] else ""
                status[g] = {"条目数": n, "来源": src or ("外部题库：" + Tree.TREE_SOURCE.get(g, "内置树"))}
            cfg = Tree.load_path_cfg()
            self._json({"grades": Tree.GRADE_ORDER, "models": analyzer.VISION_MODELS,
                        "default_model": analyzer.DEFAULT_MODEL,
                        "paths": cfg, "tree_status": status})
        elif path == "/api/status":
            q = urllib.parse.parse_qs(u.query)
            tid = (q.get("id") or [""])[0]
            st = analyzer.TASKS.get(tid)
            if not st:
                self._json({"state": "unknown"})
            else:
                self._json({k: st.get(k) for k in
                            ("id", "state", "progress", "pages", "found", "error", "trace")})
        elif path == "/api/result":
            q = urllib.parse.parse_qs(u.query)
            tid = (q.get("id") or [""])[0]
            st = analyzer.TASKS.get(tid)
            if st and st.get("state") == "done":
                self._json(st["result"])
            elif st and st.get("state") == "error":
                self._json({"state": "error", "error": st["error"]}, 500)
            else:
                self._json({"state": "pending"})
        elif path == "/api/records":
            fp = os.path.join(DATA, "records.json")
            recs = json.load(open(fp, encoding="utf-8")) if os.path.exists(fp) else []
            self._json(recs)
        elif path.startswith("/api/record/"):
            rid = path.rsplit("/", 1)[-1]
            fp = os.path.join(DATA, "records.json")
            recs = json.load(open(fp, encoding="utf-8")) if os.path.exists(fp) else []
            rec = next((r for r in recs if r.get("id") == rid), None)
            if rec:
                self._json(rec["result"] if "result" in rec else rec)
            else:
                self._json({"error": "没有这条分析记录"}, 404)
        elif path.startswith("/result/"):
            fp = os.path.join(STATIC, "result.html")
            with open(fp, "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif path == "/api/report.xlsx":
            self._excel()
        else:
            self._json({"error": "not found"}, 404)

    def _excel(self):
        fp = os.path.join(DATA, "records.json")
        recs = json.load(open(fp, encoding="utf-8")) if os.path.exists(fp) else []
        if not recs:
            self._json({"error": "还没有任何分析记录，先完成一次分析"}, 400)
            return
        out = build_excel(recs)
        with open(out, "rb") as f:
            self._send(200, f.read(),
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       {"Content-Disposition": 'attachment; filename="report.xlsx"'})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/upload":
            self._upload()
        elif u.path == "/api/config":
            ln = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(ln).decode("utf-8"))
            cfg_fp = os.path.join(KNOW, "api_key.txt")
            if body.get("api_key"):
                os.makedirs(os.path.dirname(cfg_fp), exist_ok=True)
                with open(cfg_fp, "w", encoding="utf-8") as f:
                    f.write(body["api_key"].strip())
            if body.get("default_model") in analyzer.VISION_MODELS:
                analyzer.DEFAULT_MODEL = body["default_model"]
                cfg = os.path.join(KNOW, "config.json")
                os.makedirs(os.path.dirname(cfg), exist_ok=True)
                json.dump({"default_model": analyzer.DEFAULT_MODEL}, open(cfg, "w", encoding="utf-8"))
            if "lujiao_root" in body or "zhongkao_dir" in body:
                pc = Tree.load_path_cfg()
                if "lujiao_root" in body:
                    pc["lujiao_root"] = str(body["lujiao_root"]).strip()
                if "zhongkao_dir" in body:
                    pc["zhongkao_dir"] = str(body["zhongkao_dir"]).strip()
                Tree.save_path_cfg(pc)
            self._json({"ok": True})
        elif u.path == "/api/watch":
            ln = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(ln).decode("utf-8"))
            st = analyzer.TASKS.get(body.get("id", ""))
            if st:
                st["watched"] = True
            self._json({"ok": True})
        elif u.path == "/api/open_report_folder":
            try:
                os.makedirs(DATA, exist_ok=True)
                os.startfile(DATA)      # 资源管理器打开报告所在文件夹
                self._json({"ok": True})
            except Exception as e:
                self._json({"error": str(e)}, 500)
        else:
            self._json({"error": "not found"}, 404)

    def _upload(self):
        ctype = self.headers.get("Content-Type", "")
        m = re.search(r'boundary=([^;]+)', ctype)
        if not m:
            self._json({"error": "bad request"}, 400)
            return
        ln = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(ln)
        fields, files = parse_multipart(body, m.group(1).strip('"').encode("ascii"))
        grade = fields.get("grade", "")
        student = fields.get("student", "").strip() or "未署名"
        wrong_raw = fields.get("wrong", "").strip()
        model = fields.get("model") if fields.get("model") in analyzer.VISION_MODELS else analyzer.DEFAULT_MODEL
        if grade not in Tree.GRADE_MAP:
            self._json({"error": "请先选择年级"}, 400)
            return
        wrong = [w for w in re.split(r"[,，、\s;；]+", wrong_raw) if w]
        if not files:
            self._json({"error": "请拖入卷子（PDF 或图片）"}, 400)
            return
        if not wrong:
            self._json({"error": "请填写错题题号"}, 400)
            return
        name, orig, data = files[0]
        ext = os.path.splitext(orig)[1].lower()
        if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bmp"):
            self._json({"error": "仅支持 PDF / 图片文件"}, 400)
            return
        import time as _t
        tid_base = _t.strftime("%Y%m%d-%H%M%S")
        updir = os.path.join(DATA, "uploads", tid_base)
        os.makedirs(updir, exist_ok=True)
        fp = os.path.join(updir, "paper" + ext)
        with open(fp, "wb") as f:
            f.write(data)
        tid = analyzer.start_task(fp, orig, grade, student, wrong, model)
        self._json({"id": tid})


def pick_port(start):
    for p in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError("没有可用端口")


def load_default_model():
    cfg = os.path.join(KNOW, "config.json")
    if os.path.exists(cfg):
        try:
            m = json.load(open(cfg, encoding="utf-8")).get("default_model")
            if m in analyzer.VISION_MODELS:
                analyzer.DEFAULT_MODEL = m
        except Exception:
            pass


def make_server(port):
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    """浏览器模式（开发/兜底）：起服务后打开系统浏览器。"""
    ensure_dirs()
    load_default_model()
    port = pick_port(PORT_START)
    analyzer.BASE_URL = "http://127.0.0.1:%d" % port
    srv = make_server(port)
    url = analyzer.BASE_URL
    print("服务已启动: %s" % url, flush=True)
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
