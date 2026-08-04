# IELTS 真题结构化整理项目

本项目用于把本地剑桥 IELTS 真题 PDF 转成可检索、可复核、可继续扩展的结构化资料。目前已经完成两类产品：

1. 剑桥 IELTS 10-20 听力题型/场景分类树
2. 剑桥 IELTS 20 口语题库、主题树、素材树和素材清单

原始 PDF 不会被修改；所有生成物都写入 `artifacts/`。

## 目录结构

```text
.
├─ 剑10真题.pdf ... 剑20真题.pdf
├─ ielts_tree_pipeline/
│  ├─ src/ielts_tree_pipeline/
│  │  ├─ cli.py
│  │  └─ build_listening_tree.py
│  ├─ config/
│  ├─ schemas/
│  ├─ sql/
│  └─ tests/
└─ artifacts/
   ├─ listening_tree_10_20/
   ├─ cambridge20_speaking_tree/
   └─ ocr_work/
```

## 已输出的产品

### 1. 剑10-20听力分类树

输出目录：

```text
artifacts/listening_tree_10_20/
```

核心文件：

| 文件 | 用途 |
|---|---|
| `listening_tree.md` | 最适合直接阅读的报告，包含统计、Mermaid 树状图和所有叶节点出处 |
| `listening_tree.mmd` | 独立 Mermaid 图代码，可复制到 Mermaid Live Editor、Markdown 编辑器或文档系统中渲染 |
| `listening_items.csv` | 结构化明细表，每行是一个 Listening Part |
| `listening_tree.json` | 程序可读的树结构 |
| `listening_tree.yaml` | 人工可读的树结构 |
| `review_items.csv` | 低置信分类复核项 |

当前统计：

```text
剑10-20 共 11 本
每本 4 套 Test
每套 4 个 Listening Part
总计 176 个 Listening Part
缺失项 0
```

树的层级为：

```text
Cambridge IELTS 10-20 Listening
└─ 一级场景分类
   └─ 二级场景分类
      └─ 题型
         └─ 叶节点：主题 + 出处
```

叶节点出处格式：

```text
Cambridge 20 Test 1 Part 3 Q21-30 p.15,16
```

### 2. 剑20口语素材树

输出目录：

```text
artifacts/cambridge20_speaking_tree/
```

核心文件：

| 文件 | 用途 |
|---|---|
| `reports/cambridge20_speaking_materials.md` | 剑20口语素材清单，适合教研和备课直接阅读 |
| `reports/cambridge20_speaking_materials.csv` | 口语素材结构化表 |
| `data/canonical_questions.csv` | 规范化口语题目 |
| `data/question_variants.csv` | 原始题面变体和出处 |
| `taxonomy/topic_tree.json` | 口语主题树 |
| `taxonomy/material_tree.json` | 口语素材树 |
| `data/question_material_edges.csv` | 题目到素材的关联 |
| `ielts_speaking_tree.db` | SQLite 数据库 |
| `review/review_queue.csv` | 需要人工复核的项目 |

当前统计：

```text
剑20 Speaking 页：4 页
口语题目：41 条
口语素材：18 个
```

核心素材包括：

```text
film/play again with friends
changed plan
satisfying work or study
long news discussion
walking routine
fruit habit
museum visit
personal qualities and leadership
job satisfaction
news consumption
public discussion programmes
```

## 环境准备

推荐 Python 3.11。

在 PowerShell 中进入项目根目录：

```powershell
cd E:\xhs\RealExerciseIELTS_Speaking
$env:PYTHONPATH=".\ielts_tree_pipeline\src"
```

安装基础依赖：

```powershell
python -m pip install PyMuPDF PyYAML
```

如果需要重跑扫描版 PDF 的 OCR，安装或确认 PaddleOCR 可用：

```powershell
python -m pip install paddleocr paddlepaddle
```

本机当前已能使用 PaddleOCR，剑16、剑18、剑20这类扫描 PDF 会自动走 OCR 缓存。

## 如何重新生成听力分类树

运行：

```powershell
$env:PYTHONPATH=".\ielts_tree_pipeline\src"
python -m ielts_tree_pipeline.build_listening_tree --input-dir . --output-dir .\artifacts\listening_tree_10_20
```

完成后查看：

```text
artifacts/listening_tree_10_20/listening_tree.md
```

如果只想看表格数据，打开：

```text
artifacts/listening_tree_10_20/listening_items.csv
```

CSV 主要字段：

| 字段 | 说明 |
|---|---|
| `book` | Cambridge 编号 |
| `test` | Test 编号 |
| `part` | Listening Part |
| `question_range` | 题号范围 |
| `task_type` | 题型分类 |
| `scene_l1` | 一级场景 |
| `scene_l2` | 二级场景 |
| `topic` | 自动识别主题 |
| `source_file` | 来源 PDF |
| `source_pages` | 来源页码 |
| `confidence` | 分类置信度 |
| `review_note` | 复核提示 |

## 如何使用听力树

### 查看知识结构

打开：

```text
artifacts/listening_tree_10_20/listening_tree.md
```

其中 `Tree` 部分是 Mermaid 树状图，`Leaves` 部分列出所有叶节点和出处。

### 渲染树状图

复制以下文件内容到 Mermaid 渲染工具：

```text
artifacts/listening_tree_10_20/listening_tree.mmd
```

也可以在支持 Mermaid 的 Markdown 编辑器中直接打开：

```text
artifacts/listening_tree_10_20/listening_tree.md
```

### 做题型统计

用 Excel 打开：

```text
artifacts/listening_tree_10_20/listening_items.csv
```

按 `task_type`、`scene_l1`、`scene_l2` 建透视表即可看到题型和场景分布。

## 如何重新生成剑20口语素材

如果已有口语专用 OCR 文本：

```text
artifacts/ocr_work/cambridge20_speaking_only.txt
```

直接运行：

```powershell
$env:PYTHONPATH=".\ielts_tree_pipeline\src"
python -m ielts_tree_pipeline.cli build --input .\artifacts\ocr_work\cambridge20_speaking_only.txt --output .\artifacts\cambridge20_speaking_tree
```

然后查看：

```text
artifacts/cambridge20_speaking_tree/reports/cambridge20_speaking_materials.md
```

## 如何对 PDF 做 OCR

对整本剑20做 OCR：

```powershell
$env:PYTHONPATH=".\ielts_tree_pipeline\src"
python -m ielts_tree_pipeline.cli ocr --pdf ".\剑20真题.pdf" --output ".\剑20真题_ocr.txt" --scale 1.2
```

OCR 输出是纯文本，后续可以按页提取口语或听力内容再进入结构化流程。

## 如何验证项目

运行测试：

```powershell
$env:PYTHONPATH=".\ielts_tree_pipeline\src"
python -m pytest ielts_tree_pipeline\tests -q
```

当前测试结果：

```text
5 passed
```

验证口语 SQLite 和结构文件：

```powershell
python -m ielts_tree_pipeline.cli validate --output .\artifacts\cambridge20_speaking_tree
```

## 复核机制

自动分类会保留低置信项，不会假装全部高置信。

听力复核项：

```text
artifacts/listening_tree_10_20/review_items.csv
```

口语复核项：

```text
artifacts/cambridge20_speaking_tree/review/review_queue.csv
```

建议优先复核：

1. `confidence` 较低的分类
2. OCR 导致主题残缺的题目
3. 旧版 PDF 排版导致标题识别不稳定的页面

## 版权和发布边界

本项目默认用于内部研究、教研和结构化整理。

- 不修改原始 PDF。
- 不把原始题面自动标记为可公开发布。
- `rights_status` 默认是 `unknown_internal_only`。
- 主题树、素材树、分类结构可以作为自有结构使用。
- 原题题面是否能公开发布，需要单独核验版权和授权。



### 运行程序口语树的指令
cd E:\xhs\RealExerciseIELTS_Speaking\ielts-speaking-topology-site
npm run dev -- --host 127.0.0.1


地址：http://localhost:3000/