"""对账脚本：输出 Redis 热区与 MySQL 冷区的差异快照。
运行：python -m src.scripts.reconcile
"""
import json

from ..services import persist_service


def main():
    report = persist_service.reconcile()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("\n一致性结论:", "PASS" if report["consistent"] else "FAIL")


if __name__ == "__main__":
    main()
