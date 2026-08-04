# Codex 可执行提示词：构建十年雅思口语主题域与素材树

---

## 正式提示词

你现在是一名兼具以下能力的高级工程师：

- IELTS 口语教研与课程体系设计；
- 数据工程、文本清洗和数据建模；
- NLP 语义聚类、近义题去重与知识图谱；
- Python、SQLite、CSV、JSON/YAML；
- 产品化数据质量控制。

请在当前项目中直接完成“十年雅思口语真题的主题域树与素材树构建”。不要只提供建议、伪代码或设计说明；请实际检查文件、编写程序、运行处理流程、生成结果、执行测试并输出质量报告。

### 1. 项目目标

将十年雅思口语原始资料转化为一套可继续用于课程、视频、学习文稿、AI 练习和 Skill 的结构化知识资产，最终形成：

1. **将完整真题中的speaking提取为标准题库**：原题可追溯、题面规范、Part 明确、近义题已聚类；
2. **主题域树**：回答“这道题在谈什么”；
3. **素材树**：回答“学习者可以调用什么个人经历、事实或观点来回答”；
4. **关联图谱**：明确一道题属于哪些主题、可以使用哪些素材、与哪些题可以共用素材；
5. **人工复核队列**：低置信、冲突、OCR 失败、疑似误分和疑似重复项可单独审核；
6. **可重复运行的工程**：以后增加新季度题目时，可以增量更新，而不是重新手工整理。

本阶段不构建完整能力树、不生成大量范文、不做 AI 口语评分、不做前端产品。只完成题目、主题域、素材树和关联关系。

### 2. 输入、输出与执行约束

默认参数：

```text
INPUT_DIR=./data/raw/ielts_speaking_10y
OUTPUT_DIR=./artifacts/ielts_speaking_tree
PROJECT_DIR=./ielts_tree_pipeline
```

执行要求：

1. 先阅读当前仓库的 `AGENTS.md`、`README`、现有代码和目录结构，遵循已有约定；
2. 如果 `INPUT_DIR` 不存在，使用 `rg --files` 检查当前项目两层目录内可能的 `.xlsx`、`.xls`、`.csv`、`.json`、`.txt`、`.md`、`.docx`、`.pdf` 文件；
3. 只有在存在多个无法判断的候选输入目录时才向我提一个简短问题；否则自行作出合理假设并记录在报告中；
4. 原始文件只读，禁止改名、移动、覆盖、删除或修改；
5. 所有生成内容写入 `PROJECT_DIR` 和 `OUTPUT_DIR`；
6. 不执行破坏性 Git 操作，不覆盖与任务无关的用户文件；
7. 优先使用 Python 标准库和项目已有依赖；新增依赖必须写入依赖文件并说明用途；
8. 不假设存在任何 API Key。基础流程必须在没有外部 LLM API 的情况下运行；
9. 可以建立可选 LLM 分类接口，但没有密钥时自动使用本地确定性流程，并将低置信项放入人工复核队列；
10. 对扫描 PDF 或图片型资料：如果本地 OCR 可用则处理；不可用时不要阻塞全流程，标记 `ocr_required` 并进入复核队列；
11. 先对代表性样本运行，再运行全量；
12. 整个流程必须可重复运行、结果顺序稳定、ID 稳定，重复运行不产生重复数据。

### 3. 先完成数据盘点

递归扫描输入目录并生成：

`OUTPUT_DIR/inventory/source_inventory.csv`

至少包含：

```text
source_file_id
relative_path
file_name
extension
size_bytes
sha256
estimated_year
estimated_season
estimated_region
extractability
extraction_status
question_count_estimate
rights_status
notes
```

规则：

- `source_file_id` 由相对路径和内容哈希稳定生成；
- 年份、季度、地区优先从目录名、文件名和文件内容提取；
- 不确定值写 `unknown`，不要编造；
- `rights_status` 默认写 `unknown_internal_only`，除非原始文件或现有清单明确标注授权；
- PDF、DOCX、表格等格式分别记录提取状态；
- 同内容不同文件名的文件标记为疑似重复来源，但不要删除。

### 4. 建立统一题目数据模型

从不同文件中提取口语题目，并区分：

- Part 1：主题名与连续短问题；
- Part 2：cue card 主问题与 bullet prompts；
- Part 3：与 Part 2 关联的抽象追问；
- 无法判断 Part 的题目。

生成：

`OUTPUT_DIR/data/questions_normalized.csv`

每行代表一个最小可回答问题，至少包含：

```text
question_variant_id
canonical_question_id
source_file_id
source_locator
source_year
source_season
source_region
part
raw_topic_heading
raw_prompt
normalized_prompt
cue_card_parent_id
language
extraction_status
source_confidence
rights_status
primary_topic_l1
primary_topic_l2
primary_topic_l3
secondary_topic_paths
intent_tags
object_type
material_slot_ids
duplicate_cluster_id
classification_confidence
review_status
review_reason
```

数据规范：

1. `raw_prompt` 保留原始文本，不做覆盖；
2. `normalized_prompt` 只修复明显 OCR、空格、大小写、标点和格式问题，不擅自改变语义；
3. 每个题面版本都有独立 `question_variant_id`；
4. 语义相同或高度相近的题目共享 `canonical_question_id`；
5. Part 2 的 cue card 主任务与 bullet prompts 保留父子关系；
6. Part 3 如果原资料明确关联某个 Part 2，保留关联；无法确认时不强行建立；
7. 所有 ID 使用可读前缀 + 稳定短哈希，不能依赖不稳定的行号；
8. 多值字段在 CSV 中使用 JSON 数组字符串，同时在 JSON/SQLite 中保留数组或关系表；
9. 原题的来源、权利状态和位置必须可追溯。

### 5. 近义题去重与规范题聚类

不要只做字符串完全匹配。至少组合使用：

- 规范化后的精确匹配；
- 大小写、标点、单复数和轻微 OCR 差异匹配；
- 单词级与字符级 TF-IDF 相似度；
- 核心动词、对象、时间和问题意图特征；
- 若项目环境已有可用本地 embedding，则可作为附加信号，但不能成为基础流程的强依赖；
- 对临界相似度项目生成复核项，而不是自动合并。

区分三种关系：

```text
exact_duplicate       完全重复或仅格式不同
semantic_paraphrase   语义基本相同，只是换一种问法
related_variant       主题或素材相同，但任务要求不同
```

其中只有前两类可以共享 `canonical_question_id`；`related_variant` 只能建立关联边，不能错误合并。

为每个规范题选择最清晰、语法完整、来源置信度较高的题面作为 `canonical_prompt`。所有合并都要保留原始变体。

生成：

- `OUTPUT_DIR/data/canonical_questions.csv`
- `OUTPUT_DIR/data/question_variants.csv`
- `OUTPUT_DIR/data/duplicate_clusters.csv`
- `OUTPUT_DIR/data/question_relations.csv`

### 6. 构建主题域树

主题域回答“题目讨论的对象和生活/社会场景是什么”。主题域与问题意图必须分开：

- `topic_path` 表示谈什么；
- `intent_tags` 表示要求学习者进行什么思维动作；
- `part` 表示考试任务形态。

#### 6.1 使用以下一级主题域作为种子树

使用稳定英文 key 和中文 label：

```yaml
self_and_growth: 自我与成长
family_and_relationships: 家庭与关系
education_and_work: 学习与工作
interests_and_lifestyle: 兴趣与生活方式
places_city_and_travel: 城市、地点与旅行
objects_technology_and_media: 物品、科技与媒体
culture_tradition_and_society: 文化、传统与社会
nature_environment_and_public_life: 自然、环境与公共生活
```

这些是“种子”，不是不可修改的结论。请根据真实数据归纳二级、三级主题。只有出现以下情况才能拆分、合并或新增一级主题：

- 现有一级主题明显容纳不了一组稳定、高频题；
- 某一级主题内部过大且语义明显不一致；
- 修改能显著降低歧义，而不会制造同义重复。

任何一级主题调整必须写入 `taxonomy_changelog.md`，说明数据证据、影响题数和修改理由。

#### 6.2 二级、三级主题设计规则

- L1：8 个左右的稳定宏观主题域；
- L2：20–40 个长期稳定的话题簇，如 hometown、friends、study、technology、travel；
- L3：更具体但仍可复用的语义主题，如 helping_others、online_learning、public_transport；
- 节点必须同时有 `key`、中文名、英文名、定义、包含规则、排除规则和代表题；
- 同义词只保留一个标准节点，其他写入 aliases；
- 不允许出现 `other_1`、`misc_2` 一类无意义节点；
- 低频孤立题进入最合理上位节点或复核队列，不为了单题无限新增节点；
- 每道规范题必须有 1 个 primary topic path，可有 0–3 个 secondary topic paths；
- 分类不确定时降低置信度并进入复核队列，不要强行高置信分类。

#### 6.3 问题意图标签

问题意图作为独立多标签字段，种子集合如下：

```text
describe
identify
choose
explain_reason
give_example
narrate
compare
evaluate
express_preference
describe_change
analyze_cause
analyze_impact
weigh_pros_cons
predict
propose_solution
assign_responsibility
hypothesize
```

允许根据数据添加必要标签，但要避免生成同义标签。

#### 6.4 输出

生成：

- `OUTPUT_DIR/taxonomy/topic_tree.json`
- `OUTPUT_DIR/taxonomy/topic_tree.yaml`
- `OUTPUT_DIR/taxonomy/topic_nodes.csv`
- `OUTPUT_DIR/data/question_topic_edges.csv`
- `OUTPUT_DIR/reports/taxonomy_changelog.md`

`topic_tree.json` 中每个节点至少包含：

```json
{
  "node_id": "TOPIC_L2_FRIENDS",
  "key": "friends",
  "label_zh": "朋友",
  "label_en": "Friends",
  "level": 2,
  "parent_id": "TOPIC_L1_FAMILY_RELATIONSHIPS",
  "definition": "Questions about friendships, friends and peer relationships.",
  "include_rules": [],
  "exclude_rules": [],
  "aliases": [],
  "representative_question_ids": [],
  "canonical_question_count": 0
}
```

### 7. 构建素材树

素材树回答“一个学习者可以准备什么真实素材，用来覆盖一组题”。它不是题目分类的同义复制，也不是范文目录。

#### 7.1 素材树的 8 个根节点

```yaml
person: 人物
place: 地点
object: 物品
experience: 经历与事件
activity: 活动与习惯
work_and_media: 作品与媒体
viewpoint: 观点
language_block: 语言积木
```

#### 7.2 素材节点的定义

一个素材节点必须可以被学习者填充为“自己的内容”，并复用于两道以上规范题。每个节点至少包含：

```text
material_node_id
material_type
key
label_zh
label_en
definition
parent_id
aliases
required_fields
optional_fields
story_or_argument_structure
usable_parts
recommended_topic_paths
related_question_ids
coverage_count
part_coverage
topic_coverage
reuse_score
example_placeholder_zh
review_status
```

不要在素材树中直接写死完整高分答案。`example_placeholder_zh` 只能是帮助用户填写真实经历的占位示例。

#### 7.3 各类素材的最小字段模板

**人物 person**

- 身份与关系；
- 如何认识；
- 2–3 个具体特征；
- 一次具体互动或事件；
- 对方做了什么；
- 给用户带来的影响；
- 用户的评价与情绪。

**地点 place**

- 地点与位置；
- 外观或氛围；
- 用户何时去过；
- 在那里做过什么；
- 一个具体细节；
- 情绪或意义；
- 过去与现在的变化。

**物品 object**

- 物品类别与来源；
- 外观或功能；
- 获得时间；
- 使用场景；
- 一个相关事件；
- 实用价值或情感价值；
- 与其他物品的比较。

**经历 experience**

- 背景；
- 目标或问题；
- 关键行动；
- 转折；
- 结果；
- 感受；
- 学到什么。

**活动 activity**

- 活动是什么；
- 开始原因；
- 时间、频率和同伴；
- 具体过程；
- 难点；
- 收益；
- 未来计划。

**作品与媒体 work_and_media**

- 作品/媒体类型；
- 何时、通过什么渠道接触；
- 核心内容；
- 一个具体片段或特点；
- 用户的评价；
- 影响；
- 推荐对象。

**观点 viewpoint**

- 观点主题；
- 当前立场；
- 主要原因；
- 例子或证据；
- 反方观点；
- 让步或限制条件；
- 可能的解决方案；
- 对未来的判断。

**语言积木 language_block**

- 功能，如描述细节、表达感受、叙述转折、让步、举例；
- 可替换槽位；
- 自然口语表达；
- 适用 Part；
- 禁止机械套用的场景。

#### 7.4 素材子树的生成原则

根据题目数据归纳子节点，但至少评估以下候选方向：

```text
person: family_member, friend, teacher, colleague, public_figure, stranger
place: hometown, home, school, workplace, city, countryside, natural_place, travel_place, public_venue
object: daily_item, technology, gift, old_item, clothing, tool, memorable_purchase
experience: success, failure, challenge, help, change, waiting, celebration, learning, travel, problem_solving
activity: study, work, sport, hobby, social_activity, family_activity, travel, creative_activity, volunteering, daily_routine
work_and_media: book, film, music, programme, website, app, news, advertisement, artwork
viewpoint: education, technology, environment, work, consumption, culture, public_service, generations, community
language_block: fact, detail, action, emotion, turning_point, reason, example, comparison, evaluation, concession, prediction, solution
```

不要机械保留所有候选项。以数据覆盖、可复用性和可理解性决定最终节点。

#### 7.5 题目—素材关联

每道规范题关联 1–5 个最适合的素材节点，边类型限定为：

```text
direct_answer       可直接作为主要回答素材
adaptable_answer    稍作转换即可回答
part3_support       可为 Part 3 提供例子或论据
language_support    只提供表达功能，不提供核心内容
```

边至少包含：

```text
edge_id
canonical_question_id
material_node_id
relation_type
weight
reason_zh
required_adaptation
confidence
review_status
```

`reason_zh` 必须是具体理由，不能只写“相关”。

#### 7.6 素材复用分

计算每个素材节点的复用价值。可采用以下基础逻辑并在代码中写清公式：

```text
reuse_score =
  normalized_unique_question_coverage
  * part_diversity_factor
  * topic_diversity_factor
  * source_year_stability_factor
```

该分数表示学习价值，不表示押题概率。不要使用“命中率”表述。

#### 7.7 输出

生成：

- `OUTPUT_DIR/taxonomy/material_tree.json`
- `OUTPUT_DIR/taxonomy/material_tree.yaml`
- `OUTPUT_DIR/taxonomy/material_nodes.csv`
- `OUTPUT_DIR/data/question_material_edges.csv`
- `OUTPUT_DIR/data/material_question_coverage.csv`
- `OUTPUT_DIR/reports/top_reusable_materials.md`

`top_reusable_materials.md` 至少列出前 30 个高复用素材节点，包含覆盖题数、覆盖 Part、覆盖主题、代表题及复用理由。

### 8. 构建 SQLite 数据库

生成：

`OUTPUT_DIR/ielts_speaking_tree.db`

至少包含以下表：

```text
source_files
canonical_questions
question_variants
topic_nodes
material_nodes
question_topic_edges
question_material_edges
question_relations
review_queue
pipeline_runs
```

要求：

- 外键完整；
- 稳定 ID 为主键；
- 高频查询字段建索引；
- JSON 多值字段在关系表中拆分，必要时保留原 JSON 字段作为快照；
- 提供 `schema.sql`；
- 提供至少 10 条示例查询，例如“找出可以用同一个老师素材回答的所有 Part 2 题”。

### 9. 人工复核队列

生成：

`OUTPUT_DIR/review/review_queue.csv`

以下情况必须进入队列：

- 无法判断 Part；
- OCR 或提取失败；
- 题面残缺；
- 疑似重复但相似度处于阈值边界；
- primary topic 分类置信度低；
- 多个主题路径分数接近；
- 素材关联缺乏具体理由；
- 一个素材节点只覆盖一道题且不是基础语言节点；
- 原始来源冲突；
- 权利状态不明但准备进入公开发布数据；
- 自动分类规则之间冲突。

字段至少包含：

```text
review_item_id
entity_type
entity_id
issue_type
priority
current_value
candidate_values
evidence
recommended_action
status
reviewer
reviewed_at
```

### 10. 程序结构

在 `PROJECT_DIR` 中建立清晰、可维护的项目，例如：

```text
ielts_tree_pipeline/
  README.md
  pyproject.toml 或 requirements.txt
  config/
    pipeline.yaml
    topic_seed.yaml
    material_seed.yaml
    intent_tags.yaml
  schemas/
    question.schema.json
    topic_node.schema.json
    material_node.schema.json
    edge.schema.json
  src/
    inventory.py
    extractors/
    normalize.py
    deduplicate.py
    classify_topics.py
    build_material_tree.py
    build_edges.py
    database.py
    quality.py
    cli.py
  tests/
  sql/
    schema.sql
    example_queries.sql
```

实际结构可根据现有仓库调整，但必须保持职责清晰。

提供统一 CLI，例如：

```bash
python -m ielts_tree_pipeline.cli inventory --input ./data/raw/ielts_speaking_10y
python -m ielts_tree_pipeline.cli sample --limit 100
python -m ielts_tree_pipeline.cli build --input ./data/raw/ielts_speaking_10y --output ./artifacts/ielts_speaking_tree
python -m ielts_tree_pipeline.cli validate --output ./artifacts/ielts_speaking_tree
```

命令名称可以调整，但必须提供“一条命令完成全量构建”的入口。

### 11. 处理策略

请采用“确定性批处理 + 语义复核”的方式：

1. 文件读取、规范化、哈希、ID、精确去重、统计、输出完全由代码完成；
2. 主题和素材树从种子树开始，根据数据频次和代表性样本归纳；
3. 不要逐题手工硬编码全部分类；
4. 分类规则、关键词、别名、阈值写入配置并可测试；
5. 对代表性簇和低置信项使用你的语义判断进行复核；
6. 无法可靠自动处理的内容进入复核队列，不用虚假高置信结果填满数据；
7. 如果实现可选 LLM 分类器，必须使用 JSON Schema 约束输出、批量缓存、失败重试和人工复核，并确保不开启时基础流程仍可运行。

### 12. 测试与质量门槛

至少实现以下测试：

- 不同格式的题目提取；
- 题面规范化不改变核心语义；
- 稳定 ID 与重复运行一致；
- exact duplicate 合并；
- related variant 不被错误合并；
- topic 节点无循环、无重复 key、父节点存在；
- material 节点无循环、无重复 key、父节点存在；
- 所有关联边两端实体存在；
- SQLite 外键检查通过；
- CSV、JSON、SQLite 的核心记录数一致；
- 同一输入重复运行结果一致。

全量质量目标：

```text
100% 题目变体具有稳定 ID、来源和提取状态
>=95% 可提取内容具有非空 normalized_prompt
100% 规范题具有明确 Part 或进入 review_queue
100% 规范题具有 primary topic 或进入 review_queue
100% 自动合并的重复题保留全部来源变体
100% 题目—素材边具有 relation_type、reason 和 confidence
主题树与素材树不存在孤立的非根节点
数据库 foreign_key_check 无错误
```

另外随机抽样至少 100 条规范题，输出人工抽检表；若规范题不足 100 条则全量输出。

### 13. 报告与可视化

生成：

- `OUTPUT_DIR/reports/executive_summary.md`
- `OUTPUT_DIR/reports/data_quality_report.md`
- `OUTPUT_DIR/reports/tree_overview.md`
- `OUTPUT_DIR/reports/topic_distribution.csv`
- `OUTPUT_DIR/reports/material_distribution.csv`
- `OUTPUT_DIR/reports/manual_review_sample.csv`

`executive_summary.md` 至少回答：

1. 扫描了多少文件、成功提取多少；
2. 得到多少题目变体和规范题；
3. 重复压缩比例；
4. Part 1/2/3 分布；
5. 最终主题树有多少 L1/L2/L3 节点；
6. 最终素材树各根节点有多少子节点；
7. 前 20 个高复用素材覆盖多少规范题；
8. 仍有多少低置信项目需要人工审核；
9. 当前数据最明显的缺口是什么；
10. 下一步最值得人工处理的 3–5 项工作。

`tree_overview.md` 使用简洁 Mermaid 图展示主题树和素材树。单张图过大时按一级节点拆分，不要生成无法阅读的一张巨图。

### 14. 版权与发布边界

- 本任务默认对原始题目进行内部研究与结构化处理；
- 不把 `unknown_internal_only` 的内容自动标记为可公开或可商业使用；
- 不把来源文件、扫描页、录音或官方解析复制到公开目录；
- 在数据库中保留 `rights_status`；
- 报告中明确“主题分类和素材树可以作为自有结构公开，但原题题面是否公开需单独核验”；
- 不使用“官方题库”“官方合作”“必中”“命中率”等无法证实的表述。

### 15. 工作顺序

请按以下顺序执行，不要跳过验证：

1. 检查仓库约束和输入文件；
2. 输出简短实施计划；
3. 建立目录、配置、Schema 和依赖；
4. 完成文件盘点和提取器；
5. 对 100 条代表性题目运行样本流程；
6. 检查样本中的题目拆分、去重、主题和素材关联；
7. 修正规则后运行全量；
8. 生成 CSV、JSON、YAML、SQLite；
9. 执行测试和数据质量检查；
10. 生成复核队列、统计报告和树状概览；
11. 检查 Git diff，确保未修改原始资料或无关文件；
12. 最终汇报实际完成结果、测试结果、关键统计、剩余复核量和主要文件路径。

### 16. 完成标准

只有同时满足以下条件，才算完成：

- 程序已实际运行，而不是只写了代码；
- 主题域树、素材树和题目关联数据已经生成；
- CSV/JSON/YAML/SQLite 主要结果一致；
- 测试通过，或明确列出无法通过的原因；
- 原始文件未被修改；
- 低置信内容没有被伪装成高置信结果；
- 人工复核队列可直接由教研人员打开处理；
- README 提供环境安装、命令、字段解释和增量更新方法；
- 最终报告使用真实运行统计，不写占位数字。

开始工作。除输入目录确实缺失且无法判断外，不要停留在提问阶段；优先检查项目、作出可逆假设并推进任务。

```
主要文件格式：PDF、Word、Excel
数据语言：英文题目为主，中文说明为辅
```

---

