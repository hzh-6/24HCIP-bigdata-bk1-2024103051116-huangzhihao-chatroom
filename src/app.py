"""Flask 应用入口：工厂模式，注册路由并启动归档 Worker。
运行：python -m src.app   或   flask --app src.app run
"""
import logging

from flask import Flask

from .config import config
from .extensions import check_storage
from .routes import auth, chat
from .routes.auth import get_request_token
from .services import archive_worker, realtime_service


def create_app() -> Flask:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(threadName)s] %(message)s",
    )
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = config.SECRET_KEY

    app.register_blueprint(auth.bp)
    app.register_blueprint(chat.bp)

    @app.before_request
    def _cancel_pending_close_logout():
        # 任何请求都视为“会话仍在使用”，撤销关窗时挂起的登出
        realtime_service.cancel_close_logout(get_request_token())

    # 启动时探活并启动后台归档 Worker（幂等）
    r_ok, m_ok, detail = check_storage()
    app.logger.info("存储探活: Redis=%s, MySQL=%s", r_ok, m_ok)
    if not m_ok:
        app.logger.warning("MySQL 不可用，系统以降级模式启动（消息仍在 Redis，恢复后补归档）")
    archive_worker.start()

    @app.teardown_appcontext
    def _noop(exc=None):
        pass

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
