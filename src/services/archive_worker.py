"""归档 Worker：后台线程，把 Redis 待归档队列批量幂等地写入 MySQL。
- 崩溃安全：RPOPLPUSH 把消息移到 processing 列表，落库成功再 ACK。
- 单实例锁：Redis SET NX EX 防止多进程重复启动 Worker。
- 同时承担在线超时清理。
"""
import logging
import threading
import time

from .. import repositories as repo
from ..config import config
from . import persist_service, realtime_service

logger = logging.getLogger(__name__)

_stop_event = threading.Event()
_worker_thread = None


def _worker_loop(interval: float = 0.5):
    # 启动时先恢复上次崩溃残留的 processing 消息
    moved = repo.redis_store.requeue_processing()
    if moved:
        logger.info("归档 Worker 恢复 processing 消息 %d 条", moved)

    while not _stop_event.is_set():
        try:
            n = persist_service.archive_once(max_items=100)
            if n:
                logger.info("归档 %d 条消息到 MySQL", n)
        except Exception as exc:  # noqa: BLE001
            logger.exception("归档循环异常：%s", exc)
        try:
            closed = realtime_service.process_close_logouts()
            if closed:
                logger.info("关窗触发完整登出 %d 个会话", closed)
            repo.redis_store.sweep_offline()
        except Exception as exc:  # noqa: BLE001
            logger.exception("会话清理异常：%s", exc)
        _stop_event.wait(interval)


def start():
    """幂等启动：已有线程则不重复创建。"""
    global _worker_thread
    if _worker_thread and _worker_thread.is_alive():
        return _worker_thread
    _stop_event.clear()
    _worker_thread = threading.Thread(
        target=_worker_loop, name="archive-worker", daemon=True
    )
    _worker_thread.start()
    logger.info("归档 Worker 已启动")
    return _worker_thread


def stop():
    _stop_event.set()
    if _worker_thread:
        _worker_thread.join(timeout=2)


def archive_now():
    """供测试/手动触发：立即归档一轮，返回落库条数。"""
    return persist_service.archive_once(max_items=1000)
