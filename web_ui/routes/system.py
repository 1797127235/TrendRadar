# coding=utf-8
"""系统状态路由：版本、数据目录概览、手动触发爬虫。"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/system", tags=["system"])


def _output_dir() -> Path:
    return Path(os.environ.get("OUTPUT_DIR", "output"))


@router.get("/info")
def system_info():
    """返回版本、目录等基础信息。"""
    try:
        from web_ui import __version__ as web_version
    except Exception:
        web_version = "0.0.0"
    try:
        import trendradar  # noqa: F401
        version_file = Path("version")
        app_version = version_file.read_text(encoding="utf-8").strip() if version_file.exists() else "unknown"
    except Exception:
        app_version = "unknown"

    return {
        "web_ui_version": web_version,
        "app_version": app_version,
        "python_version": os.sys.version.split()[0],
    }


@router.get("/data-stats")
def data_stats():
    """扫描 output 目录，返回简略统计（DB 数、HTML 报告数等）。"""
    out = _output_dir()
    stats = {"news_dbs": 0, "rss_dbs": 0, "html_reports": 0, "txt_snapshots": 0, "exists": out.exists()}
    if not out.exists():
        return stats
    for sub, key in [("news", "news_dbs"), ("rss", "rss_dbs")]:
        d = out / sub
        if d.exists():
            stats[key] = len(list(d.glob("*.db")))
    html_dir = out / "html"
    if html_dir.exists():
        stats["html_reports"] = sum(1 for _ in html_dir.rglob("*.html"))
    txt_dir = out / "txt"
    if txt_dir.exists():
        stats["txt_snapshots"] = sum(1 for _ in txt_dir.rglob("*.txt"))
    return stats


@router.get("/health")
def health():
    return {"ok": True}


# ---------------------------------------------------------------------------
# 手动触发爬虫
# ---------------------------------------------------------------------------

def _detect_trigger_mode() -> dict:
    """探测当前可用的触发方式。

    返回 {"mode": "docker"|"local"|"none", "container": "..."}
    - docker: 通过 docker exec 在 trendradar 容器内执行（容器名取环境变量或默认）
    - local:  直接 python -m trendradar（Web UI 与主程序同机/同容器时）
    - none:   都不可用
    """
    # 1. 显式指定容器名（环境变量 TRADARRADAR_CONTAINER / TRENDRADAR_CONTAINER）
    container = os.environ.get("TRENDRADAR_CONTAINER") or os.environ.get("TRADARRADAR_CONTAINER")
    if container:
        return {"mode": "docker", "container": container}

    # 2. 检测 docker 可用且 trendradar 容器存在
    try:
        r = subprocess.run(
            ["docker", "ps", "--filter", "name=trendradar", "--format", "{{.Names}}"],
            capture_output=True, text=True, timeout=5,
        )
        names = [n.strip() for n in r.stdout.splitlines() if n.strip()]
        # 精确匹配 trendradar（排除 trendradar-web / trendradar-mcp）
        exact = [n for n in names if n == "trendradar"]
        if exact:
            return {"mode": "docker", "container": exact[0]}
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    # 3. 本地：能否 import trendradar 并执行
    try:
        import trendradar  # noqa: F401
        return {"mode": "local", "container": None}
    except Exception:
        pass

    return {"mode": "none", "container": None}


@router.get("/trigger-mode")
def get_trigger_mode():
    """返回当前可用的爬虫触发方式。"""
    return _detect_trigger_mode()


@router.post("/trigger")
def trigger_run():
    """手动触发一次爬虫抓取。

    - docker 模式：``docker exec trendradar python manage.py run``（后台，不等待）
    - local 模式：直接 ``python -m trendradar``
    """
    info = _detect_trigger_mode()
    mode = info["mode"]

    if mode == "none":
        raise HTTPException(503, "无可用的触发方式（既无 trendradar 容器，也不能本地执行）")

    try:
        if mode == "docker":
            # 后台执行，避免长时间阻塞 HTTP 请求
            subprocess.Popen(
                ["docker", "exec", info["container"], "python", "manage.py", "run"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        else:
            subprocess.Popen(
                ["python", "-m", "trendradar"],
                cwd=str(Path(__file__).resolve().parents[2]),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
    except Exception as e:
        raise HTTPException(500, f"触发失败: {e}")

    return {"ok": True, "mode": mode, "message": "已触发，请稍后查看日志或下次定时输出"}
