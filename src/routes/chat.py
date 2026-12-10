"""聊天路由：进入聊天室、发消息、热消息、在线用户、历史翻页。"""
from flask import Blueprint, jsonify, redirect, render_template, request, url_for

from ..config import config
from ..services import realtime_service as realtime
from ..services import persist_service as persist
from .auth import get_request_token

bp = Blueprint("chat", __name__)


def _current_user():
    return realtime.validate_token(get_request_token())


@bp.route("/")
def index():
    return redirect(url_for("chat.room") if _current_user() else url_for("auth.login"))


@bp.route("/chat")
def room():
    nickname = _current_user()
    if not nickname:
        return redirect(url_for("auth.login"))
    user = {
        "nickname": nickname,
        "history_size": config.HISTORY_PAGE_SIZE,
        "spam_window": config.SPAM_WINDOW_SECONDS,
        "degraded": request.cookies.get("chat_degraded") == "1",
    }
    return render_template("chat.html", user=user)


@bp.route("/api/messages")
def api_messages():
    nickname = _current_user()
    if not nickname:
        return jsonify({"ok": False, "error": "未登录或会话过期"}), 401
    return jsonify({
        "ok": True,
        "nickname": nickname,
        "messages": realtime.read_hot_messages(nickname),
    })


@bp.route("/api/send", methods=["POST"])
def api_send():
    nickname = _current_user()
    if not nickname:
        return jsonify({"ok": False, "error": "未登录或会话过期", "code": "NO_AUTH"}), 401

    content = (request.json.get("content") if request.is_json else request.form.get("content", "")) or ""
    content = content.strip()
    if not content:
        return jsonify({"ok": False, "error": "消息不能为空", "code": "EMPTY"}), 400
    if len(content) > 500:
        return jsonify({"ok": False, "error": "单条消息不能超过 500 字", "code": "TOO_LONG"}), 400

    # 限流判定在写入之前，A2：SET NX EX 原子完成
    allowed, remain = realtime.check_spam(nickname, content)
    if not allowed:
        return jsonify({
            "ok": False,
            "error": f"120 秒内不要重复发送相同内容，请 {remain} 秒后再试",
            "code": "SPAM",
            "remain": remain,
        }), 429

    msg = realtime.send_message(nickname, content)
    return jsonify({"ok": True, "message": msg})


@bp.route("/api/online")
def api_online():
    if not _current_user():
        return jsonify({"ok": False, "error": "未登录或会话过期"}), 401
    users = realtime.online_users()
    return jsonify({"ok": True, "count": len(users), "users": users})


@bp.route("/api/leave", methods=["POST"])
def api_leave():
    """页面关闭时由 sendBeacon 调用：挂起完整登出（宽限期内有请求则撤销）。"""
    token = get_request_token()
    nickname = _current_user()
    if not nickname:
        return jsonify({"ok": False, "error": "未登录或会话过期"}), 401
    realtime.schedule_close_logout(token)
    return jsonify({"ok": True})


@bp.route("/api/history")
def api_history():
    if not _current_user():
        return jsonify({"ok": False, "error": "未登录或会话过期"}), 401
    try:
        cursor = int(request.args.get("cursor", "0"))
    except ValueError:
        cursor = 0
    try:
        items, next_cursor = persist.read_history(cursor)
        return jsonify({
            "ok": True,
            "nickname": nickname,
            "messages": items,
            "next_cursor": next_cursor,
            "has_more": next_cursor > 0,
        })
    except Exception as exc:  # noqa: BLE001 —— MySQL 不可用时历史不可读，明确提示
        return jsonify({"ok": False, "error": f"历史服务暂不可用：{exc}"}), 503
