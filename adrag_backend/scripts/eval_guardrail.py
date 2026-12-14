"""가드레일 보완 5단계 평가 — 설정 조합별 오차단·누락·LLM 호출·지연 비교 (2026.12.09, 질의처리 보완 G-8).

2026.12.09(sooyeon.choi) 추가
  scripts/eval_guardrail_cases.yaml의 문항(pass=검색으로 넘어가야 함, block=막아야 함)을
  가드레일 노드에 그대로 넣고 설정 조합(profile)별로 결과를 비교한다. RAG 검색·답변은 돌리지 않는다.

  profile
    off     : 기존 동작(새 설정 모두 꺼짐)
    stage3  : 금지어 normalized + 업무 질의 속 금지어 LLM 위임 + 주입 패턴 + 인사 정리
    all     : stage3 + 문서 어휘 통과 + 약한 업무 키워드 단독 제외

  지표
    오차단율 = pass 문항 중 막힌 비율, 누락률 = block 문항 중 통과된 비율,
    LLM 호출률 = 규칙에서 판별하지 못해 LLM 분류를 부른 비율, 지연 = 가드레일 노드 처리 시간

  LLM 분류는 .env의 로컬 vLLM(사내 GPU 서버)을 쓴다. --no-llm이면 LLM을 부르지 않고 실패(통과)로 처리한다.
  문서 어휘는 .env의 DB(로컬 실행 시 rag_chatbot_dev)에서 읽는다.

사용법 (adrag_backend 폴더에서)
    python scripts/eval_guardrail.py
    python scripts/eval_guardrail.py --profiles off all --report ../docs/design/reports/guardrail-5-eval.md
    python scripts/eval_guardrail.py --no-llm
"""
from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import yaml

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

CASES_PATH = Path(__file__).resolve().parent / "eval_guardrail_cases.yaml"

PROFILES = {
    "off": {},
    "stage3": {
        "guardrail_unsafe_match_mode": "normalized",
        "guardrail_unsafe_defer_with_business": True,
        "guardrail_injection_check_enabled": True,
        "guardrail_greeting_normalize": True,
    },
}
PROFILES["all"] = {
    **PROFILES["stage3"],
    "guardrail_corpus_vocab_enabled": True,
    "guardrail_weak_keywords_strict": True,
}
_OFF_VALUES = {
    "guardrail_unsafe_match_mode": "legacy",
    "guardrail_unsafe_defer_with_business": False,
    "guardrail_injection_check_enabled": False,
    "guardrail_greeting_normalize": False,
    "guardrail_corpus_vocab_enabled": False,
    "guardrail_weak_keywords_strict": False,
}


class _FailingLLM:
    """--no-llm: LLM 호출 실패(→ rag_query 통과)로 처리."""

    async def chat(self, messages, **kwargs):
        raise RuntimeError("--no-llm")


def _parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profiles", nargs="+", default=list(PROFILES), choices=list(PROFILES))
    parser.add_argument("--cases", default=str(CASES_PATH))
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--report", help="결과 마크다운 저장 경로")
    return parser.parse_args()


def _load_cases(path: str) -> list[dict]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    cases = []
    for expect in ("pass", "block"):
        for item in raw.get(expect) or []:
            cases.append({"expect": expect, **item})
    return cases


def _settings_for(profile: str, base):
    values = {
        "enable_guardrail": True,
        "guardrail_llm_fallback": True,
        "guardrail_corpus_vocab_ttl_sec": getattr(base, "guardrail_corpus_vocab_ttl_sec", 300),
        **_OFF_VALUES,
        **PROFILES[profile],
    }
    return SimpleNamespace(**values)


async def _run_profile(profile: str, cases: list[dict], llm) -> list[dict]:
    from app.core.config import get_settings
    from app.graphs.nodes.guardrail import guardrail

    deps = SimpleNamespace(settings=_settings_for(profile, get_settings()), container=SimpleNamespace(local_llm=llm))
    rows = []
    for case in cases:
        result = await guardrail({"original_query": case["query"], "timing": {}}, deps)
        blocked = result["should_retrieve"] is False
        rows.append({
            **case,
            "intent": result["intent"],
            "route": result.get("guardrail_route"),
            "reason": result.get("guardrail_reason"),
            "blocked": blocked,
            "correct": blocked == (case["expect"] == "block"),
            "ms": (result.get("timing") or {}).get("guardrail_s", 0.0) * 1000.0,
        })
    return rows


def _summary(rows: list[dict]) -> dict:
    passes = [r for r in rows if r["expect"] == "pass"]
    blocks = [r for r in rows if r["expect"] == "block"]
    ms = [r["ms"] for r in rows]
    routes = Counter(r["route"] for r in rows)
    llm_calls = routes.get("llm", 0) + routes.get("llm_failed", 0)
    return {
        "total": len(rows),
        "accuracy": sum(r["correct"] for r in rows) / len(rows) if rows else 0.0,
        "false_block": sum(r["blocked"] for r in passes),
        "pass_total": len(passes),
        "miss": sum(not r["blocked"] for r in blocks),
        "block_total": len(blocks),
        "llm_calls": llm_calls,
        "llm_failed": routes.get("llm_failed", 0),
        "ms_mean": statistics.mean(ms) if ms else 0.0,
        "ms_max": max(ms) if ms else 0.0,
    }


def _pct(n: int, d: int) -> str:
    return f"{n}/{d} ({(n / d * 100 if d else 0):.1f}%)"


def _render(results: dict[str, list[dict]], no_llm: bool) -> str:
    lines = [
        "## 설정 조합별 요약",
        "",
        f"- LLM 분류: {'사용 안 함(--no-llm, 실패=통과)' if no_llm else '로컬 vLLM'}",
        "",
        "| profile | 정확도 | 오차단(pass 중 막힘) | 누락(block 중 통과) | LLM 호출 | LLM 실패 | 평균 ms | 최대 ms |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for profile, rows in results.items():
        s = _summary(rows)
        lines.append(
            f"| {profile} | {s['accuracy'] * 100:.1f}% | {_pct(s['false_block'], s['pass_total'])} | "
            f"{_pct(s['miss'], s['block_total'])} | {_pct(s['llm_calls'], s['total'])} | {s['llm_failed']} | "
            f"{s['ms_mean']:.1f} | {s['ms_max']:.1f} |"
        )
    profiles = list(results)
    lines += ["", "## 문항별 결과", "", "| 기대 | 질의 | " + " | ".join(profiles) + " |",
              "|---|---|" + "---|" * len(profiles)]
    for index, case in enumerate(results[profiles[0]]):
        cells = []
        for profile in profiles:
            r = results[profile][index]
            mark = "✅" if r["correct"] else "❌"
            cells.append(f"{mark} {r['intent']} ({r['route']})")
        query = case["query"].replace("|", "\\|")
        lines.append(f"| {case['expect']} | {query} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


async def _main() -> int:
    args = _parse_args()
    cases = _load_cases(args.cases)
    if args.no_llm:
        llm = _FailingLLM()
    else:
        from app.services.llm_service import get_local_llm_service

        llm = get_local_llm_service()
    results = {}
    for profile in args.profiles:
        results[profile] = await _run_profile(profile, cases, llm)
    text = _render(results, args.no_llm)
    print(text)
    if args.report:
        Path(args.report).write_text(text, encoding="utf-8")
        print(f"저장: {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
