# Auto_tutor

数学卷错题层次定位系统。上传学生卷子（PDF / 图片），自动识别全部题目，定位到题库的
「学期 › 单元 › 节 › 题型」层次，错题高亮并给出可练素材，一键导出 Excel 报告。

界面为 **PySide6 原生桌面窗口**，无浏览器内核、无需显卡。

## 功能

- 学期口径（五四制）：初一上~初三下 → 六年级上册~八年级下册；初四上下 → 九年级上+下册；中考复习 → 34 专题
- 视觉模型（智谱）逐页读题，提取题号 / 摘要 / 考点词
- 本地结构树召回候选 + 模型裁决归属，一题多考点并列展示
- 学生错题号标红，列出题库中对应的可练素材文件
- Excel 报告：学生 / 卷子 / 题号 / 页码 / 考点 / 层次定位 / 是否错题 / 摘要 / 可练素材
- 题库路径可配置，路径无效时自动回退内置结构树

## 题库结构

`app/knowledge/鲁教版五四制初中数学_结构树_全.json`：9 个学期、2314 个题型条目。
六~八年级来自分层作业结构树；九年级题型由模型读分层作业题干归类补齐；中考复习 847 条。

## 快速开始

### 直接运行源码

```bash
pip install requests pymupdf pillow python-docx openpyxl PySide6
python app/qtapp.py
```

### 打包 exe

```bash
python scripts/build_exe.py
```

产物在 `dist/错题定位系统_交付包/`，把整个文件夹拷到任何 Windows 电脑即可运行，
无需安装 Python。构建脚本按约定**不打包 zip**，只更新交付包文件夹。

## 配置

- API Key：在程序窗口「高级设置」里填写，保存在 `app/knowledge/api_key.txt`（已加入 .gitignore，不会上传）
- 题库路径：同一设置面板可配置鲁教版题库根目录与中考复习目录；留空或无效则使用内置结构树
- 默认识别模型：`glm-4.6v`，可选 `glm-5.3-flash`、`glm-4.5v`

## 结构

```
app/
  qtapp.py                 纯 Qt 原生界面（入口）
  analyzer.py              识别管线：渲页 → 视觉读题 → 层次裁决 → 落盘
  tree.py                  结构树加载、路径配置、考点匹配
  zhongkao_parse.py        中考复习结构现场解析
  paths.py                 开发态 / 打包态路径解析
  server.py / desktop.py   历史 Web 与 pywebview 入口（保留兼容）
  ui/                      历史 Web 页面（保留兼容）
  knowledge/               结构树 JSON（API key 不入库）
scripts/
  build_exe.py             PyInstaller 打包
  build_g9_tree.py         九年级题型结构化（重建用）
  parse_zhongkao.py        中考复习解析（重建用）
```

## 许可

MIT
