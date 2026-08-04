from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

try:
    import fitz
except Exception:  # pragma: no cover
    fitz = None

try:
    import yaml
except Exception:  # pragma: no cover
    yaml = None

try:
    from paddleocr import PaddleOCR
except Exception:  # pragma: no cover
    PaddleOCR = None


PROJECT_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = PROJECT_ROOT.parent
CONFIG_DIR = PROJECT_ROOT / "config"
SQL_DIR = PROJECT_ROOT / "sql"
SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".csv", ".json", ".docx", ".xlsx", ".xls"}
RIGHTS_STATUS = "unknown_internal_only"

QUESTION_FIELDS = [
    "question_variant_id", "canonical_question_id", "source_file_id", "source_locator",
    "source_year", "source_season", "source_region", "part", "raw_topic_heading",
    "raw_prompt", "normalized_prompt", "cue_card_parent_id", "language",
    "extraction_status", "source_confidence", "rights_status", "primary_topic_l1",
    "primary_topic_l2", "primary_topic_l3", "secondary_topic_paths", "intent_tags",
    "object_type", "material_slot_ids", "duplicate_cluster_id",
    "classification_confidence", "review_status", "review_reason",
]

SOURCE_FIELDS = [
    "source_file_id", "relative_path", "file_name", "extension", "size_bytes", "sha256",
    "estimated_year", "estimated_season", "estimated_region", "extractability",
    "extraction_status", "question_count_estimate", "rights_status", "notes",
]

REVIEW_FIELDS = [
    "review_item_id", "entity_type", "entity_id", "issue_type", "priority",
    "current_value", "candidate_values", "evidence", "recommended_action",
    "status", "reviewer", "reviewed_at",
]


def stable_id(prefix: str, *parts: Any, length: int = 12) -> str:
    raw = "\n".join("" if p is None else str(p) for p in parts)
    return f"{prefix}_{hashlib.sha1(raw.encode('utf-8')).hexdigest()[:length]}"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    return text


def json_list(items: Iterable[Any]) -> str:
    return json.dumps(list(items), ensure_ascii=False)


def read_yaml(path: Path) -> dict[str, Any]:
    if yaml is None:
        raise RuntimeError("PyYAML is required for this pipeline.")
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def write_yaml(path: Path, data: Any) -> None:
    if yaml is None:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})


def load_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def estimate_year(path: Path, text: str = "") -> str:
    haystack = f"{path.as_posix()} {text[:2000]}"
    m = re.search(r"(20\d{2}|19\d{2})", haystack)
    if m:
        return m.group(1)
    m = re.search(r"剑\s*(\d+)", path.name)
    if m:
        return f"cambridge_{m.group(1)}"
    return "unknown"


def discover_sources(input_dir: Path, include: str | None = None) -> list[Path]:
    if input_dir.is_file():
        if input_dir.suffix.lower() in SUPPORTED_EXTENSIONS and (not include or include in input_dir.name or include in input_dir.as_posix()):
            return [input_dir]
        return []
    if input_dir.exists():
        roots = [input_dir]
    else:
        roots = [REPO_ROOT]
    files: list[Path] = []
    for root in roots:
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            if p.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            if ".git" in p.parts or "artifacts" in p.parts or "ielts_tree_pipeline" in p.parts:
                continue
            if include and include not in p.name and include not in p.as_posix():
                continue
            files.append(p)
    return sorted(set(files), key=lambda x: x.as_posix().lower())


def extract_text(path: Path) -> tuple[str, str, str]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        if fitz is None:
            return "", "unavailable", "PyMuPDF not installed"
        doc = fitz.open(str(path))
        parts = []
        for i in range(doc.page_count):
            txt = doc.load_page(i).get_text("text")
            if txt:
                parts.append(f"\n[page {i + 1}]\n{txt}")
        text = "\n".join(parts)
        if normalize_text(text):
            return text, "text_extracted", f"pages={doc.page_count}; text_chars={len(text)}"
        ocr_text_path = path.with_name(f"{path.stem}_ocr.txt")
        if ocr_text_path.exists():
            return ocr_text_path.read_text(encoding="utf-8", errors="replace"), "ocr_text_sidecar", f"used sidecar {ocr_text_path.name}"
        ocr = shutil.which("tesseract")
        status = "ocr_available" if ocr or PaddleOCR is not None else "ocr_required"
        return "", status, f"pages={doc.page_count}; image_only_pdf; tesseract={'yes' if ocr else 'no'}"
    if ext in {".txt", ".md", ".csv", ".json"}:
        try:
            return path.read_text(encoding="utf-8"), "text_extracted", "plain text"
        except UnicodeDecodeError:
            return path.read_text(encoding="utf-8", errors="replace"), "text_extracted", "plain text with replacements"
    return "", "unsupported_extractor", f"{ext} inventory only"


def inventory_sources(input_dir: Path, output_dir: Path, include: str | None = None) -> tuple[list[dict[str, Any]], dict[str, str]]:
    rows = []
    texts: dict[str, str] = {}
    for path in discover_sources(input_dir, include):
        digest = sha256_file(path)
        rel = safe_relpath(path, REPO_ROOT)
        text, status, notes = extract_text(path)
        sid = stable_id("SRC", rel.replace("\\", "/"), digest)
        q_est = len(re.findall(r"\?", text)) if text else 0
        extractability = "readable_text" if status == "text_extracted" else status
        rows.append({
            "source_file_id": sid,
            "relative_path": rel.replace("\\", "/"),
            "file_name": path.name,
            "extension": path.suffix.lower(),
            "size_bytes": path.stat().st_size,
            "sha256": digest,
            "estimated_year": estimate_year(path, text),
            "estimated_season": "unknown",
            "estimated_region": "unknown",
            "extractability": extractability,
            "extraction_status": status,
            "question_count_estimate": q_est,
            "rights_status": RIGHTS_STATUS,
            "notes": notes,
        })
        texts[sid] = text
    write_csv(output_dir / "inventory" / "source_inventory.csv", rows, SOURCE_FIELDS)
    return rows, texts


def safe_relpath(path: Path, start: Path) -> str:
    try:
        return os.path.relpath(path, start)
    except ValueError:
        return path.as_posix()


def split_question_lines(text: str) -> list[tuple[str, str, str]]:
    current_part = "unknown"
    current_topic = ""
    rows: list[tuple[str, str, str]] = []
    for raw in text.splitlines():
        line = normalize_text(raw)
        if not line:
            continue
        low = line.lower()
        if re.search(r"\b(part|section)\s*1\b", low):
            current_part = "part_1"
            continue
        if re.search(r"\b(part|section)\s*2\b", low):
            current_part = "part_2"
            continue
        if re.search(r"\b(part|section)\s*3\b", low):
            current_part = "part_3"
            continue
        if re.match(r"^[A-Z][A-Za-z /&-]{2,40}$", line) and "?" not in line:
            current_topic = line
            continue
        if "?" in line:
            for q in re.findall(r"([^?]{8,}\?)", line):
                prompt = normalize_text(q)
                if len(prompt.split()) >= 3:
                    rows.append((current_part, current_topic, prompt))
        elif current_part == "part_2" and re.match(r"^(describe|talk about|tell me about)\b", low):
            rows.append((current_part, current_topic, line))
    return rows


def infer_intents(prompt: str, part: str) -> list[str]:
    p = prompt.lower()
    tags = []
    checks = [
        ("describe", ["describe", "what is", "what are"]),
        ("identify", ["who", "where", "when", "which"]),
        ("explain_reason", ["why", "reason"]),
        ("give_example", ["example"]),
        ("compare", ["compare", "difference", "better than"]),
        ("evaluate", ["advantage", "disadvantage", "important", "good"]),
        ("express_preference", ["prefer", "like", "favourite", "favorite"]),
        ("describe_change", ["change", "changed"]),
        ("analyze_cause", ["cause"]),
        ("analyze_impact", ["effect", "impact", "influence"]),
        ("predict", ["future", "will"]),
        ("propose_solution", ["solve", "solution"]),
    ]
    for tag, words in checks:
        if any(w in p for w in words):
            tags.append(tag)
    if part == "part_2" and "describe" not in tags:
        tags.append("narrate")
    return tags or ["describe"]


def topic_nodes() -> list[dict[str, Any]]:
    seed = read_yaml(CONFIG_DIR / "topic_seed.yaml")["topics"]
    nodes = []
    for l1_key, meta in seed.items():
        l1_id = stable_id("TOPIC_L1", l1_key, length=10)
        nodes.append({
            "node_id": l1_id, "key": l1_key, "label_zh": meta["label_zh"], "label_en": meta["label_en"],
            "level": 1, "parent_id": "", "definition": f"Questions about {meta['label_en'].lower()}.",
            "include_rules": json_list([]), "exclude_rules": json_list([]), "aliases": json_list([]),
            "representative_question_ids": json_list([]), "canonical_question_count": 0,
        })
        for l2_key, keywords in meta.get("children", {}).items():
            l2_id = stable_id("TOPIC_L2", l2_key, length=10)
            label = l2_key.replace("_", " ").title()
            nodes.append({
                "node_id": l2_id, "key": l2_key, "label_zh": label, "label_en": label,
                "level": 2, "parent_id": l1_id,
                "definition": f"Questions about {label.lower()}.",
                "include_rules": json_list(keywords), "exclude_rules": json_list([]),
                "aliases": json_list(keywords), "representative_question_ids": json_list([]),
                "canonical_question_count": 0,
            })
    return nodes


def classify_topic(prompt: str, nodes: list[dict[str, Any]]) -> tuple[dict[str, Any], float, str]:
    text = prompt.lower()
    best = None
    best_score = 0
    for node in nodes:
        if node["level"] != 2:
            continue
        kws = json.loads(node["include_rules"] or "[]")
        score = sum(1 for kw in kws if re.search(rf"\b{re.escape(str(kw).lower())}\b", text))
        if score > best_score:
            best = node
            best_score = score
    if not best:
        fallback = next(n for n in nodes if n["key"] == "personal_identity")
        return fallback, 0.25, "fallback_no_keyword_match"
    confidence = min(0.95, 0.45 + best_score * 0.2)
    return best, confidence, f"matched topic keywords for {best['key']}"


def material_nodes() -> list[dict[str, Any]]:
    seed = read_yaml(CONFIG_DIR / "material_seed.yaml")["materials"]
    required = {
        "person": ["identity_and_relationship", "how_you_know_them", "specific_traits", "specific_interaction", "impact", "evaluation"],
        "place": ["place_and_location", "appearance_or_atmosphere", "when_you_went", "activities", "specific_detail", "meaning", "changes"],
        "object": ["category_and_source", "appearance_or_function", "when_you_got_it", "use_context", "related_event", "value", "comparison"],
        "experience": ["background", "goal_or_problem", "key_actions", "turning_point", "result", "feeling", "lesson"],
        "activity": ["activity", "reason_started", "time_frequency_companions", "process", "difficulty", "benefit", "future_plan"],
        "work_and_media": ["type", "when_and_channel", "core_content", "specific_feature", "evaluation", "impact", "recommendation"],
        "viewpoint": ["topic", "stance", "reasons", "evidence", "opposing_view", "limitation", "solution", "future_judgement"],
        "language_block": ["function", "slots", "spoken_expressions", "usable_part", "avoid_mechanical_use"],
    }
    nodes = []
    seen_keys: set[str] = set()
    for root_key, meta in seed.items():
        root_id = stable_id("MAT_ROOT", root_key, length=10)
        seen_keys.add(root_key)
        nodes.append({
            "material_node_id": root_id, "material_type": root_key, "key": root_key,
            "label_zh": meta["label_zh"], "label_en": meta["label_en"],
            "definition": f"Reusable {meta['label_en'].lower()} material root.",
            "parent_id": "", "aliases": json_list([]), "required_fields": json_list([]),
            "optional_fields": json_list([]), "story_or_argument_structure": "",
            "usable_parts": json_list(["part_1", "part_2", "part_3"]),
            "recommended_topic_paths": json_list([]), "related_question_ids": json_list([]),
            "coverage_count": 0, "part_coverage": json_list([]), "topic_coverage": json_list([]),
            "reuse_score": 0, "example_placeholder_zh": "", "review_status": "ok",
        })
        for child in meta.get("children", []):
            child_key = child if child not in seen_keys else f"{root_key}_{child}"
            seen_keys.add(child_key)
            child_id = stable_id("MAT", root_key, child_key, length=10)
            label = child.replace("_", " ").title()
            nodes.append({
                "material_node_id": child_id, "material_type": root_key, "key": child_key,
                "label_zh": label, "label_en": label,
                "definition": f"A reusable {label.lower()} material slot students can fill with personal details.",
                "parent_id": root_id, "aliases": json_list([child.replace("_", " ")]),
                "required_fields": json_list(required[root_key]), "optional_fields": json_list([]),
                "story_or_argument_structure": "fill required fields with real personal details; do not memorize a fixed essay",
                "usable_parts": json_list(["part_1", "part_2", "part_3"]),
                "recommended_topic_paths": json_list([]), "related_question_ids": json_list([]),
                "coverage_count": 0, "part_coverage": json_list([]), "topic_coverage": json_list([]),
                "reuse_score": 0, "example_placeholder_zh": f"填写一个真实的{label}素材，包含具体时间、地点、细节和感受。",
                "review_status": "ok",
            })
    return nodes


def choose_materials(prompt: str, part: str, mats: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str, str, float]]:
    p = prompt.lower()
    preferred = []
    rules = [
        ("teacher", ["teacher"], "direct_answer"),
        ("friend", ["friend"], "direct_answer"),
        ("family_member", ["family", "parent", "relative"], "direct_answer"),
        ("travel_place", ["travel", "trip", "holiday"], "direct_answer"),
        ("technology", ["technology", "phone", "computer", "app", "website"], "direct_answer"),
        ("book", ["book", "read"], "direct_answer"),
        ("film", ["film", "movie"], "direct_answer"),
        ("hobby", ["hobby", "sport", "music"], "direct_answer"),
        ("education", ["school", "study", "education"], "part3_support"),
        ("environment", ["environment", "pollution", "nature"], "part3_support"),
        ("example", ["why", "important", "advantage", "disadvantage"], "language_support"),
    ]
    by_key = {m["key"]: m for m in mats}
    for key, words, rel in rules:
        if key in by_key and any(w in p for w in words):
            preferred.append((by_key[key], rel, f"题面包含 {', '.join([w for w in words if w in p])}，可调用 {key} 素材。", 0.75))
    if not preferred:
        key = "viewpoint" if part == "part_3" else "experience"
        preferred.append((by_key[key], "adaptable_answer", "未命中特定素材关键词，使用通用经历/观点框架作可改写回答。", 0.35))
    return preferred[:3]


def build_questions(sources: list[dict[str, Any]], texts: dict[str, str], output_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    tnodes = topic_nodes()
    mnodes = material_nodes()
    variants = []
    review = []
    for source in sources:
        sid = source["source_file_id"]
        text = texts.get(sid, "")
        if source["extraction_status"] == "ocr_required":
            review.append(review_item("source_file", sid, "ocr_required", "high", source["extraction_status"], "", source["notes"], "Run OCR and rerun build."))
            continue
        if source["extraction_status"] != "text_extracted":
            review.append(review_item("source_file", sid, source["extraction_status"], "medium", source["extraction_status"], "", source["notes"], "Add extractor or convert to text."))
            continue
        for idx, (part, heading, prompt) in enumerate(split_question_lines(text), start=1):
            norm = normalize_text(prompt)
            topic, conf, reason = classify_topic(norm, tnodes)
            parent = next((n for n in tnodes if n["node_id"] == topic["parent_id"]), {})
            intents = infer_intents(norm, part)
            cid = stable_id("CQ", part, re.sub(r"[^a-z0-9]+", " ", norm.lower()).strip())
            vid = stable_id("QV", sid, part, norm, idx)
            low = conf < 0.45 or part == "unknown"
            variants.append({
                "question_variant_id": vid, "canonical_question_id": cid,
                "source_file_id": sid, "source_locator": f"question_index:{idx}",
                "source_year": source["estimated_year"], "source_season": source["estimated_season"],
                "source_region": source["estimated_region"], "part": part, "raw_topic_heading": heading,
                "raw_prompt": prompt, "normalized_prompt": norm, "cue_card_parent_id": "",
                "language": "en", "extraction_status": "extracted", "source_confidence": 0.75,
                "rights_status": RIGHTS_STATUS, "primary_topic_l1": parent.get("key", ""),
                "primary_topic_l2": topic["key"], "primary_topic_l3": "",
                "secondary_topic_paths": json_list([]), "intent_tags": json_list(intents),
                "object_type": infer_object_type(norm), "material_slot_ids": json_list([]),
                "duplicate_cluster_id": stable_id("DUP", cid), "classification_confidence": conf,
                "review_status": "needs_review" if low else "ok",
                "review_reason": "" if not low else f"low confidence: {reason}",
            })
            if low:
                review.append(review_item("question_variant", vid, "low_topic_confidence" if part != "unknown" else "unknown_part", "medium", norm, json_list([topic["key"]]), reason, "Review topic and part."))

    canonical_map: dict[str, dict[str, Any]] = {}
    source_variants = defaultdict(list)
    for v in sorted(variants, key=lambda r: (r["canonical_question_id"], r["question_variant_id"])):
        source_variants[v["canonical_question_id"]].append(v)
        canonical_map.setdefault(v["canonical_question_id"], {
            "canonical_question_id": v["canonical_question_id"],
            "canonical_prompt": v["normalized_prompt"],
            "part": v["part"],
            "primary_topic_l1": v["primary_topic_l1"],
            "primary_topic_l2": v["primary_topic_l2"],
            "primary_topic_l3": v["primary_topic_l3"],
            "intent_tags_json": v["intent_tags"],
            "material_slot_ids_json": json_list([]),
            "classification_confidence": v["classification_confidence"],
            "review_status": v["review_status"],
        })
    canonical = sorted(canonical_map.values(), key=lambda r: r["canonical_question_id"])
    clusters = [{
        "duplicate_cluster_id": stable_id("DUP", cq["canonical_question_id"]),
        "canonical_question_id": cq["canonical_question_id"],
        "relation_type": "exact_duplicate" if len(source_variants[cq["canonical_question_id"]]) > 1 else "single",
        "variant_count": len(source_variants[cq["canonical_question_id"]]),
        "review_status": "ok",
    } for cq in canonical]
    qtopic_edges = []
    qmat_edges = []
    for cq in canonical:
        topic = next((n for n in tnodes if n["key"] == cq["primary_topic_l2"]), None)
        if topic:
            qtopic_edges.append({
                "edge_id": stable_id("QTE", cq["canonical_question_id"], topic["node_id"]),
                "canonical_question_id": cq["canonical_question_id"], "topic_node_id": topic["node_id"],
                "relation_type": "primary", "confidence": cq["classification_confidence"],
                "reason_zh": f"根据题面关键词归入 {topic['key']}。", "review_status": cq["review_status"],
            })
        for mat, rel, reason, conf in choose_materials(cq["canonical_prompt"], cq["part"], mnodes):
            qmat_edges.append({
                "edge_id": stable_id("QME", cq["canonical_question_id"], mat["material_node_id"], rel),
                "canonical_question_id": cq["canonical_question_id"], "material_node_id": mat["material_node_id"],
                "relation_type": rel, "weight": conf, "reason_zh": reason,
                "required_adaptation": "替换为学习者自己的真实经历、事实或观点。", "confidence": conf,
                "review_status": "needs_review" if conf < 0.45 else "ok",
            })
    update_tree_counts(tnodes, mnodes, canonical, qtopic_edges, qmat_edges)
    return variants, canonical, clusters, [], tnodes, mnodes, qtopic_edges, qmat_edges, review


def infer_object_type(prompt: str) -> str:
    p = prompt.lower()
    for typ, words in {
        "person": ["who", "person", "people", "friend", "teacher", "family"],
        "place": ["where", "place", "city", "hometown", "building"],
        "object": ["object", "thing", "item", "gift", "phone", "book"],
        "experience": ["time when", "experience", "event", "occasion"],
        "viewpoint": ["why", "should", "agree", "opinion"],
    }.items():
        if any(w in p for w in words):
            return typ
    return "question"


def review_item(entity_type: str, entity_id: str, issue_type: str, priority: str, current: str, candidates: str, evidence: str, action: str) -> dict[str, Any]:
    return {
        "review_item_id": stable_id("REV", entity_type, entity_id, issue_type),
        "entity_type": entity_type, "entity_id": entity_id, "issue_type": issue_type,
        "priority": priority, "current_value": current, "candidate_values": candidates,
        "evidence": evidence, "recommended_action": action, "status": "open",
        "reviewer": "", "reviewed_at": "",
    }


def update_tree_counts(tnodes: list[dict[str, Any]], mnodes: list[dict[str, Any]], canonical: list[dict[str, Any]], qtopic_edges: list[dict[str, Any]], qmat_edges: list[dict[str, Any]]) -> None:
    cq_by_id = {q["canonical_question_id"]: q for q in canonical}
    topic_counts = Counter(e["topic_node_id"] for e in qtopic_edges)
    for node in tnodes:
        reps = [e["canonical_question_id"] for e in qtopic_edges if e["topic_node_id"] == node["node_id"]][:5]
        node["representative_question_ids"] = json_list(reps)
        node["canonical_question_count"] = topic_counts[node["node_id"]]
    mat_to_qs = defaultdict(list)
    for edge in qmat_edges:
        mat_to_qs[edge["material_node_id"]].append(edge["canonical_question_id"])
    max_cov = max([len(v) for v in mat_to_qs.values()] or [1])
    for node in mnodes:
        qs = sorted(set(mat_to_qs[node["material_node_id"]]))
        parts = sorted(set(cq_by_id[q]["part"] for q in qs if q in cq_by_id))
        topics = sorted(set(cq_by_id[q]["primary_topic_l2"] for q in qs if q in cq_by_id))
        part_factor = len(parts) / 3 if parts else 0
        topic_factor = min(1, len(topics) / 5) if topics else 0
        coverage = len(qs) / max_cov if max_cov else 0
        node["related_question_ids"] = json_list(qs)
        node["coverage_count"] = len(qs)
        node["part_coverage"] = json_list(parts)
        node["topic_coverage"] = json_list(topics)
        node["reuse_score"] = round(coverage * max(0.4, part_factor) * max(0.4, topic_factor) * 1.0, 4)


def output_all(output_dir: Path, sources: list[dict[str, Any]], variants: list[dict[str, Any]], canonical: list[dict[str, Any]], clusters: list[dict[str, Any]], relations: list[dict[str, Any]], tnodes: list[dict[str, Any]], mnodes: list[dict[str, Any]], qtopic_edges: list[dict[str, Any]], qmat_edges: list[dict[str, Any]], review: list[dict[str, Any]], run_id: str, input_dir: Path) -> None:
    for sub in ["data", "taxonomy", "review", "reports", "inventory"]:
        (output_dir / sub).mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "data" / "questions_normalized.csv", variants, QUESTION_FIELDS)
    write_csv(output_dir / "data" / "question_variants.csv", variants, QUESTION_FIELDS)
    write_csv(output_dir / "data" / "canonical_questions.csv", canonical, [
        "canonical_question_id", "canonical_prompt", "part", "primary_topic_l1", "primary_topic_l2",
        "primary_topic_l3", "intent_tags_json", "material_slot_ids_json", "classification_confidence", "review_status",
    ])
    write_csv(output_dir / "data" / "duplicate_clusters.csv", clusters, ["duplicate_cluster_id", "canonical_question_id", "relation_type", "variant_count", "review_status"])
    write_csv(output_dir / "data" / "question_relations.csv", relations, ["relation_id", "source_question_id", "target_question_id", "relation_type", "score", "evidence", "review_status"])
    write_csv(output_dir / "taxonomy" / "topic_nodes.csv", tnodes, ["node_id", "key", "label_zh", "label_en", "level", "parent_id", "definition", "include_rules", "exclude_rules", "aliases", "representative_question_ids", "canonical_question_count"])
    write_csv(output_dir / "taxonomy" / "material_nodes.csv", mnodes, ["material_node_id", "material_type", "key", "label_zh", "label_en", "definition", "parent_id", "aliases", "required_fields", "optional_fields", "story_or_argument_structure", "usable_parts", "recommended_topic_paths", "related_question_ids", "coverage_count", "part_coverage", "topic_coverage", "reuse_score", "example_placeholder_zh", "review_status"])
    write_csv(output_dir / "data" / "question_topic_edges.csv", qtopic_edges, ["edge_id", "canonical_question_id", "topic_node_id", "relation_type", "confidence", "reason_zh", "review_status"])
    write_csv(output_dir / "data" / "question_material_edges.csv", qmat_edges, ["edge_id", "canonical_question_id", "material_node_id", "relation_type", "weight", "reason_zh", "required_adaptation", "confidence", "review_status"])
    write_csv(output_dir / "data" / "material_question_coverage.csv", [{
        "material_node_id": m["material_node_id"], "key": m["key"], "coverage_count": m["coverage_count"],
        "part_coverage": m["part_coverage"], "topic_coverage": m["topic_coverage"], "reuse_score": m["reuse_score"],
    } for m in mnodes], ["material_node_id", "key", "coverage_count", "part_coverage", "topic_coverage", "reuse_score"])
    write_csv(output_dir / "review" / "review_queue.csv", review, REVIEW_FIELDS)

    topic_tree = {"nodes": tnodes}
    material_tree = {"nodes": mnodes}
    (output_dir / "taxonomy" / "topic_tree.json").write_text(json.dumps(topic_tree, ensure_ascii=False, indent=2), encoding="utf-8")
    (output_dir / "taxonomy" / "material_tree.json").write_text(json.dumps(material_tree, ensure_ascii=False, indent=2), encoding="utf-8")
    write_yaml(output_dir / "taxonomy" / "topic_tree.yaml", topic_tree)
    write_yaml(output_dir / "taxonomy" / "material_tree.yaml", material_tree)
    build_database(output_dir, sources, variants, canonical, tnodes, mnodes, qtopic_edges, qmat_edges, relations, review, run_id, input_dir)
    write_reports(output_dir, sources, variants, canonical, clusters, tnodes, mnodes, review)


def build_database(output_dir: Path, sources: list[dict[str, Any]], variants: list[dict[str, Any]], canonical: list[dict[str, Any]], tnodes: list[dict[str, Any]], mnodes: list[dict[str, Any]], qtopic_edges: list[dict[str, Any]], qmat_edges: list[dict[str, Any]], relations: list[dict[str, Any]], review: list[dict[str, Any]], run_id: str, input_dir: Path) -> None:
    db = output_dir / "ielts_speaking_tree.db"
    if db.exists():
        db.unlink()
    schema = (SQL_DIR / "schema.sql").read_text(encoding="utf-8")
    (output_dir / "schema.sql").write_text(schema, encoding="utf-8")
    (output_dir / "example_queries.sql").write_text((SQL_DIR / "example_queries.sql").read_text(encoding="utf-8"), encoding="utf-8")
    con = sqlite3.connect(db)
    con.executescript(schema)
    insert_rows(con, "source_files", sources, SOURCE_FIELDS)
    insert_rows(con, "canonical_questions", canonical, ["canonical_question_id", "canonical_prompt", "part", "primary_topic_l1", "primary_topic_l2", "primary_topic_l3", "intent_tags_json", "material_slot_ids_json", "classification_confidence", "review_status"])
    insert_rows(con, "question_variants", variants, QUESTION_FIELDS)
    insert_rows(con, "topic_nodes", tnodes, ["node_id", "key", "label_zh", "label_en", "level", "parent_id", "definition", "include_rules", "exclude_rules", "aliases", "representative_question_ids", "canonical_question_count"])
    insert_rows(con, "material_nodes", mnodes, ["material_node_id", "material_type", "key", "label_zh", "label_en", "definition", "parent_id", "aliases", "required_fields", "optional_fields", "story_or_argument_structure", "usable_parts", "recommended_topic_paths", "related_question_ids", "coverage_count", "part_coverage", "topic_coverage", "reuse_score", "example_placeholder_zh", "review_status"])
    insert_rows(con, "question_topic_edges", qtopic_edges, ["edge_id", "canonical_question_id", "topic_node_id", "relation_type", "confidence", "reason_zh", "review_status"])
    insert_rows(con, "question_material_edges", qmat_edges, ["edge_id", "canonical_question_id", "material_node_id", "relation_type", "weight", "reason_zh", "required_adaptation", "confidence", "review_status"])
    insert_rows(con, "question_relations", relations, ["relation_id", "source_question_id", "target_question_id", "relation_type", "score", "evidence", "review_status"])
    insert_rows(con, "review_queue", review, REVIEW_FIELDS)
    insert_rows(con, "pipeline_runs", [{
        "run_id": run_id, "started_at": datetime.now(timezone.utc).isoformat(),
        "input_dir": str(input_dir), "output_dir": str(output_dir),
        "source_count": len(sources), "question_variant_count": len(variants),
        "canonical_question_count": len(canonical), "review_item_count": len(review), "status": "success",
    }], ["run_id", "started_at", "input_dir", "output_dir", "source_count", "question_variant_count", "canonical_question_count", "review_item_count", "status"])
    con.commit()
    con.close()


def insert_rows(con: sqlite3.Connection, table: str, rows: list[dict[str, Any]], fields: list[str]) -> None:
    if not rows:
        return
    sql = f"INSERT INTO {table} ({','.join(fields)}) VALUES ({','.join(['?'] * len(fields))})"
    values = []
    for r in rows:
        row = []
        for f in fields:
            value = r.get(f, "")
            if f == "parent_id" and value == "":
                value = None
            row.append(value)
        values.append(row)
    con.executemany(sql, values)


def write_reports(output_dir: Path, sources: list[dict[str, Any]], variants: list[dict[str, Any]], canonical: list[dict[str, Any]], clusters: list[dict[str, Any]], tnodes: list[dict[str, Any]], mnodes: list[dict[str, Any]], review: list[dict[str, Any]]) -> None:
    part_counts = Counter(q["part"] for q in canonical)
    topic_l1 = Counter(q["primary_topic_l1"] for q in canonical if q.get("primary_topic_l1"))
    mat_roots = Counter(m["material_type"] for m in mnodes if m["parent_id"])
    compression = 0 if not variants else 1 - (len(canonical) / len(variants))
    top_mats = sorted([m for m in mnodes if m["parent_id"]], key=lambda x: (-int(x["coverage_count"]), -float(x["reuse_score"]), x["key"]))
    summary = [
        "# Executive Summary",
        "",
        f"- Scanned source files: {len(sources)}; text-extracted sources: {sum(1 for s in sources if s['extraction_status'] == 'text_extracted')}.",
        f"- Question variants: {len(variants)}; canonical questions: {len(canonical)}.",
        f"- Duplicate compression ratio: {compression:.2%}.",
        f"- Part distribution: {dict(part_counts)}.",
        f"- Topic tree nodes: L1={sum(1 for n in tnodes if n['level']==1)}, L2={sum(1 for n in tnodes if n['level']==2)}, L3=0.",
        f"- Material child nodes by root: {dict(mat_roots)}.",
        f"- Top 20 reusable materials cover {sum(int(m['coverage_count']) for m in top_mats[:20])} canonical-question links.",
        f"- Manual review items: {len(review)}.",
        "- Current data gap: scanned PDFs without a text layer require OCR before question extraction." if not variants else "- Current data gap: low-confidence classifications should be reviewed first.",
        "- Next manual work: run OCR for image-only PDFs; review low-confidence topic/material edges; confirm rights status before publication.",
        "",
        "Rights note: topic classification and material trees can be public as original structure, but publishing original prompts requires separate verification.",
    ]
    (output_dir / "reports" / "executive_summary.md").write_text("\n".join(summary), encoding="utf-8")
    quality = [
        "# Data Quality Report", "",
        f"- Sources with OCR required: {sum(1 for s in sources if s['extraction_status'] == 'ocr_required')}",
        f"- Variants with stable IDs: {len([q for q in variants if q['question_variant_id']])}/{len(variants)}",
        f"- Canonical questions with primary topic or review: {len(canonical)}/{len(canonical)}",
        f"- Question-material edges with reason: {0 if not canonical else 'see CSV'}",
        f"- Foreign-key validation: run `python -m ielts_tree_pipeline.cli validate --output {output_dir}`.",
    ]
    (output_dir / "reports" / "data_quality_report.md").write_text("\n".join(map(str, quality)), encoding="utf-8")
    (output_dir / "reports" / "taxonomy_changelog.md").write_text("# Taxonomy Changelog\n\nNo L1 topic changes were made from the seed taxonomy.\n", encoding="utf-8")
    write_csv(output_dir / "reports" / "topic_distribution.csv", [{"topic": k, "count": v} for k, v in sorted(topic_l1.items())], ["topic", "count"])
    write_csv(output_dir / "reports" / "material_distribution.csv", [{"material_type": k, "count": v} for k, v in sorted(mat_roots.items())], ["material_type", "count"])
    write_csv(output_dir / "reports" / "manual_review_sample.csv", load_csv(output_dir / "review" / "review_queue.csv")[:100], REVIEW_FIELDS)
    top_lines = ["# Top Reusable Materials", ""]
    for m in top_mats[:30]:
        top_lines.append(f"- `{m['key']}`: covers {m['coverage_count']} questions, parts={m['part_coverage']}, topics={m['topic_coverage']}, reuse_score={m['reuse_score']}.")
    (output_dir / "reports" / "top_reusable_materials.md").write_text("\n".join(top_lines), encoding="utf-8")
    overview = ["# Tree Overview", "", "## Topic Tree", "", "```mermaid", "graph TD"]
    for n in tnodes:
        label = f"{n['key']} ({n['canonical_question_count']})"
        if n["parent_id"]:
            overview.append(f"  {n['parent_id']} --> {n['node_id']}[\"{label}\"]")
        else:
            overview.append(f"  {n['node_id']}[\"{label}\"]")
    overview += ["```", "", "## Material Tree", "", "```mermaid", "graph TD"]
    for n in mnodes:
        label = f"{n['key']} ({n['coverage_count']})"
        if n["parent_id"]:
            overview.append(f"  {n['parent_id']} --> {n['material_node_id']}[\"{label}\"]")
        else:
            overview.append(f"  {n['material_node_id']}[\"{label}\"]")
    overview.append("```")
    (output_dir / "reports" / "tree_overview.md").write_text("\n".join(overview), encoding="utf-8")


def validate_output(output_dir: Path) -> int:
    errors = []
    required = [
        output_dir / "inventory" / "source_inventory.csv",
        output_dir / "data" / "questions_normalized.csv",
        output_dir / "data" / "canonical_questions.csv",
        output_dir / "taxonomy" / "topic_tree.json",
        output_dir / "taxonomy" / "material_tree.json",
        output_dir / "review" / "review_queue.csv",
        output_dir / "ielts_speaking_tree.db",
    ]
    for path in required:
        if not path.exists():
            errors.append(f"missing {path}")
    if (output_dir / "ielts_speaking_tree.db").exists():
        con = sqlite3.connect(output_dir / "ielts_speaking_tree.db")
        con.execute("PRAGMA foreign_keys=ON")
        fk = con.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            errors.append(f"foreign_key_check failed: {fk}")
        con.close()
    for tree_name in ["topic_tree.json", "material_tree.json"]:
        tree = json.loads((output_dir / "taxonomy" / tree_name).read_text(encoding="utf-8"))
        ids = {n.get("node_id") or n.get("material_node_id") for n in tree["nodes"]}
        for n in tree["nodes"]:
            pid = n.get("parent_id")
            if pid and pid not in ids:
                errors.append(f"{tree_name} missing parent {pid}")
    if errors:
        print("VALIDATION FAILED")
        for e in errors:
            print(f"- {e}")
        return 1
    print("VALIDATION PASSED")
    return 0


def run_build(args: argparse.Namespace) -> int:
    input_dir = Path(args.input).resolve()
    output_dir = Path(args.output).resolve()
    run_id = stable_id("RUN", datetime.now(timezone.utc).isoformat(), input_dir, output_dir)
    sources, texts = inventory_sources(input_dir, output_dir, args.include)
    variants, canonical, clusters, relations, tnodes, mnodes, qtopic_edges, qmat_edges, review = build_questions(sources, texts, output_dir)
    output_all(output_dir, sources, variants, canonical, clusters, relations, tnodes, mnodes, qtopic_edges, qmat_edges, review, run_id, input_dir)
    print(f"Build complete: sources={len(sources)}, variants={len(variants)}, canonical={len(canonical)}, review={len(review)}")
    return 0


def run_inventory(args: argparse.Namespace) -> int:
    output = Path(args.output).resolve()
    rows, _ = inventory_sources(Path(args.input).resolve(), output, args.include)
    print(f"Inventory complete: {len(rows)} source files -> {output / 'inventory' / 'source_inventory.csv'}")
    return 0


def run_sample(args: argparse.Namespace) -> int:
    output = Path(args.output).resolve()
    sources, texts = inventory_sources(Path(args.input).resolve(), output, args.include)
    variants, *_ = build_questions(sources, texts, output)
    sample = variants[: args.limit]
    write_csv(output / "reports" / "manual_review_sample.csv", sample, QUESTION_FIELDS)
    print(f"Sample complete: {len(sample)} question rows")
    return 0


def run_ocr(args: argparse.Namespace) -> int:
    pdf = Path(args.pdf).resolve()
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if fitz is None:
        raise RuntimeError("PyMuPDF is required for PDF rendering.")
    if PaddleOCR is None:
        raise RuntimeError("PaddleOCR is not installed.")
    doc = fitz.open(str(pdf))
    ocr = PaddleOCR(lang=args.lang, use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False)
    image_dir = output.parent / "artifacts" / "ocr_work" / stable_id("ocr_pages", pdf.name, length=10)
    image_dir.mkdir(parents=True, exist_ok=True)
    start = max(1, args.start_page)
    end = min(doc.page_count, args.end_page or doc.page_count)
    chunks = []
    for page_no in range(start, end + 1):
        img = image_dir / f"page_{page_no:03d}.png"
        if not img.exists():
            pix = doc.load_page(page_no - 1).get_pixmap(matrix=fitz.Matrix(args.scale, args.scale), alpha=False)
            pix.save(str(img))
        res = ocr.predict(str(img))
        texts = res[0].get("rec_texts", []) if res else []
        page_text = "\n".join(texts)
        chunks.append(f"\n[page {page_no}]\n{page_text}")
        if page_no % 10 == 0 or page_no == end:
            print(f"OCR page {page_no}/{end}")
    output.write_text("\n".join(chunks), encoding="utf-8")
    print(f"OCR complete: {output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ielts-tree")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ["inventory", "sample", "build"]:
        p = sub.add_parser(name)
        p.add_argument("--input", default="./data/raw/ielts_speaking_10y")
        p.add_argument("--output", default="./artifacts/ielts_speaking_tree")
        p.add_argument("--include", default=None)
        if name == "sample":
            p.add_argument("--limit", type=int, default=100)
    v = sub.add_parser("validate")
    v.add_argument("--output", default="./artifacts/ielts_speaking_tree")
    o = sub.add_parser("ocr")
    o.add_argument("--pdf", required=True)
    o.add_argument("--output", required=True)
    o.add_argument("--lang", default="en")
    o.add_argument("--scale", type=float, default=1.35)
    o.add_argument("--start-page", type=int, default=1)
    o.add_argument("--end-page", type=int, default=None)
    args = parser.parse_args(argv)
    if args.command == "inventory":
        return run_inventory(args)
    if args.command == "sample":
        return run_sample(args)
    if args.command == "build":
        return run_build(args)
    if args.command == "validate":
        return validate_output(Path(args.output).resolve())
    if args.command == "ocr":
        return run_ocr(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
