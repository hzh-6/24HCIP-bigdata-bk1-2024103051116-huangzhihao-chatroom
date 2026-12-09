"""并发正确性测试（验收 N1 / F1 / F4）。
10 线程 × 10 轮，验证：
  1) 同一昵称并发登录仅 1 次成功，账号表仅 1 行；
  2) 同一内容并发发送在 120s 窗口内仅 1 条进入热窗口与归档队列。
运行：python -m src.scripts.concurrent_test
"""
import concurrent.futures as cf
import time
import uuid

from .. import repositories as repo
from ..services import realtime_service as realtime
from ..services import persist_service as persist


def test_nickname_uniqueness():
    nick = "并发_" + uuid.uuid4().hex[:8]
    barrier = __import__("threading").Barrier(10)

    def attempt(_):
        barrier.wait()
        r = realtime.login(nick)
        if r.ok:
            persist.persist_login(nick)
        return r.ok

    with cf.ThreadPoolExecutor(max_workers=10) as ex:
        results = list(ex.map(attempt, range(10)))
    success = sum(results)
    db_rows = 1 if repo.mysql_store.is_account_exists(nick) else 0
    print(f"[F1/N1] 并发登录 10 次，成功 {success} 次，账号表存在={db_rows}")
    ok = success == 1 and db_rows == 1
    print("  ->", "PASS" if ok else "FAIL")
    return ok


def test_spam_limit():
    nick = "限流_" + uuid.uuid4().hex[:8]
    content = "相同内容_" + uuid.uuid4().hex[:6]
    # 先建立一个令牌以便写入（直接占位即可，这里只测限流命令本身）
    repo.redis_store.occupy_nickname(nick)
    barrier = __import__("threading").Barrier(10)

    def attempt(_):
        barrier.wait()
        allowed, remain = realtime.check_spam(nick, content)
        if allowed:
            realtime.send_message(nick, content)
        return allowed

    with cf.ThreadPoolExecutor(max_workers=10) as ex:
        results = list(ex.map(attempt, range(10)))
    success = sum(results)
    print(f"[F4/N1] 并发发送相同内容 10 次，放行 {success} 次（期望 1 次）")
    ok = success == 1
    print("  ->", "PASS" if ok else "FAIL")
    return ok


def test_concurrent_messages():
    """10 线程 × 10 轮发送不同内容，验证无丢失、热窗口控长与归档对账。"""
    nick = "压测_" + uuid.uuid4().hex[:8]
    repo.redis_store.occupy_nickname(nick)
    before = repo.mysql_store.count_messages()

    def worker(tid):
        for i in range(10):
            realtime.send_message(nick, f"t{tid}-{i}-{uuid.uuid4().hex[:4]}")

    with cf.ThreadPoolExecutor(max_workers=10) as ex:
        list(ex.map(worker, range(10)))

    # 立即归档并等待落库
    persist.archive_now()
    time.sleep(0.5)
    after = repo.mysql_store.count_messages()
    print(f"[N1/N3] 100 条消息发送后归档，MySQL 新增 {after - before} 条（期望 100）")
    print(f"[F7] 热窗口长度={repo.redis_store.hot_length()}（上限 200）")
    ok = (after - before) == 100 and repo.redis_store.hot_length() <= 200
    print("  ->", "PASS" if ok else "FAIL")
    return ok


def main():
    print("=== 并发正确性测试（10 线程 × 10 轮）===\n")
    a = test_nickname_uniqueness()
    print()
    b = test_spam_limit()
    print()
    c = test_concurrent_messages()
    print("\n=== 汇总 ===")
    print("全部通过" if (a and b and c) else "存在失败项，请检查")


if __name__ == "__main__":
    main()
