// C3 — 화면 전체 비율 지표 표기 통일: 0~1 값을 백분율(소수1자리)로 표시한다.
//   (기존 toFixed(3)은 KPI 카드·대시보드의 % 표기와 불일치했다. 모든 formatMetric
//   사용처는 hit/recall/rr/ndcg/citation 등 0~1 비율 지표이므로 % 통일이 안전하다.)
export const formatMetric = (value) => (typeof value === 'number' ? `${(value * 100).toFixed(1)}%` : '-');
export const formatMetricState = (metric) => {
  if (!metric) return '-';
  if (metric.status === 'measuring') return '평가 중'; // 2026.11.23(sooyeon.choi) 추가 - 진행 중 필수 지표
  if (metric.status === 'not_measured') return '미측정'; // 2026.11.19(sooyeon.choi) 추가
  if (metric.status === 'incomplete') return '측정 미완료';
  if (metric.status === 'excluded') return '제외';
  if (metric.status === 'error') return '오류';
  // 2026.11.19(sooyeon.choi) 추가 - ms 단위(반환 시간)는 초로 표시
  if (metric.unit === 'ms') return typeof metric.value === 'number' ? `${(metric.value / 1000).toFixed(2)}초` : '-';
  return formatMetric(metric.value);
};
