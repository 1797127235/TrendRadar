# coding=utf-8
"""
配置写入服务。

为 MCP 的配置管理 tool 提供写入能力。与现有的只读 ``parse_yaml_config`` /
``parse_frequency_words`` 对称。

设计要点：
    - ``config.yaml`` 用 ruamel.yaml round-trip 模式，保留所有注释 / 引号 / 键顺序。
    - ``frequency_words.txt`` 用**行式编辑**（追加 / 删除整个词组块），不整体重构，
      保留文件顶部的语法教学注释和组间横幅。
    - 所有写入走原子写（tmp + ``os.replace``），杜绝读到半个文件。
    - 写后 ``touch`` 文件 mtime，触发现有 mtime 缓存自动失效
      （parser_service / validators 里的 ``current_mtime != cached_mtime`` 检查）。
"""

from __future__ import annotations

import io
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, List, Optional

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from ..utils.errors import ConfigurationError, FileParseError, InvalidParameterError

# frequency_words.txt 的保留区域标记（禁止作为普通词/组名，避免语义注入）
_RESERVED_SECTIONS = {"GLOBAL_FILTER", "WORD_GROUPS"}


def _validate_single_line(value: str, field_name: str) -> str:
    """校验并清洗 frequency_words.txt 的输入（词组名 / 关键词 / 过滤词）。

    安全要求：
        - 禁止换行符（否则可注入新的行，伪造区域标记破坏文件语义）——
          这是最关键的防线，任何含换行的输入直接拒绝，因为合法的词/组名本就是单行
        - 禁止包含区域标记形态（[GLOBAL_FILTER] / [WORD_GROUPS]）
        - 去除首尾空白

    返回清洗后的单行字符串；非法则抛 InvalidParameterError。
    """
    if value is None:
        raise InvalidParameterError(f"{field_name} 不能为空")
    raw = str(value)
    # 第一步：任何换行符都直接拒绝（含 \n \r）——这是注入的核心载体
    if "\n" in raw or "\r" in raw:
        raise InvalidParameterError(
            f"{field_name} 不能包含换行符",
            suggestion="词组名 / 关键词 / 过滤词必须是单行文本"
        )
    cleaned = raw.strip()
    if not cleaned:
        raise InvalidParameterError(f"{field_name} 不能为空")
    # 第二步：检测区域标记注入（[GLOBAL_FILTER] / [WORD_GROUPS] 等保留标记）
    if cleaned.startswith("[") and cleaned.endswith("]"):
        inner = cleaned[1:-1].strip().upper()
        if inner in _RESERVED_SECTIONS:
            raise InvalidParameterError(
                f"{field_name} 不能包含保留标记 [{inner}]",
                suggestion="请使用普通文本，不要使用方括号包裹的区域标记"
            )
    return cleaned

# 进程级写锁：MCP 是单进程多协程，同一份配置文件的读改写必须串行。
_write_lock = threading.RLock()

# 复用的 ruamel 实例（与 web_ui 配置一致：保引号、缩进风格）
_yaml = YAML(typ="rt")
_yaml.preserve_quotes = True
_yaml.indent(mapping=2, sequence=4, offset=2)
_yaml.width = 4096


# ---------------------------------------------------------------------------
# 原子写
# ---------------------------------------------------------------------------


def _atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """原子写入文本：写到同目录临时文件，fsync，再 os.replace。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as f:
            f.write(content)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _touch(path: Path) -> None:
    """更新文件 mtime 到当前时间，触发缓存失效。"""
    try:
        # os.utime 设 None = 当前时间
        os.utime(path, None)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# config.yaml 保注释读改写
# ---------------------------------------------------------------------------


class ConfigWriter:
    """config.yaml 与 frequency_words.txt 的写入封装。

    每个 project_root 对应一个实例（与 ParserService 一致）。
    """

    def __init__(self, project_root: Optional[str] = None):
        if project_root:
            self.project_root = Path(project_root)
        else:
            # 与 parser_service 默认逻辑一致：三级上溯到仓库根
            self.project_root = Path(__file__).resolve().parent.parent.parent
        self.config_path = self.project_root / "config" / "config.yaml"
        self.freq_path = self.project_root / "config" / "frequency_words.txt"

    # ---- config.yaml ----

    def _read_yaml(self) -> CommentedMap:
        """读取 config.yaml 为 CommentedMap（保留注释）。文件缺失返回空 map。"""
        if not self.config_path.exists():
            return CommentedMap()
        with self.config_path.open("r", encoding="utf-8") as f:
            data = _yaml.load(f)
        return data if data is not None else CommentedMap()

    def update_yaml(self, mutator: Callable[[CommentedMap], None]) -> dict:
        """读-改-写 config.yaml。

        Args:
            mutator: ``callable(CommentedMap) -> None``，原地修改。

        Returns:
            写入后的纯 dict 快照。
        """
        with _write_lock:
            data = self._read_yaml()
            mutator(data)
            buf = io.StringIO()
            _yaml.dump(data, buf)
            _atomic_write_text(self.config_path, buf.getvalue())
            _touch(self.config_path)
            return _to_plain(data)

    # ---- RSS 订阅源 ----

    def add_rss_feed(self, feed_id: str, name: str, url: str,
                     enabled: bool = True, max_age_days: Optional[int] = None) -> dict:
        """新增/更新一个 RSS 订阅源（按 id 匹配）。返回操作摘要。"""
        existed = False

        def mutate(data: CommentedMap):
            nonlocal existed
            rss = _ensure_map(data, "rss")
            feeds = _ensure_seq(rss, "feeds")
            for entry in feeds:
                if entry.get("id") == feed_id:
                    entry["name"] = name
                    entry["url"] = url
                    entry["enabled"] = enabled
                    if max_age_days is None:
                        if "max_age_days" in entry:
                            del entry["max_age_days"]
                    else:
                        entry["max_age_days"] = max_age_days
                    existed = True
                    return
            # 新增
            new = CommentedMap()
            new["id"] = feed_id
            new["name"] = name
            new["url"] = url
            new["enabled"] = enabled
            if max_age_days is not None:
                new["max_age_days"] = max_age_days
            feeds.append(new)

        self.update_yaml(mutate)
        return {"action": "updated" if existed else "added", "id": feed_id, "name": name, "url": url}

    def remove_rss_feed(self, feed_id: str) -> dict:
        """删除一个 RSS 订阅源。找不到抛 ConfigurationError。"""
        removed = False

        def mutate(data: CommentedMap):
            nonlocal removed
            rss = data.get("rss")
            if not isinstance(rss, dict):
                return
            feeds = rss.get("feeds")
            if not isinstance(feeds, list):
                return
            for i, entry in enumerate(feeds):
                if entry.get("id") == feed_id:
                    del feeds[i]
                    removed = True
                    return

        self.update_yaml(mutate)
        if not removed:
            raise ConfigurationError(f"未找到 RSS 订阅源 id={feed_id}",
                                      suggestion="用 list_rss_feeds 查看现有订阅源")
        return {"action": "removed", "id": feed_id}

    def toggle_rss_feed(self, feed_id: str, enabled: bool) -> dict:
        """启用/禁用一个 RSS 订阅源。"""
        found = False

        def mutate(data: CommentedMap):
            nonlocal found
            rss = data.get("rss")
            if not isinstance(rss, dict):
                return
            for entry in rss.get("feeds", []) or []:
                if entry.get("id") == feed_id:
                    entry["enabled"] = enabled
                    found = True
                    return

        self.update_yaml(mutate)
        if not found:
            raise ConfigurationError(f"未找到 RSS 订阅源 id={feed_id}")
        return {"action": "toggled", "id": feed_id, "enabled": enabled}

    # ---- 热榜平台 ----

    def toggle_platform(self, platform_id: str, enabled: bool) -> dict:
        """启用/禁用一个热榜平台。"""
        found = False

        def mutate(data: CommentedMap):
            nonlocal found
            platforms = data.get("platforms")
            if not isinstance(platforms, dict):
                return
            for entry in platforms.get("sources", []) or []:
                if entry.get("id") == platform_id:
                    entry["enabled"] = enabled
                    found = True
                    return

        self.update_yaml(mutate)
        if not found:
            raise ConfigurationError(f"未找到热榜平台 id={platform_id}",
                                      suggestion="用 list_platforms 查看现有平台")
        return {"action": "toggled", "id": platform_id, "enabled": enabled}

    # ---- frequency_words.txt（行式编辑，保留原文）----

    def _read_freq_lines(self) -> List[str]:
        if not self.freq_path.exists():
            return []
        return self.freq_path.read_text(encoding="utf-8").splitlines()

    def add_word_group(self, group_name: str, words: List[str]) -> dict:
        """在 frequency_words.txt 末尾追加一个词组。

        保留文件原有全部内容（注释 / 横幅 / 现有词组）。新词组格式：
            [group_name]
            word1
            word2

        安全：对 group_name / words 做单行校验，禁止换行与区域标记注入。
        幂等：若已存在同名词组，则更新其词而非重复添加。
        """
        # 安全校验：词组名不能含换行 / 区域标记
        clean_name = _validate_single_line(group_name, "词组名")
        # 安全校验 + 清洗每个词
        clean_words = [_validate_single_line(w, "关键词") for w in (words or [])]
        if not clean_words:
            raise InvalidParameterError("词组至少需要一个关键词")

        with _write_lock:
            lines = self._read_freq_lines()
            # 幂等检查：若已存在同名词组，更新它而非重复添加
            existing_idx = _find_group_block_range(lines, clean_name)
            if existing_idx is not None:
                start, end = existing_idx
                # 用新词组替换旧块体（保留 [别名] 行，替换其下词行）
                new_block = [f"[{clean_name}]"] + clean_words
                lines = lines[:start] + new_block + lines[end:]
                content = "\n".join(lines) + "\n"
                _atomic_write_text(self.freq_path, content)
                _touch(self.freq_path)
                return {"action": "updated", "group": clean_name, "words": clean_words}

            # 新增：与前面用空行分隔
            block = [f"[{clean_name}]"]
            block.extend(clean_words)
            if lines and lines[-1].strip() != "":
                lines.append("")
            lines.extend(block)
            content = "\n".join(lines) + "\n"
            _atomic_write_text(self.freq_path, content)
            _touch(self.freq_path)
        return {"action": "added", "group": clean_name, "words": clean_words}

    def remove_word_group(self, group_name: str) -> dict:
        """删除一个词组块。

        匹配规则（按优先级）：
            1. 块首行是 ``[别名]`` 且别名 == group_name
            2. 块首词 == group_name（无别名的单行组）
        找不到抛 ConfigurationError，不误删。

        安全：对 group_name 做单行校验，禁止换行注入。
        """
        group_name = _validate_single_line(group_name, "词组名")
        with _write_lock:
            lines = self._read_freq_lines()
            # 把行分成"块"（空行分隔），记录每块在 lines 里的起止索引
            new_lines: List[str] = []
            removed_block: Optional[List[str]] = None
            i = 0
            n = len(lines)
            while i < n:
                # 收集一个块（连续非空行）
                block_start = i
                while i < n and lines[i].strip() != "":
                    i += 1
                block = lines[block_start:i]
                # 收集块后的空行（保留分隔）
                blanks_start = i
                while i < n and lines[i].strip() == "":
                    i += 1
                blanks = lines[blanks_start:i]

                if _block_matches(block, group_name):
                    removed_block = block
                    # 删除块，但保留其后的空行（避免破坏后续块的分隔）
                    new_lines.extend(blanks)
                else:
                    new_lines.extend(block)
                    new_lines.extend(blanks)

            if removed_block is None:
                raise ConfigurationError(f"未找到词组 '{group_name}'",
                                          suggestion="用 list_keywords 查看现有词组")

            # 清理首尾多余空行
            content = "\n".join(new_lines).strip("\n") + "\n"
            _atomic_write_text(self.freq_path, content)
            _touch(self.freq_path)
        return {"action": "removed", "group": group_name, "removed_lines": removed_block}

    def add_global_filter(self, word: str) -> dict:
        """在 [GLOBAL_FILTER] 区追加一个全局过滤词。"""
        # 安全校验：过滤词不能含换行 / 区域标记
        word = _validate_single_line(word, "过滤词")
        with _write_lock:
            lines = self._read_freq_lines()
            # 找 [GLOBAL_FILTER] 标记位置
            gfi = None
            for idx, ln in enumerate(lines):
                if ln.strip() == "[GLOBAL_FILTER]":
                    gfi = idx
                    break
            if gfi is None:
                raise ConfigurationError("frequency_words.txt 缺少 [GLOBAL_FILTER] 区标记")
            # 在标记后、下一个空行/标记前插入
            insert_at = gfi + 1
            # 跳过已有词
            while insert_at < len(lines) and lines[insert_at].strip() != "" \
                    and not lines[insert_at].strip().startswith("["):
                # 已存在则不重复加
                if lines[insert_at].strip() == word:
                    return {"action": "exists", "word": word}
                insert_at += 1
            lines.insert(insert_at, word)
            content = "\n".join(lines) + "\n"
            _atomic_write_text(self.freq_path, content)
            _touch(self.freq_path)
        return {"action": "added", "word": word}

    def remove_global_filter(self, word: str) -> dict:
        """从 [GLOBAL_FILTER] 区删除一个全局过滤词。"""
        word = _validate_single_line(word, "过滤词")
        with _write_lock:
            lines = self._read_freq_lines()
            removed = False
            # 只在 GLOBAL_FILTER 区内删（标记后到下一个标记/空块前）
            in_global = False
            new_lines: List[str] = []
            for ln in lines:
                stripped = ln.strip()
                if stripped == "[GLOBAL_FILTER]":
                    in_global = True
                    new_lines.append(ln)
                    continue
                if stripped.startswith("[") and stripped.endswith("]") and stripped != "[GLOBAL_FILTER]":
                    in_global = False
                    new_lines.append(ln)
                    continue
                if in_global and stripped == word:
                    removed = True
                    continue  # 跳过（删除）
                new_lines.append(ln)
            if not removed:
                raise ConfigurationError(f"[GLOBAL_FILTER] 区未找到过滤词 '{word}'")
            content = "\n".join(new_lines) + "\n"
            _atomic_write_text(self.freq_path, content)
            _touch(self.freq_path)
        return {"action": "removed", "word": word}


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


def _ensure_map(parent: Any, key: str) -> CommentedMap:
    if not isinstance(parent.get(key), dict):
        parent[key] = CommentedMap()
    return parent[key]


def _ensure_seq(parent: Any, key: str) -> CommentedSeq:
    if not isinstance(parent.get(key), list):
        parent[key] = CommentedSeq()
    return parent[key]


def _to_plain(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _to_plain(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_to_plain(v) for v in node]
    return node


def _block_matches(block: List[str], name: str) -> bool:
    """判断一个词组块是否匹配给定的组名。

    匹配规则：块首有效行是 [别名] 且别名 == name，或块首词 == name。
    """
    # 跳过块首的纯注释行
    for ln in block:
        stripped = ln.strip()
        if not stripped or stripped.startswith("#"):
            continue
        # 第一个有效行
        if stripped.startswith("[") and stripped.endswith("]"):
            return stripped[1:-1].strip() == name
        return stripped == name
    return False


def _find_group_block_range(lines: List[str], name: str) -> Optional[tuple]:
    """在整份 frequency_words.txt 行里查找名为 name 的词组块，返回 (start, end) 行索引。

    end 是排他的（即块占 lines[start:end]）。找不到返回 None。
    只在 [WORD_GROUPS] 区域内查找（避免命中 [GLOBAL_FILTER] 区的同名内容）。
    """
    in_word_groups = False
    i = 0
    n = len(lines)
    while i < n:
        stripped = lines[i].strip()
        # 区域标记切换
        if stripped.startswith("[") and stripped.endswith("]"):
            inner = stripped[1:-1].strip().upper()
            if inner == "WORD_GROUPS":
                in_word_groups = True
                i += 1
                continue
            if inner == "GLOBAL_FILTER":
                in_word_groups = False
        # 只在 WORD_GROUPS 区域内找词组块
        if in_word_groups and stripped != "":
            # 收集一个块
            block_start = i
            while i < n and lines[i].strip() != "":
                # 遇到下一个区域标记则停止（区域标记不属于词组块）
                s = lines[i].strip()
                if s.startswith("[") and s.endswith("]") and s[1:-1].strip().upper() in _RESERVED_SECTIONS:
                    break
                i += 1
            block = lines[block_start:i]
            if _block_matches(block, name):
                return (block_start, i)
            # 跳过块后空行
            while i < n and lines[i].strip() == "":
                i += 1
        else:
            i += 1
    return None


# ---------------------------------------------------------------------------
# 全局单例（按 project_root 缓存）
# ---------------------------------------------------------------------------

_writers: dict[str, ConfigWriter] = {}
_writers_lock = threading.Lock()


def get_writer(project_root: Optional[str] = None) -> ConfigWriter:
    key = str(Path(project_root).resolve()) if project_root else "__default__"
    with _writers_lock:
        if key not in _writers:
            _writers[key] = ConfigWriter(project_root)
        return _writers[key]
