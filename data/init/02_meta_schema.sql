-- 元数据库：用户、会话、执行历史、schema 元数据
USE sqlpilot_meta;

DROP TABLE IF EXISTS executions;
DROP TABLE IF EXISTS turns;
DROP TABLE IF EXISTS chat_sessions;
DROP TABLE IF EXISTS schema_docs;
DROP TABLE IF EXISTS app_users;

CREATE TABLE app_users (
  id            INT          NOT NULL AUTO_INCREMENT,
  username      VARCHAR(64)  NOT NULL,
  password_hash VARCHAR(128) NOT NULL,
  role          VARCHAR(16)  NOT NULL,
  is_active     TINYINT(1)   NOT NULL DEFAULT 1,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE chat_sessions (
  id         CHAR(36)     NOT NULL,
  user_id    INT          NOT NULL,
  title      VARCHAR(128) NOT NULL DEFAULT '新会话',
  created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE turns (
  id         BIGINT   NOT NULL AUTO_INCREMENT,
  session_id CHAR(36) NOT NULL,
  question   TEXT     NOT NULL,
  answer     TEXT     NULL,
  attempts   INT      NOT NULL DEFAULT 0,
  elapsed_ms INT      NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_session (session_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE executions (
  id          BIGINT   NOT NULL AUTO_INCREMENT,
  turn_id     BIGINT   NOT NULL,
  attempt     INT      NOT NULL,
  stage       VARCHAR(24) NOT NULL,
  sql_text    TEXT     NULL,
  status      VARCHAR(16) NOT NULL,
  error_raw   TEXT     NULL,
  error_type  VARCHAR(32) NULL,
  row_count   INT      NULL,
  elapsed_ms  INT      NULL,
  empty_cause VARCHAR(32) NULL,
  relaxed     TINYINT(1) NOT NULL DEFAULT 0,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_turn (turn_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE schema_docs (
  id             INT          NOT NULL AUTO_INCREMENT,
  table_name     VARCHAR(64)  NOT NULL,
  column_name    VARCHAR(64)  NOT NULL,
  dtype          VARCHAR(32)  NOT NULL,
  column_comment VARCHAR(255) NULL,
  samples        JSON         NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_table_column (table_name, column_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
