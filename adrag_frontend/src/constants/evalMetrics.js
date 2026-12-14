// 2026.11.25 추가 - RAG 평가 지표 이름표(평가 실행·평가 대시보드 공통).
//   화면 표기는 이 표를 기준으로 한다(서버 카탈로그 label은 여기에 없는 키의 대체값으로만 쓴다).
//   주요 지표는 AI+ 인증 시험 합의서 시험 번호(no)를 붙여 "지표 N 이름"으로 표시한다.
//   이름 규칙: 한글 이름 + 표준 약어@컷오프. 같은 약어가 서로 다른 지표에 겹치지 않게 한다.

// 인증 목표(비율 지표). 반환 시간(ms)은 단위가 달라 평가 실행 화면에서만 판정한다.
export const KPI_TARGETS = Object.freeze({
  'retrieval.rrf.hit@10': 0.80,
  'retrieval.rerank.ndcg@5': 0.80,
  'answer.judge_accuracy': 0.80,
});

export const EVAL_METRICS = Object.freeze({
  // 주요 지표 (합의서 시험 1~4)
  'retrieval.rrf.hit@10': { no: 1, label: '검색 완전성 Recall@10', short: 'Recall@10' },
  'retrieval.rerank.ndcg@5': { no: 2, label: '검색 최종 정합성 NDCG@5', short: 'NDCG@5' },
  'answer.judge_accuracy': { no: 3, label: '답변 생성 정확도 (LLM 심사)', short: '답변 정확도' },
  'answer.first_token_ms': { no: 4, label: '답변 생성 평균 반환 시간', short: '반환 시간' },
  // 보조 지표 (내부 참고)
  'retrieval.rrf.recall@10': { label: '정답 청크 커버율@10' },
  'retrieval.rerank.hit@5': { label: '재랭킹 적중률 Hit@5' },
  'retrieval.rerank.rr@5': { label: '재랭킹 MRR@5' },
  'retrieval.rrf.ndcg@10': { label: '재랭킹 전 NDCG@10' },
  'answer.correctness': { label: '답변 유사도 F2' },
  'citation.correctness': { label: '인용 정확도' },
  'citation.completeness': { label: '인용 완전성' },
  'answer.response_time_ms': { label: '전체 반환 시간' },
  // 하위 호환 — 이전 평가 run 표시용
  'answer.correctness.v1': { label: '답변 유사도 (v1)' },
  'answer.correctness.v2': { label: '답변 유사도 (v2)' },
  'answer.correctness.judge': { label: '답변 유사도 (Judge)' },
  'answer.correctness.f2': { label: '답변 유사도 F2' },
  'answer.correctness_v2_shadow': { label: '답변 유사도 F1 (legacy)' },
  'answer.correctness_v2_f2_shadow': { label: '답변 유사도 F2 (legacy)' },
  'retrieval.rerank.mrr@5': { label: '재랭킹 MRR@5 (legacy)' },
});

export const metricNo = (key) => EVAL_METRICS[key]?.no ?? null;

// 화면 표시 이름. 주요 지표는 "지표 N 이름", 그 외는 이름. 표에 없는 키는 fallback(서버 label) 또는 키.
export const metricLabel = (key, fallback) => {
  const meta = EVAL_METRICS[key];
  if (!meta) return fallback || key;
  return meta.no ? `지표 ${meta.no} ${meta.label}` : meta.label;
};

// 좁은 표 머리글용 짧은 이름 ("지표 1 Recall@10")
export const metricShortLabel = (key) => {
  const meta = EVAL_METRICS[key];
  if (!meta) return key;
  return meta.no ? `지표 ${meta.no} ${meta.short}` : meta.label;
};

// 2026.11.26 추가 - 평가 범위 이름(실행 설정·실행 이력·대시보드 공통)
export const EVAL_SCOPE_LABELS = Object.freeze({
  retrieval: '검색·재정렬 평가',
  full: '전체 RAG 평가',
});
export const scopeLabel = (scope) => EVAL_SCOPE_LABELS[scope] || scope || '-';
