# coding=utf-8
"""
环境变量覆盖层。

trendradar/core/loader.py 的语义是：**环境变量 > config.yaml > 默认值**。
这意味着用户在 Web UI 改了 config.yaml 里的某些字段（如 AI_API_KEY、各渠道
webhook），如果同名环境变量已设置，改动**不会生效**。这是最容易让人困惑的点。

本模块复刻 loader.py 的覆盖语义，对每个会被环境变量盖掉的字段，返回
``{value, source}``，其中 source ∈ {"env", "file", "default"}，供前端用徽标展示。

注意：密码/token 类敏感字段，本模块只判断"是否被 env 覆盖"，不返回真实值；
真实值的掩码展示由路由层负责。
"""

from __future__ import annotations

import os
from typing import Any, Optional

# ---------------------------------------------------------------------------
# 字段注册表：描述 config.yaml 中哪些字段可以被哪个环境变量覆盖。
# 结构: list of FieldSpec
#   yaml_path : tuple   config.yaml 里的路径
#   env_var   : str     覆盖它的环境变量名
#   kind      : str     "str" | "bool" | "int"
#   sensitive : bool    是否敏感（webhook/token/key/password）
# ---------------------------------------------------------------------------

class FieldSpec:
    __slots__ = ("yaml_path", "env_var", "kind", "sensitive")

    def __init__(self, yaml_path: tuple, env_var: str, kind: str = "str", sensitive: bool = False):
        self.yaml_path = yaml_path
        self.env_var = env_var
        self.kind = kind
        self.sensitive = sensitive


# 与 loader.py 的 _load_* 函数逐一对照得到的环境变量映射表
_OVERLAY_FIELDS: list[FieldSpec] = [
    # 通用
    FieldSpec(("app", "timezone"), "TIMEZONE", "str"),
    FieldSpec(("advanced", "debug"), "DEBUG", "bool"),
    # 平台 API
    FieldSpec(("platforms", "api_url"), "PLATFORMS_API_URL", "str"),
    # 报告
    FieldSpec(("report", "sort_by_position_first"), "SORT_BY_POSITION_FIRST", "bool"),
    FieldSpec(("report", "max_news_per_keyword"), "MAX_NEWS_PER_KEYWORD", "int"),
    # AI 模型（共享）
    FieldSpec(("ai", "model"), "AI_MODEL", "str"),
    FieldSpec(("ai", "api_key"), "AI_API_KEY", "str", sensitive=True),
    FieldSpec(("ai", "api_base"), "AI_API_BASE", "str"),
    FieldSpec(("ai", "timeout"), "AI_TIMEOUT", "int"),
    # AI 分析 / 翻译 / 筛选开关
    FieldSpec(("ai_analysis", "enabled"), "AI_ANALYSIS_ENABLED", "bool"),
    FieldSpec(("ai_translation", "enabled"), "AI_TRANSLATION_ENABLED", "bool"),
    FieldSpec(("ai_translation", "language"), "AI_TRANSLATION_LANGUAGE", "str"),
    FieldSpec(("ai_filter", "enabled"), "AI_FILTER_ENABLED", "bool"),
    # 调度
    FieldSpec(("schedule", "enabled"), "SCHEDULE_ENABLED", "bool"),
    FieldSpec(("schedule", "preset"), "SCHEDULE_PRESET", "str"),
    # 存储
    FieldSpec(("storage", "backend"), "STORAGE_BACKEND", "str"),
    FieldSpec(("storage", "formats", "txt"), "STORAGE_TXT_ENABLED", "bool"),
    FieldSpec(("storage", "formats", "html"), "STORAGE_HTML_ENABLED", "bool"),
    FieldSpec(("storage", "local", "retention_days"), "LOCAL_RETENTION_DAYS", "int"),
    FieldSpec(("storage", "remote", "endpoint_url"), "S3_ENDPOINT_URL", "str"),
    FieldSpec(("storage", "remote", "bucket_name"), "S3_BUCKET_NAME", "str"),
    FieldSpec(("storage", "remote", "access_key_id"), "S3_ACCESS_KEY_ID", "str", sensitive=True),
    FieldSpec(("storage", "remote", "secret_access_key"), "S3_SECRET_ACCESS_KEY", "str", sensitive=True),
    FieldSpec(("storage", "remote", "region"), "S3_REGION", "str"),
    FieldSpec(("storage", "remote", "retention_days"), "REMOTE_RETENTION_DAYS", "int"),
    FieldSpec(("storage", "pull", "enabled"), "PULL_ENABLED", "bool"),
    FieldSpec(("storage", "pull", "days"), "PULL_DAYS", "int"),
    # 通知渠道（全部敏感）
    FieldSpec(("notification", "channels", "feishu", "webhook_url"), "FEISHU_WEBHOOK_URL", "str", sensitive=True),
    FieldSpec(("notification", "channels", "dingtalk", "webhook_url"), "DINGTALK_WEBHOOK_URL", "str", sensitive=True),
    FieldSpec(("notification", "channels", "wework", "webhook_url"), "WEWORK_WEBHOOK_URL", "str", sensitive=True),
    FieldSpec(("notification", "channels", "wework", "msg_type"), "WEWORK_MSG_TYPE", "str"),
    FieldSpec(("notification", "channels", "telegram", "bot_token"), "TELEGRAM_BOT_TOKEN", "str", sensitive=True),
    FieldSpec(("notification", "channels", "telegram", "chat_id"), "TELEGRAM_CHAT_ID", "str"),
    FieldSpec(("notification", "channels", "email", "from"), "EMAIL_FROM", "str", sensitive=True),
    FieldSpec(("notification", "channels", "email", "password"), "EMAIL_PASSWORD", "str", sensitive=True),
    FieldSpec(("notification", "channels", "email", "to"), "EMAIL_TO", "str"),
    FieldSpec(("notification", "channels", "email", "smtp_server"), "EMAIL_SMTP_SERVER", "str"),
    FieldSpec(("notification", "channels", "email", "smtp_port"), "EMAIL_SMTP_PORT", "str"),
    FieldSpec(("notification", "channels", "ntfy", "server_url"), "NTFY_SERVER_URL", "str"),
    FieldSpec(("notification", "channels", "ntfy", "topic"), "NTFY_TOPIC", "str"),
    FieldSpec(("notification", "channels", "ntfy", "token"), "NTFY_TOKEN", "str", sensitive=True),
    FieldSpec(("notification", "channels", "bark", "url"), "BARK_URL", "str", sensitive=True),
    FieldSpec(("notification", "channels", "slack", "webhook_url"), "SLACK_WEBHOOK_URL", "str", sensitive=True),
    FieldSpec(("notification", "channels", "generic_webhook", "webhook_url"), "GENERIC_WEBHOOK_URL", "str", sensitive=True),
    FieldSpec(("notification", "channels", "generic_webhook", "payload_template"), "GENERIC_WEBHOOK_TEMPLATE", "str"),
]


def _get_env_bool(key: str) -> Optional[bool]:
    v = os.environ.get(key, "").strip().lower()
    if not v:
        return None
    return v in ("true", "1")


def _get_env_int(key: str) -> Optional[int]:
    v = os.environ.get(key, "").strip()
    if not v:
        return None
    try:
        return int(v)
    except ValueError:
        return None


def env_value(spec: FieldSpec) -> Optional[Any]:
    """返回环境变量的解析值（未设置返回 None）。"""
    raw = os.environ.get(spec.env_var, "").strip()
    if not raw:
        return None
    if spec.kind == "bool":
        return _get_env_bool(spec.env_var)
    if spec.kind == "int":
        return _get_env_int(spec.env_var)
    return raw


def resolve_with_source(spec: FieldSpec, file_value: Any, default: Any) -> dict:
    """对单个字段返回 {value, source, overridden_by_env}。

    source:
        - "env":    环境变量已设置，最终生效值取自 env
        - "file":   环境变量未设置，生效值取自 config.yaml
        - "default":两者都没设，用默认值
    """
    ev = env_value(spec)
    if ev is not None:
        return {"value": ev, "source": "env", "overridden_by_env": True, "sensitive": spec.sensitive, "env_var": spec.env_var}
    if file_value is not None:
        return {"value": file_value, "source": "file", "overridden_by_env": False, "sensitive": spec.sensitive, "env_var": spec.env_var}
    return {"value": default, "source": "default", "overridden_by_env": False, "sensitive": spec.sensitive, "env_var": spec.env_var}


def overlay_map() -> dict:
    """返回 {yaml_path_joined: FieldSpec} 便于路由层按字段查询。"""
    return {".".join(spec.yaml_path): spec for spec in _OVERLAY_FIELDS}


def list_env_overrides() -> list[dict]:
    """返回当前所有"已被环境变量覆盖"的字段清单（给前端展示用）。"""
    out = []
    for spec in _OVERLAY_FIELDS:
        ev = env_value(spec)
        if ev is not None:
            out.append({
                "field": ".".join(spec.yaml_path),
                "env_var": spec.env_var,
                "sensitive": spec.sensitive,
            })
    return out
