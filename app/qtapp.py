# -*- coding: utf-8 -*-
"""纯 Qt Widgets 桌面界面——不依赖浏览器内核/显卡，直接在 exe 里显示。

复用 analyzer 的分析流程与 tree 的题库匹配；不用 HTTP 服务。
"""
import os, sys, json, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tree as Tree
import analyzer
from paths import DATA, KNOW, ensure_dirs

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QComboBox, QLineEdit, QPushButton, QProgressBar, QTableWidget,
    QTableWidgetItem, QFileDialog, QGroupBox, QListWidget, QMessageBox, QAbstractItemView,
)
from PySide6.QtCore import Qt, QTimer, QThread, Signal, QObject

GRADES = Tree.GRADE_ORDER
GRADE_NAMES = {
    "初一上": "初一上（六年级上册）", "初一下": "初一下（六年级下册）",
    "初二上": "初二上（七年级上册）", "初二下": "初二下（七年级下册）",
    "初三上": "初三上（八年级上册）", "初三下": "初三下（八年级下册）",
    "初四上下": "初四上下（九年级上+下册）", "中考复习": "中考复习（34专题）",
}


class Log(object):
    def __init__(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.f = open(path, "a", encoding="utf-8", buffering=1)

    def write(self, s):
        try:
            self.f.write(s)
        except Exception:
            pass
        try:
            sys.__stdout__.write(s)
        except Exception:
            pass

    def flush(self):
        try:
            self.f.flush()
        except Exception:
            pass


class App(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("数学卷错题层次定位")
        self.resize(1120, 800)
        self.file = None
        self.task_id = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.build_ui()
        self.load_records()

    # ---------- UI ----------
    def build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)

        v.addWidget(QLabel("<h2>数学卷错题层次定位</h2>"))

        form = QFormLayout()
        self.cb_grade = QComboBox()
        for g in GRADES:
            self.cb_grade.addItem(GRADE_NAMES.get(g, g), g)
        self.ed_name = QLineEdit()
        self.ed_name.setPlaceholderText("如：周钰清")
        self.ed_wrong = QLineEdit()
        self.ed_wrong.setPlaceholderText("如：3,7,15（按卷面印刷题号）")
        self.cb_model = QComboBox()
        for m in analyzer.VISION_MODELS:
            self.cb_model.addItem(m)
        self.cb_model.setCurrentText(analyzer.DEFAULT_MODEL)
        form.addRow("年级：", self.cb_grade)
        form.addRow("姓名：", self.ed_name)
        form.addRow("错题题号：", self.ed_wrong)
        form.addRow("识别模型：", self.cb_model)
        v.addLayout(form)

        hf = QHBoxLayout()
        self.lb_file = QLabel("尚未选择卷子（支持 PDF / 图片，可拖入窗口）")
        btn_file = QPushButton("选择卷子…")
        btn_file.clicked.connect(self.choose_file)
        hf.addWidget(self.lb_file, 1)
        hf.addWidget(btn_file)
        v.addLayout(hf)
        self.setAcceptDrops(True)

        hb = QHBoxLayout()
        self.btn_go = QPushButton("开始分析试卷")
        self.btn_go.clicked.connect(self.start)
        btn_clear = QPushButton("清空")
        btn_clear.clicked.connect(self.clear)
        hb.addWidget(self.btn_go)
        hb.addWidget(btn_clear)
        hb.addStretch(1)
        v.addLayout(hb)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.lb_status = QLabel("")
        v.addWidget(self.progress)
        v.addWidget(self.lb_status)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["题号", "页", "考点", "层次定位（学期›单元›节›题型）", "题干摘要"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        v.addWidget(self.table, 1)

        hr = QHBoxLayout()
        btn_excel = QPushButton("一键生成 Excel 报告")
        btn_excel.clicked.connect(self.export_excel)
        btn_open = QPushButton("打开报告文件夹")
        btn_open.clicked.connect(self.open_folder)
        self.lb_reccount = QLabel("")
        hr.addWidget(btn_excel)
        hr.addWidget(btn_open)
        hr.addWidget(self.lb_reccount)
        hr.addStretch(1)
        v.addLayout(hr)

        gb = QGroupBox("高级设置（题库路径 / API Key / 默认模型）")
        gb.setCheckable(True)
        gb.setChecked(False)
        gv = QVBoxLayout(gb)
        fg = QFormLayout()
        self.ed_root = QLineEdit()
        self.ed_zk = QLineEdit()
        self.ed_key = QLineEdit()
        self.ed_key.setPlaceholderText("留空则不修改")
        self.cb_def = QComboBox()
        for m in analyzer.VISION_MODELS:
            self.cb_def.addItem(m)
        fg.addRow("鲁教版题库根目录：", self.ed_root)
        fg.addRow("中考复习目录：", self.ed_zk)
        fg.addRow("智谱 API Key：", self.ed_key)
        fg.addRow("默认模型：", self.cb_def)
        gv.addLayout(fg)
        self.lb_tree = QLabel("")
        gv.addWidget(self.lb_tree)
        btn_save = QPushButton("保存设置")
        btn_save.clicked.connect(self.save_cfg)
        gv.addWidget(btn_save)
        v.addWidget(gb)
        self.load_cfg()

    # ---------- 文件 ----------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            if os.path.isfile(p) and os.path.splitext(p)[1].lower() in (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                self.file = p
                self.lb_file.setText(os.path.basename(p))
                break

    def choose_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "选择卷子", "", "卷子 (*.pdf *.png *.jpg *.jpeg *.webp *.bmp)")
        if p:
            self.file = p
            self.lb_file.setText(os.path.basename(p))

    # ---------- 分析 ----------
    def start(self):
        if not self.file:
            QMessageBox.warning(self, "提示", "请先选择卷子文件")
            return
        wrong = [w for w in __import__("re").split(r"[,，、\s;；]+", self.ed_wrong.text().strip()) if w]
        if not wrong:
            QMessageBox.warning(self, "提示", "请填写错题题号")
            return
        model = self.cb_model.currentText()
        grade = self.cb_grade.currentData()
        try:
            self.task_id = analyzer.start_task(self.file, os.path.basename(self.file), grade,
                                               self.ed_name.text().strip() or "未署名", wrong, model)
        except Exception as e:
            QMessageBox.critical(self, "错误", str(e))
            return
        self.btn_go.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setValue(3)
        self.lb_status.setText("已开始分析…")
        self.table.setRowCount(0)
        self.timer.start(1200)

    def poll(self):
        st = analyzer.TASKS.get(self.task_id)
        if not st:
            return
        state = st.get("state")
        prog = {"queued": 5, "rendering": 12, "reading": 45, "judging": 75, "done": 100}
        self.progress.setValue(prog.get(state, 10))
        self.lb_status.setText(st.get("progress") or state)
        if state == "error":
            self.timer.stop()
            self.btn_go.setEnabled(True)
            QMessageBox.critical(self, "分析失败", st.get("error") or "未知错误")
        elif state == "done":
            self.timer.stop()
            self.btn_go.setEnabled(True)
            self.progress.setVisible(False)
            self.show_result(st["result"])
            self.load_records()

    def show_result(self, res):
        qs = res.get("题目", [])
        self.table.setRowCount(len(qs))
        for i, q in enumerate(qs):
            paths = "\n".join(Tree.path_of(e) for e in (q.get("归属") or [])) or "未定位到题库结构"
            vals = [q.get("题号"), str(q.get("页")), q.get("考点"), paths, q.get("摘要")]
            for j, val in enumerate(vals):
                item = QTableWidgetItem(str(val or ""))
                item.setToolTip(str(val or ""))
                self.table.setItem(i, j, item)
            if q.get("错题"):
                for j in range(5):
                    self.table.item(i, j).setBackground(Qt.red)
                    self.table.item(i, j).setForeground(Qt.white)
        self.table.resizeRowsToContents()

    def clear(self):
        self.file = None
        self.lb_file.setText("尚未选择卷子（支持 PDF / 图片，可拖入窗口）")
        self.table.setRowCount(0)
        self.lb_status.setText("")

    # ---------- 设置 / 报告 ----------
    def load_cfg(self):
        cfg = Tree.load_path_cfg()
        self.ed_root.setText(cfg.get("lujiao_root", ""))
        self.ed_zk.setText(cfg.get("zhongkao_dir", ""))
        trees = Tree.load_trees()
        parts = []
        for g in GRADES:
            n = len(Tree.flatten_entries(trees, Tree.GRADE_MAP[g]))
            parts.append("%s:%d" % (g, n))
        self.lb_tree.setText("题库条目数　" + "　".join(parts))

    def save_cfg(self):
        cfg = {"lujiao_root": self.ed_root.text().strip(), "zhongkao_dir": self.ed_zk.text().strip()}
        Tree.save_path_cfg(cfg)
        if self.ed_key.text().strip():
            os.makedirs(KNOW, exist_ok=True)
            with open(os.path.join(KNOW, "api_key.txt"), "w", encoding="utf-8") as f:
                f.write(self.ed_key.text().strip())
        analyzer.DEFAULT_MODEL = self.cb_def.currentText()
        with open(os.path.join(KNOW, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"default_model": analyzer.DEFAULT_MODEL}, f)
        QMessageBox.information(self, "已保存", "设置已保存并生效")
        self.load_cfg()

    def load_records(self):
        fp = os.path.join(DATA, "records.json")
        recs = json.load(open(fp, encoding="utf-8")) if os.path.exists(fp) else []
        self.lb_reccount.setText("共 %d 份记录" % len(recs))

    def export_excel(self):
        try:
            import server
            recs = json.load(open(os.path.join(DATA, "records.json"), encoding="utf-8"))
            if not recs:
                QMessageBox.warning(self, "提示", "还没有任何分析记录")
                return
            server.build_excel(recs)
            self.open_folder()
        except Exception as e:
            QMessageBox.critical(self, "导出失败", str(e))

    def open_folder(self):
        try:
            os.makedirs(DATA, exist_ok=True)
            os.startfile(DATA)
        except Exception as e:
            QMessageBox.warning(self, "提示", str(e))


def main():
    ensure_dirs()
    sys.stdout = Log(os.path.join(DATA, "app.log"))
    sys.stderr = sys.stdout
    app = QApplication([])
    app.setStyle("Fusion")
    w = App()
    w.show()
    print("== Qt 原生界面已启动", flush=True)
    app.exec()


if __name__ == "__main__":
    main()
