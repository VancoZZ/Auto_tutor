# -*- coding: utf-8 -*-
"""打包：PyInstaller onedir -> 装配交付包（纯 Qt 界面，无浏览器内核）。

用法: python scripts/build_exe.py    (构建+装配；按用户要求不再打 zip)
"""
import os, shutil, subprocess, sys, time as _t

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable
NAME = "错题定位系统"
DIST = os.path.join(ROOT, "dist")
PKG = os.path.join(DIST, NAME)          # onedir 输出目录
BUNDLE = os.path.join(DIST, NAME + "_交付包")
ZIP = os.path.join(DIST, NAME + ".zip")


def build():
    excludes = [
        "torch", "bitsandbytes", "llvmlite", "numba", "cv2", "imageio_ffmpeg",
        "pyarrow", "av", "scipy", "transformers", "botocore", "boto3", "sklearn",
        "pandas", "matplotlib", "IPython", "jupyter", " tornado", "zhipuai",
        "PyQt5", "PySide2", "tkinter", "numpy", "coqui", "TTS", "librosa",
    ]
    # 沙箱禁止删除旧构建产物：把旧工作目录与旧 onedir 改名挪开，PyInstaller 即可全新构建
    sfx = "_stale_" + _t.strftime("%H%M%S")
    old_work = os.path.join(ROOT, "build", NAME)
    if os.path.exists(old_work):
        os.rename(old_work, old_work + sfx)
    old_dist = os.path.join(DIST, NAME)
    if os.path.exists(old_dist):
        os.rename(old_dist, old_dist + sfx)
    cmd = [PY, "-m", "PyInstaller", "--noconfirm",
           "--onedir", "--name", NAME,
           "--distpath", DIST, "--workpath", os.path.join(ROOT, "build"),
           "--specpath", ROOT,
           "--collect-all", "PySide6"]
    for e in excludes:
        cmd += ["--exclude-module", e.strip()]
    cmd.append(os.path.join(ROOT, "app", "qtapp.py"))
    subprocess.run(cmd, cwd=ROOT, check=True)


def assemble():
    if os.path.exists(BUNDLE):
        os.rename(BUNDLE, BUNDLE + "_stale_" + _t.strftime("%H%M%S"))
    os.makedirs(BUNDLE)
    # exe 与 _internal
    for item in os.listdir(PKG):
        src = os.path.join(PKG, item)
        dst = os.path.join(BUNDLE, item)
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
    # knowledge / ui 与 exe 同级（可编辑）
    shutil.copytree(os.path.join(ROOT, "app", "knowledge"),
                    os.path.join(BUNDLE, "knowledge"))
    shutil.copytree(os.path.join(ROOT, "app", "ui"),
                    os.path.join(BUNDLE, "ui"))
    # 启动脚本：内容 GBK 编码（cmd 按 GBK 读），避免中文乱码
    bat = os.path.join(BUNDLE, "启动错题定位系统.bat")
    with open(bat, "w", encoding="gbk") as f:
        f.write("@echo off\r\n"
                "cd /d %~dp0\r\n"
                "start \"\" \"%~dp0{}.exe\"\r\n".format(NAME))
    # 使用说明（UTF-8 BOM，记事本兼容）
    with open(os.path.join(BUNDLE, "使用说明.txt"), "w", encoding="utf-8-sig") as f:
        f.write(README)


def make_zip():
    if os.path.exists(ZIP):
        os.remove(ZIP)
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for base, _, files in os.walk(BUNDLE):
            for fn in files:
                fp = os.path.join(base, fn)
                z.write(fp, os.path.relpath(fp, BUNDLE))


README = """错题层次定位系统 —— 使用说明
================================

一、启动
  双击「启动错题定位系统.bat」（或直接双击 错题定位系统.exe），
  弹出独立的程序窗口（原生桌面应用，不依赖浏览器、不需要显卡、不需要联网加载界面）。
  关闭程序窗口即退出。

二、分析一份卷子
  1. 选择学生年级（按学校进度教材的学期选，与当前学期无关）：
     初一上/初一下/初二上/初二下/初三上/初三下/初四上下/中考复习。
  2. 填学生姓名。
  3. 填错题题号（逗号或空格隔开，按卷面印刷的题号）。
  4. 把卷子（PDF 或图片）拖进虚线框（或点击选择文件）。
  5. 点「开始分析试卷」，等待进度条走完（整卷约 1~3 分钟，取决于页数）。
  6. 结果直接显示在窗口里（自动滚动并高亮）；如果窗口中途被关掉，
     分析完会自动再弹一个结果窗口，任务不会丢。
  7. 表格列出每道题的题库层次定位（学期›单元›节›题型），红行是错题，
     错题还会列出题库里对应的可练素材文件。

三、Excel 报告
  点「一键生成 Excel 报告」，导出全部学生、全部卷子的逐题记录：
  学生 / 卷子 / 题号 / 考点 / 层次定位 / 是否错题 / 可练素材，
  报告生成后会自动弹出所在文件夹；也可随时点「打开报告文件夹」。
  数据保存在 data/records.json，可随时补导。

四、设置
  页面底部「高级设置」可配置：
  · 题库根目录（鲁教版五四制，八个学期共用）：填本机题库根目录后，六个年级的
    结构树直接读该目录下 _结构树_分层作业 里的结构 JSON；路径无效时自动退回
    系统内置题库，不会报错中断。初四上下 = 外部骨架 + 内置九年级题型。
  · 中考复习题库目录：应含「解析版」子文件夹。内置缓存缺失或目录更换时，
    会从解析版 docx 现场解析结构（约 2 分钟，仅一次）并缓存，之后秒读。
  · 智谱 API Key 与默认识别模型（默认 glm-4.6v）。
  配置保存在 knowledge\paths.json / api_key.txt / config.json。打开设置页可见
  各学期题库条目数与数据来源，绿色数字 = 可用。

五、常见问题
  · 识别不出题：换更清晰的扫描件/照片，或在设置里换模型重试。
  · 换电脑使用：整个文件夹一起拷贝即可，无需安装 Python。
  · 需要联网（调用智谱视觉模型），本机无需其他依赖。
  · 极少数老系统若提示无法显示窗口，程序会自动退回浏览器模式，不影响使用。
"""

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    build()
    assemble()
    print("完成 ->", BUNDLE)
