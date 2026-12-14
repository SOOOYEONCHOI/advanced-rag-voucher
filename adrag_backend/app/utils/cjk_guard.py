"""
챗봇 답변 한자·중국어 혼입 차단.

2026.12.07(sooyeon.choi) 수정 - 답변에 원문에 없는 한자·중국어가 섞이는 문제 대응
  1) 생성 단계 차단: 모델 토크나이저(tokenizer.json)에서 한자가 들어간 토큰 ID를 미리 뽑아 두고,
     로컬 vLLM 요청에 logit_bias(-100)로 붙여 선택되지 않게 한다.
  2) 원문 허용: 이번 컨텍스트·질문에 들어 있는 한자로만 이루어진 토큰은 막지 않는다.
  3) 사후 검사: 생성된 답변에서 컨텍스트·질문에 없는 한자를 찾아 경고 로그로 남긴다.
토큰 ID는 모델마다 다르므로 로컬 vLLM 요청에만 붙인다(OpenAI 등 외부 프로바이더 제외).
"""

import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, FrozenSet, List, NamedTuple, Optional, Set

from app.utils.log.log import LoggingLogger

logger = LoggingLogger().getLogger(__name__)

# 한자 계열 Unicode 범위(부수·통합 한자·확장·호환 문자·반복 기호). 평가 QA 생성기 금지 범위와 같다(서로게이트 제외).
CJK_PATTERN = re.compile(
    r"[⺀-⿿々〇〻㐀-䶿一-鿿豈-﫿"
    r"\U00020000-\U0002FA1F\U00030000-\U000323AF]"
)
# UTF-8 첫 바이트 0xE4~0xE9 = U+4000~U+9FFF(통합 한자 영역). 한글(0xEA~0xED)과 겹치지 않는다.
# 바이트 단위 토큰(<0xE4> 등)이나 글자 일부만 담은 토큰으로 한자를 조합해 내는 경로를 막는다.
_CJK_LEAD_BYTE_MIN = 0xE4
_CJK_LEAD_BYTE_MAX = 0xE9
_BYTE_FALLBACK_RE = re.compile(r"^<0x([0-9A-Fa-f]{2})>$")
_LOGIT_BIAS_BLOCK = -100.0


class _CjkToken(NamedTuple):
    token_id: int
    chars: FrozenSet[str]        # 토큰에 들어 있는 완전한 한자 글자
    lead_bytes: FrozenSet[int]   # 토큰 바이트 중 한자 첫 바이트(0xE4~0xE9)


def _bytes_to_unicode() -> Dict[str, int]:
    """GPT-2 계열 byte-level BPE의 표시 문자 → 원래 바이트 역매핑."""
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1))
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return {chr(c): b for b, c in zip(bs, cs)}


def _token_bytes(token: str, byte_decoder: Dict[str, int]) -> Optional[bytes]:
    """글자 일부만 담은 토큰의 원래 바이트열을 구한다. 알 수 없으면 None."""
    match = _BYTE_FALLBACK_RE.match(token)
    if match:  # SentencePiece byte fallback (Gemma 등)
        return bytes([int(match.group(1), 16)])
    if token and all(ch in byte_decoder for ch in token):  # byte-level BPE (Qwen 등)
        return bytes(byte_decoder[ch] for ch in token)
    return None


@lru_cache(maxsize=4)
def load_cjk_tokens(tokenizer_path: str) -> List[_CjkToken]:
    """tokenizer.json에서 한자가 들어간(또는 한자를 조합하는) 토큰 목록을 만든다. 경로별 1회만 계산."""
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(Path(tokenizer_path)))
    byte_decoder = _bytes_to_unicode()
    result: List[_CjkToken] = []
    for token_id in range(tokenizer.get_vocab_size(with_added_tokens=True)):
        token = tokenizer.id_to_token(token_id)
        if token is None:
            continue
        decoded = tokenizer.decode([token_id], skip_special_tokens=False)
        chars = frozenset(CJK_PATTERN.findall(decoded))
        lead_bytes: FrozenSet[int] = frozenset()
        if "�" in decoded:  # 글자 일부만 담은 토큰 → 바이트로 판단
            raw = _token_bytes(token, byte_decoder) or b""
            lead_bytes = frozenset(b for b in raw if _CJK_LEAD_BYTE_MIN <= b <= _CJK_LEAD_BYTE_MAX)
        if chars or lead_bytes:
            result.append(_CjkToken(token_id, chars, lead_bytes))
    logger.info(f"한자 차단 토큰 {len(result)}개 준비 (어휘 {tokenizer.get_vocab_size(with_added_tokens=True)}개)")
    return result


def allowed_cjk_chars(*texts: str) -> Set[str]:
    """원문(컨텍스트·질문)에 들어 있는 한자 집합."""
    chars: Set[str] = set()
    for text in texts:
        if text:
            chars.update(CJK_PATTERN.findall(text))
    return chars


def build_cjk_logit_bias(tokenizer_path: str, allowed_chars: Set[str]) -> Dict[str, float]:
    """원문 한자로만 이루어진 토큰을 뺀 나머지 한자 토큰에 -100 bias를 준다."""
    allowed_leads = {ch.encode("utf-8")[0] for ch in allowed_chars}
    bias: Dict[str, float] = {}
    for tok in load_cjk_tokens(tokenizer_path):
        if allowed_chars and tok.chars <= allowed_chars and tok.lead_bytes <= allowed_leads:
            continue
        bias[str(tok.token_id)] = _LOGIT_BIAS_BLOCK
    return bias


def find_unexpected_cjk(answer: str, allowed_chars: Set[str]) -> List[str]:
    """답변에서 원문에 없는 한자를 등장 순서대로(중복 제거) 돌려준다."""
    seen: List[str] = []
    for ch in CJK_PATTERN.findall(answer or ""):
        if ch not in allowed_chars and ch not in seen:
            seen.append(ch)
    return seen
