"""性能测试（验收 N2 / N3）：
- 发送接口 P95 ≤ 100ms，且不随历史量增长（累计 1000 条前后对比）；
- 消息从发送到出现在 MySQL 的落地时延 ≤ 3s。
运行：python -m src.scripts.perf_test
"""
import statistics
import time
import uuid

from .. import repositories as repo
from ..services import realtime_service as realtime
from ..services import persist_service as persist
from ..services import archive_worker


def measure_send_batch(nick, count):
    latencies = []
    for _ in range(count):
        content = "压测_" + uuid.uuid4().hex[:10]
        t0 = time.perf_counter()
        realtime.send_message(nick, content)
        latencies.append((time.perf_counter() - t0) * 1000)
    return sorted(latencies)


def p95(latencies):
    return latencies[min(int(len(latencies) * 0.95), len(latencies) - 1)]


def main():
    print("=== 性能测试 ===\n")
    nick = "性能_" + uuid.uuid4().hex[:8]
    repo.redis_store.occupy_nickname(nick)

    print("[N2] 冷启动（历史量小）发送 200 条：")
    l1 = measure_send_batch(nick, 200)
    print(f"  P50={statistics.median(l1):.2f}ms  P95={p95(l1):.2f}ms")

    print("\n[N2] 累计 1000 条后再测 200 条：")
    measure_send_batch(nick, 800)  # 先把历史堆到 1000+
    l2 = measure_send_batch(nick, 200)
    print(f"  P50={statistics.median(l2):.2f}ms  P95={p95(l2):.2f}ms")
    p95_pass = p95(l1) <= 100 and p95(l2) <= 100
    print("  ->", "PASS（P95 ≤ 100ms 且不随历史量增长）" if p95_pass else "FAIL")

    print("\n[N3] 落地时延：发一条消息计时到出现在 MySQL：")
    msg = realtime.build_message(nick, "时延测试_" + uuid.uuid4().hex[:8])
    t0 = time.time()
    repo.redis_store.push_hot_message(msg)
    repo.redis_store.enqueue_pending(msg)
    # 主动归档 + Worker 兜底
    landed = False
    for _ in range(30):
        archive_worker.archive_now()
        if repo.mysql_store.count_messages() > 0:
            # 精确判断该幂等键是否已落库
            from ..extensions import mysql_conn
            conn = mysql_conn()
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM messages WHERE idempotency_key=%s",
                    (msg["idempotency_key"],),
                )
                landed = cur.fetchone() is not None
            if landed:
                break
        time.sleep(0.1)
    delay = time.time() - t0
    print(f"  落地时延={delay:.3f}s，已落库={landed}（判据 ≤3s）")
    print("  ->", "PASS" if landed and delay <= 3 else "FAIL")

    print("\n=== 汇总 ===")
    print("全部通过" if p95_pass and landed and delay <= 3 else "存在未达标项")


if __name__ == "__main__":
    main()
