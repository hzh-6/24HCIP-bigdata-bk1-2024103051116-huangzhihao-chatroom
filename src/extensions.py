"""存储连接与连接池：Redis 用 redis-py 连接池，MySQL 用 DBUtils 连接池。
本模块只负责“建连接”，不含任何业务逻辑；服务层与仓储层才使用它。"""
import redis
from dbutils.pooled_db import PooledDB
import pymysql
import logging

from .config import config

logger = logging.getLogger(__name__)

# ---------- Redis 连接池 ----------
redis_pool = redis.ConnectionPool(
    host=config.REDIS_HOST,
    port=config.REDIS_PORT,
    db=config.REDIS_DB,
    password=config.REDIS_PASSWORD,
    decode_responses=True,   # 统一返回 str，避免 bytes/str 混用
    max_connections=50,
    socket_connect_timeout=3,
    socket_timeout=3,
)
redis_client = redis.Redis(connection_pool=redis_pool)

# ---------- MySQL 连接池（InnoDB / utf8mb4） ----------
mysql_pool = PooledDB(
    creator=pymysql,
    maxconnections=30,
    mincached=2,
    maxcached=10,
    blocking=True,
    ping=1,                  # 每次取连接前 ping，断了自动重连
    host=config.MYSQL_HOST,
    port=config.MYSQL_PORT,
    user=config.MYSQL_USER,
    password=config.MYSQL_PASSWORD,
    database=config.MYSQL_DATABASE,
    charset="utf8mb4",
    autocommit=True,
    cursorclass=pymysql.cursors.DictCursor,
)


def mysql_conn():
    """从连接池取一个连接。用 with mysql_conn() as c: ... 方式使用。"""
    return mysql_pool.connection()


def check_storage():
    """启动时探活，返回 (redis_ok, mysql_ok, detail)。不抛异常。"""
    r_ok, m_ok, detail = False, False, {}
    try:
        detail["redis"] = redis_client.ping()
        r_ok = bool(detail["redis"])
    except Exception as exc:  # noqa: BLE001
        detail["redis"] = "ERROR: %s" % exc
    try:
        c = mysql_conn()
        with c.cursor() as cur:
            cur.execute("SELECT 1 AS ok")
            detail["mysql"] = cur.fetchone()
        m_ok = True
    except Exception as exc:  # noqa: BLE001
        detail["mysql"] = "ERROR: %s" % exc
    return r_ok, m_ok, detail
