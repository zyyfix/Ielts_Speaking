# IELTS Tree Pipeline

This package contains the reusable pipeline code for the repository-level IELTS
artifacts. See `../README.md` for the product-oriented guide.

It currently supports:

- IELTS Speaking question/topic/material tree generation.
- PDF OCR through PaddleOCR when available.
- Cambridge IELTS 10-20 Listening classification tree generation.

## Quick Start

From the repository root:

```powershell
$env:PYTHONPATH=".\ielts_tree_pipeline\src"
python -m ielts_tree_pipeline.build_listening_tree --input-dir . --output-dir .\artifacts\listening_tree_10_20
python -m ielts_tree_pipeline.cli build --input .\artifacts\ocr_work\cambridge20_speaking_only.txt --output .\artifacts\cambridge20_speaking_tree
```

## Common Commands

```powershell
python -m ielts_tree_pipeline.cli inventory --input .
python -m ielts_tree_pipeline.cli sample --input . --limit 100
python -m ielts_tree_pipeline.cli ocr --pdf ".\剑20真题.pdf" --output ".\剑20真题_ocr.txt" --scale 1.2
python -m ielts_tree_pipeline.cli build --input .\artifacts\ocr_work\cambridge20_speaking_only.txt --output .\artifacts\cambridge20_speaking_tree
python -m ielts_tree_pipeline.cli validate --output .\artifacts\cambridge20_speaking_tree
python -m ielts_tree_pipeline.build_listening_tree --input-dir . --output-dir .\artifacts\listening_tree_10_20
```

## Main Outputs

- `../artifacts/listening_tree_10_20/listening_tree.md`
- `../artifacts/listening_tree_10_20/listening_items.csv`
- `../artifacts/cambridge20_speaking_tree/reports/cambridge20_speaking_materials.md`
- `../artifacts/cambridge20_speaking_tree/ielts_speaking_tree.db`

## Speaking Outputs

- `inventory/source_inventory.csv`: source file inventory and extraction status.
- `data/questions_normalized.csv`: minimum answerable extracted question rows.
- `data/canonical_questions.csv`: deduplicated canonical questions.
- `taxonomy/topic_tree.json|yaml` and `taxonomy/material_tree.json|yaml`.
- `data/question_topic_edges.csv` and `data/question_material_edges.csv`.
- `review/review_queue.csv`: low-confidence, OCR-needed, or ambiguous items.
- `ielts_speaking_tree.db`: SQLite database with foreign keys and indexes.
- `reports/*.md|csv`: run summaries and quality reports.

## Incremental Use

Add new readable source files to the input directory and rerun `build`. IDs are
derived from normalized content, source hash, and stable prefixes, so reruns are
deterministic and do not duplicate rows.

## Rights Boundary

Raw prompts keep `rights_status=unknown_internal_only` unless a source explicitly
states otherwise. The topic and material taxonomy can be treated as your own
structure, but whether original prompts may be published must be checked
separately.
