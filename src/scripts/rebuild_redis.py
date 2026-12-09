"""Redis 清空后的重建脚本（验收 N4）：重建昵称集合 + 最近 200 条消息，并对账。
运行：python -m src.scripts.rebuild_redis
判据：重建后与 MySQL 比对差异为 0。
"""
import sys

from ..config import config
from ..extensions import redis_client as r
from ..services import persist_service
from .. import repositories as repo


def main():
    print("== 重建前状态 ==")
    print("Redis 昵称集合成员:", len(repo.redis_store.all_nicknames()))
    print("Redis 热窗口条数:", repo.redis_store.hot_length())

    # 模拟清空 Redis（仅清业务 key，不动连接）
    print("\n== 模拟 Redis 被清空 ==")
    keys = r.keys(f"{config.KEY_PREFIX}:*")
    if keys:
        r.delete(*keys)
    print("已清空 %d 个业务 key" % len(keys))

    print("\n== 执行重建 ==")
    result = persist_service.rebuild_redis()
    print("从 MySQL 重建账号昵称: %d 个" % result["accounts"])
    print("从 MySQL 回填最近消息: %d 条" % result["recent_messages"])

    print("\n== 对账结果 ==")
    report = persist_service.reconcile()
    for k, v in report.items():
        print(f"  {k}: {v}")
    ok = report["consistent"] and report["hot_diff"] == 0 and not report["nickname_diff"]
    print("\n结论:", "通过：差异为 0" if ok else "未通过：存在差异")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
