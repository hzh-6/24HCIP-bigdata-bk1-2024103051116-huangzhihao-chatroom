"""集中配置：全部从环境变量读取，.env 由 python-dotenv 自动加载。"""
import os

from dotenv import load_dotenv

# 从项目根目录加载 .env（若存在）
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))


def _int(name, default):
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-change-me")

    MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
    MYSQL_PORT = _int("MYSQL_PORT", 3306)
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
    MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "chatroom")

    REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
    REDIS_PORT = _int("REDIS_PORT", 6379)
    REDIS_DB = _int("REDIS_DB", 0)
    REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "") or None

    # 业务阈值
    TOKEN_TTL_SECONDS = _int("TOKEN_TTL_SECONDS", 1800)        # 30 分钟无操作重登
    SPAM_WINDOW_SECONDS = _int("SPAM_WINDOW_SECONDS", 120)     # 重复内容 120s
    ONLINE_TIMEOUT_SECONDS = _int("ONLINE_TIMEOUT_SECONDS", 600)  # 10 分钟离线（集合清理）
    PRESENCE_TIMEOUT_SECONDS = _int("PRESENCE_TIMEOUT_SECONDS", 30)  # 在线列表只显示 30 秒内活跃者
    CLOSE_LOGOUT_GRACE_SECONDS = _int("CLOSE_LOGOUT_GRACE_SECONDS", 3)  # 关窗延迟登出宽限期
    HOT_WINDOW_MAX = _int("HOT_WINDOW_MAX", 200)               # 热窗口上限
    HISTORY_PAGE_SIZE = _int("HISTORY_PAGE_SIZE", 20)          # 每页 20

    # 统一 key 前缀
    KEY_PREFIX = "cr"


config = Config()
