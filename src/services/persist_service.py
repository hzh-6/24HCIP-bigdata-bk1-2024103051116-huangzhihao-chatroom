"""持久服务层：账号落库、登录审计、历史分页查询、数据重建与对账。
不参与毫秒级限流判定。"""
import logging
from typing import Dict, List, Tuple

from .. import repositories as repo
from ..config import config

logger = logging.getLogger(__name__)


def persist_login(nickname: str, ip: str = "") -> bool:
    """账号落库 + 最近登录时间更新 + 审计。返回 MySQL 是否可用。"""
    try:
        inserted = repo.mysql_store.insert_account(nickname)
        if not inserted:
            repo.mysql_store.touch_account(nickname)
        repo.mysql_store.insert_audit(nickname, "login", ip)
        return True
    except Exception as exc:  # noqa: BLE001 —— MySQL 不可用时降级
        logger.warning("MySQL 不可用，登录降级放行：%s", exc)
        return False


def persist_logout(nickname: str, ip: str = "") -> bool:
    try:
        repo.mysql_store.insert_audit(nickname, "logout", ip)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("MySQL 不可用，登出审计跳过：%s", exc)
        return False


def read_history(cursor_id: int) -> Tuple[List[dict], int]:
    """历史翻页走 MySQL，不走缓存。"""
    return repo.mysql_store.get_history_page(cursor_id, config.HISTORY_PAGE_SIZE)


# ---------------------------------------------------------------- 恢复与对账
def rebuild_redis() -> Dict:
    """Redis 被清空后的重建：昵称集合 + 最近 200 条消息。"""
    accounts = sorted(repo.mysql_store.all_nicknames())
    repo.redis_store.replace_nicknames(accounts)
    recent = repo.mysql_store.get_latest_messages(config.HOT_WINDOW_MAX)
    repo.redis_store.rebuild_hot_messages(recent)
    return {"accounts": len(accounts), "recent_messages": len(recent)}


def reconcile() -> Dict:
    """对账：比对 Redis 热窗口/昵称集合与 MySQL 的源数据，输出差异。"""
    db_accounts = repo.mysql_store.all_nicknames()
    rds_accounts = repo.redis_store.all_nicknames()
    db_count = repo.mysql_store.count_messages()
    rds_hot = repo.redis_store.hot_length()
    expected_hot = min(db_count, config.HOT_WINDOW_MAX)
    return {
        "mysql_accounts": len(db_accounts),
        "redis_nicknames": len(rds_accounts),
        "nickname_diff": sorted(db_accounts ^ rds_accounts),
        "mysql_messages": db_count,
        "redis_hot_messages": rds_hot,
        "hot_expected": expected_hot,
        "hot_diff": rds_hot - expected_hot,
        "pending_archive": repo.redis_store.pending_length(),
        "processing_archive": repo.redis_store.processing_length(),
        "consistent": (
            not (db_accounts ^ rds_accounts)
            and rds_hot == expected_hot
        ),
    }


def archive_once(max_items: int = 100) -> int:
    """把一个批次的待归档消息幂等写入 MySQL，成功 ack，失败回队。"""
    batch = repo.redis_store.dequeue_pending_batch(max_items)
    if not batch:
        return 0
    try:
        inserted = repo.mysql_store.insert_messages_batch(batch)
        for msg in batch:
            repo.redis_store.ack_pending(msg)
        return inserted
    except Exception as exc:  # noqa: BLE001 —— 归档失败：消息回队重试
        logger.warning("归档失败，%d 条消息回队重试：%s", len(batch), exc)
        for msg in batch:
            repo.redis_store.enqueue_pending(msg)
            repo.redis_store.ack_pending(msg)
        return 0
