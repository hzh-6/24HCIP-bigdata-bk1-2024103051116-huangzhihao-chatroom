-- ============================================================
-- 项目一 用 Redis 开发一个聊天室网站 —— MySQL 8.0 冷区建库建表脚本
-- 直接执行：mysql -u root -p < sql/init.sql
--  character set utf8mb4 / engine InnoDB / 全部约束在建表时建立
-- ============================================================

CREATE DATABASE IF NOT EXISTS chatroom
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;

USE chatroom;

-- ------------------------------------------------------------
-- 1. 账号表：昵称唯一性是“最终裁决”，Redis 的 SADD 只是前置快速判断
-- ------------------------------------------------------------
DROP TABLE IF EXISTS accounts;
CREATE TABLE accounts (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  nickname      VARCHAR(32)     NOT NULL                COMMENT '昵称（1-32字符）',
  created_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  last_login_at DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '最近登录时间',
  status        TINYINT         NOT NULL DEFAULT 1      COMMENT '状态：1正常 0禁用',
  PRIMARY KEY (id),
  UNIQUE KEY uk_nickname (nickname)                     -- 昵称唯一约束（最终裁决）
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='账号表：昵称唯一性的权威来源';

-- ------------------------------------------------------------
-- 2. 消息表：幂等键唯一保证重复归档被丢弃；冗余 nickname 免跨库 JOIN
-- ------------------------------------------------------------
DROP TABLE IF EXISTS messages;
CREATE TABLE messages (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键，同时作为历史分页游标',
  idempotency_key VARCHAR(64)  NOT NULL                COMMENT '幂等键：Redis 消息体与 MySQL 共用同一值',
  nickname     VARCHAR(32)     NOT NULL                COMMENT '昵称（冗余，读历史不连账号表）',
  content      VARCHAR(500)    NOT NULL                COMMENT '消息内容（<=500字）',
  sent_at      DATETIME(3)     NOT NULL                COMMENT '发送时间（毫秒精度）',
  created_at   DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '归档落库时间',
  nick_seq     INT UNSIGNED    NOT NULL DEFAULT 0      COMMENT '该昵称的消息序号（配合昵称做复合索引）',
  PRIMARY KEY (id),
  UNIQUE KEY uk_idempotency (idempotency_key),         -- 幂等键唯一：重复归档被丢弃
  KEY idx_sent_at (sent_at),                           -- 时间索引
  KEY idx_nick_seq (nickname, nick_seq)                -- 昵称+序号复合索引
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='消息表：历史消息权威持久层';

-- ------------------------------------------------------------
-- 3. 审计表：登录/登出动作留痕
-- ------------------------------------------------------------
DROP TABLE IF EXISTS audit_log;
CREATE TABLE audit_log (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  nickname   VARCHAR(32)     NOT NULL                COMMENT '昵称',
  action     VARCHAR(16)     NOT NULL                COMMENT '动作：login / logout',
  source_ip  VARCHAR(64)     NOT NULL DEFAULT ''     COMMENT '来源 IP',
  created_at DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '动作时间',
  PRIMARY KEY (id),
  KEY idx_nick_time (nickname, created_at)           -- 昵称+时间复合索引
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='审计表：登录登出流水';

-- ------------------------------------------------------------
-- 验证建表结果
-- ------------------------------------------------------------
SHOW TABLES;
SHOW INDEX FROM accounts;
SHOW INDEX FROM messages;
SHOW INDEX FROM audit_log;
