# -*- coding: utf-8 -*-
"""卷子识别管线：渲染页面 -> 视觉模型读题 -> 题库层次归类 -> 结果落盘。"""
import base64, json, os, re, sys, threading, time, traceback
import requests
import pymupdf
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tree as Tree
from paths import DATA

API = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
VISION_MODELS = ["glm-4.6v", "glm-5.3-flash", "glm-4.5v"]
DEFAULT_MODEL = "glm-4.6v"
KEYFILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge", "api_key.txt")

DPI = 150
MAX_SIDE = 2000          # 送模型的图最长边
TASKS = {}               # task_id -> state dict
BASE_URL = None          # 由 server 启动时写入，如 http://127.0.0.1:8765
DESKTOP = False          # 桌面窗口模式（pywebview）时置 True
_LOCK = threading.Lock()

PAGE_PROMPT = (
    "这是一份数学试卷第 %d 页（共 %d 页）的图片。请逐题列出本页出现的所有题目：\n"
    "1. 每题输出: {\"题号\": \"卷面印刷的题号\", \"摘要\": \"≤45字的题干要点（含关键数字与图形描述）\", \"考点\": \"2~6字的考点名词\"}。\n"
    "2. 题号必须原样照抄卷面印刷数字；如果同一题跨页，只在本页出现题干的部分照常列出。\n"
    "3. 选择题选项行不是题；大标题（如 一、选择题）不是题。\n"
    "4. 考点名词用教辅通行说法，例如：科学记数法、垂径定理、切线的判定、二次函数最值、平行线判定。"
    "不要写\"本题\"\"如图\"这类泛词。\n"
    "5. 只输出 JSON 数组，不要任何其他文字。空页输出 []。"
)

DISAMBIG_PROMPT = (
    "下面是数学试卷中的题目（题号+题干摘要+考点判断），以及每题在《%(grade)s》题库结构里的候选归属。"
    "请为每题从候选中选出真正的归属（可多个，最多3个），必要时修正考点判断。\n"
    "输出 JSON 数组: {\"题号\":\"..\",\"题型\":[\"候选ID\",..],\"考点\":\"修正后的考点词\"}，只输出 JSON。\n"
    "注意：候选ID必须逐字照抄。若某题候选为「（无候选）」，就从候选列表末尾的章节清单里选一个最贴近的节名填入 \"节\" 字段。\n"
    "题目列表：\n%(qs)s\n\n候选（ID -> 层次路径）：\n%(cands)s\n\n章节清单（仅兜底用）：\n%(secs)s"
)


def api_key():
    import paths
    p = os.path.join(paths.KNOW, "api_key.txt")
    return open(p, encoding="utf-8").read().strip()


def chat(model, content, max_tokens=6000, timeout=180, retry=2):
    key = api_key()
    for i in range(retry + 1):
        try:
            r = requests.post(API, headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                              json={"model": model, "messages": [{"role": "user", "content": content}],
                                    "temperature": 0.1, "max_tokens": max_tokens}, timeout=timeout)
            if not r.ok:
                if r.status_code == 429:
                    time.sleep(4)
                    continue
                raise RuntimeError("HTTP %s %s" % (r.status_code, r.text[:150]))
            ch = r.json()["choices"][0]
            return ch["message"].get("content") or ""
        except requests.RequestException as e:
            if i == retry:
                raise
            time.sleep(3)
    return ""


def parse_json_array(txt):
    txt = re.sub(r"^```(json)?\s*|\s*```$", "", txt.strip(), flags=re.M)
    m = re.search(r"\[.*\]", txt, re.S)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
        return arr if isinstance(arr, list) else []
    except Exception:
        # 宽松修复：单引号、尾逗号
        s = m.group(0).replace("'", '"').replace(",]", "]").replace(",\n]", "\n]")
        try:
            arr = json.loads(s)
            return arr if isinstance(arr, list) else []
        except Exception:
            return []


def render_pages(path, workdir):
    """PDF -> 页图；图片文件直接规整。返回 [页图路径]。"""
    pages = []
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        doc = pymupdf.open(path)
        for i, page in enumerate(doc):
            pix = page.get_pixmap(dpi=DPI)
            fp = os.path.join(workdir, "p%02d.png" % (i + 1))
            pix.save(fp)
            pages.append(fp)
        doc.close()
    else:
        img = Image.open(path)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        w, h = img.size
        if max(w, h) > MAX_SIDE:
            r = MAX_SIDE / max(w, h)
            img = img.resize((int(w * r), int(h * r)), Image.LANCZOS)
        fp = os.path.join(workdir, "img.png")
        img.save(fp)
        pages.append(fp)
    return pages


def b64img(fp):
    img = Image.open(fp)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    w, h = img.size
    if max(w, h) > MAX_SIDE:
        r = MAX_SIDE / max(w, h)
        img = img.resize((int(w * r), int(h * r)), Image.LANCZOS)
    import io
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def run_task(task_id):
    st = TASKS[task_id]
    try:
        _analyze(st)
    except Exception as e:
        st["state"] = "error"
        st["error"] = str(e)
        st["trace"] = traceback.format_exc()[-1500:]
    finally:
        with _LOCK:
            pass


def _analyze(st):
    model = st["model"]
    trees = Tree.load_trees()
    semesters = Tree.GRADE_MAP[st["grade"]]
    entries = Tree.flatten_entries(trees, semesters)

    st["state"] = "rendering"
    st["progress"] = "渲染卷面…"
    pages = render_pages(st["path"], st["dir"])
    st["pages"] = len(pages)

    # 1) 逐页读题
    questions = []          # {"题号","摘要","考点","页"}
    seen = set()
    for i, fp in enumerate(pages):
        st["state"] = "reading"
        st["progress"] = "视觉识别第 %d/%d 页…" % (i + 1, len(pages))
        content = [
            {"type": "image_url", "image_url": {"url": b64img(fp)}},
            {"type": "text", "text": PAGE_PROMPT % (i + 1, len(pages))},
        ]
        arr = parse_json_array(chat(model, content))
        for q in arr:
            if not isinstance(q, dict):
                continue
            no = str(q.get("题号") or q.get("no") or "").strip()
            if not no:
                continue
            key = (no, i)
            if key in seen:
                continue
            seen.add(key)
            questions.append({
                "题号": no, "页": i + 1,
                "摘要": str(q.get("摘要") or "")[:60],
                "考点": str(q.get("考点") or q.get("考点词") or "").strip(),
            })
        st["found"] = len(questions)

    if not questions:
        st["state"] = "error"
        st["error"] = "未能从卷面识别出任何题目，请换更清晰的图片或更换模型重试"
        return

    # 2) 本地召回候选
    st["progress"] = "对照题库结构定位层次…"
    cand_map = {}
    for q in questions:
        ranked = Tree.classify_candidates(q, entries)
        cand_map[q["题号"] + "@" + str(q["页"])] = ranked

    # 3) 模型裁决（分批，每批 12 题）
    st["state"] = "judging"
    sections = sorted({e["节名"] for e in entries})
    sec_txt = "\n".join("- " + s for s in sections[:400])
    qkeys = list(cand_map.keys())
    final_map = {}
    for bi in range(0, len(qkeys), 12):
        batch = qkeys[bi:bi + 12]
        qs = []
        lines = []
        cands_txt = []
        for k in batch:
            q = next(x for x in questions if x["题号"] + "@" + str(x["页"]) == k)
            qs.append({"题号": q["题号"], "页": q["页"], "摘要": q["摘要"], "考点": q["考点"]})
            ranked = cand_map[k][:8]
            if ranked:
                cands_txt.append("[%s] " % k + "\n  ".join(
                    "%s -> %s" % (Tree.id_of(e), Tree.path_of(e)) for e, s in ranked))
            else:
                cands_txt.append("[%s] （无候选）" % k)
        prompt = DISAMBIG_PROMPT % {"grade": st["grade"], "qs": json.dumps(qs, ensure_ascii=False),
                                    "cands": "\n".join(cands_txt), "secs": sec_txt}
        arr = parse_json_array(chat(model, prompt, max_tokens=16000))
        for a in arr:
            if not isinstance(a, dict):
                continue
            no = str(a.get("题号") or "").strip()
            ids = a.get("题型") or []
            if isinstance(ids, str):
                ids = [ids]
            if no:
                final_map.setdefault(no, []).extend([str(x) for x in ids])
            # 无题型但给了节名的兜底
            sec_name = str(a.get("节") or "").strip()
            if no and not ids and sec_name:
                sec_ents = [e for e in entries if e["节名"] == sec_name]
                final_map.setdefault(no, []).extend(Tree.id_of(e) for e in sec_ents[:4])
        st["progress"] = "层次裁决 %d/%d 题…" % (min(bi + 12, len(qkeys)), len(qkeys))

    # 4) 组装结果（未裁决的用本地候选）
    ent_by_id = {}
    for e in entries:
        ent_by_id.setdefault(Tree.id_of(e), e)

    wrong_set = set(st["wrong"])
    results = []
    for q in questions:
        k = q["题号"]
        ids = [x for x in final_map.get(k, []) if x in ent_by_id]
        if not ids:  # 回退本地候选
            ranked = cand_map.get(k + "@" + str(q["页"]), [])
            ids = [Tree.id_of(e) for e, s in ranked[:3]]
        # 去重保序
        seen2, uids = set(), []
        for x in ids:
            if x not in seen2:
                seen2.add(x)
                uids.append(x)
        is_wrong = k in wrong_set
        rec = {
            "题号": k, "页": q["页"], "摘要": q["摘要"], "考点": q["考点"],
            "错题": is_wrong,
            "归属": [dict(ent_by_id[x], ID=x) for x in uids if x in ent_by_id],
        }
        if not rec["归属"]:
            rec["归属"] = []
        results.append(rec)

    st["state"] = "done"
    st["progress"] = "完成"
    st["result"] = {
        "学生": st["student"], "年级": st["grade"], "模型": model,
        "文件": os.path.basename(st["orig_name"]),
        "错题": st["wrong"],
        "总题数": len(results), "错题数": sum(1 for r in results if r["错题"]),
        "题目": results,
        "时间": time.strftime("%Y-%m-%d %H:%M"),
    }
    _save_record(st, st["result"])
    _open_result_if_unwatched(st)


def _open_result_if_unwatched(st):
    """页面不在观看（已关闭/刷新丢失）时，自动弹出独立结果窗口。"""
    if st.get("watched") or not BASE_URL:
        return
    url = BASE_URL + "/result/" + st["id"]
    try:
        if DESKTOP:
            import webview
            webview.create_window("分析结果 · " + st.get("student", ""), url,
                                  width=1080, height=820)
        else:
            import webbrowser
            webbrowser.open(url)
    except Exception:
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:
            pass


def _save_record(st, result):
    recs_fp = os.path.join(DATA, "records.json")
    recs = []
    if os.path.exists(recs_fp):
        try:
            recs = json.load(open(recs_fp, encoding="utf-8"))
        except Exception:
            recs = []
    recs.append({
        "id": st["id"], "学生": st["student"], "年级": st["grade"],
        "文件": os.path.basename(st["orig_name"]), "错题": st["wrong"],
        "时间": result["时间"], "result": result,
    })
    json.dump(recs, open(recs_fp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def start_task(path, orig_name, grade, student, wrong, model):
    tid = time.strftime("%Y%m%d-%H%M%S") + "-" + os.path.splitext(os.path.basename(path))[0][:16]
    workdir = os.path.join(DATA, "uploads", tid)
    os.makedirs(workdir, exist_ok=True)
    st = {
        "id": tid, "path": path, "orig_name": orig_name, "dir": workdir,
        "grade": grade, "student": student, "wrong": wrong, "model": model,
        "state": "queued", "progress": "排队中…", "found": 0, "pages": 0,
    }
    with _LOCK:
        TASKS[tid] = st
    t = threading.Thread(target=run_task, args=(tid,), daemon=True)
    t.start()
    return tid
