-- InformalBuff 2.0 minimal durable analytics state (SQLite/Postgres-compatible types simplified)
CREATE TABLE IF NOT EXISTS v2_editions (
  edition_id TEXT PRIMARY KEY,
  slot TEXT NOT NULL,
  topic TEXT,
  hook TEXT,
  style TEXT NOT NULL DEFAULT 'cinematic_top10',
  private_dry_run INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS v2_assets (
  asset_id TEXT PRIMARY KEY,
  edition_id TEXT NOT NULL REFERENCES v2_editions(edition_id),
  path TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  rights_status TEXT NOT NULL,
  source_url TEXT,
  archive_label TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS v2_publish_receipts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  idempotency_key TEXT NOT NULL UNIQUE,
  edition_id TEXT NOT NULL REFERENCES v2_editions(edition_id),
  channel TEXT NOT NULL,
  status TEXT NOT NULL,
  post_id TEXT,
  published_at TEXT,
  error TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS v2_metric_snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  edition_id TEXT NOT NULL REFERENCES v2_editions(edition_id),
  channel TEXT NOT NULL,
  age_hours REAL NOT NULL,
  captured_at TEXT NOT NULL,
  views INTEGER,
  engagements INTEGER,
  shares INTEGER,
  follower_growth INTEGER,
  stale INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL DEFAULT 'fixture'
);

CREATE INDEX IF NOT EXISTS idx_v2_metrics_edition_age ON v2_metric_snapshots(edition_id, channel, age_hours);
