<!-- 2026.07.22(sychoi) 추가 - RAG 평가 실행/결과 화면 (P3-③ 최소 UI) -->
<template>
  <div class="admin-layout">
    <AdminSidebar :isOpen="sidebarOpen" activePage="eval" :isAdmin="isAdmin"
      :displayName="displayName" @close="sidebarOpen = false" @logout="logout" />

    <div class="admin-main">
      <header class="admin-header">
        <div class="header-left">
          <button class="btn-hamburger" @click="sidebarOpen = true"><i class="fa-solid fa-bars"></i></button>
          <div class="header-text">
            <h1>평가 실행 <span class="admin-badge">관리자</span></h1>
            <p>골드셋으로 RAG 파이프라인을 평가하고 인증 지표와 내부 참고 지표를 확인합니다.</p>
          </div>
        </div>
      </header>

      <main class="admin-content">
        <div v-if="loadError" class="alert error"><i class="fa-solid fa-circle-exclamation"></i> {{ loadError }}</div>

        <div class="grid-2">
          <!-- 새 평가 실행 -->
          <section class="card run-create-card">
            <div class="card-title"><i class="fa-solid fa-sliders"></i> 새 평가 실행</div>
            <div class="form-row">
              <label>골드셋</label>
              <select v-model="runForm.goldset_id" :disabled="!goldsets.length">
                <option v-if="!goldsets.length" value="" disabled>생성된 골드셋이 없습니다</option>
                <option v-for="g in goldsets" :key="g.goldset_id" :value="g.goldset_id">
                  {{ g.dataset_name || g.collection_name }} v{{ g.version }} ({{ g.item_count }}건){{ g.dataset_kind === 'merged' ? ' [합본]' : '' }}
                </option>
              </select>
            </div>
            <!-- 2026.11.20(sooyeon.choi) 수정 - 합본 골드셋 안내 -->
            <p v-if="goldsets.find((g) => g.goldset_id === runForm.goldset_id)?.dataset_kind === 'merged'" class="merged-run-hint">
              <i class="fa-solid fa-layer-group"></i> 합본: 문항마다 원래 법령 컬렉션에서 검색하고, 지표는 단독 평가와 같은 식으로 항목별 계산 후 전체로 집계합니다.
            </p>
            <div class="form-row">
              <label>평가 범위</label>
              <select v-model="runForm.scope">
                <option value="retrieval">검색·재정렬 평가</option>
                <option value="full">전체 RAG 평가</option>
              </select>
              <span class="hint">{{ runForm.scope === 'full'
                ? '검색·재정렬과 답변·인용 품질을 함께 평가합니다. 실제 답변 생성이 포함됩니다.'
                : '답변을 생성하지 않고 검색 및 재정렬 품질만 빠르게 평가합니다.' }}</span>
            </div>
            <div class="form-grid">
              <!-- 2026.11.26 수정 - N/K 오류를 입력란 바로 아래에 표시하고, 오류가 있으면 실행 버튼을 막는다 -->
              <div>
                <label for="run-top-n">검색 후보 수 N</label>
                <input id="run-top-n" type="number" v-model="runForm.retrieval_top_n" min="1"
                       :class="{ invalid: runFormErrors.n }" :aria-invalid="!!runFormErrors.n" />
                <span v-if="runFormErrors.n" class="field-error" role="alert">{{ runFormErrors.n }}</span>
              </div>
              <div>
                <label for="run-top-k">최종 문서 수 K</label>
                <input id="run-top-k" type="number" v-model="runForm.rerank_top_k" min="1" :max="runForm.retrieval_top_n"
                       :class="{ invalid: runFormErrors.k }" :aria-invalid="!!runFormErrors.k" />
                <span v-if="runFormErrors.k" class="field-error" role="alert">{{ runFormErrors.k }}</span>
              </div>
            </div>
            <button class="btn-primary"
                    :disabled="!runForm.goldset_id || hasRunFormError"
                    @click="onStartClick">
              <i class="fa-solid fa-play"></i> 실행 시작
            </button>
            <div v-if="!goldsets.length" class="goldset-empty-hint">
              <strong>평가를 시작하려면 확정된 골드셋이 필요합니다.</strong>
              <span>먼저 '평가 데이터셋'에서 골드셋을 생성해주세요.</span>
            </div>
          </section>

          <!-- 실행 이력 -->
          <section class="card history-card">
            <div class="card-title"><i class="fa-solid fa-clock-rotate-left"></i> 실행 이력
              <span v-if="runs.length" class="count-hint">총 {{ runs.length }}건</span>
              <button class="refresh-btn" :disabled="isLoading" title="새로고침" @click="loadRuns">
                <i class="fa-solid fa-rotate-right" :class="{ 'fa-spin': isLoading }"></i>
              </button>
            </div>
            <p v-if="!runs.length" class="hint">실행 이력이 없습니다.</p>
            <div v-else class="history-scroll">
            <table class="data-table stack-table history-table">
              <thead><tr><th class="center">순번</th><th>데이터셋</th><th class="center">유형</th><th class="center">상태</th><th class="center">진행</th><th class="center">실행일</th><th class="center">다운로드</th><th class="center">삭제</th></tr></thead>
              <tbody>
                <tr v-for="(r, index) in runs" :key="r.run_id" :class="{ sel: selectedRun && selectedRun.run_id === r.run_id }"
                    @click="selectRun(r)">
                  <td class="center stack-seq">{{ runs.length - index }}</td>
                  <td class="ds-cell stack-title">
                    <span class="strong">{{ r.dataset_name || r.collection_name || '-' }}</span>
                    <span v-if="r.dataset_kind === 'merged'" class="merged-badge">합본</span>
                    <span v-if="r.goldset_version" class="ver">v{{ r.goldset_version }}</span>
                  </td>
                  <td class="center" data-label="유형">{{ runTypeLabel(r.run_type) }}</td>
                  <td class="center" data-label="상태"><span class="status-badge" :class="r.status">{{ statusLabel(r.status) }}</span></td>
                  <td class="center" data-label="진행">{{ r.progress_done }}/{{ r.progress_total }}</td>
                  <td class="center nowrap" data-label="실행일">{{ formatDate(r.created_at) }}</td>
                  <td class="center stack-action-first">
                    <button class="btn-download-excel"
                            :disabled="r.status !== 'completed' || downloadingRunId !== null"
                            :title="r.status === 'completed'
                              ? '평가 결과 Excel 다운로드'
                              : ['pending', 'running'].includes(r.status)
                                ? '평가 완료 후 다운로드할 수 있습니다'
                                : '완료된 평가만 다운로드할 수 있습니다'"
                            @click.stop="downloadRunExcel(r)">
                      <i class="fa-solid"
                         :class="downloadingRunId === r.run_id ? 'fa-spinner fa-spin' : 'fa-file-excel'"></i>
                    </button>
                  </td>
                  <td class="center">
                    <button class="btn-delete-doc"
                            :disabled="['pending', 'running'].includes(r.status)"
                            :title="['pending', 'running'].includes(r.status)
                              ? '실행 중에는 삭제할 수 없습니다. 먼저 취소해주세요.' : '실행 이력 삭제'"
                            @click.stop="deleteRun(r.run_id)">
                      <i class="fa-solid fa-trash"></i>
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
            </div>
          </section>
        </div>

        <!-- 선택된 run 상세 -->
        <template v-if="selectedRun">
          <section class="card" v-if="isRunning">
            <div class="progress-head">
              <span>실행 중… {{ selectedRun.progress_done }}/{{ selectedRun.progress_total }} ({{ progressPercent }}%)</span>
              <button class="btn-secondary" @click="cancelRun"><i class="fa-solid fa-stop"></i> 취소</button>
            </div>
            <div class="progress-bar"><div class="progress-fill" :style="{ width: progressPercent + '%' }"></div></div>
          </section>

          <!-- 2026.11.26 추가 - 인증 기준 판정 요약(주요 지표 달성 수 · 미달 · 판정 불가) -->
          <section v-if="verdict" class="verdict-banner" :class="verdict.tone" role="status">
            <i class="fa-solid verdict-icon"
               :class="verdict.tone === 'pass' ? 'fa-circle-check' : verdict.tone === 'fail' ? 'fa-circle-xmark' : 'fa-circle-half-stroke'"></i>
            <div class="verdict-text">
              <div class="verdict-title">인증 기준 <b>{{ verdict.passed }}/{{ verdict.total }}</b> 달성</div>
              <div class="verdict-detail">
                <span v-if="verdict.failed.length">미달: {{ verdict.failed.map((k) => k.label).join(', ') }}</span>
                <span v-if="verdict.unjudged.length">판정 불가: {{ verdict.unjudged.map((k) => `${k.label}(${formatMetricState(k)})`).join(', ') }}</span>
                <span v-if="!isFullRun">검색·재정렬 평가는 지표 1·2만 판정합니다. 지표 3·4는 전체 RAG 평가에서 확인하세요.</span>
                <span v-if="verdict.tone === 'pass' && isFullRun">모든 주요 지표가 목표를 달성했습니다.</span>
              </div>
            </div>
          </section>

          <section class="card run-settings" v-if="selectedRun.status === 'completed'">
            <div class="card-title"><i class="fa-solid fa-gear"></i> 실행 설정</div>
            <div class="run-contract-meta">
              평가 범위: {{ runTypeLabel(selectedRun.scope || selectedRun.run_type) }} ·
              검색 후보 N={{ runCutoffs.n }} · 최종 문서 K={{ runCutoffs.k }}
              <span v-if="selectedRun.legacy" class="mini-badge warn">과거 실행</span>
            </div>
            <!-- 2026.11.25 추가 - 같은 데이터셋의 이전 실행과 대시보드에서 비교 -->
            <button class="btn-secondary run-compare-link" @click="goDashboardCompare">
              <i class="fa-solid fa-code-compare"></i> 대시보드에서 이전 실행과 비교
            </button>
          </section>

          <!-- 주요 지표 -->
          <section class="card primary-metrics" v-if="hasSearchKpis || hasAnswerKpis">
            <div class="card-title"><i class="fa-solid fa-bullseye"></i> 주요 지표</div>

            <div class="primary-metric-groups">
            <div class="primary-metric-group" v-if="hasSearchKpis">
              <!-- 2026.11.19(sooyeon.choi) 수정 - AI+ 인증 시험 합의서 시험 1·2 (화면 표기는 '지표') -->
              <div class="primary-metric-title">검색 품질 (지표 1·2)</div>
              <p class="metric-section-desc">
                하이브리드 검색 상위 10개에 정답 근거가 포함되는지(Recall@10), 재랭킹 상위 5개의 순위 정합성(NDCG@5)을 평가합니다. 분모는 전체 시험 질의 수입니다.
              </p>
              <div class="kpi-grid">
                <div v-for="kpi in searchKpis" :key="kpi.key" class="kpi-card"
                     :class="{ pass: kpi.pass === true, fail: kpi.pass === false }" :title="kpi.desc">
                  <div class="kpi-label">{{ kpi.label }}</div>
                  <div class="kpi-value">{{ formatMetricState(kpi) }}</div>
                  <div class="kpi-std" v-if="kpi.value != null && kpi.std != null">{{ formatKpiStd(kpi) }}</div>
                  <div class="kpi-desc">{{ kpi.desc }}</div>
                  <div class="kpi-target" v-if="kpi.target != null">{{ formatKpiTarget(kpi) }}</div>
                  <!-- 2026.11.20(sooyeon.choi) 수정 - 합본 실행 법령별 값(참고, 판정은 전체 값) -->
                  <div class="kpi-law" v-if="isMergedRun && lawBreakdown(kpi)" title="같은 실행의 항목을 법령별로 나눠 같은 식으로 집계한 참고 값">
                    <span>법령별</span> {{ lawBreakdown(kpi) }}
                  </div>
                  <div class="kpi-status" v-if="kpi.pass !== null">
                    {{ kpi.pass ? '달성' : '미달' }}
                  </div>
                </div>
              </div>
            </div>

            <div class="primary-metric-group primary-metric-divider" v-if="hasAnswerKpis"
                 :class="{ divided: hasSearchKpis }">
              <!-- 2026.11.19(sooyeon.choi) 수정 - AI+ 인증 시험 합의서 시험 3·4 (화면 표기는 '지표') -->
              <div class="primary-metric-title">답변 생성 (지표 3·4)</div>
              <p class="metric-section-desc">
                3종 LLM 심사의 답변 생성 정확도와, 답변 생성 요청부터 완료까지의 평균 반환 시간을 평가합니다.
              </p>
              <div class="kpi-grid">
                <div v-for="kpi in answerKpis" :key="kpi.key" class="kpi-card"
                     :class="{ pass: kpi.pass === true, fail: kpi.pass === false }" :title="kpi.desc">
                  <div class="kpi-label">{{ kpi.label }}</div>
                  <div class="kpi-value">{{ formatMetricState(kpi) }}</div>
                  <!-- 2026.11.19(sooyeon.choi) 수정 - 지표 4: 표준편차를 첫 토큰·전체 반환 시간 위에 두고,
                       평가·제외·오류 건수와 목표치는 표시하지 않는다(달성·미달 판정은 유지) -->
                  <div class="kpi-std" v-if="kpi.value != null && kpi.std != null">{{ formatKpiStd(kpi) }}</div>
                  <div class="kpi-breakdown" v-if="kpi.companion">
                    <div><span>첫 토큰 반환 시간 (판정 기준)</span><b>{{ formatMetricState(kpi) }}</b></div>
                    <div><span>{{ kpi.companion.label }}</span><b>{{ formatMetricState(kpi.companion) }}</b></div>
                  </div>
                  <template v-if="!kpi.companion">
                    <div class="kpi-desc">{{ kpi.desc }}</div>
                    <div class="kpi-target" v-if="kpi.target != null">{{ formatKpiTarget(kpi) }}</div>
                  </template>
                  <!-- 2026.11.20(sooyeon.choi) 수정 - 합본 실행 법령별 값(참고) -->
                  <div class="kpi-law" v-if="isMergedRun && lawBreakdown(kpi)" title="같은 실행의 항목을 법령별로 나눠 같은 식으로 집계한 참고 값">
                    <span>법령별</span> {{ lawBreakdown(kpi) }}
                  </div>
                  <div class="kpi-status" v-if="kpi.pass !== null">
                    {{ kpi.pass ? '달성' : '미달' }}
                  </div>
                </div>
              </div>
            </div>
            </div>
          </section>

          <details class="card secondary-metrics" v-if="secondaryKpis.length">
            <summary class="card-title">
              <span><i class="fa-solid fa-chart-line"></i> 보조 지표 (내부 참고) {{ secondaryKpis.length }}개 보기</span>
              <span class="secondary-metrics-hint">
                클릭하여 펼쳐 보세요
                <i class="fa-solid fa-chevron-down secondary-metrics-chevron"></i>
              </span>
            </summary>
            <!-- 2026.11.25 수정 - 첫 토큰 시간은 주요 지표 4(판정 기준)로 옮겨졌으므로 설명 정정 -->
            <p class="metric-section-desc">보조 지표는 이 화면의 달성·미달 판정에 쓰지 않는 내부 참고 값입니다. 단, 전체 반환 시간은 합의서 시험 4 정의(≤ 15초)이므로 함께 확인하세요.</p>
            <div class="kpi-grid">
              <div v-for="kpi in secondaryKpis" :key="kpi.key" class="kpi-card" :title="kpi.desc">
                <div class="kpi-label">{{ kpi.label }}</div>
                <div class="kpi-value">{{ formatMetricState(kpi) }}</div>
                <div class="kpi-std" v-if="kpi.std != null">{{ formatKpiStd(kpi) }}</div>
                <div class="kpi-target">{{ kpi.desc }}</div>
              </div>
            </div>
          </details>

          <!-- 항목별 결과 -->
          <section class="card">
            <div class="card-title">
              <i class="fa-solid fa-list-check"></i> 항목별 결과 ({{ resultsTotal }}건)
              <span class="filters">
                <label><input type="checkbox" v-model="resultsFailedOnly" /> 문제 항목만</label>
                <!-- 2026.11.20(sooyeon.choi) 수정 - 합본 실행 법령 필터 -->
                <select v-if="isMergedRun" v-model="resultsLawFilter" aria-label="법령 필터">
                  <option value="">전체 법령</option>
                  <option v-for="law in lawOptions" :key="law" :value="law">{{ law }}</option>
                </select>
                <select v-model="resultsTypeFilter">
                  <option value="">전체 유형</option>
                  <option value="factual">사실형</option>
                  <option value="procedural">절차형</option>
                  <option value="comparative">비교형</option>
                  <option value="multihop">멀티홉</option>
                  <!-- 2026.11.19(sooyeon.choi) 추가 - 단일 출처 생성 문항 -->
                  <option value="law">법령</option>
                  <option value="general">일반</option>
                </select>
                <!-- 2026.07.24(sychoi) 추가 - 정렬 선택 -->
                <select v-model="resultsSortBy">
                  <option value="worst">낮은 점수부터</option>
                  <option value="dataset_sequence">번호순</option>
                </select>
              </span>
            </div>
            <p v-if="!displayResults.length" class="hint">결과가 없습니다.</p>
            <div v-else class="results-table-scroll" :style="questionColumnStyle" @mousedown="startQuestionResizeFromHeader">
            <table class="data-table stack-table results-table">
              <colgroup>
                <col class="col-qa" />
                <!-- 2026.11.20(sooyeon.choi) 수정 - 질의ID·(합본)법령 열 -->
                <col class="col-qid" />
                <col v-if="isMergedRun" class="col-law" />
                <col class="col-type" />
                <col class="col-question" />
              </colgroup>
              <thead>
                <tr>
                  <th>번호</th><th>질의ID</th><th v-if="isMergedRun" class="center">법령</th><th class="center">유형</th><th class="question-header" title="오른쪽 경계를 드래그해 너비 조절">질문</th>
                  <!-- 2026.11.19(sooyeon.choi) 수정 - 주요 지표만 표시(인용 완전성·F2 유사도 등 보조 지표 제외) -->
                  <!-- 2026.11.25 수정 - 머리글은 공통 지표 이름표(constants/evalMetrics.js) 기준 -->
                  <th class="center" :title="`${metricLabel('retrieval.rrf.hit@10')}: 재랭킹 전 하이브리드 검색 상위 10개에 정답 근거 청크 포함 여부`">{{ metricShortLabel('retrieval.rrf.hit@10') }}</th>
                  <th class="center" :title="`${metricLabel('retrieval.rerank.ndcg@5')}: 재랭킹 상위 5개 기준 NDCG`">{{ metricShortLabel('retrieval.rerank.ndcg@5') }}</th>
                  <!-- 2026.11.26 수정 - 지표 3은 측정 전까지 열을 숨긴다(미측정은 주요 지표 카드·판정 배너에 표시) -->
                  <th v-if="isFullRun && judgeMeasured" class="center" :title="`${metricLabel('answer.judge_accuracy')}: 3종 LLM 심사`">{{ metricShortLabel('answer.judge_accuracy') }}</th>
                  <th v-if="isFullRun" class="center" :title="`${metricLabel('answer.first_token_ms')}: 첫 토큰 반환 시간(판정 기준) / ${metricLabel('answer.response_time_ms')}`">{{ metricShortLabel('answer.first_token_ms') }}</th>
                  <th class="center">상세보기</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in displayResults" :key="item.result_id">
                  <td class="stack-seq" :title="`내부 QA ID: ${item.qa_id}`">{{ item.dataset_sequence ?? '-' }}</td>
                  <td class="nowrap stack-qid">{{ item.query_id || '-' }}</td>
                  <td v-if="isMergedRun" class="center"><span class="merged-badge" :title="item.law_label">{{ lawShortLabel(item.law_label) || '-' }}</span></td>
                  <td class="center"><span class="type-badge">{{ questionTypeLabel(item.question_type) }}</span></td>
                  <td class="q-cell stack-full" :class="{ expanded: isQuestionExpanded(item.result_id) }"
                      title="클릭하여 질문 전체 보기/접기" @click="toggleQuestion(item.result_id)">
                    <span class="question-text">{{ item.question || '' }}</span>
                    <span v-if="item.status !== 'ok'" class="evaluation-error-badge"
                          :title="item.error_message || '평가 처리 중 오류가 발생했습니다.'">
                      <i class="fa-solid fa-circle-exclamation"></i> 평가 오류
                    </span>
                    <span v-else-if="item._issueType === 'metric_error'" class="evaluation-error-badge">지표 오류</span>
                  </td>
                  <td class="center" :data-label="metricShortLabel('retrieval.rrf.hit@10')">
                    <span class="mini-badge" :class="item.hit10Metric?.value === 1 ? 'good' : item.hit10Metric?.value === 0 ? 'bad' : 'na'">
                      {{ formatHit(item.hit10Metric) }}
                    </span>
                  </td>
                  <td class="center" :data-label="metricShortLabel('retrieval.rerank.ndcg@5')">
                    <span class="mini-badge" :class="item.ndcg5Metric?.value == null ? 'na' : item.ndcg5Metric.value >= 0.8 ? 'good' : item.ndcg5Metric.value > 0 ? 'warn' : 'bad'">
                      {{ formatMetricState(item.ndcg5Metric) }}
                    </span>
                  </td>
                  <td v-if="isFullRun && judgeMeasured" class="center" :data-label="metricShortLabel('answer.judge_accuracy')"><span class="mini-badge na">미측정</span></td>
                  <td v-if="isFullRun" class="center latency-cell" :data-label="metricShortLabel('answer.first_token_ms')">
                    <span :class="{ 'latency-over': item.firstTokenMs != null && item.firstTokenMs > 5000 }">{{ formatSeconds(item.firstTokenMs) }}</span>
                    <span class="latency-total"> / {{ formatSeconds(item.latency_ms) }}</span>
                  </td>
                  <td class="center stack-full detail-cell"><button class="btn-detail" @click="showDetail(item)">상세</button></td>
                </tr>
              </tbody>
            </table>
            </div>
            <!-- 2026.07.24(sychoi) 추가 - 페이저 복원. 서버가 page 단위로만 결과를 내려주므로
                 페이저 없이는 page_size(20) 초과 항목에 접근 불가했음 -->
            <div class="pagination" v-if="resultsTotalPages > 1">
              <button :disabled="resultsPage <= 1" @click="goToResultsPage(resultsPage - 1)">이전</button>
              <span>{{ resultsPage }} / {{ resultsTotalPages }}</span>
              <button :disabled="resultsPage >= resultsTotalPages" @click="goToResultsPage(resultsPage + 1)">다음</button>
            </div>
          </section>
        </template>
      </main>
    </div>

    <!-- 2026.11.26 추가 - 전체 RAG 평가 실행 전 확인(답변 생성이 포함돼 오래 걸리고 LLM 비용이 든다) -->
    <div v-if="showRunConfirm" class="modal-overlay" @pointerdown.self="showRunConfirm = false">
      <div class="modal narrow" role="dialog" aria-modal="true" aria-labelledby="run-confirm-title">
        <div class="modal-head"><h3 id="run-confirm-title"><i class="fa-solid fa-play"></i> 전체 RAG 평가를 시작할까요?</h3></div>
        <div class="detail-body">
          <dl class="run-confirm-list">
            <dt>골드셋</dt>
            <dd>{{ selectedGoldset ? `${selectedGoldset.dataset_name || selectedGoldset.collection_name} v${selectedGoldset.version}` : '-' }}</dd>
            <dt>문항 수</dt><dd>{{ selectedGoldset?.item_count ?? '-' }}건</dd>
            <dt>평가 범위</dt><dd>전체 RAG (검색·재정렬 + 답변 생성·인용)</dd>
            <dt>검색 설정</dt><dd>검색 후보 N={{ runForm.retrieval_top_n }} · 최종 문서 K={{ runForm.rerank_top_k }}</dd>
            <dt>예상 소요</dt>
            <dd>{{ estimatedDurationLabel }}</dd>
          </dl>
          <p class="run-confirm-note">
            <i class="fa-solid fa-circle-info"></i>
            문항마다 실제 답변을 생성하므로 시간이 오래 걸리고 LLM 호출 비용이 발생할 수 있습니다. 실행 중에도 취소할 수 있습니다.
          </p>
        </div>
        <div class="modal-actions confirm-actions">
          <button class="btn-cancel" @click="showRunConfirm = false">취소</button>
          <button class="btn-primary" @click="confirmStartRun"><i class="fa-solid fa-play"></i> 실행 시작</button>
        </div>
      </div>
    </div>

    <!-- 실행 이력 삭제 확인 모달 -->
    <div v-if="deleteRunId != null" class="modal-overlay confirm-overlay" @pointerdown.self="closeDeleteRunModal">
      <div class="modal confirm-modal" role="dialog" aria-modal="true" aria-labelledby="delete-run-title">
        <div class="confirm-icon"><i class="fa-solid fa-triangle-exclamation"></i></div>
        <h3 id="delete-run-title">평가 실행 이력을 삭제할까요?</h3>
        <p>
          해당 실행의 항목별 결과와 모든 지표가 삭제됩니다.<br />
          삭제 후에는 복구할 수 없습니다.
        </p>
        <div class="confirm-actions">
          <button class="btn-cancel" :disabled="isDeletingRun" @click="closeDeleteRunModal">취소</button>
          <button class="btn-danger" :disabled="isDeletingRun" @click="confirmDeleteRun">
            <i class="fa-solid fa-trash"></i> {{ isDeletingRun ? '삭제 중…' : '삭제' }}
          </button>
        </div>
      </div>
    </div>

    <!-- 상세 모달: 답변 비교·인용 진단·근거 청크·채널 순위 -->
    <div v-if="detailItem" class="modal-overlay" @pointerdown.self="closeDetail">
      <div class="modal xwide detail-modal">
        <div class="modal-head">
          <h3><i class="fa-solid fa-magnifying-glass"></i> QA 결과 상세
            <span v-if="detailItem.query_id || detailItem.dataset_sequence != null" class="detail-id">
              {{ detailItem.query_id || `#${detailItem.dataset_sequence}` }}
            </span>
          </h3>
          <button class="btn-icon" @click="closeDetail"><i class="fa-solid fa-xmark"></i></button>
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
                       class="citation-ref-item ref-clickable" @click="openDocument(ref.documentId, ref.pageNumber)">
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
                       @click="openDocument(ref.documentId, ref.pageNumber)">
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
                      @click="openDocument(ref.documentId, ref.pageNumber)">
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
                      @click="openDocument(ref.documentId, ref.pageNumber)">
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
          <button class="btn-secondary" :disabled="!detailNav.hasPrev" @click="goDetail(-1)">
            <i class="fa-solid fa-chevron-left"></i> 이전 항목
          </button>
          <span class="detail-pos">{{ detailNav.position }}</span>
          <button class="btn-secondary" :disabled="!detailNav.hasNext" @click="goDetail(1)">
            다음 항목 <i class="fa-solid fa-chevron-right"></i>
          </button>
          <span class="detail-nav-spacer"></span>
          <button class="btn-secondary" @click="closeDetail">닫기</button>
        </div>
      </div>
    </div>

    <AppToast :message="toast.visible ? toast.message : ''" :type="toast.type" admin-position
      @close="toast.visible = false" />
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import AdminSidebar from '../components/AdminSidebar.vue';
import AppToast from '../components/AppToast.vue';
import { useEvalRuns } from '../composables/useEvalRuns';
import { metricLabel, metricShortLabel } from '../constants/evalMetrics';

const {
  isAdmin, displayName, sidebarOpen, isLoading, loadError, toast,
  goldsets, runs, selectedRun, displayResults, resultsTotal,
  resultsPage, resultsTotalPages, goToResultsPage,
  resultsTypeFilter, resultsFailedOnly, resultsSortBy, detailItem,
  // 2026.11.20(sooyeon.choi) 수정 - 합본 실행
  resultsLawFilter, isMergedRun, lawOptions, lawShortLabel, lawBreakdown,
  deleteRunId, isDeletingRun, downloadingRunId,
  runForm, isRunning, isFullRun, progressPercent, runCutoffs,
  searchKpis, hasSearchKpis, secondaryKpis, answerKpis, hasAnswerKpis, formatKpiTarget, formatKpiStd,
  loadGoldsets, loadRuns, startRun, selectRun, cancelRun, downloadRunExcel, deleteRun,
  closeDeleteRunModal, confirmDeleteRun,
  showDetail, closeDetail, logout,
  formatMetric, formatLatency, formatHit, formatSeconds, questionTypeLabel,
  statusLabel, runTypeLabel, formatDate,
  channelLabel, goldRefs, systemRefs, openDocument, prettyJson, formatMetricState,
} = useEvalRuns();

// 2026.11.26 추가 - 실행 설정 입력 검증(입력란 아래 표시)
const runFormErrors = computed(() => {
  const n = Number(runForm.value.retrieval_top_n);
  const k = Number(runForm.value.rerank_top_k);
  const errors = { n: '', k: '' };
  if (!Number.isInteger(n) || n < 1) errors.n = '1 이상의 정수를 입력하세요.';
  if (!Number.isInteger(k) || k < 1) errors.k = '1 이상의 정수를 입력하세요.';
  else if (!errors.n && k > n) errors.k = '검색 후보 수 N보다 클 수 없습니다.';
  return errors;
});
const hasRunFormError = computed(() => !!(runFormErrors.value.n || runFormErrors.value.k));

// 2026.11.26 추가 - 전체 RAG 평가는 확인 후 시작(검색·재정렬 평가는 바로 시작)
const showRunConfirm = ref(false);
const selectedGoldset = computed(() => goldsets.value.find((g) => g.goldset_id === runForm.value.goldset_id) || null);
const parseTime = (value) => (value ? new Date(String(value).replace(' ', 'T')).getTime() : NaN);
// 같은 범위로 최근 완료된 실행(최대 5건)의 문항당 평균 소요 시간 × 문항 수
const estimatedSeconds = computed(() => {
  const goldset = selectedGoldset.value;
  if (!goldset?.item_count) return null;
  const perItem = runs.value
    .filter((r) => r.status === 'completed' && (r.scope || r.run_type) === runForm.value.scope && r.progress_total > 0)
    .map((r) => (parseTime(r.finished_at) - parseTime(r.started_at)) / 1000 / r.progress_total)
    .filter((v) => Number.isFinite(v) && v > 0)
    .slice(0, 5);
  if (!perItem.length) return null;
  return (perItem.reduce((sum, v) => sum + v, 0) / perItem.length) * goldset.item_count;
});
const estimatedDurationLabel = computed(() => {
  const sec = estimatedSeconds.value;
  if (sec == null) return '이전 실행 기록이 없어 추정할 수 없습니다';
  if (sec < 60) return '약 1분 이내 (최근 실행 기준)';
  const minutes = Math.round(sec / 60);
  if (minutes < 60) return `약 ${minutes}분 (최근 실행 기준)`;
  return `약 ${Math.floor(minutes / 60)}시간 ${minutes % 60}분 (최근 실행 기준)`;
});
const onStartClick = () => {
  if (!runForm.value.goldset_id || hasRunFormError.value) return;
  if (runForm.value.scope === 'full') showRunConfirm.value = true;
  else startRun();
};
const confirmStartRun = () => {
  showRunConfirm.value = false;
  startRun();
};

// 2026.11.26 추가 - 결과 상세 탭(내용이 있는 탭만 표시, 항목을 넘겨도 같은 탭 유지)
const detailTab = ref('answer');
// 2026.11.26 추가 - 모달 크기는 고정, 본문만 스크롤. 항목·탭을 바꾸면 본문을 맨 위로
const detailBodyRef = ref(null);
watch([() => detailItem.value?.result_id, detailTab], () => {
  if (detailBodyRef.value) detailBodyRef.value.scrollTop = 0;
}, { flush: 'post' });
const detailTabs = computed(() => {
  const item = detailItem.value;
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

// 2026.11.26 추가 - 결과 상세 이전·다음 이동
const detailIndex = computed(() => (detailItem.value
  ? displayResults.value.findIndex((r) => r.result_id === detailItem.value.result_id) : -1));
const detailNav = computed(() => {
  const index = detailIndex.value;
  const count = displayResults.value.length;
  const pageInfo = resultsTotalPages.value > 1 ? ` · ${resultsPage.value}/${resultsTotalPages.value}쪽` : '';
  return {
    hasPrev: index > 0 || resultsPage.value > 1,
    hasNext: (index >= 0 && index < count - 1) || resultsPage.value < resultsTotalPages.value,
    position: index >= 0 ? `${index + 1} / ${count}${pageInfo}` : '',
  };
});
const goDetail = async (delta) => {
  const list = displayResults.value;
  const next = detailIndex.value + delta;
  if (next >= 0 && next < list.length) { showDetail(list[next]); return; }
  const targetPage = resultsPage.value + (delta > 0 ? 1 : -1);
  if (targetPage < 1 || targetPage > resultsTotalPages.value) return;
  await goToResultsPage(targetPage);
  const items = displayResults.value;
  if (items.length) showDetail(delta > 0 ? items[0] : items[items.length - 1]);
};

// 2026.11.26 추가 - 인증 기준 판정 요약
const verdict = computed(() => {
  if (selectedRun.value?.status !== 'completed') return null;
  const list = [...searchKpis.value, ...answerKpis.value];
  if (!list.length) return null;
  const passed = list.filter((k) => k.pass === true).length;
  const failed = list.filter((k) => k.pass === false);
  const unjudged = list.filter((k) => k.pass == null);
  const tone = failed.length ? 'fail' : unjudged.length ? 'partial' : 'pass';
  return { total: list.length, passed, failed, unjudged, tone };
});
// 지표 3(LLM 심사)은 측정 전까지 항목별 결과 열을 숨긴다
const judgeMeasured = computed(() => answerKpis.value.some(
  (k) => k.key === 'answer.judge_accuracy' && k.status !== 'not_measured' && k.status !== 'measuring'));

// 0~1 비율 값 색상 등급 (요약 타일 막대) — badgeClass와 동일 기준
const pctClass = (v) => (v >= 0.8 ? 'good' : v >= 0.5 ? 'mid' : 'bad');

const questionColumnWidth = ref(280);
const expandedQuestionIds = ref(new Set());
let questionResizeState = null;

const questionColumnStyle = computed(() => ({
  '--question-column-width': `${questionColumnWidth.value}px`,
}));

const stopQuestionResize = () => {
  if (!questionResizeState) return;
  window.removeEventListener('mousemove', onQuestionResizeMove);
  window.removeEventListener('mouseup', stopQuestionResize);
  questionResizeState = null;
};

const onQuestionResizeMove = (event) => {
  if (!questionResizeState) return;
  const delta = event.clientX - questionResizeState.startX;
  questionColumnWidth.value = Math.min(640, Math.max(180, questionResizeState.startWidth + delta));
};

const startQuestionResizeFromHeader = (event) => {
  const header = event.currentTarget?.querySelector('.question-header');
  if (!header || !header.contains(event.target)) return;
  const rect = header.getBoundingClientRect();
  if (rect.right - event.clientX > 12) return;
  event.preventDefault();
  stopQuestionResize();
  questionResizeState = { startX: event.clientX, startWidth: questionColumnWidth.value };
  window.addEventListener('mousemove', onQuestionResizeMove);
  window.addEventListener('mouseup', stopQuestionResize);
};

const isQuestionExpanded = (resultId) => expandedQuestionIds.value.has(resultId);
const toggleQuestion = (resultId) => {
  const next = new Set(expandedQuestionIds.value);
  if (next.has(resultId)) next.delete(resultId);
  else next.add(resultId);
  expandedQuestionIds.value = next;
};

// 2026.11.25 추가 - 페이지 연결·URL 상태
//   ?goldset=ID : 평가 데이터셋 화면의 [평가 실행]에서 넘어오면 해당 골드셋을 미리 선택
//   ?run=ID     : 선택한 실행을 URL에 남겨 새로고침·링크 공유 시 유지
const route = useRoute();
const router = useRouter();
watch(() => selectedRun.value?.run_id, (id) => {
  if (String(id ?? '') === String(route.query.run ?? '')) return;
  router.replace({ query: { ...route.query, run: id ?? undefined } });
});

const goDashboardCompare = () => {
  const run = selectedRun.value;
  if (!run) return;
  const datasetName = runs.value.find((r) => r.run_id === run.run_id)?.dataset_name || run.dataset_name;
  router.push({ path: '/admin/eval/dashboard', query: { dataset: datasetName || undefined, run: run.run_id } });
};

onMounted(async () => {
  await Promise.all([loadGoldsets(), loadRuns()]);
  const goldsetId = Number(route.query.goldset);
  if (goldsetId && goldsets.value.some((g) => g.goldset_id === goldsetId)) {
    runForm.value.goldset_id = goldsetId;
  }
  if (route.query.goldset) await router.replace({ query: { ...route.query, goldset: undefined } });
  const runId = Number(route.query.run);
  const target = runId && runs.value.find((r) => r.run_id === runId);
  if (target) await selectRun(target);
});

onBeforeUnmount(stopQuestionResize);
</script>

<style scoped src="../styles/evalAdmin.css"></style>

<style scoped>
/* 2026.11.25 수정 - 레이아웃·카드·버튼·표·모달 공통 규칙은 styles/evalAdmin.css로 이동. 아래는 이 화면 전용 */
.admin-content { --evaluation-overview-card-height: clamp(390px, 45vh, 460px); }
.grid-2 { display: grid; grid-template-columns: 360px minmax(0, 1fr); gap: 1.25rem; }
.run-create-card, .history-card { min-height: var(--evaluation-overview-card-height); box-sizing: border-box; }
.history-card { display: flex; flex-direction: column; }
.history-scroll { flex: 1 1 0; height: 0; min-height: 0; overflow-y: auto; margin-top: 0.2rem; }
/* 스크롤 중에도 헤더 고정 */
.history-scroll thead th { position: sticky; top: 0; background: #fff; z-index: 1; }
.card-title .refresh-btn { margin-left: auto; }
.ds-cell .ver { margin-left: 6px; font-size: 0.72rem; color: #64748b; }
.nowrap { white-space: nowrap; }
.run-settings { display: flex; align-items: center; flex-wrap: wrap; gap: 0.5rem 1rem; padding-top: 1rem; padding-bottom: 1rem; }
.run-settings > .card-title { flex-shrink: 0; margin-bottom: 0; }
.run-contract-meta { color: #64748b; font-size: 0.82rem; }
.run-settings .run-compare-link { margin-left: auto; }
/* 2026.11.26 추가 - 판정 배너, 입력 오류, 실행 확인 모달 */
.verdict-banner { display: flex; align-items: flex-start; gap: 0.85rem; border-radius: 12px; padding: 1rem 1.25rem; border: 1px solid; }
.verdict-banner.pass { background: #f0fdf4; border-color: #86efac; color: #14532d; }
.verdict-banner.fail { background: #fef2f2; border-color: #fca5a5; color: #7f1d1d; }
.verdict-banner.partial { background: #fffbeb; border-color: #fcd34d; color: #78350f; }
.verdict-icon { font-size: 1.5rem; margin-top: 2px; }
.verdict-banner.pass .verdict-icon { color: #16a34a; }
.verdict-banner.fail .verdict-icon { color: #dc2626; }
.verdict-banner.partial .verdict-icon { color: #d97706; }
.verdict-title { font-size: 1.05rem; font-weight: 700; }
.verdict-title b { font-size: 1.2rem; }
.verdict-detail { display: flex; flex-direction: column; gap: 2px; margin-top: 0.25rem; font-size: 0.8rem; line-height: 1.5; opacity: 0.9; }
.field-error { display: block; margin-top: 3px; color: #b91c1c; font-size: 0.72rem; }
input.invalid { border-color: #f87171; }
.modal.narrow { width: min(480px, 92vw); }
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
.run-confirm-list { display: grid; grid-template-columns: max-content 1fr; gap: 0.45rem 1rem; margin: 0; font-size: 0.85rem; }
.run-confirm-list dt { color: #64748b; }
.run-confirm-list dd { margin: 0; color: #0f172a; font-weight: 500; }
.run-confirm-note { display: flex; gap: 0.5rem; align-items: flex-start; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px;
  padding: 0.6rem 0.75rem; font-size: 0.78rem; line-height: 1.55; color: #475569; }
.run-confirm-note i { margin-top: 3px; color: #2563eb; }
.card-title { margin-bottom: 0.9rem; }
.card-title .filters { margin-left: auto; display: flex; gap: 0.75rem; font-weight: 400; font-size: 0.8rem; align-items: center; }
.form-row { display: flex; flex-direction: column; gap: 4px; margin-bottom: 0.7rem; }
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0.7rem; margin-bottom: 0.7rem; }
.form-row label, .form-grid label { font-size: 0.78rem; color: #475569; }
select, input { padding: 0.5rem 0.6rem; border: 1px solid #cbd5e1; border-radius: 8px;
  font-size: 0.85rem; box-sizing: border-box; }
input[type="checkbox"] { width: auto; padding: 0; border: none; flex-shrink: 0; }
.form-row select, .form-row input, .form-grid select, .form-grid input { width: 100%; }
.card-title .filters label { white-space: nowrap; display: inline-flex; align-items: center; gap: 5px; }
.card-title .filters select { min-width: 120px; }
.btn-icon { background: none; border: none; color: #64748b; cursor: pointer; padding: 4px; }
.btn-icon:hover { color: #ef4444; }
.hint { margin-top: 0.5rem; }
.goldset-empty-hint { color: #94a3b8; margin-top: 1rem; }
.goldset-empty-hint strong { display: block; color: #334155; font-size: 0.9rem; font-weight: 700; }
.goldset-empty-hint span { display: block; margin-top: 0.2rem; font-size: 0.78rem; }
.data-table tbody tr { cursor: pointer; }
.data-table tbody tr.sel { background: #eff6ff; }
.results-table-scroll { overflow-x: auto; -webkit-overflow-scrolling: touch; }
.results-table { min-width: calc(var(--question-column-width, 280px) + 920px); table-layout: fixed; }
.results-table .col-qa { width: 64px; }
.results-table .col-type { width: 78px; }
/* 2026.11.20(sooyeon.choi) 수정 - 질의ID·법령 열, 합본 표시 */
.results-table .col-qid { width: 84px; }
.results-table .col-law { width: 120px; }
.merged-run-hint { color: #6d28d9; font-size: 0.78rem; margin: 0.2rem 0 0.6rem; }
.kpi-law { margin: 0.2rem 0 0; padding-top: 0.25rem; border-top: 1px dashed #e2e8f0; font-size: 0.72rem; color: #475569; }
.kpi-law span { color: #7c3aed; font-weight: 700; margin-right: 0.2rem; }
.results-table .col-question { width: var(--question-column-width, 280px); }
.results-table .question-header { position: relative; cursor: col-resize; user-select: none; padding-right: 1.6rem; }
.results-table .question-header::after { content: '\2194'; position: absolute; top: 0; right: 0; bottom: 0; width: 18px;
  border-right: 2px solid #cbd5e1; color: #94a3b8; display: flex; align-items: center; justify-content: center; }
.results-table .question-header:hover::after { border-right-color: #2563eb; color: #2563eb; }
.q-cell { width: var(--question-column-width, 280px); max-width: var(--question-column-width, 280px); cursor: pointer; }
.q-cell .question-text { display: inline-block; max-width: calc(var(--question-column-width, 280px) - 70px); overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap; vertical-align: middle; }
.q-cell.expanded { vertical-align: top; }
.q-cell.expanded .question-text { display: block; max-width: none; overflow: visible; text-overflow: clip; white-space: normal; line-height: 1.55; }
.evaluation-error-badge { display: inline-flex; align-items: center; gap: 3px; margin-left: 6px; padding: 2px 6px;
  border-radius: 999px; background: #fee2e2; color: #b91c1c; font-size: 0.68rem; font-weight: 700; white-space: nowrap; vertical-align: middle; }
.type-badge { display: inline-block; min-width: 46px; padding: 3px 8px; border-radius: 10px; background: #f1f5f9; color: #475569; font-size: 0.72rem; font-weight: 600; white-space: nowrap; }
.latency-cell { color: #64748b; white-space: nowrap; }
/* 2026.11.19(sooyeon.choi) 추가 - 지표 4: 첫 토큰(판정) / 전체 반환 시간 */
.latency-cell .latency-total { color: #94a3b8; font-size: 0.75rem; }
.latency-cell .latency-over { color: #b91c1c; font-weight: 600; }
.btn-detail { padding: 6px 14px; border: 1px solid #dbe3ed; border-radius: 8px; background: #fff; color: #334155; font-size: 0.78rem; cursor: pointer; white-space: nowrap; }
.btn-detail:hover { border-color: #94a3b8; background: #f8fafc; color: #0f172a; }
.status-badge.running, .status-badge.pending { background: #dbeafe; color: #1d4ed8; }
.status-badge.completed, .status-badge.ok { background: #dcfce7; color: #15803d; }
.status-badge.failed, .status-badge.error { background: #fee2e2; color: #b91c1c; }
.status-badge.cancelled { background: #f1f5f9; color: #64748b; }
.primary-metrics > .card-title { margin-bottom: 1rem; }
.primary-metric-groups { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); }
.primary-metric-group { min-width: 0; }
/* 2026.11.19(sooyeon.choi) 수정 - 지표 1·2와 지표 3·4 카드 4개 높이를 같게.
   두 묶음의 제목·설명·카드 줄을 같은 격자 줄(subgrid)에 맞춰, 설명 길이가 달라도 카드 줄 높이가 같다 */
.primary-metrics .primary-metric-groups { grid-template-rows: auto auto 1fr; }
.primary-metrics .primary-metric-group { display: grid; grid-row: span 3; grid-template-rows: subgrid; }
.primary-metrics .primary-metric-group .kpi-grid { grid-auto-rows: 1fr; align-self: stretch; }
.primary-metrics .kpi-card { display: flex; flex-direction: column; }
/* 2026.11.19(sooyeon.choi) 수정 - 주요 지표 카드 높이 축소(설명 최소 높이 해제, 여백 축소) */
.primary-metrics .kpi-card .kpi-desc { min-height: 0; margin: 0.1rem 0; }
.primary-metrics .kpi-card .kpi-value { margin: 0.1rem 0; }
.primary-metrics .kpi-card .kpi-status { margin-top: auto; align-self: center; }
.primary-metric-title { margin-bottom: 0.25rem; color: #334155; font-size: 0.9rem; font-weight: 700; }
.metric-section-desc { margin: 0 0 0.75rem; color: #64748b; font-size: 0.78rem; line-height: 1.45; }
.primary-metric-divider.divided { margin-left: 1.25rem; padding-left: 1.25rem; border-left: 1px solid #e2e8f0; }
.secondary-metrics > summary { display: flex; align-items: center; justify-content: flex-start; gap: 0.75rem; cursor: pointer; }
.secondary-metrics-hint { display: inline-flex; align-items: center; gap: 0.35rem; color: #94a3b8; font-size: 0.7rem; font-weight: 400; }
.secondary-metrics-chevron { transition: transform 0.2s ease; }
.secondary-metrics[open] .secondary-metrics-chevron { transform: rotate(180deg); }
.kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 0.8rem; }
.kpi-card { border: 1px solid #e2e8f0; border-radius: 10px; padding: 0.65rem 0.75rem; text-align: center; }
.kpi-card.pass { border-color: #86efac; background: #f0fdf4; }
.kpi-card.fail { border-color: #fca5a5; background: #fef2f2; }
.kpi-label { font-size: 0.75rem; color: #475569; line-height: 1.3; }
.kpi-value { font-size: 1.5rem; font-weight: 800; margin: 0.15rem 0; }
.kpi-std { font-size: 0.72rem; color: #94a3b8; margin-bottom: 0.1rem; }
/* 2026.11.19(sooyeon.choi) 추가 - 지표 4 전체·첫 토큰 반환 시간 */
.kpi-breakdown { margin: 0.25rem 0; font-size: 0.74rem; color: #475569; }
.kpi-breakdown > div { display: flex; justify-content: space-between; gap: 0.5rem; }
.kpi-breakdown b { color: #1e293b; font-weight: 600; }
.kpi-desc { min-height: 2em; margin: 0.2rem 0; color: #64748b; font-size: 0.72rem; line-height: 1.35; }
.kpi-target { display: inline-block; margin-right: 0.45rem; color: #64748b; font-size: 0.7rem; }
.kpi-status { display: inline-block; padding: 0.08rem 0.65rem; border-radius: 999px; font-size: 0.7rem; font-weight: 700; }
.kpi-card.pass .kpi-status { background: #dcfce7; color: #15803d; }
.kpi-card.fail .kpi-status { background: #fee2e2; color: #b91c1c; }
.mini-badge { font-size: 0.72rem; padding: 2px 7px; border-radius: 8px; background: #e2e8f0; color: #475569; }
.mini-badge.good { background: #dcfce7; color: #15803d; }
.mini-badge.warn { background: #fef9c3; color: #a16207; }
.mini-badge.bad { background: #fee2e2; color: #b91c1c; }
.mini-badge.na { background: #f1f5f9; color: #94a3b8; }
.modal { width: min(680px, 92vw); }
.modal.xwide { width: min(920px, 94vw); }
/* 2026.11.26 추가 - 결과 상세 모달은 내용과 관계없이 크기 고정(머리·하단 고정, 본문만 스크롤) */
.modal.detail-modal { height: min(820px, calc(100dvh - 48px)); max-height: none; display: flex; flex-direction: column; overflow: hidden; }
.modal.detail-modal .modal-head, .modal.detail-modal .modal-actions { flex-shrink: 0; position: static; }
.modal.detail-modal .detail-body { flex: 1; min-height: 0; overflow-y: auto; scrollbar-gutter: stable; }
.modal-head { display: flex; justify-content: space-between; align-items: center; padding: 1rem 1.25rem; border-bottom: 1px solid #e2e8f0; position: sticky; top: 0; background: #fff; z-index: 1; }
.modal-head h3 { display: flex; align-items: center; gap: 8px; font-size: 1rem; font-weight: 700; }

/* ── 상세 모달 본문 (reference 이식) ── */
.detail-body { padding: 1.1rem 1.25rem; display: flex; flex-direction: column; gap: 1.1rem; }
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
.modal-actions { padding: 0.8rem 1.25rem; border-top: 1px solid #e2e8f0; display: flex; justify-content: flex-end; position: sticky; bottom: 0; background: #fff; }

@media (max-width: 900px) {
  .answer-compare, .citation-compare { grid-template-columns: 1fr; }
}

/* 2026.11.02(woojin.jung) 수정 - 반응형(태블릿/모바일) 대응 */
@media (max-width: 1024px) {
  .modal { width: min(680px, calc(100vw - 32px)); }
  .modal.xwide { width: min(920px, calc(100vw - 32px)); }
  .card-title { flex-wrap: wrap; }
  .card-title .filters { flex-wrap: wrap; }
  .grid-2 { grid-template-columns: minmax(0, 1fr); }
  .primary-metric-groups { grid-template-columns: 1fr; }
  .primary-metric-divider.divided { margin: 1.25rem 0 0; padding: 1.25rem 0 0; border-top: 1px solid #e2e8f0; border-left: 0; }
}
@media (max-width: 768px) {
  .card-title .filters { margin-left: 0; width: 100%; gap: 0.5rem; }
  .card-title .filters select { flex: 1 1 120px; }
  .history-scroll { overflow: auto; -webkit-overflow-scrolling: touch; }
  .history-scroll .data-table { min-width: 680px; }
  .citation-metric-row { flex-wrap: wrap; }
  .detail-section { min-width: 0; overflow-x: auto; }
  .modal-head { padding: 0.85rem 1rem; }
  .detail-body { padding: 1rem; }
  .modal-actions { padding: 0.7rem 1rem; }
  .btn-icon { width: 40px; height: 40px; }
  .btn-detail { min-height: 36px; }
  .data-table.mini { min-width: 440px; }
}
/* 2026.11.26 추가 - 반응형 보완: 휴대폰은 실행 이력·항목별 결과를 카드로, 상세 모달 탭·이동 버튼 정리 */
@media (max-width: 768px) {
  .history-scroll { height: auto; max-height: 60dvh; flex: none; }
  .history-scroll .data-table { min-width: 0; }
  .history-table tbody td.stack-action-first { margin-left: auto; }
  .run-create-card, .history-card { min-height: 0; }
  .run-settings .run-compare-link { margin-left: 0; width: 100%; justify-content: center; }
  .verdict-banner { padding: 0.85rem 1rem; }
  .results-table-scroll { overflow-x: visible; }
  .results-table.stack-table, .results-table.stack-table:has(.col-law) { min-width: 0; }
  .results-table.stack-table td.q-cell, .results-table.stack-table td.q-cell .question-text {
    width: auto; max-width: none; display: block; white-space: normal; overflow: visible; line-height: 1.5; }
  .results-table.stack-table td.q-cell { display: block; font-size: 0.86rem; cursor: default; }
  .results-table.stack-table .evaluation-error-badge { margin: 4px 0 0; }
  .results-table.stack-table td.stack-qid { font-weight: 600; }
  .results-table.stack-table td.detail-cell .btn-detail { width: 100%; min-height: 40px; }
  .detail-tabs { overflow-x: auto; scrollbar-width: none; }
  .detail-tab { white-space: nowrap; min-height: 40px; }
  .detail-nav { flex-wrap: wrap; }
  .detail-pos { flex: 0 0 100%; order: -1; }
  .detail-nav .btn-secondary { flex: 1 1 0; justify-content: center; }
  .detail-nav-spacer { display: none; }
  .modal.detail-modal { height: calc(100dvh - 32px); }
}
@media (max-width: 480px) {
  .form-grid { grid-template-columns: 1fr; }
  .kpi-grid { grid-template-columns: 1fr; }
  .verdict-icon { font-size: 1.25rem; }
}
/* 2026.11.23(woojin.jung) 수정 - 반응형 점검 보완 */
.results-table .merged-badge { max-width: 100%; overflow: hidden; text-overflow: ellipsis; vertical-align: middle; }
.results-table:has(.col-law) { min-width: calc(var(--question-column-width, 280px) + 1040px); }
</style>
