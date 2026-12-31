"""Embedded question bank loader and cache-friendly prompt builder.

Bundles `《国家安全教育》题库（核对修订版）` directly inside the package so
DeepSeek Vision can match screenshots against all 474 objective questions
(even when option order A/B/C/D is shuffled on screen) while benefiting from
DeepSeek's automatic prefix context caching.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_PATH = Path(__file__).resolve().parent / "data" / "national_security_bank.json"

_PUNCT_RE = re.compile(r"[\s，。、；：？！“”\"'‘’（）()【】\[\]《》—\-·.,;:?!]+")


@dataclass(frozen=True)
class QuestionItem:
    """A single question entry from the embedded bank."""

    qtype: str
    number: int
    question: str
    options: dict[str, str]
    answer: str
    answer_texts: tuple[str, ...]

    @property
    def code(self) -> str:
        prefix = self.qtype[0] if self.qtype else "题"
        return f"{prefix}{self.number}"


@dataclass(frozen=True)
class QuestionBank:
    """In-memory representation of the embedded question bank."""

    title: str
    items: tuple[QuestionItem, ...]

    @property
    def total_count(self) -> int:
        return len(self.items)

    @property
    def objective_items(self) -> tuple[QuestionItem, ...]:
        return tuple(i for i in self.items if i.answer_texts)


def _normalize_text(text: str) -> str:
    return _PUNCT_RE.sub("", (text or "").lower())


@lru_cache(maxsize=1)
def load_question_bank(path: Path = DATA_PATH) -> QuestionBank:
    """Load the embedded question bank JSON once and cache in memory."""
    if not path.is_file():
        return QuestionBank(title="", items=())

    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    items: list[QuestionItem] = []
    for entry in raw.get("items") or []:
        if not isinstance(entry, dict):
            continue
        items.append(
            QuestionItem(
                qtype=str(entry.get("type") or ""),
                number=int(entry.get("number") or 0),
                question=str(entry.get("question") or ""),
                options={
                    str(k): str(v) for k, v in (entry.get("options") or {}).items()
                },
                answer=str(entry.get("answer") or ""),
                answer_texts=tuple(str(t) for t in (entry.get("answer_texts") or [])),
            )
        )
    return QuestionBank(title=str(raw.get("title") or ""), items=tuple(items))


@lru_cache(maxsize=1)
def build_bank_system_prompt() -> str:
    """Build a deterministic, cache-friendly system reference prompt for DeepSeek."""
    bank = load_question_bank()
    objective = bank.objective_items
    if not objective:
        return ""

    lines = [
        f"以下是程序内置的标准题库：{bank.title}（共 {len(objective)} 道单选/多选题）。",
        "答题规则：",
        "1. 识别截图题目后，请先对照下方内置题库；",
        "2. 若命中题库（注意：考试界面可能会打乱 A/B/C/D 选项顺序），请务必以题库中 `=>` 后的**标准答案内容**为准，匹配截图里对应的选项字母；在回答最开头标注 `【命中内置题库 · 题号】`，先直接给出最终正确选项，再给简明解析；",
        "3. 若截图题目不在内置题库中（或为简答题/其他学科），请正常独立解答，不要强行套用题库。",
        "",
        "--- 内置题库开始 ---",
    ]
    for item in objective:
        ans_str = "；".join(item.answer_texts)
        lines.append(f"[{item.code}] {item.question} => {ans_str}")
    lines.append("--- 内置题库结束 ---")
    return "\n".join(lines)


def search_question_bank(query: str, top_k: int = 3) -> list[tuple[float, QuestionItem]]:
    """Return top-k matching questions by normalized string similarity."""
    norm_q = _normalize_text(query)
    if not norm_q:
        return []
    bank = load_question_bank()
    scored: list[tuple[float, QuestionItem]] = []
    for item in bank.items:
        norm_stem = _normalize_text(item.question)
        if not norm_stem:
            continue
        if norm_q in norm_stem or norm_stem in norm_q:
            score = 0.95 + 0.05 * (min(len(norm_q), len(norm_stem)) / max(len(norm_q), len(norm_stem)))
        else:
            score = SequenceMatcher(None, norm_q, norm_stem).ratio()
        scored.append((score, item))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored[:top_k]
