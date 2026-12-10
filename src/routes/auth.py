"""认证路由：登录 / 登出。Cookie 只存令牌，视图层不碰存储。"""
from flask import Blueprint, jsonify, redirect, render_template, request, make_response, url_for

from ..config import config
from ..services import realtime_service as realtime
from ..services import persist_service as persist

bp = Blueprint("auth", __name__)

COOKIE_NAME = "chat_token"


def get_request_token() -> str:
    """当前请求身份：请求头 / 地址参数优先，Cookie 兜底。

    同一浏览器的多个标签页共享 Cookie，但每个标签页可以持有自己的令牌
    （前端存在 sessionStorage 并随请求带上），从而实现多用户并行聊天。
    """
    return (request.headers.get("X-Chat-Token")
            or request.args.get("t", "")
            or request.cookies.get(COOKIE_NAME, ""))


@bp.route("/api/login", methods=["POST"])
def api_login():
    """AJAX 登录：返回令牌供前端按标签页保存，同时写 Cookie 兼容旧页面。"""
    nickname = (request.form.get("nickname") or (request.json or {}).get("nickname") or "").strip()
    ip = request.remote_addr or ""
    result = realtime.login(nickname, ip)
    if not result.ok:
        return jsonify({"ok": False, "error": result.reason}), 200

    degraded = not persist.persist_login(nickname, ip)
    # 不写共享 Cookie：否则会覆盖其他标签页的身份。令牌只由本标签页持有。
    return jsonify({
        "ok": True,
        "token": result.token,
        "nickname": nickname,
        "degraded": degraded,
    })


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
    token = get_request_token()
    nickname = realtime.validate_token(token) or ""
    if nickname:
        persist.persist_logout(nickname, request.remote_addr or "")
        realtime.logout(token, nickname)
    resp = make_response(redirect(url_for("auth.login")))
    resp.delete_cookie(COOKIE_NAME)
    resp.delete_cookie("chat_degraded")
    return resp
