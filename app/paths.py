# -*- coding: utf-8 -*-
"""路径解析：开发态 app/ 布局；打包态 exe 旁布局（knowledge/ui/data 与 exe 同级）。"""
import os, sys

FROZEN = getattr(sys, "frozen", False)

if FROZEN:
    ROOT = os.path.dirname(os.path.abspath(sys.executable))
    HERE = ROOT                       # app 目录 == exe 所在目录
    KNOW = os.path.join(ROOT, "knowledge")
    UI = os.path.join(ROOT, "ui")
    DATA = os.path.join(ROOT, "data")
else:
    HERE = os.path.dirname(os.path.abspath(__file__))
    ROOT = os.path.dirname(HERE)
    KNOW = os.path.join(HERE, "knowledge")
    UI = os.path.join(HERE, "ui")
    DATA = os.path.join(ROOT, "data")


def ensure_dirs():
    os.makedirs(DATA, exist_ok=True)
    os.makedirs(os.path.join(DATA, "uploads"), exist_ok=True)
