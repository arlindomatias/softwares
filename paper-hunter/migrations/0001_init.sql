CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;

CREATE TABLE feeds (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('journal', 'search')),
  query TEXT NOT NULL,
  nlm_id TEXT UNIQUE,
  query_version INTEGER NOT NULL DEFAULT 1,
  paused INTEGER NOT NULL DEFAULT 0,
  history_from TEXT NOT NULL,
  keep_days INTEGER NOT NULL DEFAULT 90,
  covered_to TEXT,
  completed_at INTEGER,
  revised_at INTEGER,
  partial INTEGER NOT NULL DEFAULT 0,
  last_error TEXT
);

CREATE TABLE articles (
  pmid INTEGER PRIMARY KEY,
  doi TEXT,
  title TEXT NOT NULL,
  journal TEXT NOT NULL,
  authors TEXT NOT NULL,
  published TEXT NOT NULL,
  added TEXT NOT NULL,
  abstract TEXT NOT NULL,
  types TEXT NOT NULL,
  notices TEXT NOT NULL
);
CREATE INDEX articles_added ON articles (added DESC, pmid DESC);

CREATE TABLE feed_articles (
  feed_id INTEGER NOT NULL REFERENCES feeds (id) ON DELETE CASCADE,
  pmid INTEGER NOT NULL,
  included_at INTEGER NOT NULL,
  PRIMARY KEY (feed_id, pmid)
) WITHOUT ROWID;
CREATE INDEX feed_articles_pmid ON feed_articles (pmid);

CREATE TABLE article_state (
  pmid INTEGER PRIMARY KEY,
  read INTEGER NOT NULL DEFAULT 0,
  read_version INTEGER NOT NULL DEFAULT 0,
  saved INTEGER NOT NULL DEFAULT 0,
  saved_version INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE sync_jobs (
  id INTEGER PRIMARY KEY,
  feed_id INTEGER NOT NULL REFERENCES feeds (id) ON DELETE CASCADE,
  query_version INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('new', 'revise')),
  date_from TEXT NOT NULL,
  date_to TEXT NOT NULL,
  round_to TEXT NOT NULL,
  position INTEGER NOT NULL DEFAULT 0,
  attempts INTEGER NOT NULL DEFAULT 0,
  not_before INTEGER NOT NULL DEFAULT 0,
  last_error TEXT
);

CREATE TABLE applied_ops (id TEXT PRIMARY KEY, applied_at INTEGER NOT NULL) WITHOUT ROWID;
