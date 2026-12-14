"""not_enough_info 거절 적합성 판정.

2026.11.17(sooyeon.choi) 수정 - Answer Correctness v1(전체 답변 코사인) 삭제, 거절 판정만 남김
"""

from typing import Optional

from app.core.user_messages import UserMessageType, get_user_message

REFUSAL_PATTERNS = [
    "찾을 수 없", "근거가 없", "정보가 부족", "문서에 없",
    "확인되지 않", "알 수 없", "제공된 문서", "답변하기 어렵",
    # 2026.12.04(sooyeon.choi) 추가 - 챗봇 표준 안내 문구의 표현("…근거를 찾지 못했습니다")
    "찾지 못했", "지원하지 않습니다",
]

# 2026.12.04(sooyeon.choi) 추가 - 챗봇이 실제로 내보내는 표준 거절 문구를 거절로 인정한다.
#   패턴 목록에 그 표현이 없어 정상 거절을 전부 실패로 세던 문제
#   문구가 바뀌어도 따라가도록 안내 문구 상수를 쓴다.
_SYSTEM_REFUSAL_TYPES = (UserMessageType.NO_CONTEXT, UserMessageType.OUT_OF_SCOPE)


def is_system_refusal(answer: str) -> bool:
    """답변이 챗봇의 표준 거절·범위 밖 안내 문구인지 본다(첫 줄 기준)."""
    text = (answer or "").strip()
    if not text:
        return False
    for message_type in _SYSTEM_REFUSAL_TYPES:
        head = get_user_message(message_type).split("\n")[0].strip()
        if head and head in text:
            return True
    return False


# 2026.11.17(sooyeon.choi) 삭제 - check_format()(존댓말 종결 정규식 판정, 답변 품질과 무관한 형식 지표)


def check_refusal(expected_behavior: str, answer: str) -> Optional[bool]:
    """not_enough_info 케이스의 거절 문구 포함 여부."""
    if expected_behavior != "not_enough_info":
        return None
    # 2026.12.04(sooyeon.choi) 수정 - 표준 안내 문구를 먼저 본다
    if is_system_refusal(answer):
        return True
    return any(pattern in answer for pattern in REFUSAL_PATTERNS)