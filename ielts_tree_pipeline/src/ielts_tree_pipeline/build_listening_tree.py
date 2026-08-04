from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import fitz
import yaml

try:
    from paddleocr import PaddleOCR
except Exception:  # pragma: no cover
    PaddleOCR = None


OUT_FIELDS = [
    "item_id", "book", "test", "part", "question_range", "task_type",
    "scene_l1", "scene_l2", "topic", "prompt_summary", "source_file",
    "source_pages", "extract_method", "confidence", "review_note",
]


KNOWN_STARTS = {
    10: [3, 26, 50, 73],
    11: [9, 32, 56, 79],
    12: [11, 31, 54, 75],
    13: [11, 33, 55, 77],
    14: [11, 33, 54, 76],
    15: [11, 32, 53, 75],
    16: [10, 31, 55, 75],
    17: [10, 31, 53, 75],
    18: [11, 33, 55, 77],
    19: [12, 35, 57, 80],
    20: [12, 34, 55, 77],
}


TASK_PATTERNS = [
    ("map_plan_labeling", r"Label the (map|plan|diagram)|map below|plan below"),
    ("multiple_choice", r"Choose the correct letter|Choose TWO letters|Choose THREE letters"),
    ("matching", r"What .* say about each|Match|Which .* mentions|Choose .* from the box"),
    ("form_completion", r"Complete the form below"),
    ("table_completion", r"Complete the table below"),
    ("flowchart_completion", r"Complete the flow-?chart below"),
    ("summary_completion", r"Complete the summary below"),
    ("note_completion", r"Complete the notes below"),
    ("sentence_completion", r"Complete the sentences below"),
    ("short_answer", r"Answer the questions below"),
]


SCENE_RULES = [
    ("Everyday transactions", "Travel and accommodation", ["hotel", "hostel", "tour", "holiday", "trip", "travel", "airport", "train", "boat", "route", "lighthouse"]),
    ("Everyday transactions", "Services and bookings", ["booking", "reservation", "appointment", "club", "membership", "course", "class", "restaurant", "insurance", "crime report"]),
    ("Everyday transactions", "Work and volunteering", ["job", "work", "volunteer", "conservation", "apprentice", "company", "employment"]),
    ("Public and community life", "Parks and environment", ["park", "garden", "beach", "wildlife", "reserve", "recycling", "environment", "river", "island"]),
    ("Public and community life", "Culture and events", ["museum", "festival", "theatre", "arts", "music", "cookery", "exhibition", "history"]),
    ("Public and community life", "Facilities and orientation", ["library", "campus", "building", "centre", "map", "plan", "house", "farm", "town"]),
    ("Education and research", "Student discussion", ["students", "presentation", "project", "research", "assignment", "seminar", "module", "essay"]),
    ("Education and research", "Course and training", ["course", "study", "school", "university", "training", "lecture"]),
    ("Academic lecture", "Science and technology", ["science", "technology", "medical", "brain", "energy", "marine", "engine", "robot", "data"]),
    ("Academic lecture", "Nature and archaeology", ["animals", "animal", "bird", "bear", "forest", "archaeology", "ancient", "fields", "labyrinth"]),
    ("Academic lecture", "Business and society", ["business", "marketing", "consumer", "social", "urban", "transport", "design"]),
]


def stable_id(*parts: Any) -> str:
    raw = "|".join(str(p) for p in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def normalize(text: str) -> str:
    text = text.replace("\u2003", " ").replace("\ufeff", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def page_text(doc: fitz.Document, page_no: int) -> str:
    return normalize(doc.load_page(page_no - 1).get_text("text"))


def ocr_page(pdf: Path, doc: fitz.Document, page_no: int, out_dir: Path, ocr: Any) -> str:
    cache = out_dir / f"cambridge_{book_number(pdf)}_page_{page_no:03d}.txt"
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    img_dir = out_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    img = img_dir / f"cambridge_{book_number(pdf)}_page_{page_no:03d}.png"
    if not img.exists():
        pix = doc.load_page(page_no - 1).get_pixmap(matrix=fitz.Matrix(1.2, 1.2), alpha=False)
        pix.save(str(img))
    res = ocr.predict(str(img))
    texts = res[0].get("rec_texts", []) if res else []
    text = normalize("\n".join(texts))
    cache.write_text(text, encoding="utf-8")
    return text


def book_number(path: Path) -> int:
    m = re.search(r"(\d+)", path.name)
    if not m:
        raise ValueError(f"Cannot infer book number from {path}")
    return int(m.group(1))


def get_listening_pages(pdf: Path, out_dir: Path, ocr: Any | None) -> list[dict[str, Any]]:
    book = book_number(pdf)
    doc = fitz.open(str(pdf))
    starts = KNOWN_STARTS[book]
    pages: list[dict[str, Any]] = []
    for test_idx, start in enumerate(starts, start=1):
        for page_no in range(start, min(start + 9, doc.page_count + 1)):
            txt = page_text(doc, page_no)
            method = "text_layer"
            if len(txt) < 30:
                if ocr is None:
                    continue
                txt = ocr_page(pdf, doc, page_no, out_dir, ocr)
                method = "paddleocr"
            if page_no > start and re.search(r"^\s*(?:Test\s*\d+\s*)?READING\b|READING\s+PASSAGE", txt, re.I):
                break
            pages.append({
                "book": book,
                "test": test_idx,
                "page_no": page_no,
                "text": txt,
                "method": method,
                "source_file": pdf.name,
            })
    return pages


def split_part_blocks(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    by_test = defaultdict(list)
    for p in pages:
        by_test[(p["book"], p["test"])].append(p)
    for (book, test), tpages in sorted(by_test.items()):
        assigned: dict[int, list[dict[str, Any]]] = {1: [], 2: [], 3: [], 4: []}
        current_part = 1
        for p in sorted(tpages, key=lambda x: x["page_no"]):
            part = infer_part_from_page(p["text"]) or current_part
            current_part = part
            assigned[part].append(p)
        for part in range(1, 5):
            part_pages = assigned[part]
            if not part_pages:
                blocks.append({
                    "book": book,
                    "test": test,
                    "part": part,
                    "text": f"Missing extracted text for Cambridge {book} Test {test} Part {part}",
                    "source_pages": "",
                    "source_file": tpages[0]["source_file"],
                    "extract_method": "missing",
                })
                continue
            block = "\n".join(f"\n[page {p['page_no']}]\n{p['text']}" for p in part_pages)
            page_nums = [p["page_no"] for p in part_pages]
            blocks.append({
                "book": book,
                "test": test,
                "part": part,
                "text": block,
                "source_pages": ",".join(map(str, page_nums)),
                "source_file": tpages[0]["source_file"],
                "extract_method": "+".join(sorted(set(p["method"] for p in tpages if p["page_no"] in page_nums))),
            })
    return dedupe_blocks(blocks)


def infer_part_from_page(text: str) -> int | None:
    text = normalize(text)
    upper = text.upper()
    heading = re.search(r"\b(?:SECTION|PART)\s*([1-4])\b", upper)
    ranges = []
    for m in re.finditer(r"Questions?\s*(\d{1,4})(?:\s*[-–+一—]\s*(\d{1,2}))?", text, re.I):
        start_raw = m.group(1)
        end_raw = m.group(2)
        if end_raw:
            start = int(start_raw)
            end = int(end_raw)
        else:
            compact = int(start_raw)
            if compact in {110, 1120, 2130, 3140}:
                start, end = {110: (1, 10), 1120: (11, 20), 2130: (21, 30), 3140: (31, 40)}[compact]
            elif compact in {1416, 1720, 2730, 3640, 2126}:
                start, end = {
                    1416: (14, 16), 1720: (17, 20), 2730: (27, 30),
                    3640: (36, 40), 2126: (21, 26),
                }[compact]
            else:
                start, end = compact, compact
        ranges.append((start, end))
    if ranges:
        start = min(r[0] for r in ranges)
        if start <= 10:
            return 1
        if start <= 20:
            return 2
        if start <= 30:
            return 3
        return 4
    if heading:
        return int(heading.group(1))
    return None


def dedupe_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    result = []
    for b in blocks:
        key = (b["book"], b["test"], b["part"])
        if key in seen:
            continue
        seen.add(key)
        result.append(b)
    return result


def classify_block(block: dict[str, Any]) -> dict[str, Any]:
    text = normalize(block["text"])
    clean = re.sub(r"\[page\s+\d+\]", " ", text)
    qrange = infer_question_range(clean, block["part"])
    task = infer_task_type(clean)
    topic = infer_topic(clean)
    scene_l1, scene_l2, scene_conf = infer_scene(clean, block["part"])
    item = {
        "item_id": f"LIS_C{block['book']}_T{block['test']}_P{block['part']}_{stable_id(clean)}",
        "book": f"Cambridge {block['book']}",
        "test": f"Test {block['test']}",
        "part": f"Part {block['part']}",
        "question_range": qrange,
        "task_type": task,
        "scene_l1": scene_l1,
        "scene_l2": scene_l2,
        "topic": topic,
        "prompt_summary": summarize(clean),
        "source_file": block["source_file"],
        "source_pages": block["source_pages"],
        "extract_method": block["extract_method"],
        "confidence": scene_conf,
        "review_note": "" if scene_conf >= 0.55 else "low scene confidence; review topic manually",
    }
    return item


def infer_question_range(text: str, part: int) -> str:
    m = re.search(r"Questions?\s+(\d+)\s*[-–]\s*(\d+)", text, re.I)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    return {1: "1-10", 2: "11-20", 3: "21-30", 4: "31-40"}.get(part, "unknown")


def infer_task_type(text: str) -> str:
    for name, pat in TASK_PATTERNS:
        if re.search(pat, text, re.I):
            return name
    return "mixed_or_unknown"


def infer_scene(text: str, part: int) -> tuple[str, str, float]:
    low = text.lower()
    best = ("Other", "Needs review", 0)
    for l1, l2, words in SCENE_RULES:
        score = sum(1 for w in words if w in low)
        if score > best[2]:
            best = (l1, l2, score)
    if best[2] == 0:
        defaults = {
            1: ("Everyday transactions", "Services and bookings"),
            2: ("Public and community life", "Facilities and orientation"),
            3: ("Education and research", "Student discussion"),
            4: ("Academic lecture", "Science and technology"),
        }
        l1, l2 = defaults.get(part, ("Other", "Needs review"))
        return l1, l2, 0.45
    return best[0], best[1], min(0.95, 0.45 + best[2] * 0.12)


def infer_topic(text: str) -> str:
    lines = [normalize(x) for x in text.splitlines() if normalize(x)]
    skip = re.compile(r"^(SECTION|PART|Questions?|Complete|Write|Choose|Label|What|Which|[A-E]\b|Test|Listening|page|\d+)", re.I)
    candidates = []
    for line in lines:
        line = re.sub(r"^\W+", "", line)
        if 3 <= len(line) <= 80 and not skip.search(line):
            if len(re.findall(r"[A-Za-z]", line)) >= 5:
                candidates.append(line)
    if candidates:
        return candidates[0][:80]
    return "Topic needs review"


def summarize(text: str) -> str:
    topic = infer_topic(text)
    qtype = infer_task_type(text).replace("_", " ")
    return f"{topic}; {qtype}"


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUT_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in OUT_FIELDS})


def build_tree(rows: list[dict[str, Any]]) -> dict[str, Any]:
    root = {"name": "Cambridge IELTS 10-20 Listening", "children": []}
    by_l1 = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r in rows:
        by_l1[r["scene_l1"]][r["scene_l2"]][r["task_type"]].append(r)
    for l1 in sorted(by_l1):
        l1_node = {"name": l1, "children": []}
        for l2 in sorted(by_l1[l1]):
            l2_node = {"name": l2, "children": []}
            for task in sorted(by_l1[l1][l2]):
                task_node = {"name": task, "children": []}
                for r in sorted(by_l1[l1][l2][task], key=lambda x: (x["book"], x["test"], x["part"])):
                    src = f"{r['book']} {r['test']} {r['part']} Q{r['question_range']} p.{r['source_pages']}"
                    task_node["children"].append({
                        "name": f"{r['topic']} ({src})",
                        "source": src,
                        "item_id": r["item_id"],
                    })
                l2_node["children"].append(task_node)
            l1_node["children"].append(l2_node)
        root["children"].append(l1_node)
    return root


def mermaid(tree: dict[str, Any]) -> str:
    lines = ["```mermaid", "graph TD"]
    counter = 0

    def node_id() -> str:
        nonlocal counter
        counter += 1
        return f"N{counter}"

    def label(s: str) -> str:
        s = re.sub(r"[\n\r]+", " ", s)
        return s.replace('"', "'")[:160]

    def walk(node: dict[str, Any], parent: str | None = None) -> None:
        nid = node_id()
        lines.append(f'  {nid}["{label(node["name"])}"]')
        if parent:
            lines.append(f"  {parent} --> {nid}")
        for child in node.get("children", []):
            walk(child, nid)

    walk(tree)
    lines.append("```")
    return "\n".join(lines)


def markdown_report(path: Path, rows: list[dict[str, Any]], tree: dict[str, Any]) -> None:
    counts = Counter((r["scene_l1"], r["scene_l2"]) for r in rows)
    lines = [
        "# Cambridge IELTS 10-20 Listening Classification Tree",
        "",
        f"Total listening part blocks: {len(rows)}.",
        "",
        "## Scene Distribution",
        "",
    ]
    for (l1, l2), c in sorted(counts.items(), key=lambda x: (-x[1], x[0])):
        lines.append(f"- {l1} / {l2}: {c}")
    lines += ["", "## Tree", "", mermaid(tree), "", "## Leaves", ""]
    for r in sorted(rows, key=lambda x: (x["scene_l1"], x["scene_l2"], x["task_type"], x["book"], x["test"], x["part"])):
        lines.append(f"- {r['scene_l1']} > {r['scene_l2']} > {r['task_type']} > {r['topic']} [{r['book']} {r['test']} {r['part']} Q{r['question_range']}, p.{r['source_pages']}]")
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default=".")
    ap.add_argument("--output-dir", default="artifacts/listening_tree_10_20")
    args = ap.parse_args()
    root = Path(args.input_dir).resolve()
    out = Path(args.output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    ocr_dir = out / "ocr_cache"
    ocr_dir.mkdir(parents=True, exist_ok=True)
    pdfs = []
    for n in range(10, 21):
        matches = list(root.glob(f"剑{n}*.pdf"))
        if matches:
            pdfs.append(matches[0])
    if not pdfs:
        raise SystemExit("No 剑10-20 PDFs found.")
    ocr = None
    if PaddleOCR is not None:
        if PaddleOCR is None:
            raise RuntimeError("PaddleOCR is required for scanned PDFs.")
        ocr = PaddleOCR(lang="en", use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False)
    pages = []
    for pdf in pdfs:
        book_pages = get_listening_pages(pdf, ocr_dir, ocr)
        pages.extend(book_pages)
        print(f"Cambridge {book_number(pdf)}: listening pages={len(book_pages)}")
    blocks = split_part_blocks(pages)
    rows = [classify_block(b) for b in blocks]
    rows = sorted(rows, key=lambda r: (int(r["book"].split()[-1]), int(r["test"].split()[-1]), int(r["part"].split()[-1])))
    tree = build_tree(rows)
    write_csv(out / "listening_items.csv", rows)
    (out / "listening_tree.json").write_text(json.dumps(tree, ensure_ascii=False, indent=2), encoding="utf-8")
    write_yaml = yaml.safe_dump(tree, allow_unicode=True, sort_keys=False)
    (out / "listening_tree.yaml").write_text(write_yaml, encoding="utf-8")
    markdown_report(out / "listening_tree.md", rows, tree)
    review = [r for r in rows if r["review_note"]]
    write_csv(out / "review_items.csv", review)
    print(f"Done: items={len(rows)}, review={len(review)}, output={out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
