# -*- coding: utf-8 -*-
"""从一轮复习 word 解析版标题解析 专题->考点->题型 结构（供运行时按配置路径现场解析）。"""
import json, os, re
from docx import Document

CN = "一二三四五六七八九十百"
RE_ZT = re.compile(r"^专题\s*(\d{1,2})\s*([^（(]*)")
RE_KD = re.compile(r"^(考点[" + CN + r"]+)\s*[：:]\s*(.+)$")
RE_TX = re.compile(r"^(题型[" + CN + r"]+)\s*[：:]\s*(.+)$")


def cn_num(s):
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
    kaodian, order, cur = {}, [], None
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


def parse_to(src_dir, out_path):
    """解析 src_dir/解析版/*.docx -> 结构树 dict，并缓存到 out_path。"""
    data = {"学期": "中考复习", "单元": [],
            "说明": "专题 -> 考点 -> 题型（源自一轮复习解析版标题结构）"}
    src = os.path.join(src_dir, "解析版")
    for fn in sorted(os.listdir(src)):
        if not fn.endswith(".docx") or "解析" not in fn:
            continue
        m = RE_ZT.match(fn)
        if not m:
            continue
        no = int(m.group(1))
        kds = parse_docx(os.path.join(src, fn))
        data["单元"].append({
            "单元": "专题%02d" % no, "章名": m.group(2).strip(), "专题数": len(kds),
            "题型数": sum(len(k["题型"]) for k in kds),
            "专题": [{"名称": k["名称"], "考点号": k["序号"], "题型": k["题型"]} for k in kds],
        })
    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        data["来源目录"] = src_dir
        json.dump(data, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return data
