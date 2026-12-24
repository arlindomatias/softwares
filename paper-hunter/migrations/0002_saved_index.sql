-- The schedule looks for saved articles every minute. Without this index it reads every reading mark.
CREATE INDEX article_state_saved ON article_state (pmid) WHERE saved = 1;
