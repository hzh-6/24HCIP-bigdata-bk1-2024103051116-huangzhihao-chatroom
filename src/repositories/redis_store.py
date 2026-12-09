"""Redis 热区仓储：六类 key 的全部原子操作集中在这里。

key 清单（统一前缀 cr:）：
  cr:nick:set            Set     昵称占用集合（原子去重，不过期，可重建）
  cr:token:<token>       String  会话令牌（必须 TTL，不可重建）
  cr:hot:msgs            List    最近 200 条热消息窗口（靠 LTRIM 控长，可重建）
  cr:online:set          Set     在线集合（定时清理，不可重建）
  cr:active:map          Hash    昵称->最近活跃时间（定时清理，不可重建）
  cr:spam:<hash>         String  刷屏限制标记（TTL 120s，不需重建）
  cr:pending             List    待归档队列（写后落库的中转，可重建）
  cr:archiver:lock       String  归档 Worker 单实例锁（TTL，可丢弃）
"""
import json
import time
from typing import List, Optional, Tuple

from ..config import config
from ..extensions import redis_client as r

P = config.KEY_PREFIX

K_NICK_SET = f"{P}:nick:set"
K_TOKEN = f"{P}:token:"          # + token
K_HOT_MSGS = f"{P}:hot:msgs"
K_ONLINE = f"{P}:online:set"
K_ACTIVE = f"{P}:active:map"
K_SPAM = f"{P}:spam:"            # + sha256(nickname|content)
K_PENDING = f"{P}:pending"
K_ARCHIVER_LOCK = f"{P}:archiver:lock"


# ---------------------------------------------------------------- 昵称占位
def occupy_nickname(nickname: str) -> bool:
    """A2：SADD 单条命令完成“判断+写入”。返回 True 表示本次成功占位。"""
    return r.sadd(K_NICK_SET, nickname) == 1


def release_nickname(nickname: str) -> None:
    r.srem(K_NICK_SET, nickname)


def is_nickname_occupied(nickname: str) -> bool:
    return bool(r.sismember(K_NICK_SET, nickname))


def all_nicknames() -> set:
    return r.smembers(K_NICK_SET)


def replace_nicknames(nicknames: List[str]) -> None:
    """重建：用给定集合整体覆盖昵称占用集合（单条 DEL+SADD 通过 pipeline）。"""
    pipe = r.pipeline(transaction=True)
    pipe.delete(K_NICK_SET)
    if nicknames:
        pipe.sadd(K_NICK_SET, *nicknames)
    pipe.execute()


# ---------------------------------------------------------------- 会话令牌
def issue_token(token: str, nickname: str, ttl: int = None) -> bool:
    """A2：SET ... NX EX 单条命令完成“存在性判定+写入+TTL”。"""
    ttl = ttl or config.TOKEN_TTL_SECONDS
    return bool(r.set(K_TOKEN + token, nickname, ex=ttl, nx=True))


def get_token_owner(token: str) -> Optional[str]:
    return r.get(K_TOKEN + token)


def refresh_token(token: str, ttl: int = None) -> bool:
    """有操作则续期，实现 30 分钟无操作重登。"""
    ttl = ttl or config.TOKEN_TTL_SECONDS
    return bool(r.expire(K_TOKEN + token, ttl))


def revoke_token(token: str) -> None:
    r.delete(K_TOKEN + token)


def token_ttl(token: str) -> int:
    return r.ttl(K_TOKEN + token)


# ---------------------------------------------------------------- 刷屏限流
def mark_spam_key(spam_key: str, ttl: int = None) -> Tuple[bool, int]:
    """A2：SET NX EX 原子占位。
    返回 (是否允许发送, 剩余秒数)。允许=占位成功；拒绝=已存在，给出剩余秒数。"""
    ttl = ttl or config.SPAM_WINDOW_SECONDS
    ok = r.set(K_SPAM + spam_key, "1", ex=ttl, nx=True)
    if ok:
        return True, 0
    return False, max(r.ttl(K_SPAM + spam_key), 0)


# ---------------------------------------------------------------- 热消息窗口
def push_hot_message(msg: dict) -> int:
    """LPUSH + LTRIM 在一个 pipeline 内完成控长，保证窗口不超过 200 条。"""
    raw = json.dumps(msg, ensure_ascii=False)
    pipe = r.pipeline(transaction=True)
    pipe.lpush(K_HOT_MSGS, raw)
    pipe.ltrim(K_HOT_MSGS, 0, config.HOT_WINDOW_MAX - 1)
    result = pipe.execute()
    return result[0]


def get_hot_messages(limit: int = 20) -> List[dict]:
    """LRANGE 0 limit-1：列表头部是最新消息。"""
    raws = r.lrange(K_HOT_MSGS, 0, max(limit - 1, 0))
    out = []
    for raw in raws:
        try:
            out.append(json.loads(raw))
        except (ValueError, TypeError):
            continue
    return out


def hot_length() -> int:
    return r.llen(K_HOT_MSGS)


def rebuild_hot_messages(messages: List[dict]) -> None:
    """重建：用最近 200 条覆盖热窗口。入参按时间从旧到新，LPUSH 后头部为最新。"""
    pipe = r.pipeline(transaction=True)
    pipe.delete(K_HOT_MSGS)
    for m in messages[: config.HOT_WINDOW_MAX]:
        pipe.lpush(K_HOT_MSGS, json.dumps(m, ensure_ascii=False))
    pipe.ltrim(K_HOT_MSGS, 0, config.HOT_WINDOW_MAX - 1)
    pipe.execute()


# ---------------------------------------------------------------- 在线与活跃
def mark_online(nickname: str) -> None:
    """SADD 在线集合 + HSET 活跃时间，pipeline 一次往返。"""
    pipe = r.pipeline(transaction=True)
    pipe.sadd(K_ONLINE, nickname)
    pipe.hset(K_ACTIVE, nickname, int(time.time()))
    pipe.execute()


def touch_active(nickname: str) -> None:
    r.hset(K_ACTIVE, nickname, int(time.time()))


def offline(nickname: str) -> None:
    pipe = r.pipeline(transaction=True)
    pipe.srem(K_ONLINE, nickname)
    pipe.hdel(K_ACTIVE, nickname)
    pipe.execute()


def online_users() -> List[str]:
    return sorted(r.smembers(K_ONLINE))


def is_online(nickname: str) -> bool:
    return bool(r.sismember(K_ONLINE, nickname))


def sweep_offline(timeout: int = None) -> int:
    """定时清理：扫描活跃哈希，超过 timeout 秒无活动的成员移出在线集合。"""
    timeout = timeout or config.ONLINE_TIMEOUT_SECONDS
    now = int(time.time())
    stale = [n for n, ts in r.hgetall(K_ACTIVE).items() if now - int(ts or 0) > timeout]
    if not stale:
        return 0
    pipe = r.pipeline(transaction=True)
    for n in stale:
        pipe.srem(K_ONLINE, n)
        pipe.hdel(K_ACTIVE, n)
    pipe.execute()
    return len(stale)


# ---------------------------------------------------------------- 待归档队列
def enqueue_pending(msg: dict) -> None:
    r.rpush(K_PENDING, json.dumps(msg, ensure_ascii=False))


def dequeue_pending_batch(max_items: int = 100) -> List[dict]:
    """用 RPOPLPUSH 把待归档消息移到处理中列表，保证崩溃不丢（at-least-once）。"""
    out = []
    for _ in range(max_items):
        raw = r.rpoplpush(K_PENDING, f"{P}:processing")
        if raw is None:
            break
        try:
            out.append(json.loads(raw))
        except (ValueError, TypeError):
            # 坏消息也要从处理列表移除，避免卡死
            r.lrem(f"{P}:processing", 1, raw)
    return out


def ack_pending(msg: dict) -> None:
    r.lrem(f"{P}:processing", 1, json.dumps(msg, ensure_ascii=False))


def requeue_processing() -> int:
    """Worker 启动时把上次崩溃残留的“处理中”消息放回待归档队列。"""
    moved = 0
    while True:
        raw = r.rpoplpush(f"{P}:processing", K_PENDING)
        if raw is None:
            break
        moved += 1
    return moved


def pending_length() -> int:
    return r.llen(K_PENDING)


def processing_length() -> int:
    return r.llen(f"{P}:processing")
