"""实时服务层：昵称占位、令牌、热窗口读写、刷屏判定、在线与心跳。
只操作 Redis，不落库、不做历史分页。"""
import hashlib
import uuid
from datetime import datetime

from .. import repositories as repo
from ..config import config


def spam_hash(nickname: str, content: str) -> str:
    """同一昵称+同一内容在窗口内视为重复，用摘要避免 key 过长。"""
    raw = f"{nickname}|{content}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class LoginResult:
    def __init__(self, ok, reason="", token=None, degraded=False):
        self.ok = ok
        self.reason = reason
        self.token = token
        self.degraded = degraded   # MySQL 不可用时的降级放行标记


def login(nickname: str, ip: str = "") -> LoginResult:
    """登录：先 Redis 原子占位判断重复，再签发令牌。
    账号落库由调用方（持久服务）完成；MySQL 失败时降级放行。
    """
    nickname = (nickname or "").strip()
    if not (1 <= len(nickname) <= 32):
        return LoginResult(False, "昵称必须为 1 至 32 位字符")

    # A2：SADD 单条命令完成判断+写入，并发下仅一个成功
    if not repo.redis_store.occupy_nickname(nickname):
        return LoginResult(False, "该昵称已被占用，请更换")

    token = uuid.uuid4().hex
    if not repo.redis_store.issue_token(token, nickname):
        repo.redis_store.release_nickname(nickname)
        return LoginResult(False, "会话创建失败，请重试")

    repo.redis_store.mark_online(nickname)
    return LoginResult(True, token=token)


def validate_token(token: str) -> str:
    """返回昵称；令牌缺失或过期返回 None。有操作则续期。"""
    if not token:
        return None
    nickname = repo.redis_store.get_token_owner(token)
    if not nickname:
        return None
    repo.redis_store.refresh_token(token)
    repo.redis_store.touch_active(nickname)
    return nickname


def logout(token: str, nickname: str) -> None:
    repo.redis_store.revoke_token(token)
    repo.redis_store.offline(nickname)


def check_spam(nickname: str, content: str):
    """返回 (是否允许, 剩余秒数)。"""
    return repo.redis_store.mark_spam_key(spam_hash(nickname, content))


def build_message(nickname: str, content: str, nick_seq: int = 0) -> dict:
    """构造消息体：幂等键同时写入 Redis 消息体与后续 MySQL 唯一索引。"""
    return {
        "idempotency_key": uuid.uuid4().hex,
        "nickname": nickname,
        "content": content,
        "sent_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
        "nick_seq": nick_seq,
    }


def send_message(nickname: str, content: str) -> dict:
    """发送：只写 Redis（热窗口 + 待归档队列），不落库。"""
    msg = build_message(nickname, content)
    repo.redis_store.push_hot_message(msg)     # 热窗口控长 <=200
    repo.redis_store.enqueue_pending(msg)      # 写后落库的待归档队列
    repo.redis_store.touch_active(nickname)
    return msg


def read_hot_messages(nickname: str = None) -> list:
    """旁路缓存读：先读 Redis；为空则回源 MySQL 最近 200 条回填（只回填 200 条）。"""
    msgs = repo.redis_store.get_hot_messages(config.HISTORY_PAGE_SIZE)
    if msgs:
        return msgs
    # 回源：仅最近 200 条，绝不把全量历史灌回内存
    fallback = repo.mysql_store.get_latest_messages(config.HOT_WINDOW_MAX)
    if fallback:
        repo.redis_store.rebuild_hot_messages(fallback)
    return fallback[: config.HISTORY_PAGE_SIZE]


def online_users() -> list:
    repo.redis_store.sweep_offline()
    return repo.redis_store.online_users()


def online_count() -> int:
    return len(online_users())
