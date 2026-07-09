# coding=utf-8
"""推送通知渠道配置路由。

支持 9 个渠道：飞书、钉钉、企业微信、Telegram、邮件、ntfy、Bark、Slack、通用 Webhook。
以及总开关 ``notification.enabled``。

敏感字段（webhook/token/password）在 GET 时掩码返回；PUT 时若回传的是掩码值则忽略
（保留原值），避免误清空。同时感知环境变量覆盖（env_overlay）。
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter

from ..services import env_overlay
from ..services.yaml_store import ensure_map, get_default_store
from ..utils import mask_sensitive, is_masked

router = APIRouter(prefix="/api/notification", tags=["notification"])

# 每个渠道的字段定义：(yaml_key, env_var, sensitive)
_CHANNEL_FIELDS = {
    "feishu": [("webhook_url", "FEISHU_WEBHOOK_URL", True)],
    "dingtalk": [("webhook_url", "DINGTALK_WEBHOOK_URL", True)],
    "wework": [("webhook_url", "WEWORK_WEBHOOK_URL", True), ("msg_type", "WEWORK_MSG_TYPE", False)],
    "telegram": [("bot_token", "TELEGRAM_BOT_TOKEN", True), ("chat_id", "TELEGRAM_CHAT_ID", False)],
    "email": [
        ("from", "EMAIL_FROM", True), ("password", "EMAIL_PASSWORD", True),
        ("to", "EMAIL_TO", False), ("smtp_server", "EMAIL_SMTP_SERVER", False),
        ("smtp_port", "EMAIL_SMTP_PORT", False),
    ],
    "ntfy": [("server_url", "NTFY_SERVER_URL", False), ("topic", "NTFY_TOPIC", False), ("token", "NTFY_TOKEN", True)],
    "bark": [("url", "BARK_URL", True)],
    "slack": [("webhook_url", "SLACK_WEBHOOK_URL", True)],
    "generic_webhook": [("webhook_url", "GENERIC_WEBHOOK_URL", True), ("payload_template", "GENERIC_WEBHOOK_TEMPLATE", False)],
}


@router.get("")
def get_notification():
    """返回所有渠道配置（敏感字段掩码）+ 总开关 + env 覆盖状态。"""
    store = get_default_store()
    data = store.read_plain()
    notification = data.get("notification", {}) or {}
    channels = notification.get("channels", {}) or {}

    result_channels = {}
    for ch_name, fields in _CHANNEL_FIELDS.items():
        ch_data = channels.get(ch_name, {}) or {}
        result_channels[ch_name] = {}
        for field, env_var, sensitive in fields:
            file_val = ch_data.get(field)
            overlay = env_overlay.resolve_with_source(
                env_overlay.FieldSpec(("notification", "channels", ch_name, field), env_var, "str", sensitive),
                file_val,
                "" if field != "ntfy.server_url" else "https://ntfy.sh",
            )
            display_value = overlay["value"]
            if sensitive and display_value:
                display_value = mask_sensitive(str(display_value))
            result_channels[ch_name][field] = {
                "value": display_value,
                "source": overlay["source"],
                "env_var": env_var if overlay["source"] == "env" else None,
                "sensitive": sensitive,
            }

    return {
        "enabled": bool(notification.get("enabled", True)),
        "channels": result_channels,
    }


@router.put("")
def update_notification(body: dict):
    """更新通知渠道配置。

    body 形如：{"enabled": true, "channels": {"feishu": {"webhook_url": "https://..."}, ...}}
    敏感字段若回传掩码值（以 *** 结尾）则忽略，保留原值。
    """
    store = get_default_store()

    def mutate(data):
        notification = ensure_map(data, "notification")
        if "enabled" in body:
            notification["enabled"] = bool(body["enabled"])
        if "channels" not in body:
            return

        channels = ensure_map(notification, "channels")
        body_channels = body["channels"] or {}
        for ch_name, fields in _CHANNEL_FIELDS.items():
            ch_body = body_channels.get(ch_name)
            if ch_body is None:
                continue
            ch_yaml = ensure_map(channels, ch_name)
            for field, _env_var, sensitive in fields:
                if field not in ch_body:
                    continue
                new_val = ch_body[field]
                # 敏感字段且是掩码值 → 不覆盖（保留文件原值）
                if sensitive and isinstance(new_val, str) and is_masked(new_val):
                    continue
                # 空字符串也写入（用户清空）
                ch_yaml[field] = new_val if new_val != "" or not sensitive else ""

    store.update(mutate)
    return {"ok": True}
