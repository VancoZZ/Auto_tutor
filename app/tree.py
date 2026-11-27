# -*- coding: utf-8 -*-
"""结构树装配与考点匹配。

学期口径（五四制）：
  初一上=六年级上册  初一下=六年级下册  初二上=七年级上册  初二下=七年级下册
  初三上=八年级上册  初三下=八年级下册  初四上下=九年级上册+下册  中考复习=一轮复习34专题
层级口径：
  六~九年级：单元(章) > 专题(节) > 题型
  中考复习：专题(章) > 考点(节) > 题型
"""
import json, os, re, unicodedata

from paths import KNOW, HERE


SRC_TREE = r"D:\中考数学题库\结构化3\鲁教版（五四制）初中数学\_结构树_分层作业\鲁教版五四制初中数学_分层作业_题型结构.json"

GRADE_MAP = {
    "初一上": ["六年级上册"],
    "初一下": ["六年级下册"],
    "初二上": ["七年级上册"],
    "初二下": ["七年级下册"],
    "初三上": ["八年级上册"],
    "初三下": ["八年级下册"],
    "初四上下": ["九年级上册", "九年级下册"],
    "中考复习": ["中考复习"],
}

GRADE_ORDER = ["初一上", "初一下", "初二上", "初二下", "初三上", "初三下", "初四上下", "中考复习"]

SYMBOL_MAP = str.maketrans({
    "≌": "全等", "△": "三角形", "√": "根式", "∠": "角", "°": "度",
    "⊙": "圆", "∥": "平行", "⊥": "垂直", "∽": "相似", "～": "相似",
    "：": ":", "，": ",", "；": ";", "（": "(", "）": ")", "．": ".",
})


def _norm(s):
    s = unicodedata.normalize("NFKC", s or "").translate(SYMBOL_MAP).lower()
    s = re.sub(r"\s+", "", s)
    return s


PATH_CFG = os.path.join(KNOW, "paths.json")
DEFAULT_PATHS = {"lujiao_root": r"D:\中考数学题库\结构化3\鲁教版（五四制）初中数学",
                 "zhongkao_dir": r"D:\中考数学题库\结构化2\中考数学一轮复习word"}
TREE_SOURCE = {}          # 学期 -> 数据来源说明（最后一次 load_trees 时更新）


def load_path_cfg():
    cfg = dict(DEFAULT_PATHS)
    if os.path.exists(PATH_CFG):
        try:
            saved = json.load(open(PATH_CFG, encoding="utf-8"))
            if isinstance(saved, dict):
                cfg.update({k: v for k, v in saved.items() if k in DEFAULT_PATHS})
        except Exception:
            pass
    return cfg


def save_path_cfg(cfg):
    os.makedirs(KNOW, exist_ok=True)
    json.dump({k: (cfg.get(k) or "").strip() for k in DEFAULT_PATHS},
              open(PATH_CFG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _lujiao_src_file(root):
    return os.path.join(root, "_结构树_分层作业",
                        "鲁教版五四制初中数学_分层作业_题型结构.json")


def _merge_g9_types(tree_sem, g9_sem):
    """把补齐的九年级题型（按 专题名称 匹配）并入来自外部根目录的树。"""
    if not g9_sem:
        return tree_sem
    by_name = {}
    for u in g9_sem.get("单元", []):
        for t in u.get("专题", []):
            if t.get("题型依据"):
                by_name[t["名称"]] = t
    for u in tree_sem.get("单元", []):
        for t in u.get("专题", []):
            m = by_name.get(t["名称"])
            if m:
                t["题型"] = m.get("题型") or []
                t["题型数"] = m.get("题型数", len(t["题型"]))
                t["题型依据"] = m.get("题型依据") or []
                t["来源"] = m.get("来源") or []
    return tree_sem


def load_trees():
    """返回 {学期: tree_dict}。

    优先级：
      1. 用户配置的题库根目录（paths.json）下的 _结构树_分层作业 JSON（六~八年级；
         九年级用其骨架 + 内置补齐题型合并）
      2. knowledge/ 内置合并树 / 各学期 JSON
      3. 开发机源路径 SRC_TREE（仅本机存在）
    中考复习：内置 JSON 优先；缺失时若配置了中考复习目录则现场解析并缓存。
    """
    trees = {}
    TREE_SOURCE.clear()
    cfg = load_path_cfg()

    # 1) 内置合并树兜底
    merged = os.path.join(KNOW, "鲁教版五四制初中数学_结构树_全.json")
    if os.path.exists(merged):
        try:
            trees = json.load(open(merged, encoding="utf-8"))
        except Exception:
            trees = {}

    # 2) 用户配置的鲁教版根目录（覆盖六~八年级；九年级合并内置题型）
    src_file = _lujiao_src_file(cfg["lujiao_root"]) if cfg["lujiao_root"] else ""
    if src_file and os.path.exists(src_file):
        try:
            src = json.load(open(src_file, encoding="utf-8"))
            g9 = os.path.join(KNOW, "鲁教版五四制初中数学_题型结构.json")
            g9d = json.load(open(g9, encoding="utf-8")) if os.path.exists(g9) else {}
            for k in ["六年级上册", "六年级下册", "七年级上册", "七年级下册",
                      "八年级上册", "八年级下册"]:
                if k in src:
                    trees[k] = src[k]
                    TREE_SOURCE[k] = "外部题库：" + cfg["lujiao_root"]
            for k in ["九年级上册", "九年级下册"]:
                if k in src:
                    trees[k] = _merge_g9_types(src[k], g9d.get(k, {}))
                    TREE_SOURCE[k] = "外部题库骨架 + 内置九年级题型"
        except Exception:
            pass
    else:
        for k in list(trees.keys()):
            if k != "中考复习":
                TREE_SOURCE[k] = "内置树"

    # 3) 中考复习：配置路径有效则优先（带缓存），否则用内置
    zk = os.path.join(KNOW, "中考复习.json")
    zk_cfg_ok = bool(cfg["zhongkao_dir"]) and \
        os.path.isdir(os.path.join(cfg["zhongkao_dir"], "解析版"))
    if zk_cfg_ok:
        cached = None
        if os.path.exists(zk):
            try:
                cached = json.load(open(zk, encoding="utf-8"))
            except Exception:
                cached = None
        if cached and cached.get("来源目录") == cfg["zhongkao_dir"]:
            trees["中考复习"] = cached
            TREE_SOURCE["中考复习"] = "配置题库缓存：" + cfg["zhongkao_dir"]
        else:
            try:
                import zhongkao_parse
                trees["中考复习"] = zhongkao_parse.parse_to(cfg["zhongkao_dir"], zk)
                TREE_SOURCE["中考复习"] = "现场解析：" + cfg["zhongkao_dir"]
            except Exception:
                pass
    elif os.path.exists(zk):
        try:
            trees["中考复习"] = json.load(open(zk, encoding="utf-8"))
        except Exception:
            pass
    if "中考复习" in trees:
        TREE_SOURCE.setdefault("中考复习", "内置树")

    # 4) 开发机源路径兜底（打包环境下不存在则跳过）
    need_src = [k for k in ["六年级上册", "六年级下册", "七年级上册", "七年级下册",
                            "八年级上册", "八年级下册", "九年级上册", "九年级下册"]
                if k not in trees]
    if need_src and os.path.exists(SRC_TREE):
        src = json.load(open(SRC_TREE, encoding="utf-8"))
        for k in need_src:
            if k in src:
                trees[k] = src[k]
                TREE_SOURCE[k] = "本机源路径"
        if "九年级上册" in need_src or "九年级下册" in need_src:
            g9 = os.path.join(KNOW, "鲁教版五四制初中数学_题型结构.json")
            if os.path.exists(g9):
                g9d = json.load(open(g9, encoding="utf-8"))
                if "九年级上册" in need_src:
                    trees["九年级上册"] = g9d.get("九年级上册", trees.get("九年级上册", {}))
                if "九年级下册" in need_src:
                    trees["九年级下册"] = g9d.get("九年级下册", trees.get("九年级下册", {}))
    for k in need_src:
        TREE_SOURCE.setdefault(k, "缺失")
    return trees


def flatten_entries(trees, semesters):
    """把若干学期的树拉平成题型条目列表。

    条目: {"学期","单元号","单元名","节名","题型名","来源":[...]}
    """
    out = []
    for sem in semesters:
        tree = trees.get(sem, {})
        for unit in tree.get("单元", []):
            uno = unit.get("单元", "")
            uname = unit.get("章名") or uno
            if uno and uno not in uname:
                uname = "%s %s" % (uno, uname)
            for t in unit.get("专题", []):
                tname = t.get("名称", "")
                srcs = t.get("来源") or t.get("题型来源") or []
                types = t.get("题型") or []
                for ty in types:
                    out.append({
                        "学期": sem, "单元号": uno, "单元名": uname,
                        "节名": tname, "题型名": ty, "来源": srcs,
                    })
    return out


# ---------- 匹配 ----------

def _ngrams(s, n=(2, 3, 4)):
    out = set()
    for k in n:
        if len(s) >= k:
            for i in range(len(s) - k + 1):
                out.add(s[i:i + k])
    return out


def _digits(s):
    return re.findall(r"\d+(?:\.\d+)*", s)


def score_query(query, entry):
    """考点词/题干摘要 vs 题型条目 的匹配分。"""
    q = _norm(query)
    if not q:
        return 0.0
    tn = _norm(entry["题型名"])
    jn = _norm(entry["节名"])
    un = _norm(entry["单元名"])
    score = 0.0
    # 题型名整串命中
    if len(tn) >= 3 and tn in q:
        score += 10.0
    qg = _ngrams(q)
    tg = _ngrams(tn)
    if qg and tg:
        inter = qg & tg
        idf_like = sum(1.0 / (1 + 0.0) for _ in inter)  # n-gram 命中
        score += 2.2 * len(inter)
        # 题型名开头词组加权
        head = tn[:6]
        if head and head in q:
            score += 2.5
    # 节名命中（定位到节也有价值）
    if len(jn) >= 3:
        jcore = _norm(re.sub(r"^\d+(\.\d+)*\s*", "", entry["节名"]))
        if jcore and jcore in q:
            score += 3.0
        jg = _ngrams(jcore)
        if jg & qg:
            score += 0.8 * len(jg & qg)
    if un and _ngrams(un) & qg:
        score += 0.4
    return score


def match_question(query, entries, topk=6):
    """返回 [(entry, score)] 去重（同题型名只留最高分）。"""
    scored = []
    for e in entries:
        s = score_query(query, e)
        if s > 0:
            scored.append((s, e))
    scored.sort(key=lambda x: -x[0])
    seen, out = set(), []
    for s, e in scored:
        key = (e["学期"], e["节名"], e["题型名"])
        if key in seen:
            continue
        seen.add(key)
        out.append((e, s))
        if len(out) >= topk:
            break
    return out


def classify_candidates(per_q, entries, topk=8):
    """per_q: {"题号","摘要","考点"} -> 候选列表。"""
    cands = {}
    for key in ("考点", "摘要"):
        txt = (per_q.get(key) or "").strip()
        if not txt:
            continue
        for e, s in match_question(txt, entries, topk=topk):
            k = id_of(e)
            if k not in cands or s > cands[k][1]:
                cands[k] = (e, s)
    ranked = sorted(cands.values(), key=lambda x: -x[1])
    return ranked


def id_of(entry):
    return "%s|%s|%s" % (entry["学期"], entry["节名"], entry["题型名"])


def path_of(entry):
    """层次路径文本。"""
    return "%s › %s › %s › %s" % (entry["学期"], entry["单元名"], entry["节名"], entry["题型名"])
