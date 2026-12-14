<template>
  <!-- 상세 모달: 답변 비교·인용 진단·근거 청크·채널 순위 -->
  <div v-if="detailItem" class="modal-overlay" @pointerdown.self="$emit('close')">
    <div v-dialog-focus class="modal xwide detail-modal" role="dialog" aria-modal="true" aria-labelledby="qa-detail-title" tabindex="-1">
      <div class="modal-head">
        <h3 id="qa-detail-title"><i class="fa-solid fa-magnifying-glass"></i> QA 결과 상세
          <span v-if="detailItem.query_id || detailItem.dataset_sequence != null" class="detail-id">
            {{ detailItem.query_id || `#${detailItem.dataset_sequence}` }}
          </span>
        </h3>
        <button class="btn-icon" aria-label="닫기" @click="$emit('close')"><i class="fa-solid fa-xmark"></i></button>
      </div>
      <div ref="detailBodyRef" class="detail-body">
        <div v-if="detailItem.error_message" class="alert error">
          <i class="fa-solid fa-circle-exclamation"></i> {{ detailItem.error_message }}
        </div>

        <!-- 질문 -->
        <div v-if="detailItem.question" class="detail-question">
          <span class="q-badge">Q</span> {{ detailItem.question }}
        </div>

        <!-- 2026.11.26 추가 - 상세 내용을 탭으로 나눔(답변 / 근거·인용 / 검색 / 디버그) -->
        <div class="detail-tabs" role="tablist" aria-label="결과 상세 구분">
          <button v-for="tab in detailTabs" :key="tab.key" type="button" role="tab" class="detail-tab"
                  :class="{ on: detailTab === tab.key }" :aria-selected="detailTab === tab.key" @click="detailTab = tab.key">
            <i :class="tab.icon"></i> {{ tab.label }}
          </button>
        </div>

        <template v-if="detailTab === 'answer'">
        <!-- 답변 비교: 골드 vs 시스템 -->
        <div class="answer-compare" v-if="detailItem.gold_answer || detailItem.answer_text">
          <div class="answer-col">
            <div class="answer-col-label gold"><i class="fa-solid fa-medal"></i> 정답(Gold) 답변</div>
            <div class="answer-box gold">
              {{ detailItem.gold_answer || '(등록된 정답 없음)' }}
              <div v-if="goldRefs(detailItem).length" class="citation-ref-map gold">
                <div class="citation-ref-title gold">참조 문서</div>
                <div v-for="ref in goldRefs(detailItem)" :key="ref.num"
                     class="citation-ref-item ref-clickable" @click="$emit('open-document', ref.documentId, ref.pageNumber)">
                  <span class="ref-num gold">[{{ ref.num }}]</span>
                  <span class="ref-content">
                    <span class="ref-name">{{ ref.name }}</span>
                    <span v-if="ref.headerPath || ref.pageNumber" class="ref-meta">
                      <span v-if="ref.headerPath" class="ref-section">{{ ref.headerPath }}</span>
                      <span v-if="ref.pageNumber" class="ref-page">페이지 p.{{ ref.pageNumber }}</span>
                    </span>
                  </span>
                  <i class="fa-solid fa-arrow-up-right-from-square open-icon"></i>
                </div>
              </div>
            </div>
          </div>
          <div class="answer-col">
            <div class="answer-col-label system"><i class="fa-solid fa-robot"></i> 시스템 생성 답변</div>
            <div class="answer-box system">
              {{ detailItem.answer_text || '(답변 없음)' }}
              <div v-if="systemRefs(detailItem).length" class="citation-ref-map">
                <div class="citation-ref-title">참조 문서</div>
                <div v-for="ref in systemRefs(detailItem)" :key="ref.num"
                     class="citation-ref-item ref-clickable" :class="{ unused: !ref.referencedInAnswer }"
                     @click="$emit('open-document', ref.documentId, ref.pageNumber)">
                  <span class="ref-num">[{{ ref.num }}]</span>
                  <span class="ref-content">
                    <span class="ref-name">{{ ref.name }}</span>
                    <span v-if="ref.headerPath || ref.pageNumber || !ref.referencedInAnswer" class="ref-meta">
                      <span v-if="ref.headerPath" class="ref-section">{{ ref.headerPath }}</span>
                      <span v-if="ref.pageNumber" class="ref-page">페이지 p.{{ ref.pageNumber }}</span>
                      <span v-if="!ref.referencedInAnswer" class="ref-unused-badge">미인용</span>
                    </span>
                  </span>
                  <i class="fa-solid fa-arrow-up-right-from-square open-icon"></i>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div v-if="detailItem.correctnessV2F2Metric" class="detail-section">
          <h4><i class="fa-solid fa-flask"></i> {{ metricLabel('answer.correctness') }} (내부 참고)</h4>
          <div class="citation-metric-row">
            <span class="mini-badge na">
              종합 {{ formatMetricState(detailItem.correctnessV2F2Metric) }}
            </span>
            <span class="mini-badge">
              Gold Coverage {{ formatMetric(detailItem.correctnessV2F2Metric.metadata?.gold_coverage) }}
            </span>
            <span class="mini-badge">
              System Precision {{ formatMetric(detailItem.correctnessV2F2Metric.metadata?.system_precision) }}
            </span>
          </div>
          <p class="hint">기존 v2 임베딩 정렬 결과를 재사용하며 Gold Coverage에 더 높은 가중치를 둔 F2 점수입니다.</p>
        </div>

        </template>

        <template v-if="detailTab === 'evidence'">
        <div v-if="detailItem.citationDiagnostics && Object.keys(detailItem.citationDiagnostics).length"
             class="detail-section">
          <h4><i class="fa-solid fa-stethoscope"></i> Citation 진단</h4>
          <div class="citation-metric-row">
            <span class="mini-badge" :class="detailItem.citationDiagnostics.invalid_citation_count ? 'bad' : 'good'">
              잘못된 인용 {{ detailItem.citationDiagnostics.invalid_citation_count || 0 }}건
            </span>
            <span class="mini-badge" :class="detailItem.citationDiagnostics.missing_citation ? 'bad' : 'good'">
              필수 인용 {{ detailItem.citationDiagnostics.missing_citation ? '누락' : '확인' }}
            </span>
          </div>
          <p v-if="detailItem.citationDiagnostics.invalid_numbers?.length" class="hint">
            유효하지 않은 번호: {{ detailItem.citationDiagnostics.invalid_numbers.join(', ') }}
          </p>
          <p v-if="detailItem.citationDiagnostics.missing_gold_chunk_ids?.length" class="hint">
            누락된 골드 청크: {{ detailItem.citationDiagnostics.missing_gold_chunk_ids.join(', ') }}
          </p>
        </div>

        <!-- 근거인용 비교 -->
        <div v-if="detailItem.citation" class="detail-section">
          <h4><i class="fa-solid fa-quote-left"></i> 근거인용 비교</h4>
          <div class="citation-metric-row">
            <span class="mini-badge na">
              {{ metricLabel('citation.completeness') }} {{ formatMetric(detailItem.citation.completeness) }}
            </span>
          </div>
          <div class="citation-compare">
            <div class="citation-col">
              <div class="citation-col-label">정답 근거 문서 (Gold)</div>
              <ul class="citation-list gold" v-if="goldRefs(detailItem).length">
                <li v-for="ref in goldRefs(detailItem)" :key="ref.num"
                    class="citation-document-item ref-clickable"
                    @click="$emit('open-document', ref.documentId, ref.pageNumber)">
                  <i class="fa-solid fa-file-lines citation-doc-icon gold-icon"></i>
                  <span class="ref-content">
                    <span class="ref-name">{{ ref.name }}</span>
                    <span v-if="ref.headerPath || ref.pageNumber" class="ref-meta">
                      <span v-if="ref.headerPath" class="citation-section">{{ ref.headerPath }}</span>
                      <span v-if="ref.pageNumber" class="ref-page">페이지 p.{{ ref.pageNumber }}</span>
                    </span>
                  </span>
                  <i class="fa-solid fa-arrow-up-right-from-square open-icon"></i>
                </li>
              </ul>
              <div v-else class="empty-mini">등록된 정답 문서 없음</div>
            </div>
            <div class="citation-col">
              <div class="citation-col-label">시스템이 실제 인용한 문서</div>
              <ul class="citation-list system" v-if="systemRefs(detailItem, true).length">
                <li v-for="ref in systemRefs(detailItem, true)" :key="ref.num"
                    class="citation-document-item ref-clickable"
                    :class="{ match: detailItem.goldDocumentIds?.includes(ref.documentId) }"
                    @click="$emit('open-document', ref.documentId, ref.pageNumber)">
                  <i class="citation-doc-icon"
                     :class="detailItem.goldDocumentIds?.includes(ref.documentId) ? 'fa-solid fa-check ok' : 'fa-solid fa-xmark no'"></i>
                  <span class="ref-content">
                    <span class="ref-name">{{ ref.name }}</span>
                    <span v-if="ref.headerPath || ref.pageNumber" class="ref-meta">
                      <span v-if="ref.headerPath" class="citation-section">{{ ref.headerPath }}</span>
                      <span v-if="ref.pageNumber" class="ref-page">페이지 p.{{ ref.pageNumber }}</span>
                    </span>
                  </span>
                  <i class="fa-solid fa-arrow-up-right-from-square open-icon"></i>
                </li>
              </ul>
              <div v-else-if="!detailItem.citationDiagnostics.cited_numbers?.length" class="empty-mini">
                답변에 인용 표시([N])가 없음
              </div>
              <div v-else-if="detailItem.citationDiagnostics.invalid_numbers?.length" class="empty-mini">
                답변의 인용 번호가 유효 범위를 벗어남
                ({{ detailItem.citationDiagnostics.invalid_numbers.join(', ') }})
              </div>
              <div v-else class="empty-mini">인용 번호를 근거 청크에 매핑하지 못함</div>
            </div>
          </div>
        </div>

        <!-- 정답 근거 청크 원문 -->
        <div v-if="detailItem.goldChunkTexts?.length" class="detail-section">
          <h4><i class="fa-solid fa-file-lines"></i> 정답 근거 청크 원문</h4>
          <pre v-for="(text, i) in detailItem.goldChunkTexts" :key="i" class="chunk-text">{{ text }}</pre>
        </div>

        </template>

        <!-- 채널별 검색 결과 -->
        <div v-if="detailTab === 'retrieval' && detailItem.retrieval" class="detail-section">
          <h4><i class="fa-solid fa-magnifying-glass-chart"></i> 채널별 검색 결과</h4>
          <table class="data-table mini">
            <thead><tr><th>채널</th><th class="center">Hit@5</th><th class="center">Recall@5</th><th class="center">MRR@5</th><th class="center">정답 청크 순위</th></tr></thead>
            <tbody>
              <tr v-for="(m, channel) in detailItem.retrieval" :key="channel">
                <td>{{ channelLabel(channel) }}</td>
                <td class="center">{{ formatMetric(m['hit@5']) }}</td>
                <td class="center">{{ formatMetric(m['recall@5']) }}</td>
                <td class="center">{{ formatMetric(m['rr@5']) }}</td>
                <td class="center">{{ m.gold_ranks?.length ? m.gold_ranks.join(', ') + '위' : '미검출' }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- 원본 JSON (디버깅) -->
        <div v-if="detailTab === 'debug'" class="detail-section">
          <h4><i class="fa-solid fa-code"></i> 원본 JSON (디버깅용)</h4>
          <pre class="json-view">{{ prettyJson({ metrics: detailItem.metrics, retrieval: detailItem.retrieval, citation: detailItem.citation, citationDetail: detailItem.citationDetail }) }}</pre>
        </div>
      </div>
      <!-- 2026.11.26 추가 - 이전·다음 항목 이동(페이지 경계에서는 이웃 페이지로) -->
      <div class="modal-actions detail-nav">
        <button class="btn-secondary" :disabled="!detailNav.hasPrev" @click="$emit('step', -1)">
          <i class="fa-solid fa-chevron-left"></i> 이전 항목
        </button>
        <span class="detail-pos">{{ detailNav.position }}</span>
        <button class="btn-secondary" :disabled="!detailNav.hasNext" @click="$emit('step', 1)">
          다음 항목 <i class="fa-solid fa-chevron-right"></i>
        </button>
        <span class="detail-nav-spacer"></span>
        <button class="btn-secondary" @click="$emit('close')">닫기</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import { metricLabel } from '../constants/evalMetrics';
import { vDialogFocus } from '../utils/dialogKeydown';
import { formatMetric, formatMetricState } from '../utils/evalMetricFormat';

const props = defineProps({
  detailItem: { type: Object, default: null },
  detailNav: { type: Object, required: true },
});
defineEmits(['close', 'open-document', 'step']);

// 2026.11.26 추가 - 결과 상세 탭(내용이 있는 탭만 표시, 항목을 넘겨도 같은 탭 유지)
const detailTab = ref('answer');
// 2026.11.26 추가 - 모달 크기는 고정, 본문만 스크롤. 항목·탭을 바꾸면 본문을 맨 위로
const detailBodyRef = ref(null);
watch([() => props.detailItem?.result_id, detailTab], () => {
  if (detailBodyRef.value) detailBodyRef.value.scrollTop = 0;
}, { flush: 'post' });
const detailTabs = computed(() => {
  const item = props.detailItem;
  if (!item) return [];
  const tabs = [];
  if (item.gold_answer || item.answer_text || item.correctnessV2F2Metric) {
    tabs.push({ key: 'answer', label: '답변', icon: 'fa-solid fa-comment-dots' });
  }
  if ((item.citationDiagnostics && Object.keys(item.citationDiagnostics).length) || item.citation || item.goldChunkTexts?.length) {
    tabs.push({ key: 'evidence', label: '근거·인용', icon: 'fa-solid fa-quote-left' });
  }
  if (item.retrieval) tabs.push({ key: 'retrieval', label: '검색', icon: 'fa-solid fa-magnifying-glass-chart' });
  tabs.push({ key: 'debug', label: '디버그', icon: 'fa-solid fa-code' });
  return tabs;
});
watch(detailTabs, (tabs) => {
  if (tabs.length && !tabs.some((t) => t.key === detailTab.value)) detailTab.value = tabs[0].key;
});

// ── 상세 모달 헬퍼 (reference EvalRunView 이식) ──────────────────────────
const channelLabel = (c) => ({
  dense: '벡터 검색 (Dense)', kiwi_bm25: '키워드 검색 (Kiwi BM25)',
  rrf: '하이브리드 (RRF)', rerank: '리랭킹 후 (Top-5)',
}[c] || c);
const formatHeaderPath = (hp) => (Array.isArray(hp) && hp.length ? hp.join(' > ') : '');

// 골드/시스템 참조를 동일 형태로 통일: {num, documentId, name, headerPath, pageNumber, referencedInAnswer}
const goldRefs = (item) => {
  if (!item?.goldDocumentIds?.length) return [];
  const single = item.goldDocumentIds.length === 1;
  return item.goldDocumentIds.map((docId, i) => ({
    num: i + 1,
    documentId: docId,
    name: (single && item.goldSourceMeta?.original_filename) || docId,
    headerPath: single ? (formatHeaderPath(item.goldSourceMeta?.header_path) || item.goldSourceMeta?.section_title || '') : '',
    pageNumber: single ? item.goldSourceMeta?.page_number : null,
  }));
};
const systemRefs = (item, onlyReferenced = false) => {
  if (!item?.citationDetail?.cited?.length) return [];
  const list = onlyReferenced
    ? item.citationDetail.cited.filter((c) => c.referenced_in_answer)
    : item.citationDetail.cited;
  return list.map((c) => ({
    num: c.citation_id,
    documentId: c.document_id,
    name: c.original_filename || c.document_id,
    headerPath: formatHeaderPath(c.header_path),
    pageNumber: c.page_number,
    referencedInAnswer: c.referenced_in_answer,
  }));
};
const prettyJson = (value) => JSON.stringify(value, null, 2);
</script>

<style scoped src="../styles/evalAdmin.css"></style>
<style scoped src="../styles/evalDialog.css"></style>
<style scoped src="../styles/evalRunDialog.css"></style>

<style scoped>
/* 2026.11.26 추가 - 결과 상세 탭·이동 */
.detail-id { font-size: 0.78rem; font-weight: 600; color: #475569; background: #f1f5f9; border-radius: 6px; padding: 1px 8px; }
.detail-tabs { display: flex; gap: 0.25rem; border-bottom: 1px solid #e2e8f0; margin-bottom: -0.4rem; }
.detail-tab { background: none; border: none; border-bottom: 2px solid transparent; padding: 0.5rem 0.85rem; font-size: 0.82rem;
  color: #64748b; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; margin-bottom: -1px; }
.detail-tab:hover { color: #0f172a; }
.detail-tab.on { color: #1d4ed8; border-bottom-color: #2563eb; font-weight: 600; }
.detail-tabs + .detail-section, .detail-tabs + .answer-compare { border-top: 0; }
.detail-nav { align-items: center; gap: 0.5rem; }
.detail-pos { font-size: 0.8rem; color: #64748b; min-width: 90px; text-align: center; }
.detail-nav-spacer { flex: 1; }

.btn-icon { background: none; border: none; color: #64748b; cursor: pointer; padding: 4px; }
.btn-icon:hover { color: #ef4444; }

.modal.xwide { width: min(920px, 94vw); }
/* 2026.11.26 추가 - 결과 상세 모달은 내용과 관계없이 크기 고정(머리·하단 고정, 본문만 스크롤) */
.modal.detail-modal { max-height: calc(100dvh - 32px); display: flex; flex-direction: column; overflow: hidden; }
.modal.detail-modal .modal-head, .modal.detail-modal .modal-actions { flex-shrink: 0; position: static; }
.modal.detail-modal .detail-body { block-size: clamp(15rem, 60dvh, 36rem); min-height: 0; overflow-y: auto; scrollbar-gutter: stable; }

/* ── 상세 모달 본문 (reference 이식) ── */
.detail-body { padding: 1.1rem 1.25rem; display: flex; flex-direction: column; gap: 1.1rem; }
.detail-body > * { flex-shrink: 0; }
.detail-question { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.7rem 0.9rem; font-size: 0.9rem; font-weight: 600; }
.q-badge { background: #2563eb; color: #fff; border-radius: 6px; padding: 1px 8px; margin-right: 6px; font-size: 0.8rem; }
.detail-section { border-top: 1px solid #f1f5f9; padding-top: 0.9rem; }
.detail-section h4 { font-size: 0.85rem; font-weight: 700; margin-bottom: 0.7rem; display: flex; align-items: center; gap: 6px; color: #334155; }

.answer-compare { display: grid; grid-template-columns: 1fr 1fr; gap: 0.9rem; }
.answer-col-label { font-size: 0.78rem; font-weight: 600; margin-bottom: 5px; display: flex; align-items: center; gap: 6px; }
.answer-col-label.gold { color: #b45309; }
.answer-col-label.system { color: #1d4ed8; }
.answer-box { border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.75rem 0.85rem; font-size: 0.83rem; white-space: pre-wrap; word-break: break-word; }
.answer-box.gold { background: #fffbeb; border-color: #fde68a; }
.answer-box.system { background: #eff6ff; border-color: #bfdbfe; }
.citation-ref-map { margin-top: 0.7rem; padding-top: 0.6rem; border-top: 1px dashed #e2e8f0; }
.citation-ref-title { font-size: 0.72rem; color: #64748b; margin-bottom: 4px; }
.citation-ref-item { font-size: 0.76rem; display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: start; gap: 6px; padding: 5px 0; }
.citation-ref-item.unused { opacity: 0.55; }
.ref-num { font-weight: 700; color: #1d4ed8; }
.ref-num.gold { color: #b45309; }
.ref-content { min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.ref-name { font-weight: 500; white-space: normal; word-break: normal; overflow-wrap: anywhere; line-height: 1.35; }
.ref-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 10px; font-size: 0.7rem; line-height: 1.35; }
.ref-section, .ref-page { color: #64748b; }
.ref-page { white-space: nowrap; }
.ref-unused-badge { font-size: 0.66rem; background: #e2e8f0; color: #64748b; padding: 0 6px; border-radius: 6px; }
.ref-clickable { cursor: pointer; }
.ref-clickable:hover .ref-name { text-decoration: underline; color: #2563eb; }
.open-icon { font-size: 0.65rem; color: #94a3b8; margin: 3px 0 0 2px; flex-shrink: 0; }

.citation-metric-row { display: flex; gap: 6px; margin-bottom: 0.7rem; }
.citation-compare { display: grid; grid-template-columns: 1fr 1fr; gap: 0.9rem; }
.citation-col-label { font-size: 0.76rem; color: #64748b; margin-bottom: 5px; }
.citation-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.citation-list li { font-size: 0.78rem; padding: 7px 8px; border-radius: 7px; }
.citation-list li.citation-document-item { display: grid; grid-template-columns: 16px minmax(0, 1fr) auto; align-items: start; gap: 7px; }
.citation-doc-icon { width: 16px; margin-top: 3px; text-align: center; flex-shrink: 0; }
.citation-doc-icon.gold-icon { color: #d97706; }
.citation-list.gold li { background: #fffbeb; }
.citation-list.system li { background: #f8fafc; }
.citation-list.system li.match { background: #f0fdf4; }
.citation-list .ok { color: #16a34a; }
.citation-list .no { color: #ef4444; }
.citation-section { color: #64748b; overflow-wrap: anywhere; }
.empty-mini { font-size: 0.78rem; color: #94a3b8; padding: 4px 0; }

.chunk-text { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.6rem 0.7rem; font-size: 0.76rem; white-space: pre-wrap; word-break: break-word; margin-bottom: 0.4rem; max-height: 240px; overflow-y: auto; }
.data-table.mini th, .data-table.mini td { font-size: 0.78rem; }
.raw-json { font-size: 0.78rem; }
.raw-json summary { cursor: pointer; color: #64748b; }
.json-view { background: #0f172a; color: #e2e8f0; border-radius: 8px; padding: 0.8rem; font-size: 0.72rem; overflow-x: auto; margin-top: 0.5rem; max-height: 320px; overflow-y: auto; }

@media (max-width: 900px) {
  .answer-compare, .citation-compare { grid-template-columns: 1fr; }
}

@media (max-width: 1024px) {
  .modal.xwide { width: min(920px, calc(100vw - 32px)); }
}
@media (max-width: 768px) {
  .citation-metric-row { flex-wrap: wrap; }
  .detail-section { min-width: 0; overflow-x: auto; }
  .detail-body { padding: 1rem; }
  .btn-icon { width: 40px; height: 40px; }
  .data-table.mini { min-width: 440px; }
  .detail-tabs { overflow-x: auto; scrollbar-width: none; }
  .detail-tab { white-space: nowrap; min-height: 40px; }
  .detail-nav { flex-wrap: wrap; }
  .detail-pos { flex: 0 0 100%; order: -1; }
  .detail-nav .btn-secondary { flex: 1 1 0; justify-content: center; }
  .detail-nav-spacer { display: none; }
}
</style>
