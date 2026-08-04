PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS source_files (
  source_file_id TEXT PRIMARY KEY,
  relative_path TEXT NOT NULL,
  file_name TEXT NOT NULL,
  extension TEXT NOT NULL,
  size_bytes INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  estimated_year TEXT,
  estimated_season TEXT,
  estimated_region TEXT,
  extractability TEXT,
  extraction_status TEXT,
  question_count_estimate INTEGER,
  rights_status TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS canonical_questions (
  canonical_question_id TEXT PRIMARY KEY,
  canonical_prompt TEXT NOT NULL,
  part TEXT NOT NULL,
  primary_topic_l1 TEXT,
  primary_topic_l2 TEXT,
  primary_topic_l3 TEXT,
  intent_tags_json TEXT,
  material_slot_ids_json TEXT,
  classification_confidence REAL,
  review_status TEXT
);

CREATE TABLE IF NOT EXISTS question_variants (
  question_variant_id TEXT PRIMARY KEY,
  canonical_question_id TEXT REFERENCES canonical_questions(canonical_question_id),
  source_file_id TEXT NOT NULL REFERENCES source_files(source_file_id),
  source_locator TEXT,
  source_year TEXT,
  source_season TEXT,
  source_region TEXT,
  part TEXT,
  raw_topic_heading TEXT,
  raw_prompt TEXT,
  normalized_prompt TEXT,
  cue_card_parent_id TEXT,
  language TEXT,
  extraction_status TEXT,
  source_confidence REAL,
  rights_status TEXT,
  primary_topic_l1 TEXT,
  primary_topic_l2 TEXT,
  primary_topic_l3 TEXT,
  secondary_topic_paths TEXT,
  intent_tags TEXT,
  object_type TEXT,
  material_slot_ids TEXT,
  duplicate_cluster_id TEXT,
  classification_confidence REAL,
  review_status TEXT,
  review_reason TEXT
);

CREATE TABLE IF NOT EXISTS topic_nodes (
  node_id TEXT PRIMARY KEY,
  key TEXT NOT NULL UNIQUE,
  label_zh TEXT,
  label_en TEXT,
  level INTEGER NOT NULL,
  parent_id TEXT REFERENCES topic_nodes(node_id),
  definition TEXT,
  include_rules TEXT,
  exclude_rules TEXT,
  aliases TEXT,
  representative_question_ids TEXT,
  canonical_question_count INTEGER
);

CREATE TABLE IF NOT EXISTS material_nodes (
  material_node_id TEXT PRIMARY KEY,
  material_type TEXT,
  key TEXT NOT NULL UNIQUE,
  label_zh TEXT,
  label_en TEXT,
  definition TEXT,
  parent_id TEXT REFERENCES material_nodes(material_node_id),
  aliases TEXT,
  required_fields TEXT,
  optional_fields TEXT,
  story_or_argument_structure TEXT,
  usable_parts TEXT,
  recommended_topic_paths TEXT,
  related_question_ids TEXT,
  coverage_count INTEGER,
  part_coverage TEXT,
  topic_coverage TEXT,
  reuse_score REAL,
  example_placeholder_zh TEXT,
  review_status TEXT
);

CREATE TABLE IF NOT EXISTS question_topic_edges (
  edge_id TEXT PRIMARY KEY,
  canonical_question_id TEXT NOT NULL REFERENCES canonical_questions(canonical_question_id),
  topic_node_id TEXT NOT NULL REFERENCES topic_nodes(node_id),
  relation_type TEXT NOT NULL,
  confidence REAL,
  reason_zh TEXT,
  review_status TEXT
);

CREATE TABLE IF NOT EXISTS question_material_edges (
  edge_id TEXT PRIMARY KEY,
  canonical_question_id TEXT NOT NULL REFERENCES canonical_questions(canonical_question_id),
  material_node_id TEXT NOT NULL REFERENCES material_nodes(material_node_id),
  relation_type TEXT NOT NULL,
  weight REAL,
  reason_zh TEXT,
  required_adaptation TEXT,
  confidence REAL,
  review_status TEXT
);

CREATE TABLE IF NOT EXISTS question_relations (
  relation_id TEXT PRIMARY KEY,
  source_question_id TEXT NOT NULL REFERENCES canonical_questions(canonical_question_id),
  target_question_id TEXT NOT NULL REFERENCES canonical_questions(canonical_question_id),
  relation_type TEXT NOT NULL,
  score REAL,
  evidence TEXT,
  review_status TEXT
);

CREATE TABLE IF NOT EXISTS review_queue (
  review_item_id TEXT PRIMARY KEY,
  entity_type TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  issue_type TEXT NOT NULL,
  priority TEXT NOT NULL,
  current_value TEXT,
  candidate_values TEXT,
  evidence TEXT,
  recommended_action TEXT,
  status TEXT,
  reviewer TEXT,
  reviewed_at TEXT
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
  run_id TEXT PRIMARY KEY,
  started_at TEXT NOT NULL,
  input_dir TEXT NOT NULL,
  output_dir TEXT NOT NULL,
  source_count INTEGER,
  question_variant_count INTEGER,
  canonical_question_count INTEGER,
  review_item_count INTEGER,
  status TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_question_variants_source ON question_variants(source_file_id);
CREATE INDEX IF NOT EXISTS idx_question_variants_part ON question_variants(part);
CREATE INDEX IF NOT EXISTS idx_canonical_part ON canonical_questions(part);
CREATE INDEX IF NOT EXISTS idx_topic_parent ON topic_nodes(parent_id);
CREATE INDEX IF NOT EXISTS idx_material_parent ON material_nodes(parent_id);
CREATE INDEX IF NOT EXISTS idx_review_issue ON review_queue(issue_type, priority);
