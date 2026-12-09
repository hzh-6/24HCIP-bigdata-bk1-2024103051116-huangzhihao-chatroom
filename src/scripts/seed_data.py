"""造数据脚本：为 F3（30 条数据看首屏 20 条）与 F6（翻页）准备数据。
运行：python -m src.scripts.seed_data [条数]
"""
import sys
import uuid

from .. import repositories as repo
from ..services import realtime_service as realtime
from ..services import persist_service as persist
from ..services import archive_worker


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    nick = "演示_" + uuid.uuid4().hex[:6]
    repo.redis_store.occupy_nickname(nick)
    for i in range(n):
        realtime.send_message(nick, f"演示消息 {i+1}/{n} - {uuid.uuid4().hex[:4]}")
    archive_worker.archive_now()
    print(f"已发送 {n} 条消息并归档。")
    print("热窗口长度:", repo.redis_store.hot_length())
    print("MySQL 消息总数:", repo.mysql_store.count_messages())


if __name__ == "__main__":
    main()
