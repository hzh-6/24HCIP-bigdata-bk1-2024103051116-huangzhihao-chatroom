"""认证路由：登录 / 登出。Cookie 只存令牌，视图层不碰存储。"""
from flask import Blueprint, redirect, render_template, request, make_response, url_for

from ..config import config
from ..services import realtime_service as realtime
from ..services import persist_service as persist

bp = Blueprint("auth", __name__)

COOKIE_NAME = "chat_token"


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html", error=None)

    nickname = request.form.get("nickname", "")
    ip = request.remote_addr or ""
    result = realtime.login(nickname, ip)

    if not result.ok:
        return render_template("login.html", error=result.reason), 200

    # 账号落库与审计：MySQL 失败则降级放行，页面提示
    degraded = not persist.persist_login(nickname, ip)

    resp = make_response(redirect(url_for("chat.room")))
    resp.set_cookie(
        COOKIE_NAME,
        result.token,
        max_age=config.TOKEN_TTL_SECONDS,
        httponly=True,
        samesite="Lax",
    )
    if degraded:
        resp.set_cookie("chat_degraded", "1", max_age=300, samesite="Lax")
    return resp


@bp.route("/logout", methods=["POST", "GET"])
def logout():
    token = request.cookies.get(COOKIE_NAME, "")
    nickname = realtime.validate_token(token) or ""
    if nickname:
        persist.persist_logout(nickname, request.remote_addr or "")
        realtime.logout(token, nickname)
    resp = make_response(redirect(url_for("auth.login")))
    resp.delete_cookie(COOKIE_NAME)
    resp.delete_cookie("chat_degraded")
    return resp
