-- Comments on the site's article pages. Nothing is public until Owen approves it.
-- email is for Owen only and is never returned by the public endpoint.
-- ip_hash is a salted SHA-256 of the visitor's IP (for the posting limits); the IP itself is never stored.
CREATE TABLE comments (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  slug       TEXT    NOT NULL,
  name       TEXT    NOT NULL,
  email      TEXT,
  body       TEXT    NOT NULL,
  created_at TEXT    NOT NULL,
  status     TEXT    NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
  ip_hash    TEXT    NOT NULL
);
CREATE INDEX comments_slug_status ON comments (slug, status, created_at);
CREATE INDEX comments_ip_time ON comments (ip_hash, created_at);
CREATE INDEX comments_status_time ON comments (status, created_at);
