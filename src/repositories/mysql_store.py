"""MySQL 冷区仓储：只做 SQL 读写，不含业务判断。
- 写用 INSERT IGNORE，靠唯一索引天然幂等，重复归档被丢弃。
- 读历史用“主键游标分页”（WHERE id < :cursor），不深分页。
"""
from typing import List, Optional, Tuple

from ..config import config
from ..extensions import mysql_conn


def insert_account(nickname: str) -> bool:
    """返回 True 表示新插入；False 表示昵称已存在（唯一索引裁决）。"""
    conn = mysql_conn()
    with conn.cursor() as cur:
        n = cur.execute(
            "INSERT IGNORE INTO accounts (nickname) VALUES (%s)", (nickname,)
        )
    return n == 1


def touch_account(nickname: str) -> None:
    conn = mysql_conn()
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE accounts SET last_login_at = NOW() WHERE nickname = %s",
            (nickname,),
        )


def is_account_exists(nickname: str) -> bool:
    conn = mysql_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM accounts WHERE nickname = %s LIMIT 1", (nickname,))
        return cur.fetchone() is not None


def insert_audit(nickname: str, action: str, ip: str = "") -> None:
    conn = mysql_conn()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO audit_log (nickname, action, source_ip) VALUES (%s, %s, %s)",
            (nickname, action, ip),
        )


def insert_messages_batch(rows: List[dict]) -> int:
    """批量幂等归档。rows 每项含 idempotency_key/nickname/content/sent_at/nick_seq。
    返回真实插入行数（重复幂等键被 IGNORE，不计入）。"""
    if not rows:
        return 0
    conn = mysql_conn()
    data = [
        (m["idempotency_key"], m["nickname"], m["content"], m["sent_at"], m.get("nick_seq", 0))
        for m in rows
    ]
    with conn.cursor() as cur:
        return cur.executemany(
            "INSERT IGNORE INTO messages "
            "(idempotency_key, nickname, content, sent_at, nick_seq) "
            "VALUES (%s, %s, %s, %s, %s)",
            data,
        )


def count_messages() -> int:
    conn = mysql_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM messages")
        return cur.fetchone()["c"]


def count_accounts() -> int:
    conn = mysql_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM accounts")
        return cur.fetchone()["c"]


def get_latest_messages(limit: int = 200) -> List[dict]:
    """回填热窗口：取最近 limit 条，按时间从旧到新返回（便于 LPUSH 后头部为最新）。"""
    conn = mysql_conn()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT idempotency_key, nickname, content, sent_at, nick_seq "
            "FROM messages ORDER BY id DESC LIMIT %s",
            (limit,),
        )
        rows = cur.fetchall()
    result = []
    for row in reversed(rows):
        result.append(
            {
                "idempotency_key": row["idempotency_key"],
                "nickname": row["nickname"],
                "content": row["content"],
                "sent_at": row["sent_at"].strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
                "nick_seq": row["nick_seq"],
            }
        )
    return result


def get_latest_message_id() -> int:
    conn = mysql_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT COALESCE(MAX(id), 0) AS mid FROM messages")
        return int(cur.fetchone()["mid"])


def get_history_page(cursor_id: int, limit: int = None) -> Tuple[List[dict], int]:
    """主键游标分页：返回 (按时间从新到旧的当页数据, 下一页游标)。
    下一页游标为当页最小 id；无更多数据时返回 0。"""
    limit = limit or config.HISTORY_PAGE_SIZE
    conn = mysql_conn()
    with conn.cursor() as cur:
        if cursor_id > 0:
            cur.execute(
                "SELECT id, idempotency_key, nickname, content, sent_at FROM messages "
                "WHERE id < %s ORDER BY id DESC LIMIT %s",
                (cursor_id, limit + 1),
            )
        else:
            cur.execute(
                "SELECT id, idempotency_key, nickname, content, sent_at FROM messages "
                "ORDER BY id DESC LIMIT %s",
                (limit + 1,),
            )
        rows = cur.fetchall()

    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [
        {
            "id": row["id"],
            "nickname": row["nickname"],
            "content": row["content"],
            "sent_at": row["sent_at"].strftime("%Y-%m-%d %H:%M:%S"),
        }
        for row in rows
    ]
    next_cursor = items[-1]["id"] if has_more and items else 0
    return items, next_cursor


def all_nicknames() -> set:
    conn = mysql_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT nickname FROM accounts")
        return {row["nickname"] for row in cur.fetchall()}
