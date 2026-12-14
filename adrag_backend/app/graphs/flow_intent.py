"""흐름 청크 질문 의도 필터 (2026.12.01(sooyeon.choi) 추가 - 흐름도 보강 A안, R3-4).

보고서 `flowchart-vlm-6.md` §4 A안. 흐름도 보강(`FLOWCHART_GEOM_ENABLED`)을 켜면 판단 노드 이름이 검사 시트
이름과 같은 경우("전장 BOX 사전 검수", "Rotor 입고 검수", "출하 검사", "중간 검수") "○○ 항목" 질문의 문맥
절반 이상을 흐름 청크(`flow_overview`·`flow_branch`)가 차지하고, 실제 검수 항목이 답변에서 빠졌다.

- 질문에 **흐름 의도 낱말**이 하나도 없으면 흐름 청크를 문맥 후보의 **맨 뒤로** 보낸다(`demote`, 기본) 또는 뺀다(`drop`).
- 흐름 의도가 있으면 아무것도 하지 않는다(흐름 질문의 현재 동작 유지).
- `FLOW_CHUNK_FILTER_ENABLED=false`(기본)면 호출해도 입력을 그대로 돌려준다.
- 대상 판단은 payload `content_type`(없으면 `chunk_type`·`block_type`)으로 한다. `vlm_status`·`review_status`는
  Qdrant payload에 실리지 않으므로 신뢰도 기준으로는 거를 수 없다(보고서 5.4절).
- 순위 자체(검색·리랭커 점수)는 바꾸지 않는다. 문맥에 넣을 후보의 순서만 바꾼다.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Optional, Sequence

# 보고서 §4 A안이 든 낱말 + 같은 뜻의 흔한 표현. 모두 소문자·공백 제거 기준으로 비교한다.
DEFAULT_FLOW_INTENT_KEYWORDS: tuple[str, ...] = (
    "다음", "이후", "다음공정", "다음단계", "이전", "전에", "앞에",
    "어디로", "어디서", "어디에", "흐름", "순서", "절차", "분기", "공정도", "플로우",
    "ng", "ok", "불합격", "합격", "판정", "되돌", "재작업", "반려", "진행",
)

_NON_WORD = re.compile(r"[\W_]+", re.UNICODE)

DEFAULT_TARGET_TYPES: tuple[str, ...] = ("flow_overview", "flow_branch")
MODE_DEMOTE = "demote"
MODE_DROP = "drop"


def normalize(text: Optional[str]) -> str:
    """공백·기호를 뺀 소문자(한글은 그대로)."""
    return _NON_WORD.sub("", (text or "").lower())


def _as_tuple(value: Any, default: Sequence[str]) -> tuple[str, ...]:
    """쉼표로 구분한 설정 문자열(또는 목록) → 소문자 튜플. 비어 있으면 기본값."""
    if isinstance(value, (list, tuple, set)):
        items = [str(v).strip().lower() for v in value]
    else:
        items = [part.strip().lower() for part in str(value or "").split(",")]
    items = [item for item in items if item]
    return tuple(items) if items else tuple(default)


def intent_keywords(settings: Any = None) -> tuple[str, ...]:
    raw = getattr(settings, "flow_chunk_filter_keywords", "") if settings is not None else ""
    return tuple(normalize(k) for k in _as_tuple(raw, DEFAULT_FLOW_INTENT_KEYWORDS))


def target_types(settings: Any = None) -> tuple[str, ...]:
    raw = getattr(settings, "flow_chunk_filter_types", "") if settings is not None else ""
    return _as_tuple(raw, DEFAULT_TARGET_TYPES)


def has_flow_intent(query: str, keywords: Optional[Iterable[str]] = None) -> bool:
    """질문에 흐름 의도 낱말이 하나라도 있으면 True."""
    text = normalize(query)
    if not text:
        return False
    return any(k and k in text for k in (keywords if keywords is not None else DEFAULT_FLOW_INTENT_KEYWORDS))


def is_flow_chunk(chunk: Any, types: Optional[Iterable[str]] = None) -> bool:
    """payload의 청크 종류가 대상(`flow_overview`·`flow_branch`)인지."""
    meta = (chunk or {}).get("metadata") or {}
    kind = meta.get("content_type") or meta.get("chunk_type") or meta.get("block_type")
    return str(kind or "").lower() in tuple(types if types is not None else DEFAULT_TARGET_TYPES)


def apply_flow_chunk_policy(chunks: list, query: str, settings: Any = None) -> tuple[list, dict[str, Any]]:
    """(문맥 후보 목록, 진단 정보). 설정이 꺼져 있거나 흐름 질문이면 입력을 그대로 돌려준다.

    ``demote``는 흐름 청크의 상대 순서를 유지한 채 맨 뒤로 보내고, ``drop``은 뺀다.
    """
    info: dict[str, Any] = {"applied": False, "mode": None, "flow_intent": None, "flow_chunks": 0}
    if not getattr(settings, "flow_chunk_filter_enabled", False) or not chunks:
        return chunks, info

    keywords = intent_keywords(settings)
    types = target_types(settings)
    info["flow_intent"] = has_flow_intent(query, keywords)
    flow = [c for c in chunks if is_flow_chunk(c, types)]
    info["flow_chunks"] = len(flow)
    if info["flow_intent"] or not flow:
        return chunks, info

    mode = str(getattr(settings, "flow_chunk_filter_mode", MODE_DEMOTE) or MODE_DEMOTE).lower()
    mode = MODE_DROP if mode == MODE_DROP else MODE_DEMOTE   # 알 수 없는 값은 안전한 demote
    rest = [c for c in chunks if not is_flow_chunk(c, types)]
    info.update(applied=True, mode=mode)
    return (rest if mode == MODE_DROP else rest + flow), info
