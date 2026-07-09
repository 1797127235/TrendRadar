# coding=utf-8
"""
原子文件写入。

项目本身没有任何文件锁机制（cron 每次跑都会重新读 config.yaml），
因此 Web UI 写配置时必须保证读端永远看不到半个文件：

    1. 写到同目录下的临时文件
    2. fsync 刷盘
    3. os.replace 原子改名（POSIX 上原子，Windows 上也有最佳努力语义）

同时保留一份 .bak 备份，万一改坏了能回滚。
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Union

PathLike = Union[str, Path]


def atomic_write_text(path: PathLike, content: str, encoding: str = "utf-8", *, backup: bool = True) -> None:
    """原子地写入文本内容。

    Args:
        path: 目标文件
        content: 要写入的内容
        encoding: 编码，默认 utf-8
        backup: 是否在覆盖前备份到 ``path + '.bak'``
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    # 备份现有文件
    if backup and target.exists():
        bak = target.with_suffix(target.suffix + ".bak")
        try:
            shutil.copy2(target, bak)
        except OSError:
            # 备份失败不阻断写入，但记录不到也就算了
            pass

    # 写临时文件（与目标同目录，确保 os.replace 在同一文件系统）
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as f:
            f.write(content)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        # 原子改名
        os.replace(tmp_path, target)
    except Exception:
        # 出错时清理临时文件
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def atomic_write_bytes(path: PathLike, data: bytes, *, backup: bool = True) -> None:
    """原子地写入二进制内容。语义同 :func:`atomic_write_text`。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    if backup and target.exists():
        bak = target.with_suffix(target.suffix + ".bak")
        try:
            shutil.copy2(target, bak)
        except OSError:
            pass

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp_path, target)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def restore_backup(path: PathLike) -> bool:
    """从 ``path.bak`` 恢复。成功返回 True。"""
    target = Path(path)
    bak = target.with_suffix(target.suffix + ".bak")
    if bak.exists():
        shutil.copy2(bak, target)
        return True
    return False
