import json
import sqlite3
from pathlib import Path

from ielts_tree_pipeline.cli import (
    build_questions,
    inventory_sources,
    normalize_text,
    split_question_lines,
    stable_id,
    validate_output,
    run_build,
)


def test_normalize_keeps_meaning():
    assert normalize_text("  Why   do you like  books ? ") == "Why do you like books ?"


def test_stable_id_is_repeatable():
    assert stable_id("Q", "a", "b") == stable_id("Q", "a", "b")


def test_question_extraction_parts():
    text = """
    Part 1
    Work
    Do you work or study?
    Why did you choose it?
    Part 2
    Describe a teacher who helped you.
    Part 3
    Why are teachers important?
    """
    rows = split_question_lines(text)
    assert ("part_1", "Work", "Do you work or study?") in rows
    assert any(r[0] == "part_2" for r in rows)
    assert any(r[0] == "part_3" for r in rows)


def test_build_on_synthetic_text(tmp_path):
    src = tmp_path / "input"
    out = tmp_path / "out"
    src.mkdir()
    (src / "sample.txt").write_text("Part 1\nStudy\nDo you work or study?\nPart 3\nWhy is education important?", encoding="utf-8")
    sources, texts = inventory_sources(src, out)
    variants, canonical, *_rest = build_questions(sources, texts, out)
    assert len(variants) == 2
    assert len(canonical) == 2


def test_validate_minimal_build(tmp_path):
    src = tmp_path / "input"
    out = tmp_path / "out"
    src.mkdir()
    (src / "sample.txt").write_text("Part 1\nBooks\nDo you like reading books?", encoding="utf-8")
    class Args:
        input = str(src)
        output = str(out)
        include = None
    assert run_build(Args()) == 0
    assert validate_output(out) == 0
    con = sqlite3.connect(out / "ielts_speaking_tree.db")
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    con.close()
