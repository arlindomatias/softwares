CREATE TABLE IF NOT EXISTS articles (
  id INTEGER PRIMARY KEY,
  type TEXT NOT NULL DEFAULT 'article',
  title TEXT NOT NULL,
  authors TEXT NOT NULL DEFAULT '[]',   -- JSON [{first,last}]
  journal TEXT NOT NULL DEFAULT '',
  year INTEGER,
  volume TEXT NOT NULL DEFAULT '',
  issue TEXT NOT NULL DEFAULT '',
  pages TEXT NOT NULL DEFAULT '',
  publisher TEXT NOT NULL DEFAULT '',
  doi TEXT UNIQUE,                      -- bare, lowercase, NULL when unknown
  url TEXT NOT NULL DEFAULT '',
  abstract TEXT NOT NULL DEFAULT '',
  keywords TEXT NOT NULL DEFAULT '[]',  -- JSON [string]
  read INTEGER NOT NULL DEFAULT 0,
  favorite INTEGER NOT NULL DEFAULT 0,
  needs_review INTEGER NOT NULL DEFAULT 0,
  added_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  title_norm TEXT NOT NULL,
  authors_norm TEXT NOT NULL,
  journal_norm TEXT NOT NULL,
  abstract_norm TEXT NOT NULL,
  keywords_norm TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS pdfs (
  article_id INTEGER PRIMARY KEY REFERENCES articles(id) ON DELETE CASCADE,
  filename TEXT NOT NULL,
  data BLOB NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS folders (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  parent_id INTEGER REFERENCES folders(id) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS article_folders (
  article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  folder_id INTEGER NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
  PRIMARY KEY (article_id, folder_id)
) STRICT, WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS tags (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  name_norm TEXT NOT NULL UNIQUE
) STRICT;

CREATE TABLE IF NOT EXISTS article_tags (
  article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
  PRIMARY KEY (article_id, tag_id)
) STRICT, WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS article_folders_folder ON article_folders(folder_id);
CREATE INDEX IF NOT EXISTS article_tags_tag ON article_tags(tag_id);
