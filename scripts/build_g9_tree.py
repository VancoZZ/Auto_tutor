# -*- coding: utf-8 -*-
"""用智谱文本模型读九年级上下册分层作业 docx 题干，归类题型，填入结构树。

逐小节增量保存（JSON 里已有结果的专题跳过），方便中断续跑与定位问题文件。
"""
import re, json, os, sys, glob, time
import requests
from docx import Document

ROOT = r"D:\中考数学题库\结构化3\鲁教版（五四制）初中数学"
HERE = os.path.dirname(os.path.abspath(__file__))
TREE = os.path.join(HERE, "..", "app" + os.sep + "knowledge", "鲁教版五四制初中数学_题型结构.json")
SRC_TREE = os.path.join(ROOT, "_结构树_分层作业", "鲁教版五四制初中数学_分层作业_题型结构.json")
KEYFILE = os.path.join(HERE, "..", "app" + os.sep + "knowledge", "api_key.txt")

API = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
TEXT_MODEL = "glm-5.3-flash"

HEADING = re.compile(r"^(题型|考点|第.{1,6}单元|[一二三四五六七八九十]+、|参考答案|【|专题\s*\d)")
OPT = re.compile(r"^[A-DＡ-Ｄ]\s*[．.、]\s*\S*$")          # 单选项行
ANS = re.compile(r"【答案】|【解析】|【分析】|【点睛】|【详解】")


def para_text(p_el):
    return "".join((n.text or "") for n in p_el.iter() if n.tag.split("}")[-1] == "t")


def docx_stems(path, max_lines=60):
    """题目区段落文本（含公式对象文字），到答案区截断。"""
    try:
        doc = Document(path)
    except Exception as e:
        print("   !! 打不开 %s : %s" % (os.path.basename(path), e), flush=True)
        return []
    lines = []
    numbered, plain, in_answer = [], [], False
    for p in doc.paragraphs:
        t = re.sub(r"\s+", " ", para_text(p._p)).strip()
        if not t or HEADING.match(t):
            continue
        if ANS.search(t[:8]):
            in_answer = True
        # 题号行优先收集（解析版逐题带【分析】也不断流）
        if re.match(r"^\d{1,3}\s*[．.、]\s*\S", t) and "【答案】" not in t[:14]:
            numbered.append(t[:80])
            continue
        if in_answer or OPT.match(t) or ANS.search(t) or t.startswith("故选"):
            continue
        plain.append(t[:80])
    lines = numbered if len(numbered) >= 8 else plain
    return lines[:max_lines]


def grade_files(grade_dir, sub, sec_no):
    pat = os.path.join(ROOT, grade_dir, sub, "**", "*.docx")
    out = []
    for f in glob.glob(pat, recursive=True):
        fn = os.path.basename(f)
        if "解析" not in fn and "原卷" in fn:
            continue
        base = re.sub(r"^专题\s*", "", fn)
        if base.startswith(sec_no) and (len(sec_no) >= len(base) or not base[len(sec_no)].isdigit()):
            out.append(f)
    return out


def call_llm(key, sec_name, lines, retry=3):
    prompt = (
        "下面是初中数学《%s》一节同步练习里的题干文字（数学公式符号可能有缺字，按上下文理解）。\n"
        "请归纳这一节考察的题型：\n"
        "1. 输出 JSON 数组，每项 {\"题型\": \"题型一 ×××\", \"依据题号\": [\"1\",\"3\"]}。\n"
        "2. 题型名用通行教辅说法（如「求反比例函数的表达式」「由三视图判断几何体」），"
        "不要照抄题干原文，不带书名号或句号。\n"
        "3. 同类题合并；覆盖全部内容，题型数量 4~12 条为宜。\n"
        "只输出 JSON 数组，不要其他文字。\n题干清单（原文件按 1.2.3… 编号，此处按顺序列出）：\n"
        + "\n".join(lines)
    ) % sec_name
    for i in range(retry):
        try:
            r = requests.post(API, headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                              json={"model": TEXT_MODEL, "messages": [{"role": "user", "content": prompt}],
                                    "temperature": 0.2, "max_tokens": 16000}, timeout=240)
            if not r.ok:
                print("   http", r.status_code, r.text[:100], flush=True)
                time.sleep(3)
                continue
            ch = r.json()["choices"][0]
            txt = (ch["message"].get("content") or "").strip()
            txt = re.sub(r"^```(json)?\s*|\s*```$", "", txt, flags=re.M).strip()
            m = re.search(r"\[.*\]", txt, re.S)
            if not m:
                print("   无JSON(finish=%s) 重试" % ch.get("finish_reason"), flush=True)
                time.sleep(2)
                continue
            arr = json.loads(m.group(0))
            ok = [a for a in arr if isinstance(a, dict) and a.get("题型") and "无法" not in a["题型"]]
            if ok:
                return ok
        except Exception as e:
            print("   err", str(e)[:100], flush=True)
            time.sleep(3)
    return []


def main():
    tree = json.load(open(SRC_TREE, encoding="utf-8"))
    key = open(KEYFILE, encoding="utf-8").read().strip()
    # 已完成的进度（增量续跑）
    done = {}
    if os.path.exists(TREE):
        done = json.load(open(TREE, encoding="utf-8"))
    for sem, (gdir, sub) in {"九年级上册": ("九年级数学上册（鲁教版）", "分层作业"),
                             "九年级下册": ("九年级数学下册（鲁教版）", "分层作业")}.items():
        print("==", sem, flush=True)
        done_units = {u["单元"]: u for u in done.get(sem, {}).get("单元", [])}
        for unit in tree[sem]["单元"]:
            du = done_units.get(unit["单元"])
            for t in unit["专题"]:
                if du:
                    dt = next((x for x in du["专题"] if x["名称"] == t["名称"]), None)
                    if dt and dt.get("题型依据"):
                        t.update(dt)
                        continue
                m = re.match(r"^(\d+(?:\.\d+)+)", t["名称"])
                if not m:
                    t["题型"], t["题型数"], t["题型依据"] = [], 0, []
                    continue
                sec = m.group(1)
                files = grade_files(gdir, sub, sec)
                if not files:
                    t["题型"], t["题型数"], t["题型依据"] = [], 0, []
                    print("  %-42s 找不到源docx" % t["名称"], flush=True)
                    continue
                lines = []
                for f in files[:6]:
                    lines += docx_stems(f)
                lines = lines[:60]
                if not lines:
                    t["题型"], t["题型数"], t["题型依据"] = [], 0, []
                    print("  %-42s 源docx无可读题干" % t["名称"], flush=True)
                    continue
                arr = call_llm(key, t["名称"], lines)
                t["题型"] = [a["题型"] for a in arr]
                t["题型数"] = len(arr)
                t["题型依据"] = arr
                t["来源"] = [os.path.relpath(f, ROOT).replace("\\", "/") for f in files[:6]]
                print("  %-42s 题型 %2d (行 %d)" % (t["名称"], len(arr), len(lines)), flush=True)
                # 增量保存
                json.dump(tree, open(TREE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        tree[sem]["统计"]["题型条目数"] = sum(
            len(x.get("题型") or []) for u in tree[sem]["单元"] for x in u["专题"])
    json.dump(tree, open(TREE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("saved ->", TREE, flush=True)


if __name__ == "__main__":
    main()
