"""
문서 파싱/청킹 설정
레퍼런스: reference_code/Chatbot_Backend_v1/app/services/pdf_chunking/config.py
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class ChunkingConfig:
    """청킹 설정"""

    # ── 법령 문서 ──────────────────────────────────────────
    law_chunk_size: int = 800
    law_chunk_overlap: int = 0

    # ── 일반 문서 ──────────────────────────────────────────
    general_chunk_size: int = 800
    general_chunk_overlap: int = 160

    # ── 매뉴얼 문서 ────────────────────────────────────────
    manual_chunk_size: int = 800
    manual_chunk_overlap: int = 160

    # ── 법령 판정 ──────────────────────────────────────────
    law_score_threshold: int = 6
    law_article_threshold: int = 2

    # ── 매뉴얼 판정 ────────────────────────────────────────
    # 다중 신호 스코어링: 가중치 합산 점수가 임계값 이상이면 매뉴얼로 판정(detectors/manual.py)
    
    manual_score_threshold: int = 18

    # ── 파서 ───────────────────────────────────────────────
    # "pdfplumber" | "docling"
    parser_type: str = "docling"
    # 사용자가 지정한 문서 유형. auto이면 detector를 실행한다.
    requested_doc_type: str = "auto"
    # 표지/목차/소개로 구성된 초반 페이지가 많은 화면 매뉴얼은 UI 시그널이 늦게 나오므로 8페이지까지 본다
    sample_pages: int = 8               # 문서 유형 판정용 샘플 페이지 수

    # ── 테이블 처리 ────────────────────────────────────────
    flatten_tables: bool = False

    # ── header_path 설정 ────────────────────────────────────
    include_header_path_in_content: bool = True
    # 라벨을 "목차"로 쓴다("위치"는 질문에 자주 나와 모든 청크에 들어가면 검색 잡음이 된다)
    header_path_format: str = "[목차: {path}]"

    # ── 매뉴얼 섹션 prefix ─────────────────────────────────
    # 이 값은 chunkers/manual.py에서 사용하지 않는다(하위 호환용 필드)
    manual_section_prefix_format: str = "[섹션: {section_title}]"

    # ── 공통 오버라이드 (설정 시 law/general 양쪽 적용) ────
    chunk_size: Optional[int] = None
    chunk_overlap: Optional[int] = None

    def __post_init__(self):
        if self.chunk_size is not None:
            self.law_chunk_size = self.chunk_size
            self.general_chunk_size = self.chunk_size
        if self.chunk_overlap is not None:
            self.law_chunk_overlap = self.chunk_overlap
            self.general_chunk_overlap = self.chunk_overlap


DEFAULT_CONFIG = ChunkingConfig()