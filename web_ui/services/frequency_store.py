# coding=utf-8
"""
frequency_words.txt 的保结构读写层。

官方的 :func:`trendradar.core.frequency.load_frequency_words` 是单向、有损的解析：
它丢掉了注释、横幅、空行美学、组的原始行文本。直接用它做 Web UI 的"读-改-写"
会导致整个文件被改得面目全非（尤其是文件顶部那一大段语法教学注释）。

因此这里另写一套**保结构**的解析/序列化，目标：
    1. 读取时把 WORD_GROUPS 区域拆成有序的「块」列表。每个块要么是
       **纯注释块**（文档/横幅，原样保留），要么是**词组块**（结构化编辑）。
    2. 序列化时：纯注释块原样回写；词组块按结构化字段重建（这样编辑才生效）。
       文件头注释、区域间注释、组间横幅全部忠实保留。
    3. 顺序有意义（report.sort_by_position_first 会按定义顺序排序）。

格式要点（与 trendradar/core/frequency.py 的解析器对齐）：
    - 文件用空行（连续两个 ``\n``）分块。
    - ``[GLOBAL_FILTER]`` / ``[WORD_GROUPS]`` 是区域标记（行首行尾方括号）。
    - 词组区域里，一个"块"就是一个词组；块的第一行若是 ``[别名]``（非区域标记）
      就是组别名。
    - 词前缀：``+`` 必须、``!`` 过滤、``@N`` 限数；``/正则/``；``词 => 别名``。
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Optional, Union

from . import atomic_io

PathLike = Union[str, Path]

# 区域标记
SECTION_GLOBAL = "GLOBAL_FILTER"
SECTION_WORDS = "WORD_GROUPS"
_SECTION_NAMES = {SECTION_GLOBAL, SECTION_WORDS}

# 词类型
TYPE_NORMAL = "normal"      # 普通词
TYPE_REQUIRED = "required"  # +必须
TYPE_FILTER = "filter"      # !过滤
TYPE_MAXCOUNT = "max_count"  # @N 限数（组的属性，非真正"词"）
WORD_TYPES = [TYPE_NORMAL, TYPE_REQUIRED, TYPE_FILTER]


def _strip_prefix(raw_line: str) -> tuple[str, str]:
    """剥掉词的类型前缀，返回 (type, rest)。"""
    line = raw_line.strip()
    if line.startswith("+"):
        return TYPE_REQUIRED, line[1:].strip()
    if line.startswith("!"):
        return TYPE_FILTER, line[1:].strip()
    if line.startswith("@"):
        return TYPE_MAXCOUNT, line[1:].strip()
    return TYPE_NORMAL, line


# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------


@dataclass
class Word:
    """一个关键词条目。"""
    type: str = TYPE_NORMAL
    text: str = ""
    is_regex: bool = False
    display: Optional[str] = None


@dataclass
class Block:
    """WORD_GROUPS 区域中的一个块。

    一个块是一段连续的非空行（以空行与相邻块分隔）。它要么是：

    - **纯注释块**（is_comment_block=True）：全是注释行，作为文档/横幅，
      序列化时原样输出 ``raw``，结构化字段忽略。
    - **词组块**（is_comment_block=False）：含至少一个有效词，
      用结构化字段重建，``leading_comments`` 是块首的注释（如组的小标题）。
    """
    is_comment_block: bool = False
    raw: str = ""                       # 整块原始文本（注释块序列化时用）
    alias: Optional[str] = None         # [组别名]
    words: List[Word] = field(default_factory=list)
    max_count: int = 0                  # @N
    leading_comments: List[str] = field(default_factory=list)


@dataclass
class FrequencyFile:
    """整个 frequency_words.txt 的结构化表示。"""
    header: List[str] = field(default_factory=list)        # 第一个区域标记之前的所有行
    between_sections: List[str] = field(default_factory=list)  # [GLOBAL_FILTER] 与 [WORD_GROUPS] 之间的注释
    global_filter_words: List[str] = field(default_factory=list)
    blocks: List[Block] = field(default_factory=list)      # WORD_GROUPS 区域的有序块（注释+词组）
    raw: str = ""


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------

_SECTION_RE = re.compile(r"^\s*\[([A-Z_]+)\]\s*$")
_GROUP_ALIAS_RE = re.compile(r"^\s*\[(.+?)\]\s*$")
_REGEX_RE = re.compile(r"^/(.+)/[a-zA-Z]*$")
_ALIAS_RE = re.compile(r"\s*=>\s*")


def parse_word_line(line: str) -> Word:
    """把一行（已剥过注释/空白，非区域标记、非空）解析成 Word。"""
    wtype, rest = _strip_prefix(line)

    text_part = rest
    display: Optional[str] = None
    if "=>" in rest:
        parts = _ALIAS_RE.split(rest, 1)
        text_part = parts[0].strip()
        if len(parts) > 1 and parts[1].strip():
            display = parts[1].strip()

    is_regex = bool(_REGEX_RE.match(text_part))
    text = text_part
    if is_regex:
        text = _REGEX_RE.match(text_part).group(1)

    return Word(type=wtype, text=text, is_regex=is_regex, display=display)


def serialize_word(word: Word) -> str:
    """把 Word 重拼成原始行。"""
    body = f"/{word.text}/" if word.is_regex else word.text
    if word.display:
        body = f"{body} => {word.display}"
    if word.type == TYPE_REQUIRED:
        return f"+{body}"
    if word.type == TYPE_FILTER:
        return f"!{body}"
    return body


def _classify_block(lines: List[str]) -> Block:
    """把一个块（连续非空行）分类成 Block。"""
    block = Block(raw="\n".join(lines))

    # 把注释行和有效行分开（注释行必须在有效行之前才算 leading）
    leading_comments: List[str] = []
    effective: List[str] = []
    seen_effective = False
    for ln in lines:
        stripped = ln.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            if not seen_effective:
                leading_comments.append(ln)
            continue
        seen_effective = True
        effective.append(stripped)

    if not effective:
        # 纯注释块
        block.is_comment_block = True
        block.leading_comments = leading_comments
        return block

    # 词组块
    block.is_comment_block = False
    block.leading_comments = leading_comments

    idx = 0
    # 第一行若是组别名（且不是区域标记）
    if effective:
        am = _GROUP_ALIAS_RE.match(effective[0])
        if am and am.group(1).strip().upper() not in _SECTION_NAMES:
            block.alias = am.group(1).strip()
            idx = 1

    for ln in effective[idx:]:
        wtype, rest = _strip_prefix(ln)
        if wtype == TYPE_MAXCOUNT:
            try:
                n = int(rest)
                if n > 0:
                    block.max_count = n
            except ValueError:
                pass
            continue
        block.words.append(parse_word_line(ln))

    return block


def _split_blocks(region_lines: List[str]) -> List[List[str]]:
    """按空行把区域行切成块（每块是一段连续非空行）。"""
    blocks: List[List[str]] = []
    current: List[str] = []
    for ln in region_lines:
        if ln.strip() == "":
            if current:
                blocks.append(current)
                current = []
        else:
            current.append(ln)
    if current:
        blocks.append(current)
    return blocks


def parse_frequency_file(path: PathLike) -> FrequencyFile:
    """解析 frequency_words.txt。"""
    p = Path(path)
    content = p.read_text(encoding="utf-8") if p.exists() else ""
    result = FrequencyFile(raw=content)

    lines = content.splitlines()

    # 找第一个区域标记
    first_section_idx = None
    first_section_name = None
    for i, ln in enumerate(lines):
        m = _SECTION_RE.match(ln)
        if m and m.group(1) in _SECTION_NAMES:
            first_section_idx = i
            first_section_name = m.group(1)
            break

    if first_section_idx is None:
        # 无区域标记：整文件视为 WORD_GROUPS
        _parse_word_groups_region(lines, result)
        return result

    result.header = lines[:first_section_idx]

    # 按区域标记切段（含区域名索引）
    regions: List[tuple[str, List[str]]] = []
    current_section = first_section_name
    region_lines: List[str] = []
    for ln in lines[first_section_idx:]:
        m = _SECTION_RE.match(ln)
        if m and m.group(1) in _SECTION_NAMES:
            if current_section is not None:
                regions.append((current_section, region_lines))
            current_section = m.group(1)
            region_lines = []
        else:
            region_lines.append(ln)
    regions.append((current_section, region_lines))

    # 处理各区域。GLOBAL_FILTER 后面通常直接是词组区文档注释，
    # 我们把这些注释归入 between_sections，但区分 GLOBAL_FILTER 自身内部的注释。
    for idx, (name, rlines) in enumerate(regions):
        if name == SECTION_GLOBAL:
            inside_comments, words = _parse_global_region(rlines)
            result.global_filter_words = words
            # 内部注释 + 后续区域前的注释都进 between_sections
            result.between_sections.extend(inside_comments)
            # 紧跟其后若不是 WORD_GROUPS 区域（理论上不会），注释已含在上面
        else:
            _parse_word_groups_region(rlines, result)

    return result


def _parse_global_region(region_lines: List[str]) -> tuple[List[str], List[str]]:
    """解析 GLOBAL_FILTER 区域，返回 (区域内注释, 过滤词)。

    区域内注释会保留，序列化时紧跟在 [GLOBAL_FILTER] 之后、过滤词之前。
    """
    inside_comments: List[str] = []
    words: List[str] = []
    for ln in region_lines:
        stripped = ln.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            inside_comments.append(ln)
            continue
        if stripped.startswith(("!", "+", "@")):
            continue
        words.append(stripped)
    return inside_comments, words


def _parse_word_groups_region(region_lines: List[str], result: FrequencyFile) -> None:
    """解析 WORD_GROUPS 区域。按空行分块；每块分类成注释块或词组块。"""
    for chunk in _split_blocks(region_lines):
        result.blocks.append(_classify_block(chunk))


# ---------------------------------------------------------------------------
# 序列化
# ---------------------------------------------------------------------------


def serialize_frequency_file(freq: FrequencyFile) -> str:
    """把结构化的 FrequencyFile 重新拼回原始文本。

    规则：
        - header 原样输出。
        - [GLOBAL_FILTER] 区域 + 全局过滤词。
        - [GLOBAL_FILTER] 与 [WORD_GROUPS] 之间的注释（between_sections）原样输出。
        - [WORD_GROUPS] 区域：按 blocks 顺序输出，块之间空一行。
          纯注释块输出其 raw；词组块输出 leading_comments + 结构化词行。
    """
    out: List[str] = []

    if freq.header:
        out.append("\n".join(freq.header).rstrip("\n"))

    # GLOBAL_FILTER 区域
    gf_lines: List[str] = [f"[{SECTION_GLOBAL}]"]
    gf_lines.extend(freq.global_filter_words)
    out.append("\n".join(gf_lines))

    # 区域间注释（如果有）
    if freq.between_sections:
        out.append("\n".join(freq.between_sections))

    # WORD_GROUPS 区域
    out.append(f"[{SECTION_WORDS}]")

    block_texts: List[str] = []
    for b in freq.blocks:
        block_texts.append(_serialize_block(b))
    if block_texts:
        out.append("\n\n".join(block_texts))

    return "\n\n".join(out) + "\n"


def _serialize_block(b: Block) -> str:
    """序列化单个块。"""
    if b.is_comment_block:
        # 注释块：优先用 leading_comments，否则用 raw
        if b.leading_comments:
            return "\n".join(b.leading_comments)
        return b.raw

    # 词组块
    lines: List[str] = list(b.leading_comments)
    if b.alias:
        lines.append(f"[{b.alias}]")
    for w in b.words:
        lines.append(serialize_word(w))
    if b.max_count and b.max_count > 0:
        lines.append(f"@{b.max_count}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 高层封装
# ---------------------------------------------------------------------------


class FrequencyStore:
    """frequency_words.txt 的读写封装。"""

    def __init__(self, path: PathLike):
        self.path = Path(path)

    def read(self) -> FrequencyFile:
        return parse_frequency_file(self.path)

    def read_dict(self) -> dict:
        """返回给前端用的纯 dict 结构。

        前端只关心"词组块"（is_comment_block=False）；注释块视为不可见的文档，
        但保留在内部以便忠实回写。
        """
        f = self.read()
        groups = []
        for b in f.blocks:
            if b.is_comment_block:
                continue
            groups.append({
                "alias": b.alias,
                "max_count": b.max_count,
                "leading_comments": list(b.leading_comments),
                "words": [
                    {
                        "type": w.type,
                        "text": w.text,
                        "is_regex": w.is_regex,
                        "display": w.display,
                    }
                    for w in b.words
                ],
            })
        return {
            "header": "\n".join(f.header),
            "global_filters": list(f.global_filter_words),
            "groups": groups,
        }

    def write_groups(self, groups_data: List[dict], global_filters: Optional[List[str]] = None) -> dict:
        """用前端传来的词组列表覆盖写入词组块。

        策略：保留文件中所有**注释块**的位置不变，把**词组块**替换为前端传来的新列表。
        具体：按原有 blocks 顺序，遇到注释块就保留，遇到词组块就用新数据依次替换；
        若新数据比原词组块多，多出的追加到末尾；若少，剩余原词组块被丢弃。
        header / between_sections / global_filters 都保留。
        """
        with _freq_lock:
            existing = self.read()
            freq = FrequencyFile(
                header=existing.header,
                between_sections=existing.between_sections,
                global_filter_words=list(global_filters) if global_filters is not None else existing.global_filter_words,
            )

            # 准备新的词组 Block 列表
            new_group_blocks: List[Block] = []
            for gd in groups_data:
                b = Block(
                    is_comment_block=False,
                    alias=(gd.get("alias") or None),
                    max_count=int(gd.get("max_count") or 0),
                    leading_comments=list(gd.get("leading_comments") or []),
                )
                for wd in gd.get("words", []):
                    b.words.append(Word(
                        type=wd.get("type") or TYPE_NORMAL,
                        text=wd.get("text", ""),
                        is_regex=bool(wd.get("is_regex", False)),
                        display=wd.get("display") or None,
                    ))
                new_group_blocks.append(b)

            # 重建 blocks：注释块原位保留，词组块用新列表替换
            new_blocks: List[Block] = []
            gi = 0  # 新词组块的指针
            for b in existing.blocks:
                if b.is_comment_block:
                    new_blocks.append(b)
                else:
                    if gi < len(new_group_blocks):
                        new_blocks.append(new_group_blocks[gi])
                        gi += 1
                    # 原词组块被丢弃（已被替换）
            # 追加多出的新词组块
            while gi < len(new_group_blocks):
                new_blocks.append(new_group_blocks[gi])
                gi += 1

            freq.blocks = new_blocks
            content = serialize_frequency_file(freq)
            atomic_io.atomic_write_text(self.path, content, backup=True)
            return self.read_dict()

    def write_raw(self, content: str) -> None:
        """直接写入原始文本（用于"源码编辑"模式）。"""
        with _freq_lock:
            atomic_io.atomic_write_text(self.path, content, backup=True)


# 写锁
_freq_lock = threading.RLock()

# 全局单例
_stores: dict[str, FrequencyStore] = {}
_stores_lock = threading.Lock()


def get_store(path: PathLike) -> FrequencyStore:
    key = str(Path(path).resolve())
    with _stores_lock:
        if key not in _stores:
            _stores[key] = FrequencyStore(path)
        return _stores[key]


def _default_path() -> str:
    import os

    return os.environ.get("FREQUENCY_WORDS_PATH", "config/frequency_words.txt")


def get_default_store() -> FrequencyStore:
    return get_store(_default_path())
