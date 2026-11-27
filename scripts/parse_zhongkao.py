# -*- coding: utf-8 -*-
"""解析中考数学一轮复习 word（专题 -> 考点 -> 题型），生成结构树 JSON。"""
import re, json, os, sys
from docx import Document

SRC = r"D:\中考数学题库\结构化2\中考数学一轮复习word\解析版"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge", "中考复习.json")

CN = "一二三四五六七八九十百"
RE_ZT = re.compile(r"^专题\s*(\d{1,2})\s*([^（(]*)")
RE_KD = re.compile(r"^(考点[" + CN + r"]+)\s*[：:]\s*(.+)$")
RE_TX = re.compile(r"^(题型[" + CN + r"]+)\s*[：:]\s*(.+)$")


def cn_num(s):
    """中文序号转数字（十以内组合）。"""
    m = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    if s == "十":
        return 10
    if len(s) == 2 and s[0] == "十":
        return 10 + m.get(s[1], 0)
    if len(s) == 2 and s[1] == "十":
        return m.get(s[0], 0) * 10
    if len(s) == 3 and "十" in s:
        a, b = s.split("十")
        return m.get(a, 1) * 10 + (m.get(b, 0) if b else 0)
    return m.get(s, 0)


def parse_docx(path):
    doc = Document(path)
    kaodian = {}          # key -> {"序号","名称","题型":[...]}
    order = []
    cur = None
    for p in doc.paragraphs:
        t = p.text.strip()
        if not t:
            continue
        mkd = RE_KD.match(t)
        if mkd:
            key = mkd.group(1)
            if key not in kaodian:
                kaodian[key] = {"序号": cn_num(key[2:]), "名称": mkd.group(2).strip(), "题型": []}
                order.append(key)
            cur = kaodian[key]
            continue
        mtx = RE_TX.match(t)
        if mtx and cur is not None:
            name = mtx.group(2).strip()
            if name not in cur["题型"]:
                cur["题型"].append(name)
    return [kaodian[k] for k in order if kaodian[k]["题型"]]


def main():
    files = sorted(os.listdir(SRC))
    data = {"学期": "中考复习", "单元": [], "说明": "专题 -> 考点 -> 题型（源自一轮复习解析版标题结构）"}
    miss = []
    for fn in files:
        if not fn.endswith(".docx") or "解析" not in fn:
            continue
        m = RE_ZT.match(fn)
        if not m:
            miss.append(fn)
            continue
        no = int(m.group(1))
        name = m.group(2).strip()
        kds = parse_docx(os.path.join(SRC, fn))
        data["单元"].append({
            "单元": "专题%02d" % no, "章名": name, "专题数": len(kds),
            "题型数": sum(len(k["题型"]) for k in kds),
            "专题": [{"名称": k["名称"], "考点号": k["序号"], "题型": k["题型"]} for k in kds],
        })
        print("专题%02d %-22s 考点 %2d  题型 %3d" % (no, name, len(kds), sum(len(k["题型"]) for k in kds)))
    if miss:
        print("!! 未匹配文件名:", miss)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    tot = sum(u["题型数"] for u in data["单元"])
    print("合计: 专题 %d, 考点 %d, 题型 %d -> %s" % (len(data["单元"]), sum(u["专题数"] for u in data["单元"]), tot, OUT))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
