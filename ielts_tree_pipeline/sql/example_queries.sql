-- 1. All Part 2 questions that can use a teacher material.
SELECT cq.canonical_question_id, cq.canonical_prompt
FROM canonical_questions cq
JOIN question_material_edges qme ON qme.canonical_question_id = cq.canonical_question_id
JOIN material_nodes mn ON mn.material_node_id = qme.material_node_id
WHERE cq.part = 'part_2' AND mn.key = 'teacher';

-- 2. Questions waiting for OCR.
SELECT * FROM review_queue WHERE issue_type = 'ocr_required';

-- 3. Topic distribution.
SELECT primary_topic_l1, COUNT(*) FROM canonical_questions GROUP BY primary_topic_l1;

-- 4. Part distribution.
SELECT part, COUNT(*) FROM canonical_questions GROUP BY part;

-- 5. Highest reuse materials.
SELECT key, label_en, coverage_count, reuse_score FROM material_nodes ORDER BY reuse_score DESC, key LIMIT 30;

-- 6. Source extraction status.
SELECT file_name, extraction_status, question_count_estimate, notes FROM source_files ORDER BY file_name;

-- 7. Low-confidence classifications.
SELECT canonical_question_id, canonical_prompt, classification_confidence
FROM canonical_questions
WHERE classification_confidence < 0.45;

-- 8. Question variants for one canonical question.
SELECT * FROM question_variants WHERE canonical_question_id = :canonical_question_id;

-- 9. Topic nodes without coverage.
SELECT key, label_en FROM topic_nodes WHERE canonical_question_count = 0 ORDER BY key;

-- 10. Foreign-key check.
PRAGMA foreign_key_check;
