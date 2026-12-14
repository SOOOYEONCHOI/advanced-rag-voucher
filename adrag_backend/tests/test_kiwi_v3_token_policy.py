# 2026.12.08(sooyeon.choi) 추가 - 형태소 분석 보완(M-1~M-6): kiwi-bm25-v3 토큰 정책, 키워드 조사 제거, 약어 1회 치환, 단계 번호 가산
#   설계: docs/design/질의처리_보완설계_v0.1.md 1장
import sys
import types
from types import SimpleNamespace

import pytest

config_stub = types.ModuleType("app.core.config")
config_stub.LOG_PATH = "./instance/log"
sys.modules.setdefault("app.core.config", config_stub)

from app.graphs.preprocessing.query_preprocessor import QueryPreprocessor  # noqa: E402
from app.graphs.retrieval_engine import apply_soft_boost, extract_step_numbers  # noqa: E402
from app.utils import kiwi_tokenizer  # noqa: E402
from app.utils.kiwi_tokenizer import (  # noqa: E402
    expand_abbreviations,
    extract_search_terms,
    token_policy_for_version,
    tokenize_corpus,
    tokenize_query_for_bm25,
)

sys.modules.pop("app.core.config", None)


_REAL_KIWI: dict = {}


def _real_kiwi(policy: str):
    if policy not in _REAL_KIWI:
        _REAL_KIWI[policy] = kiwi_tokenizer._build_kiwi(policy)
    return _REAL_KIWI[policy]


@pytest.fixture()
def real_kiwi(monkeypatch):
    """다른 테스트가 전역 Kiwi를 가짜로 바꿔 둬도 실제 v2(기본)·v3 인스턴스로 고정한다."""
    pytest.importorskip("kiwipiepy")
    if _real_kiwi("v2") is None or _real_kiwi("v3") is None:
        pytest.skip("Kiwi 초기화 실패")
    monkeypatch.setattr(kiwi_tokenizer, "_kiwi", _real_kiwi("v2"))
    monkeypatch.setattr(kiwi_tokenizer, "_kiwi_policy", "v2")
    monkeypatch.setitem(kiwi_tokenizer._kiwi_by_policy, "v2", _real_kiwi("v2"))
    monkeypatch.setitem(kiwi_tokenizer._kiwi_by_policy, "v3", _real_kiwi("v3"))


# ── 정책 선택 ──────────────────────────────────────────────────────────────────

def test_encoder_version_selects_v3_policy():
    assert token_policy_for_version("kiwi-bm25-v3") == "v3"
    assert token_policy_for_version("kiwi-bm25-v2") == "v2"
    assert token_policy_for_version("kiwi-bm25-v1") == "v1"


# ── M-1 1음절 명사 ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("text", "must_have"),
    [
        ("핀 체결 순서 알려줘", ["핀", "체결", "순서"]),
        ("캡 장착 후 링 확인", ["캡", "장착", "링", "확인"]),
    ],
)
def test_v3_keeps_single_char_nouns_in_query_and_corpus(real_kiwi, text, must_have):
    query_tokens = tokenize_query_for_bm25(text, "v3")
    corpus_tokens = tokenize_corpus(text, "v3")
    for token in must_have:
        assert token in query_tokens, (token, query_tokens)
        assert token in corpus_tokens, (token, corpus_tokens)


def test_v2_still_drops_single_char_nouns(real_kiwi):
    """v2 색인과의 호환: v2 결과는 바뀌지 않는다."""
    assert tokenize_query_for_bm25("핀 체결 순서 알려줘", "v2") == ["체결", "순서"]
    assert tokenize_corpus("캡 장착 후 링 확인", "v2") == ["장착", "확인"]


def test_v3_query_drops_single_char_noise_words(real_kiwi):
    assert "후" not in tokenize_query_for_bm25("캡 장착 후 링 확인", "v3")


# ── M-2 숫자·단계 번호 / M-3 동사 어간 / M-4 단위 경계 ─────────────────────────

@pytest.mark.parametrize(
    ("text", "must_have"),
    [
        ("3번 공정 볼트 조이는 순서는?", ["3번", "공정", "볼트", "조이", "순서"]),
        ("10번 공정 12N·m", ["10번", "공정", "12nm"]),
        ("3번째 단계 토크값", ["3번째", "단계", "토크"]),
        ("브라켓을 끼우는 방법", ["브라켓", "끼우", "방법"]),
        ("누르는 버튼 위치", ["누르", "버튼", "위치"]),
        ("1인치 볼트 2회전 풀기", ["1인치", "볼트", "2회전"]),
    ],
)
def test_v3_query_and_corpus_share_numbers_verbs_units(real_kiwi, text, must_have):
    query_tokens = tokenize_query_for_bm25(text, "v3")
    corpus_tokens = tokenize_corpus(text, "v3")
    for token in must_have:
        assert token in query_tokens, (token, query_tokens)
        assert token in corpus_tokens, (token, corpus_tokens)


def test_v3_query_drops_request_verb_stems(real_kiwi):
    tokens = tokenize_query_for_bm25("브라켓을 끼우는 방법 보여줘 알려줘", "v3")
    assert "보이" not in tokens
    assert "알리" not in tokens


def test_v3_unit_needs_right_boundary(real_kiwi):
    tokens = tokenize_corpus("1인치 볼트", "v3")
    assert "1인" not in tokens
    # 조립·호기 보존 규칙(v2)은 v3에서도 유지
    assert "조립" in tokenize_corpus("2조립 라인", "v3")
    assert "3호기" in tokenize_corpus("3호기 브라켓", "v3")


def test_v3_keeps_v2_code_and_spec_tokens(real_kiwi):
    tokens = tokenize_corpus("XG-500A 모델 M6 볼트 1.5mm", "v3")
    for token in ["xg500a", "500a", "m6", "1_5mm", "모델", "볼트"]:
        assert token in tokens, (token, tokens)


def test_v1_v2_unchanged_for_units(real_kiwi):
    assert "1인" in tokenize_corpus("1인치 볼트", "v2")
    assert "2회" in tokenize_corpus("2회전", "v1")


# ── M-5 키워드 조사 제거 ───────────────────────────────────────────────────────

def test_keyword_particles_kept_by_default(real_kiwi):
    terms = extract_search_terms("브라켓을 끼우는 방법")
    assert "브라켓을" in terms
    assert "끼우는" in terms


def test_keyword_strip_particles(real_kiwi):
    terms = extract_search_terms("브라켓을 끼우는 방법 순서는 XG-500A의", strip_particles=True)
    assert "브라켓" in terms and "순서" in terms and "XG-500A" in terms
    assert not {"브라켓을", "끼우는", "순서는", "XG-500A의"} & set(terms)


def test_keyword_strip_keeps_compound_terms(real_kiwi):
    terms = extract_search_terms("파견근로자보호법 개정안", strip_particles=True)
    assert "파견근로자보호법" in terms


def test_preprocessor_passes_strip_option(real_kiwi):
    off = QueryPreprocessor().preprocess("브라켓을 끼우는 방법").extracted_keywords
    on = QueryPreprocessor(keyword_strip_particles=True).preprocess("브라켓을 끼우는 방법").extracted_keywords
    assert "브라켓을" in off
    assert "브라켓을" not in on and "브라켓" in on


# ── M-6 약어 1회 치환 ──────────────────────────────────────────────────────────

def test_expand_abbreviations_longest_first_and_single_pass():
    abbreviations = {"AB": "에이비", "ABC": "에이비씨", "비": "AB"}
    text, expanded = expand_abbreviations("ABC와 AB와 비", abbreviations)
    # 긴 약어 우선, 치환 결과("AB")를 다시 치환하지 않음
    assert text == "에이비씨와 에이비와 AB"
    assert expanded == ["에이비", "에이비씨", "AB"]


def test_expand_abbreviations_same_result_for_current_dictionary():
    text, expanded = expand_abbreviations("산안법과 파견법", {"산안법": "산업안전보건법", "파견법": "파견근로자보호법"})
    assert text == "산업안전보건법과 파견근로자보호법"
    assert expanded == ["산업안전보건법", "파견근로자보호법"]


# ── M-2 단계 번호 가산 ─────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("3단계 토크값", [3]),
        ("3번째 작업은?", [3]),
        ("3번 작업 순서", [3]),
        ("step 4 사진", [4]),
        ("3번 볼트 규격", []),
        ("10단계와 2단계 차이", [10, 2]),
    ],
)
def test_extract_step_numbers(query, expected):
    assert extract_step_numbers(query) == expected


def _results():
    return [
        ("a", 1.0, {"step_no": 2}),
        ("b", 0.95, {"step_no": "3"}),
        ("c", 0.9, {}),
    ]


def test_step_boost_off_by_default_keeps_order():
    settings = SimpleNamespace(
        soft_boost_keyword=0.05, soft_boost_tag=0.03, soft_boost_document_type=0.1,
        soft_boost_intent=0.05, soft_boost_step_no=0.0,
    )
    boosted = apply_soft_boost(_results(), {"keywords": [], "step_numbers": [3]}, settings)
    assert [item[0] for item in boosted] == ["a", "b", "c"]
    assert [item[1] for item in boosted] == [1.0, 0.95, 0.9]


def test_step_boost_moves_matching_step_up():
    settings = SimpleNamespace(
        soft_boost_keyword=0.05, soft_boost_tag=0.03, soft_boost_document_type=0.1,
        soft_boost_intent=0.05, soft_boost_step_no=0.1,
    )
    boosted = apply_soft_boost(_results(), {"keywords": [], "step_numbers": [3]}, settings)
    assert boosted[0][0] == "b"
    assert boosted[0][1] == pytest.approx(0.95 * 1.1)


def test_soft_boost_without_settings_ignores_step_numbers():
    boosted = apply_soft_boost(_results(), {"keywords": [], "step_numbers": [3]})
    assert [item[0] for item in boosted] == ["a", "b", "c"]
