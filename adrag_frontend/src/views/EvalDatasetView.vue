<!-- 2026.07.22(sychoi) 추가 - RAG 평가 테스트셋 생성/검수 화면 -->
<template>
  <div class="admin-layout">
    <AdminSidebar :isOpen="sidebarOpen" activePage="eval-datasets" :isAdmin="isAdmin"
      :displayName="displayName" @close="sidebarOpen = false" @logout="logout" />

    <div class="admin-main">
      <header class="admin-header">
        <div class="header-left">
          <button class="btn-hamburger" @click="sidebarOpen = true"><i class="fa-solid fa-bars"></i></button>
          <div class="header-text">
            <h1>평가 데이터셋 <span class="admin-badge">관리자</span></h1>
            <p>지식베이스 기반 테스트 QA를 자동 생성하고, 검토·승인하여 골드데이터셋을 확정합니다.</p>
          </div>
        </div>
        <div class="header-actions">
          <!-- 2026.12.04(sooyeon.choi) 추가 - 사람이 만든 질의셋 파일로 평가 데이터셋 만들기(설계 6장).
               질의 로그 화면의 [엑셀 다운로드]와 같은 테두리 버튼 스타일 -->
          <button v-if="importEnabled" class="btn-outline" @click="openImportModal">
            <i class="fa-solid fa-file-arrow-up"></i> 질의셋 업로드
          </button>
          <button class="btn-primary" @click="openCreate"><i class="fa-solid fa-plus"></i> 테스트셋 생성</button>
        </div>
      </header>

      <main class="admin-content">
        <div v-if="loadError" class="alert error"><i class="fa-solid fa-circle-exclamation"></i> {{ loadError }}</div>

        <!-- 2026.12.04(sooyeon.choi) 추가 - 질의셋 업로드 결과 요약 -->
        <section v-if="importSummary" class="card import-summary-card">
          <div class="card-title">
            <i class="fa-solid fa-file-circle-check"></i> 질의셋 등록 결과
            <span class="count-hint">{{ importSummary.name }} · 총 {{ importSummary.total }}건</span>
            <button class="refresh-btn" title="닫기" @click="clearImportSummary"><i class="fa-solid fa-xmark"></i></button>
          </div>
          <!-- 2026.12.04(sooyeon.choi) 추가 - 자동 채움(검색으로 근거를 찾은 경우)은 칸 문구가 다르다 -->
          <div class="import-stats">
            <div class="import-stat ok">
              <b>{{ (importSummary.matched || 0) + (importSummary.confirmed || 0) }}</b>
              <span v-if="importSummary.mode === 'auto_fill'">근거 채움<small>검색 상위 결과</small></span>
              <span v-else>근거 자동 확정</span>
            </div>
            <div v-if="importSummary.mode === 'auto_fill'" class="import-stat">
              <b>{{ importSummary.answer_llm || 0 }}</b>
              <span>정답 초안 생성<small>파일에 있던 정답 {{ importSummary.answer_file || 0 }}건</small></span>
            </div>
            <div v-else class="import-stat warn">
              <b>{{ importSummary.matched_weak || 0 }}</b>
              <span>근거 확인 필요<small>정답 답변으로 대조</small></span>
            </div>
            <div class="import-stat bad">
              <b>{{ importSummary.unmatched || 0 }}</b>
              <span>근거 못 찾음</span>
            </div>
            <div class="import-stat">
              <b>{{ importSummary.no_evidence || 0 }}</b>
              <span>근거 없음 유형<small>거절이 정답</small></span>
            </div>
          </div>
          <p v-if="importSummary.document_not_found" class="import-note warn">
            <i class="fa-solid fa-triangle-exclamation"></i>
            근거 문서명을 찾지 못한 질의가 {{ importSummary.document_not_found }}건입니다.
            파일의 문서명이 등록된 문서명과 같은지 확인하세요.
          </p>
          <p v-if="importSummary.mode === 'auto_fill'" class="import-note warn">
            <i class="fa-solid fa-triangle-exclamation"></i>
            근거와 정답을 <b>검색·LLM이 추정</b>했습니다. 그대로 쓰면 검색 품질을 스스로 유리하게 평가할 수 있으니,
            아래 <b>QA 검토</b>에서 근거 원문과 정답을 반드시 확인하세요.
            <span v-if="importSummary.answer_missing">정답을 만들지 못한 질의 {{ importSummary.answer_missing }}건은 직접 채워야 합니다.</span>
          </p>
          <p class="import-note">
            <i class="fa-solid fa-circle-info"></i>
            근거를 확인해야 하는 질의는 아래 <b>QA 검토</b>에서 근거 원문을 보고 승인·수정하세요.
            모두 승인한 뒤 골드셋을 확정하면 평가를 실행할 수 있습니다.
          </p>
          <div class="import-tables">
            <div class="import-table">
              <h4>질의 유형별</h4>
              <table class="data-table">
                <thead><tr><th>파일의 유형</th><th class="center">건수</th></tr></thead>
                <tbody>
                  <tr v-for="(count, label) in (importSummary.types || {})" :key="label">
                    <td>{{ label }}</td><td class="center">{{ count }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div class="import-table">
              <h4>열 인식 결과</h4>
              <table class="data-table">
                <thead><tr><th>항목</th><th>파일의 열</th></tr></thead>
                <tbody>
                  <tr v-for="(header, role) in (importSummary.columns || {})" :key="role">
                    <td>{{ IMPORT_COLUMN_LABELS[role] || role }}</td>
                    <td :class="{ muted: !header }">{{ header || '없음' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- 1. 데이터셋 목록 -->
        <section class="card dataset-list-card">
          <div class="card-title"><i class="fa-solid fa-database"></i> 데이터셋 목록
            <span v-if="datasets.length" class="count-hint">총 {{ datasets.length }}건</span>
            <button class="refresh-btn" :disabled="isLoading" title="새로고침" @click="loadDatasets">
              <i class="fa-solid fa-rotate-right" :class="{ 'fa-spin': isLoading }"></i>
            </button>
          </div>
          <p v-if="datasets.length && !selectedDataset" class="list-guide">
            <i class="fa-solid fa-circle-info"></i>
            위 목록에서 데이터셋 행을 클릭하면 QA 검토(승인·수정·반려)와 골드셋 버전 확정을 진행할 수 있습니다.
          </p>
          <!-- 2026.11.20(sooyeon.choi) 수정 - 합본 데이터셋: 확정 데이터셋 2개 이상 체크 → [합본 데이터셋 만들기] -->
          <div v-if="datasets.length && mergeEnabled && mergeSelection.length" class="merge-bar" aria-live="polite">
            <b>{{ mergeSelection.length }}개 선택</b>
            <span class="merge-sum">
              {{ mergeSelection.length >= 2
                ? mergeSelectedDatasets.map((d) => `${d.name} ${d.approved_count ?? 0}`).join(' + ') + ` = ${mergeItemTotal}문항`
                : '2개 이상 골라야 합칠 수 있습니다' }}
            </span>
            <span class="merge-spacer"></span>
            <button class="btn-secondary" @click="clearMergeSelection">선택 해제</button>
            <button class="btn-merge" :disabled="mergeSelection.length < 2" @click="openMergeModal">
              <i class="fa-solid fa-layer-group"></i> 합본 데이터셋 만들기
            </button>
          </div>
          <p v-else-if="datasets.length && mergeEnabled" class="merge-hint">
            <i class="fa-solid fa-layer-group"></i> 확정된 데이터셋 2개 이상을 체크하면 한 데이터셋(합본)으로 합쳐 한 번에 평가할 수 있습니다.
          </p>
          <div v-if="!datasets.length" class="empty-state">
            <i class="fa-regular fa-folder-open"></i>
            <p>생성된 데이터셋이 없습니다. "테스트셋 생성"으로 시작하세요.</p>
          </div>
          <div v-else class="dataset-table-scroll" role="region" aria-label="평가 데이터셋 목록" tabindex="0">
            <table class="data-table stack-table">
              <thead>
                <tr><th v-if="mergeEnabled" class="center" title="합본에 넣을 확정 데이터셋 선택">선택</th><th class="center">순번</th><th>이름</th><th>컬렉션</th><th class="center" title="시험 데이터셋 Excel의 질의ID 앞부분(예: 산안 → 산안-001)">질의ID 접두어</th><th class="center">상태</th><th class="center">QA 승인 진척</th><th class="center" title="마우스를 올리면 생성일을 볼 수 있습니다">최종 수정일</th><th class="center">관리</th></tr>
              </thead>
              <tbody>
                <tr v-for="(d, index) in datasets" :key="d.dataset_id"
                    :class="{ selected: selectedDataset && selectedDataset.dataset_id === d.dataset_id }"
                    @click="onSelectRow(d)">
                  <td v-if="mergeEnabled" class="center" @click.stop>
                    <input type="checkbox" :checked="isMergeSelected(d)" :disabled="!canMergeSelect(d)"
                           :title="isMerged(d) ? '합본은 다시 합칠 수 없습니다' : (canMergeSelect(d) ? '합본에 넣기' : '확정(골드셋)된 데이터셋만 합칠 수 있습니다')"
                           :aria-label="`${d.name} 합본 선택`" @change="toggleMergeSelect(d)" />
                  </td>
                  <td class="center stack-seq">{{ datasets.length - index }}</td>
                  <td class="strong stack-title">{{ d.name }} <span v-if="isMerged(d)" class="merged-badge">합본</span><!-- 2026.12.04(sooyeon.choi) 추가 -->
                    <span v-if="isImported(d)" class="imported-badge" :title="`질의셋 파일 등록: ${importInfo(d).filename || ''}`">질의셋</span></td>
                  <td data-label="컬렉션">{{ collectionLabel(d) }}</td>
                  <!-- 2026.11.23(sooyeon.choi) 추가 - 질의ID 접두어 표시·변경(확정 데이터셋 포함, 합본은 원본 질의ID 유지) -->
                  <td class="center" data-label="질의ID 접두어" @click.stop>
                    <span v-if="isMerged(d)" class="prefix-muted" title="합본은 원본 질의ID를 그대로 씁니다">원본 유지</span>
                    <template v-else>
                      <code class="prefix-code">{{ queryIdPrefix(d) }}</code>
                      <button class="btn-prefix-edit" :disabled="d.status === 'generating'"
                              :title="d.status === 'generating' ? '생성 중에는 바꿀 수 없습니다' : '질의ID 접두어 변경'"
                              :aria-label="`${d.name} 질의ID 접두어 변경`" @click="openPrefixModal(d)">
                        <i class="fa-solid fa-pen"></i>
                      </button>
                    </template>
                  </td>
                  <!-- 2026.11.26 수정 - 생성 중이면 진행률(%)을 함께 표시 -->
                  <td class="center" data-label="상태">
                    <span class="status-badge" :class="d.status">{{ statusLabel(d.status) }}<template
                      v-if="d.status === 'generating' && d.progress_total"> {{ rowProgress(d) }}%</template></span>
                  </td>
                  <!-- 2026.11.26 수정 - 승인/전체를 진척 막대로 -->
                  <td class="center" data-label="QA 승인" :title="`승인 ${d.approved_count ?? 0} / 전체 ${d.item_count ?? 0}`">
                    <div class="qa-progress-cell">
                      <div class="qa-progress"><div class="qa-progress-fill" :style="{ width: approvalPercent(d) + '%' }"></div></div>
                      <span class="qa-progress-text">{{ d.approved_count ?? 0 }} / {{ d.item_count ?? 0 }}</span>
                    </div>
                  </td>
                  <!-- 최종 수정일 (생성 진행/상태 변경 + QA 검수 시 갱신). 생성일은 툴팁 -->
                  <td class="center" data-label="최종 수정일" :title="`생성일 ${formatDate(d.created_at)}`">{{ formatDate(d.updated_at) }}</td>
                  <!-- 2026.11.26 수정 - 다운로드·삭제를 한 열(관리)로 -->
                  <td class="center" data-label="관리" @click.stop>
                    <div class="row-actions">
                    <!-- 2026.11.19(sooyeon.choi) 수정 - 다운로드를 하나로 통합(질의·정답 근거·검수 정보·요약).
                         승인 QA Excel 버튼은 내용이 겹쳐 숨김(API approved-items.xlsx는 유지) -->
                    <button class="btn-download-excel"
                            :disabled="(d.approved_count ?? 0) < 1 || downloadingDatasetId !== null"
                            :title="(d.approved_count ?? 0) < 1 ? '승인된 QA가 없습니다' : '데이터셋 다운로드(질의·정답 근거·검수 정보)'"
                            @click.stop="downloadTestsetExcel(d)">
                      <i class="fa-solid"
                         :class="downloadingDatasetId === d.dataset_id ? 'fa-spinner fa-spin' : 'fa-file-excel'"></i>
                    </button>
                    <button class="btn-delete-doc" :disabled="d.status === 'generating'"
                            :title="d.status === 'generating' ? '생성 중에는 삭제할 수 없습니다' : '데이터셋 삭제'"
                            @click.stop="deleteDataset(d)">
                      <i class="fa-solid fa-trash"></i>
                    </button>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <template v-if="selectedDataset">
          <!-- 2026.11.26 추가 - 목록에서 행을 누르면 이 위치(상세)로 스크롤 -->
          <div ref="detailAnchor" class="detail-anchor" aria-hidden="true"></div>
          <!-- 생성 진행률 -->
          <section class="card" v-if="isGenerating">
            <div class="progress-head">
              <span>생성 중… {{ selectedDataset.progress_done }}/{{ selectedDataset.progress_total }} ({{ generateProgress }}%)</span>
            </div>
            <div class="progress-bar"><div class="progress-fill" :style="{ width: generateProgress + '%' }"></div></div>
          </section>

          <!-- 2. QA 검토 -->
          <section class="card" v-else>
            <div class="card-header">
              <div class="card-title"><i class="fa-solid fa-list-check"></i> QA 검토 — {{ selectedDataset.name }}</div>
              <div class="card-header-actions">
                <div class="counts">
                  승인 <b>{{ approvedCount }}</b> / {{ datasetItemCount }}
                  <!-- 2026.11.19(sooyeon.choi) 수정 - '미검출' → '검색 확인 필요' -->
                  <span v-if="undetectedCount" class="warn-inline">
                    · 검색 확인 필요 <b>{{ undetectedCount }}</b>
                  </span>
                </div>
                <!-- 2026.11.26 수정 - 골드셋 확정 버튼을 검토 카드 상단으로 옮기고 확인 단계를 거친다 -->
                <button v-if="!selectedIsMerged" class="btn-primary" :disabled="!approvedCount" @click="openFinalizeModal">
                  <i class="fa-solid fa-flag-checkered"></i> 골드셋 확정 ({{ approvedCount }}건)
                </button>
              </div>
            </div>

            <!-- 2026.11.26 추가 - 검수 상태 칩(개수 표시, 누르면 해당 상태로 필터) -->
            <div class="status-chips" role="group" aria-label="검수 상태 필터">
              <button v-for="chip in statusChips" :key="chip.value" type="button" class="status-chip"
                      :class="[chip.value || 'all', { on: statusFilter === chip.value }]"
                      :aria-pressed="statusFilter === chip.value" @click="setStatusFilter(chip.value)">
                {{ chip.label }} <b>{{ chip.count }}</b>
              </button>
            </div>

            <div class="filter-row">
              <select v-model="typeFilter" @change="applyFilters">
                <option value="">전체 유형</option>
                <option value="factual">사실형</option>
                <option value="procedural">절차형</option>
                <option value="comparative">비교형</option>
                <option value="multihop">멀티홉</option>
                <!-- 2026.11.19(sooyeon.choi) 추가 - 단일 출처 생성 문항 -->
                <option value="law">법령</option>
                <option value="general">일반</option>
              </select>
              <label class="chk" title="생성 직후 사전 검색에서 원본 근거가 상위 10위 밖이었던 문항(검수 참고용)">
                <input type="checkbox" v-model="undetectedOnly" @change="applyFilters" /> 검색 확인 필요만
              </label>
              <span class="spacer"></span>
              <button
                v-if="!selectedIsMerged"
                class="btn-secondary"
                :disabled="!displayQaItems.length || isSelectingAll"
                @click="toggleSelectAll"
              >
                <i class="fa-solid" :class="isSelectingAll ? 'fa-spinner fa-spin' : (isAllSelected ? 'fa-square-minus' : 'fa-square-check')"></i>
                {{ isSelectingAll ? '선택 중…' : (isAllSelected ? '전체 해제' : '전체 선택') }}
              </button>
              <template v-if="!selectedIsMerged">
                <button class="btn-secondary" :disabled="!selectedQaIds.length" @click="bulkApprove">
                  <i class="fa-solid fa-check-double"></i> 일괄 승인 ({{ selectedQaIds.length }})
                </button>
                <button class="btn-secondary danger" :disabled="!selectedQaIds.length" @click="bulkReject">일괄 반려</button>
              </template>
            </div>
            <!-- 2026.11.20(sooyeon.choi) 수정 - 합본은 읽기 전용(수정은 원본에서 → 확정 → 합본 다시 만들기) -->
            <div v-if="selectedIsMerged" class="merged-note">
              <i class="fa-solid fa-layer-group"></i>
              구성:
              <template v-for="(source, i) in mergedSources(selectedDataset)" :key="source.dataset_id">
                <b>{{ source.dataset_name }}</b> 확정 v{{ source.goldset_version }} ({{ source.item_count }}문항)<template v-if="i < mergedSources(selectedDataset).length - 1"> + </template>
              </template>
              <br />문항은 읽기 전용입니다. 고칠 문항이 있으면 원본에서 수정·확정한 뒤 합본을 다시 만들어 주세요.
            </div>

            <div v-if="!displayQaItems.length" class="empty-state">
              <p>{{ undetectedOnly ? '검색 확인이 필요한 항목이 없습니다.' : 'QA 항목이 없습니다.' }}</p>
            </div>
            <div v-else class="qa-list">
              <article v-for="item in displayQaItems" :key="item.qa_id" class="qa-item"
                       :class="[item.review_status, { focused: focusedQaId === item.qa_id }]" :data-qa-id="item.qa_id">
                <div class="qa-row">
                  <input v-if="!selectedIsMerged" type="checkbox" :value="item.qa_id" v-model="selectedQaIds" />
                  <div class="qa-body" @click="focusItem(item); toggleExpand(item)">
                    <div class="qa-meta">
                      <!-- 2026.11.20(sooyeon.choi) 수정 - 합본 문항의 질의ID·법령 -->
                      <span v-if="item.source_meta?.query_id" class="type-badge">{{ item.source_meta.query_id }}</span>
                      <span v-if="item.source_meta?.law_label" class="merged-badge">{{ item.source_meta.law_label }}</span>
                      <span class="type-badge">{{ typeLabel(item.question_type) }}</span>
                      <span class="status-badge" :class="item.review_status">{{ reviewLabel(item.review_status) }}</span>
                      <!-- 2026.12.04(sooyeon.choi) 추가 - 자동 채움 문항은 검색 순위가 품질 근거가 못 되므로 따로 표시 -->
                      <span v-if="item.source_meta?.match?.status === 'auto_search'" class="warn-badge"
                            title="질의문으로 검색한 상위 결과를 근거로 넣은 문항입니다. 근거 원문을 확인하세요">
                        <i class="fa-solid fa-magnifying-glass"></i> 검색으로 채운 근거
                      </span>
                      <span v-else-if="item.self_valid_rank == null" class="warn-badge"
                            title="생성 직후 사전 검색에서 원본 근거가 상위 10위 밖이었던 문항(검수 참고용)">
                        <i class="fa-solid fa-triangle-exclamation"></i> 검색 확인 필요
                      </span>
                      <span v-else class="rank-badge">검색 순위 {{ item.self_valid_rank }}위</span>
                      <span v-if="item.expected_behavior && item.expected_behavior !== 'answer'" class="behavior-badge">
                        {{ behaviorLabel(item.expected_behavior) }}
                      </span>
                      <span v-for="t in item.tags_parsed" :key="t" class="tag">{{ tagLabel(t) }}</span>
                    </div>
                    <div class="qa-question">Q. {{ item.question }}</div>
                    <div class="qa-answer">A. {{ item.gold_answer }}</div>
                  </div>
                  <div class="qa-actions">
                    <template v-if="!selectedIsMerged">
                      <button class="icon-btn approve" title="승인" @click.stop="onApprove(item)"><i class="fa-solid fa-check"></i></button>
                      <button class="icon-btn edit" title="수정" @click.stop="focusItem(item); startEdit(item)"><i class="fa-solid fa-pen"></i></button>
                      <button class="icon-btn reject" title="반려" @click.stop="onReject(item)"><i class="fa-solid fa-xmark"></i></button>
                    </template>
                    <!-- 2026.11.19(sooyeon.choi) 추가 - '검색 확인 필요' 문항만 같은 조항(섹션)으로 다시 생성 -->
                    <button v-if="canRegenerate(item)" class="icon-btn edit" :title="regenerateLabel(item)"
                            :disabled="regeneratingQaId !== null" @click.stop="regenerateItem(item)">
                      <i class="fa-solid" :class="regeneratingQaId === item.qa_id ? 'fa-spinner fa-spin' : 'fa-rotate'"></i>
                    </button>
                  </div>
                </div>
                <!-- 근거 원문 펼침 -->
                <div v-if="item.expanded" class="qa-source">
                  <div class="source-meta">
                    <i class="fa-solid fa-file-lines"></i>
                    {{ item.source_meta.original_filename || '문서 정보 없음' }}
                    <template v-if="item.source_meta.section_title"> · {{ item.source_meta.section_title }}</template>
                    <template v-if="item.source_meta.page_number"> · p.{{ item.source_meta.page_number }}</template>
                  </div>
                  <pre v-for="(text, i) in item.gold_chunk_texts_parsed" :key="i" class="chunk-text">{{ text }}</pre>
                  <p v-if="!item.gold_chunk_texts_parsed.length" class="muted">근거 청크 원문이 없습니다.</p>
                </div>
              </article>
            </div>

            <div class="pagination" v-if="qaTotalPages > 1">
              <button :disabled="qaPage <= 1" @click="goToPage(qaPage - 1)">이전</button>
              <span>{{ qaPage }} / {{ qaTotalPages }}</span>
              <button :disabled="qaPage >= qaTotalPages" @click="goToPage(qaPage + 1)">다음</button>
            </div>
          </section>

          <!-- 3. 골드셋 버전 -->
          <section class="card" v-if="!isGenerating">
            <div class="card-title"><i class="fa-solid fa-medal"></i> 골드셋 버전</div>
            <p v-if="selectedIsMerged" class="hint">합본은 만들 때 확정(v1)됩니다. 원본을 고쳤다면 합본을 다시 만들어 주세요.</p>
            <p v-else class="hint">QA 검토 카드 상단의 [골드셋 확정]으로 승인·수정 문항을 새 버전으로 확정합니다.</p>
            <table v-if="goldsets.length" class="data-table stack-table goldset-table">
              <thead><tr><th class="center">버전</th><th class="center">항목 수</th><th>메모</th><th class="center">확정일</th><th class="center">평가</th></tr></thead>
              <tbody>
                <tr v-for="g in goldsets" :key="g.goldset_id">
                  <td class="center strong stack-title">v{{ g.version }}</td>
                  <td class="center" data-label="항목 수">{{ g.item_count }}</td>
                  <td data-label="메모">{{ g.note || '-' }}</td>
                  <td class="center" data-label="확정일">{{ formatDate(g.created_at) }}</td>
                  <!-- 2026.11.25 추가 - 확정한 골드셋으로 바로 평가 실행 화면 이동(골드셋 미리 선택) -->
                  <td class="center stack-full">
                    <button class="btn-secondary" @click.stop="goRunWithGoldset(g)">
                      <i class="fa-solid fa-play"></i> 평가 실행
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
            <p v-else class="hint">확정된 골드셋이 없습니다. 승인 항목이 있으면 확정할 수 있습니다.</p>
          </section>
        </template>
      </main>
    </div>

    <!-- 테스트셋 자동 생성 모달 -->
    <!-- 2026.12.04(sooyeon.choi) 추가 - 질의셋 업로드 모달 (설계 6장) -->
    <EvalFormDialog
      v-if="showImportModal"
      class="import-dataset-dialog"
      title="질의셋 업로드"
      title-id="import-title"
      icon="fa-file-arrow-up"
      initial-focus=".import-file-picker"
      @close="closeImportModal"
      @submit="submitImport"
    >
      <p class="import-intro">질의셋 파일을 등록하여 평가 데이터셋을 생성합니다.</p>
      <div class="form-row">
        <label for="import-file-picker">질의셋 파일 <span class="import-required">*</span></label>
        <input ref="importFileInput" type="file" accept=".xlsx,.csv" hidden :disabled="isImporting" @change="onImportFileChange" />
        <div
          class="import-dropzone"
          :class="{ 'has-file': importForm.file, 'is-dragging': isImportDragging, 'has-error': importError, 'is-disabled': isImporting }"
          @dragover.prevent="onImportDragOver"
          @dragleave="onImportDragLeave"
          @drop.prevent="onImportFileDrop"
        >
          <button
            ref="importFilePicker"
            id="import-file-picker"
            type="button"
            class="import-file-picker"
            :disabled="isImporting"
            :aria-label="importForm.file ? `선택한 파일 ${importForm.file.name}, 파일 변경` : '질의셋 파일 선택'"
            aria-describedby="import-file-hint"
            @click="importFileInput.click()"
          >
            <template v-if="importForm.file">
              <span class="import-file-icon selected"><i class="fa-solid fa-file-excel" aria-hidden="true"></i></span>
              <span class="import-file-meta">
                <strong :title="importForm.file.name">{{ importForm.file.name }}</strong>
                <span id="import-file-hint">{{ formatFileSize(importForm.file.size) }} · 파일 선택 완료</span>
              </span>
              <span class="import-replace">변경</span>
            </template>
            <template v-else>
              <span class="import-file-icon"><i class="fa-solid fa-cloud-arrow-up" aria-hidden="true"></i></span>
              <strong class="import-drop-title">{{ isImportDragging ? '여기에 파일을 놓으세요' : '파일을 이곳에 끌어다 놓으세요' }}</strong>
              <span id="import-file-hint" class="import-file-hint">XLSX, CSV · 최대 10MB · 파일 1개</span>
              <span class="import-browse"><i class="fa-solid fa-folder-open" aria-hidden="true"></i> 파일 선택</span>
            </template>
          </button>
          <button v-if="importForm.file" type="button" class="import-file-remove" title="파일 삭제" aria-label="선택한 파일 삭제" :disabled="isImporting" @click="removeImportFile">
            <i class="fa-solid fa-xmark" aria-hidden="true"></i>
          </button>
        </div>
        <p v-if="importError" class="import-feedback" role="alert">
          <i class="fa-solid fa-circle-exclamation" aria-hidden="true"></i> {{ importError }}
        </p>
        <div v-if="importErrors.length" class="import-error-list dialog-data-region" role="region" aria-label="질의셋 파일 오류" tabindex="0">
          <table class="data-table">
            <thead><tr><th class="center">행</th><th>열</th><th>사유</th></tr></thead>
            <tbody>
              <tr v-for="(err, i) in importErrors" :key="i">
                <td class="center">{{ err.row ?? '-' }}</td>
                <td>{{ err.column || '-' }}</td>
                <td>{{ err.reason }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <details class="import-guide">
        <summary><i class="fa-regular fa-circle-question" aria-hidden="true"></i> 파일 양식 안내 <span>필수 열 · 질의ID, 질의문</span></summary>
        <div class="import-guide-content">
          <p><b>지원 열</b> 질의ID, 질의문, 정답 답변, 질의 유형, 근거 문서명, 근거 시트명, 근거 내용, 정답 판정 핵심 요소, 기대 사진, 청크ID</p>
          <p>열 이름은 영문(query_id, question …)도 인식합니다. 한 행이라도 오류가 있으면 데이터셋을 생성하지 않습니다.</p>
        </div>
      </details>
      <div class="import-fields">
        <div class="form-row">
          <label for="import-collection">대상 대화 주제 <span class="import-required">*</span></label>
          <select id="import-collection" v-model="importForm.collection_id" :disabled="isImporting" aria-describedby="import-collection-hint">
            <option :value="null" disabled>대화 주제 선택</option>
            <option v-for="c in collections" :key="c.collection_id" :value="c.collection_id">
              {{ c.qdrant_name || c.collection_name || `컬렉션 #${c.collection_id}` }}
            </option>
          </select>
          <span id="import-collection-hint" class="import-field-hint">선택한 주제의 문서에서 근거를 찾습니다.</span>
        </div>
        <div class="form-row">
          <label for="import-name">데이터셋 이름 <span class="label-hint">선택</span></label>
          <input id="import-name" v-model="importForm.name" maxlength="100" placeholder="예: 검증 질의셋 v1.0" :disabled="isImporting" aria-describedby="import-name-hint" />
          <span id="import-name-hint" class="import-field-hint">비우면 파일명을 사용합니다.</span>
        </div>
      </div>
      <!-- 2026.12.04(sooyeon.choi) 추가 - 자동 채움: 질의문만 있는 질의셋도 바로 테스트셋이 된다 -->
      <div v-if="importAutoFillEnabled" class="import-autofill" :class="{ enabled: importForm.auto_fill }">
        <label class="import-autofill-label">
          <span class="import-autofill-icon"><i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i></span>
          <strong>근거·정답 자동 채우기</strong>
          <input v-model="importForm.auto_fill" class="import-switch" type="checkbox" role="switch" :disabled="isImporting" aria-describedby="import-autofill-hint" />
        </label>
        <div id="import-autofill-hint" class="import-autofill-hint">
          <template v-if="importForm.auto_fill">
            <p>질의문으로 문서를 검색하고 비어 있는 정답의 초안을 생성합니다. '근거 없음' 유형은 검색에서 제외되며, 생성 진행률은 등록 후 확인할 수 있습니다.</p>
            <p class="import-review-note"><i class="fa-solid fa-circle-info" aria-hidden="true"></i> 골드셋 확정 전, QA 검토에서 자동 생성된 근거와 정답을 확인하세요.</p>
          </template>
          <p v-else>파일에 적은 근거 문서명·시트명·내용으로 근거 청크를 찾습니다.</p>
        </div>
      </div>
      <div v-if="!(importAutoFillEnabled && importForm.auto_fill)" class="form-row">
        <label for="import-threshold">근거 일치 기준 <span class="label-hint">선택 · 0~1</span></label>
        <input id="import-threshold" v-model="importForm.match_threshold" type="number" min="0" max="1" step="0.05" placeholder="서버 기본값 사용" :disabled="isImporting" aria-describedby="import-threshold-hint" />
        <span id="import-threshold-hint" class="import-field-hint">기준을 낮추면 자동 확정되는 근거가 늘어나지만 정확도가 떨어질 수 있습니다.</span>
      </div>
      <template #actions>
        <button type="button" class="btn-cancel" :disabled="isImporting" @click="closeImportModal">취소</button>
        <button type="submit" class="btn-primary" :disabled="!canImport">
          <i class="fa-solid" :class="isImporting ? 'fa-spinner fa-spin' : 'fa-file-arrow-up'" aria-hidden="true"></i>
          {{ isImporting ? '등록 중…' : '질의셋 등록' }}
        </button>
      </template>
    </EvalFormDialog>

    <EvalFormDialog
      v-if="showCreateModal"
      class="create-dataset-dialog"
      title="테스트셋 자동 생성"
      title-id="create-title"
      icon="fa-wand-magic-sparkles"
      @close="showCreateModal = false"
      @submit="submitCreateDataset"
    >
      <div class="form-row">
        <label>데이터셋 이름</label>
        <input v-model="createForm.name" placeholder="예: 산업안전법 QA v1" />
      </div>
      <div class="form-row">
        <label>대상 컬렉션</label>
        <select v-model="createForm.collection_id">
          <option :value="null" disabled>선택하세요</option>
          <!-- 관리자는 전체 사용자 컬렉션을 보므로 전역 유니크한 qdrant_name(ID_컬렉션명)으로 구분 -->
          <option v-for="c in collections" :key="c.collection_id" :value="c.collection_id">
            {{ c.qdrant_name || c.collection_name || `컬렉션 #${c.collection_id}` }}
          </option>
        </select>
      </div>
      <!-- 2026.11.19(sooyeon.choi) 추가 - 생성 방식. 단일 출처 = 질의 1건당 근거 청크 1개, 질문 유형 구분 없음 -->
      <!-- 2026.11.26 수정 - 생성 방식을 설명·예시가 있는 카드로 선택 -->
      <div class="form-row">
        <label id="gen-mode-label">생성 방식</label>
        <div class="mode-cards" role="radiogroup" aria-labelledby="gen-mode-label">
          <label v-for="mode in GENERATION_MODES" :key="mode.value" class="mode-card"
                 :class="{ on: createForm.generation_mode === mode.value }">
            <input type="radio" name="generation-mode" :value="mode.value" v-model="createForm.generation_mode" />
            <span class="mode-title"><i :class="mode.icon"></i> {{ mode.title }}</span>
            <span class="mode-desc">{{ mode.desc }}</span>
            <span class="mode-example">예) {{ mode.example }}</span>
          </label>
        </div>
      </div>
      <div class="form-row">
        <label>생성 목표 건수 <span class="label-hint">5~200{{ createForm.generation_mode === 'law_article' ? ' · 법령별 60 권장' : '' }}</span></label>
        <input type="number" v-model="createForm.target_count" min="5" max="200"
               aria-describedby="target-count-error" :aria-invalid="!!targetCountError" :class="{ invalid: targetCountError }" />
        <span id="target-count-error" class="field-error dialog-message" role="status">{{ targetCountError }}</span>
      </div>
      <template v-if="createForm.generation_mode === 'law_article'">
        <div class="form-row">
          <label>조항 직접 언급 비율 <span class="label-hint">% · 질문에 "제N조"를 넣는 비율</span></label>
          <input type="number" v-model="createForm.article_ref_ratio" min="0" max="100" />
        </div>
        <div class="form-row">
          <label class="chk"><input type="checkbox" v-model="createForm.include_annex" /> 별표 포함 <span class="label-hint">끄면 조문이 모자랄 때만 보충</span></label>
        </div>
      </template>
      <div class="form-row" v-if="createForm.generation_mode !== 'typed'">
        <label>질의ID 접두어 <span class="label-hint">예: 산안 → 산안-001 (비우면 Q)</span></label>
        <input v-model="createForm.query_id_prefix" maxlength="20" placeholder="Q" />
      </div>
      <div class="form-row">
        <label>생성 LLM</label>
        <select v-model="createForm.llm_backend">
          <option value="vllm">로컬 vLLM (무료)</option>
          <option value="openai">OpenAI</option>
        </select>
      </div>
      <!-- 2026.11.18(sooyeon.choi) 추가 - vLLM에 띄워진 모델 중 선택. 꺼진 모델은 선택 불가(데이터셋 생성 기간에만 켜는 모델 등) -->
      <div class="form-row" v-if="createForm.llm_backend === 'vllm'">
        <label>생성 모델</label>
        <select v-model="createForm.llm_model" :disabled="genModelsLoading">
          <option v-if="genModelsLoading" value="">불러오는 중...</option>
          <option
            v-for="m in genModels"
            :key="m.model"
            :value="m.model"
            :disabled="!m.available && !m.is_default"
          >{{ m.model }}{{ m.is_default ? ' (챗봇 기본)' : '' }}{{ m.available ? '' : ' (꺼짐)' }}</option>
        </select>
      </div>
      <!-- 2026.07.24(sychoi) 수정 - OpenAI 키는 최초 1회만 저장(관리자 계정 단위), 이후 재사용.
           ChatView처럼 서버에 암호화 저장되고 원문은 노출되지 않는다. -->
      <div class="form-row" v-if="createForm.llm_backend === 'openai'">
        <label>OpenAI API 키</label>
        <div v-if="hasOpenAIKey && !changingKey" class="key-saved">
          <span><i class="fa-solid fa-circle-check"></i> 저장된 키 사용 (재입력 불필요)</span>
          <button type="button" class="link-btn" @click="changingKey = true">키 변경</button>
        </div>
        <div v-else class="key-edit">
          <input type="password" v-model="keyInput" placeholder="sk-..." autocomplete="off" />
          <button type="button" class="btn-mini" :disabled="savingKey || !keyInput" @click="onSaveKey">
            {{ savingKey ? '저장 중…' : '키 저장' }}
          </button>
          <button v-if="hasOpenAIKey" type="button" class="link-btn" @click="changingKey = false">취소</button>
        </div>
        <div class="key-feedback dialog-message" role="status">
          <span v-if="keyError" class="key-error">{{ keyError }}</span>
          <span v-else class="label-hint">키는 암호화되어 저장되며 이 계정의 평가 생성·실행에 재사용됩니다.</span>
        </div>
      </div>
      <template #actions>
        <button type="button" class="btn-cancel" @click="showCreateModal = false">취소</button>
        <button type="submit" class="btn-primary" :disabled="!canCreateDataset">
          <i class="fa-solid fa-play"></i> 생성 시작
        </button>
      </template>
    </EvalFormDialog>

    <!-- QA 수정 모달 (①축 기대동작·태그 포함) -->
    <div v-if="editingItem" class="modal-overlay qa-edit-overlay" @pointerdown.self="dismissEditFromBackdrop">
      <div v-dialog-focus class="modal wide dialog-layout" role="dialog" aria-modal="true" aria-labelledby="qa-edit-title" tabindex="-1">
        <div class="modal-head"><h3 id="qa-edit-title"><i class="fa-solid fa-pen"></i> QA 수정</h3></div>
        <div class="modal-body dialog-scroll">
          <div class="form-row">
            <label>질문</label>
            <textarea v-model="editingItem.question" rows="3"></textarea>
          </div>
          <div class="form-row">
            <label>골드 답변(정답)</label>
            <textarea v-model="editingItem.gold_answer" rows="5"></textarea>
          </div>
          <div class="form-row">
            <label>기대 동작 <span class="label-hint">거절·가드레일 평가 분기 기준</span></label>
            <select v-model="editingItem.expected_behavior">
              <option v-for="o in EXPECTED_BEHAVIOR_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</option>
            </select>
          </div>
          <div class="form-row">
            <label>검색 취약 태그 <span class="label-hint">세그먼트별 지표 집계에 사용</span></label>
            <div class="tag-picker">
              <label v-for="t in AVAILABLE_TAGS" :key="t.value" class="tag-chip"
                     :class="{ on: editingItem.tags.includes(t.value) }">
                <input type="checkbox" :checked="editingItem.tags.includes(t.value)" @change="toggleEditTag(t.value)" />
                {{ t.label }}
              </label>
            </div>
          </div>
        </div>
        <div class="modal-actions">
          <button class="btn-cancel" @click="cancelEdit">취소</button>
          <button class="btn-primary" @click="saveEdit">저장 (수정됨으로 표시)</button>
        </div>
      </div>
    </div>

    <!-- 2026.11.20(sooyeon.choi) 수정 - 합본 데이터셋 만들기 모달 -->
    <EvalFormDialog
      v-if="showMergeModal"
      title="합본 데이터셋 만들기"
      title-id="merge-title"
      icon="fa-layer-group"
      @close="closeMergeModal"
      @submit="submitMerge"
    >
      <div class="form-row">
        <label for="merge-name">합본 이름</label>
        <input id="merge-name" v-model="mergeName" maxlength="200" required />
      </div>
      <div class="form-row">
        <label>합칠 데이터셋 (고른 순서대로 이어 붙임)</label>
        <ol class="merge-list dialog-data-region" tabindex="0" aria-label="합칠 데이터셋">
          <li v-for="d in mergeSelectedDatasets" :key="d.dataset_id">
            <b>{{ d.name }}</b> · 최신 확정본 · {{ d.collection_name }} · 접두어 <code class="prefix-code">{{ queryIdPrefix(d) }}</code>
          </li>
        </ol>
        <!-- 2026.11.23(sooyeon.choi) 추가 - 접두어가 같으면 질의ID가 겹쳐 합본이 거부되므로 미리 안내 -->
        <div v-if="mergePrefixClashes.length" class="merge-warnings dialog-data-region">
          <p v-for="clash in mergePrefixClashes" :key="clash.prefix" class="prefix-clash" role="alert">
            <i class="fa-solid fa-triangle-exclamation"></i>
            {{ clash.names.join(' · ') }}의 접두어가 모두 <b>{{ clash.prefix }}</b>라 질의ID({{ clash.prefix }}-001 …)가 겹칩니다.
            목록의 질의ID 접두어 <i class="fa-solid fa-pen"></i> 버튼으로 서로 다르게 바꿔 주세요.
          </p>
        </div>
      </div>
      <ul class="merge-rules">
        <li>질의ID는 원본 그대로 유지합니다(겹치면 만들지 않음).</li>
        <li>문항마다 원래 컬렉션에서 검색합니다. 지표 계산은 단독 평가와 같습니다(항목별 계산 → 전체 집계).</li>
        <li>만들면 바로 확정(v1)되어 평가 실행에서 고를 수 있습니다.</li>
        <li>원본을 고친 뒤에는 원본을 다시 확정하고 합본을 새로 만들어야 반영됩니다.</li>
      </ul>
      <template #actions>
        <button type="button" class="btn-cancel" :disabled="isMerging" @click="closeMergeModal">취소</button>
        <button type="submit" class="btn-primary" :disabled="isMerging || !mergeName.trim() || mergePrefixClashes.length > 0">
          <i class="fa-solid" :class="isMerging ? 'fa-spinner fa-spin' : 'fa-layer-group'"></i>
          {{ isMerging ? '만드는 중…' : '만들기' }}
        </button>
      </template>
    </EvalFormDialog>

    <!-- 2026.11.23(sooyeon.choi) 추가 - 질의ID 접두어 변경 모달 -->
    <EvalFormDialog
      v-if="prefixTarget"
      title="질의ID 접두어 변경"
      title-id="prefix-title"
      icon="fa-pen"
      initial-focus="#prefix-input"
      @close="closePrefixModal"
      @submit="savePrefix"
    >
      <div class="form-row">
        <label for="prefix-input">{{ prefixTarget.name }} <span class="label-hint">예: 산안 → 산안-001 (비우면 Q)</span></label>
        <input id="prefix-input" v-model="prefixInput" maxlength="20" placeholder="Q" />
      </div>
      <ul class="merge-rules">
        <li>한글·영문·숫자·_·- 만 쓸 수 있습니다(최대 20자).</li>
        <li>문항·확정본(골드셋) 내용은 바뀌지 않고, 질의ID 앞부분만 바뀝니다.</li>
        <li>새로 내려받는 시험 데이터셋 Excel부터 적용됩니다. 이전에 받은 Excel의 질의ID는 그대로입니다.</li>
        <li>이미 만든 합본은 만들 때의 질의ID를 유지합니다. 반영하려면 합본을 다시 만들어 주세요.</li>
      </ul>
      <template #actions>
        <button type="button" class="btn-cancel" :disabled="isSavingPrefix" @click="closePrefixModal">취소</button>
        <button type="submit" class="btn-primary" :disabled="isSavingPrefix">
          <i class="fa-solid" :class="isSavingPrefix ? 'fa-spinner fa-spin' : 'fa-check'"></i>
          {{ isSavingPrefix ? '저장 중…' : '저장' }}
        </button>
      </template>
    </EvalFormDialog>

    <!-- 평가 데이터셋 삭제 확인 모달 -->
    <EvalDeleteDialog
      v-if="deleteDatasetTarget"
      title="평가 데이터셋을 삭제할까요?"
      :pending="isDeletingDataset"
      @close="closeDeleteDatasetModal"
      @confirm="confirmDeleteDataset"
    >
      <strong>'{{ deleteDatasetTarget.name }}'</strong> 데이터셋과 확정된 골드셋,<br />
      관련 평가 실행 이력이 함께 삭제됩니다.<br />
      삭제 후에는 복구할 수 없습니다.
    </EvalDeleteDialog>

    <!-- 2026.11.26 추가 - 골드셋 확정 확인 모달 -->
    <EvalFormDialog
      v-if="showFinalizeModal && selectedDataset"
      title="골드셋 확정"
      title-id="finalize-title"
      icon="fa-flag-checkered"
      @close="closeFinalizeModal"
      @submit="finalizeDataset"
    >
      <p class="finalize-summary">
        <b>{{ selectedDataset.name }}</b>의 승인·수정 문항 <b>{{ approvedCount }}건</b>을
        골드셋 <b>v{{ nextGoldsetVersion }}</b>로 확정합니다.
      </p>
      <div class="form-row">
        <label for="finalize-note">버전 메모 <span class="label-hint">선택</span></label>
        <input id="finalize-note" v-model="finalizeNote" maxlength="200" placeholder="예: 초기 30문항" />
      </div>
      <template #actions>
        <div class="finalize-feedback dialog-message dialog-action-feedback" role="status">
          <p v-if="reviewCounts.pending || reviewCounts.rejected" class="finalize-warn">
            <i class="fa-solid fa-triangle-exclamation"></i>
            <span>
              <template v-if="reviewCounts.pending">대기 <b>{{ reviewCounts.pending }}건</b></template>
              <template v-if="reviewCounts.pending && reviewCounts.rejected"> · </template>
              <template v-if="reviewCounts.rejected">반려 <b>{{ reviewCounts.rejected }}건</b></template> 제외
            </span>
          </p>
        </div>
        <button type="button" class="btn-cancel" :disabled="isFinalizing" @click="closeFinalizeModal">취소</button>
        <button type="submit" class="btn-primary" :disabled="isFinalizing || !approvedCount">
          <i class="fa-solid" :class="isFinalizing ? 'fa-spinner fa-spin' : 'fa-flag-checkered'"></i>
          {{ isFinalizing ? '확정 중…' : `${approvedCount}건 확정` }}
        </button>
      </template>
    </EvalFormDialog>

    <AppToast :message="toast.message" :type="toast.type" admin-position
      :action-label="toast.action?.label || ''" @action="runToastAction" @close="closeToast" />
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import AdminSidebar from '../components/AdminSidebar.vue';
import AppToast from '../components/AppToast.vue';
import EvalDeleteDialog from '../components/EvalDeleteDialog.vue';
import EvalFormDialog from '../components/EvalFormDialog.vue';
import { vDialogFocus } from '../utils/dialogKeydown';
import { useEvalDatasets } from '../composables/useEvalDatasets';
import { useEvalSettings } from '../composables/useEvalSettings';
import { formatFileSize } from '../utils/textFormat';

const {
  isAdmin, displayName, sidebarOpen, isLoading, loadError, toast, closeToast,
  datasets, selectedDataset, downloadingDatasetId, downloadingKind, isGenerating, generateProgress,
  displayQaItems, qaTotal, qaPage, qaTotalPages,
  statusFilter, typeFilter, undetectedOnly, undetectedCount,
  selectedQaIds, isAllSelected, isSelectingAll, toggleSelectAll, editingItem,
  approvedCount, datasetItemCount, showCreateModal, collections, createForm, goldsets, finalizeNote,
  genModels, genModelsLoading, loadGenModels,
  deleteDatasetTarget, isDeletingDataset,
  loadDatasets, loadCollections, selectDataset, downloadApprovedExcel, downloadTestsetExcel, applyFilters, goToPage, toggleExpand,
  createDataset, approveItem, rejectItem, bulkApprove, bulkReject,
  regeneratingQaId, canRegenerate, regenerateLabel, regenerateItem,
  startEdit, toggleEditTag, saveEdit, cancelEdit, dismissEditFromBackdrop, finalizeDataset, deleteDataset,
  closeDeleteDatasetModal, confirmDeleteDataset, logout,
  statusLabel, typeLabel, reviewLabel, tagLabel, behaviorLabel, formatDate,
  EXPECTED_BEHAVIOR_OPTIONS, AVAILABLE_TAGS,
  // 2026.11.20(sooyeon.choi) 수정 - 합본 데이터셋
  mergeEnabled, mergeSelection, showMergeModal, mergeName, isMerging, mergeSelectedDatasets, mergeItemTotal,
  selectedIsMerged, isMerged, mergedSources, collectionLabel, canMergeSelect, isMergeSelected,
  toggleMergeSelect, clearMergeSelection, openMergeModal, submitMerge,
  // 2026.11.23(sooyeon.choi) 추가 - 질의ID 접두어 변경
  queryIdPrefix, mergePrefixClashes, prefixTarget, prefixInput, isSavingPrefix, openPrefixModal, closePrefixModal, savePrefix,
  // 2026.11.26 추가 - 상태별 개수·토스트 동작(실행 취소)·골드셋 확정 확인
  reviewCounts, runToastAction, showFinalizeModal, isFinalizing, openFinalizeModal, closeFinalizeModal,
  // 2026.12.04(sooyeon.choi) 추가 - 질의셋 업로드
  importEnabled, importAutoFillEnabled, showImportModal, isImporting, importError, importErrors,
  importSummary, importForm,
  canImport, setImportFile, openImportModal, closeImportModal, submitImport, clearImportSummary,
  isImported, importInfo, IMPORT_COLUMN_LABELS,
} = useEvalDatasets();

// 2026.12.04(sooyeon.choi) 추가 - 파일 선택(확장자·크기는 composable에서 검사)
const importFileInput = ref(null);
const importFilePicker = ref(null);
const isImportDragging = ref(false);

const onImportFileChange = (event) => {
  const file = event.target.files?.[0];
  if (file) setImportFile(file);
  event.target.value = '';
};

const onImportDragOver = (event) => {
  const acceptsFile = !isImporting.value && event.dataTransfer.types.includes('Files');
  event.dataTransfer.dropEffect = acceptsFile ? 'copy' : 'none';
  isImportDragging.value = acceptsFile;
};

const onImportDragLeave = (event) => {
  if (!event.currentTarget.contains(event.relatedTarget)) isImportDragging.value = false;
};

const onImportFileDrop = (event) => {
  isImportDragging.value = false;
  if (isImporting.value) return;
  const files = event.dataTransfer.files;
  if (files.length > 1) {
    setImportFile(null);
    importError.value = '질의셋 파일은 한 번에 한 개만 선택할 수 있습니다.';
  } else if (files.length === 1) {
    setImportFile(files[0]);
  }
};

const removeImportFile = async () => {
  setImportFile(null);
  await nextTick();
  importFilePicker.value?.focus();
};

watch(showImportModal, () => { isImportDragging.value = false; });

// 2026.07.24(sychoi) 추가 - 평가 전용 OpenAI 키 1회 저장/재사용
const { hasOpenAIKey, keyInput, savingKey, keyError, loadKeyStatus, saveKey } = useEvalSettings();
const changingKey = ref(false);
const onSaveKey = async () => { if (await saveKey()) changingKey.value = false; };
// 2026.11.18(sooyeon.choi) 수정 - vLLM은 모델 목록을 다 불러온 뒤에만 생성 가능
// 2026.11.26 추가 - 생성 목표 건수 범위(5~200) 검증
const targetCountError = computed(() => {
  const n = Number(createForm.value.target_count);
  return Number.isInteger(n) && n >= 5 && n <= 200 ? '' : '5~200 사이의 정수를 입력하세요.';
});
const canCreateDataset = computed(() => !isGenerating.value && !targetCountError.value
  && (createForm.value.llm_backend !== 'openai' || hasOpenAIKey.value)
  && (createForm.value.llm_backend !== 'vllm' || !genModelsLoading.value));
const submitCreateDataset = () => {
  if (canCreateDataset.value) createDataset();
};

const closeMergeModal = () => {
  if (!isMerging.value) showMergeModal.value = false;
};

const openCreate = () => {
  showCreateModal.value = true;
  changingKey.value = false;
  loadCollections();
  loadKeyStatus();
  loadGenModels();
};

// 2026.11.25 추가 - 선택한 데이터셋을 URL(?dataset=ID)에 남겨 새로고침·링크 공유 시 유지
const route = useRoute();
const router = useRouter();
watch(() => selectedDataset.value?.dataset_id, (id) => {
  const current = route.query.dataset;
  if (String(id ?? '') === String(current ?? '')) return;
  router.replace({ query: { ...route.query, dataset: id ?? undefined } });
});

const goRunWithGoldset = (goldset) => {
  router.push({ path: '/admin/eval/runs', query: { goldset: goldset.goldset_id } });
};

// 2026.11.26 추가 - 생성 방식 카드(설명·예시 질문)
const GENERATION_MODES = [
  { value: 'typed', title: '유형별', icon: 'fa-solid fa-shapes',
    desc: '사실·절차·비교·멀티홉 4가지 질문 유형을 섞어 만듭니다.',
    example: '두 절차의 신고 기한은 어떻게 다른가요? (비교형)' },
  { value: 'law_article', title: '법령 조항', icon: 'fa-solid fa-scale-balanced',
    desc: '조항별로 고르게 만들고, 질문마다 근거 조항 1개를 둡니다.',
    example: '안전보건교육은 얼마나 자주 실시해야 하나요?' },
  { value: 'single_section', title: '일반 문서', icon: 'fa-solid fa-file-lines',
    desc: '문서 섹션별로 고르게 만들고, 질문마다 근거 섹션 1개를 둡니다.',
    example: '출장비 정산 때 제출할 서류는 무엇인가요?' },
];

// 2026.11.26 추가 - 목록 진척 표시
const approvalPercent = (d) => (d.item_count ? Math.round(((d.approved_count ?? 0) / d.item_count) * 100) : 0);
const rowProgress = (d) => (d.progress_total ? Math.round(((d.progress_done ?? 0) / d.progress_total) * 100) : 0);

// 2026.11.26 추가 - 행을 누르면 상세(QA 검토)로 스크롤
const detailAnchor = ref(null);
const onSelectRow = async (dataset) => {
  await selectDataset(dataset);
  await nextTick();
  detailAnchor.value?.scrollIntoView({ behavior: 'smooth', block: 'start' });
};

// 2026.11.26 추가 - 검수 상태 칩
const statusChips = computed(() => [
  { value: '', label: '전체', count: datasetItemCount.value },
  { value: 'pending', label: '검토 대기', count: reviewCounts.value.pending },
  { value: 'approved', label: '승인', count: reviewCounts.value.approved },
  { value: 'edited', label: '수정됨', count: reviewCounts.value.edited },
  { value: 'rejected', label: '반려', count: reviewCounts.value.rejected },
]);
const setStatusFilter = (value) => {
  if (statusFilter.value === value) return;
  statusFilter.value = value;
  applyFilters();
};
const nextGoldsetVersion = computed(() =>
  (goldsets.value.length ? Math.max(...goldsets.value.map((g) => Number(g.version) || 0)) : 0) + 1);

// 2026.11.26 추가 - 검수 포커스: 승인·반려 뒤 다음 검토 대기 문항으로 이동·강조 (2026.11.26 단축키는 제거)
const focusedQaId = ref(null);
const focusItem = (item) => { focusedQaId.value = item?.qa_id ?? null; };
const scrollFocusedIntoView = async () => {
  await nextTick();
  document.querySelector(`[data-qa-id="${focusedQaId.value}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
};
// 승인·반려 뒤에는 아래쪽의 다음 '검토 대기' 문항으로(없으면 바로 다음 문항으로) 넘어간다
const advanceAfterReview = (item) => {
  const list = displayQaItems.value;
  const rest = list.slice(list.findIndex((i) => i.qa_id === item.qa_id) + 1);
  const next = rest.find((i) => i.review_status === 'pending') || rest[0];
  if (!next) return;
  focusItem(next);
  scrollFocusedIntoView();
};
const onApprove = async (item) => {
  focusItem(item);
  if (await approveItem(item)) advanceAfterReview(item);
};
const onReject = async (item) => {
  focusItem(item);
  if (await rejectItem(item)) advanceAfterReview(item);
};
onMounted(async () => {
  await loadDatasets();
  const queryId = Number(route.query.dataset);
  if (!queryId || selectedDataset.value?.dataset_id === queryId) return;
  const target = datasets.value.find((d) => d.dataset_id === queryId);
  if (target) await selectDataset(target);
});
</script>

<style scoped src="../styles/evalAdmin.css"></style>
<style scoped src="../styles/evalDialog.css"></style>
<style scoped src="../styles/evalDatasetDialog.css"></style>
<style scoped src="../styles/evalDialogActions.css"></style>

<style scoped>
/* 2026.11.25 수정 - 레이아웃·카드·버튼·표 공통 규칙은 styles/evalAdmin.css로 이동. 아래는 이 화면 전용 */
.admin-content { --evaluation-overview-card-height: clamp(390px, 45vh, 460px); }

.card-title .refresh-btn { margin-left: auto; }
.card-header { display: flex; justify-content: space-between; align-items: center; gap: 1rem; margin-bottom: 0.9rem; }
.counts { font-size: 0.82rem; color: #64748b; }
.counts b { color: #0f172a; }
.warn-inline { color: #b45309; }
/* 2026.11.20(sooyeon.choi) 수정 - 합본 데이터셋 */
.merge-bar { display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap; background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 8px; padding: 0.5rem 0.75rem; margin-bottom: 0.6rem; font-size: 0.82rem; color: #1e3a8a; }
.merge-sum { color: #475569; }
.merge-spacer { flex: 1; }
.merge-hint { color: #64748b; font-size: 0.78rem; margin: 0 0 0.5rem; }
.btn-merge { background: #7c3aed; border: 1px solid #7c3aed; color: #fff; border-radius: 6px; padding: 0.4rem 0.75rem; font-size: 0.78rem; cursor: pointer; display: inline-flex; gap: 5px; align-items: center; }
.btn-merge:disabled { opacity: 0.45; cursor: not-allowed; }
.merged-note { background: #f5f3ff; border: 1px dashed #a78bfa; color: #4c1d95; border-radius: 8px; padding: 0.6rem 0.8rem; margin: 0.6rem 0; font-size: 0.8rem; line-height: 1.6; }
.merge-list { max-block-size: min(10rem, 28dvh); margin: 0.2rem 0 0; padding-left: 1.2rem; font-size: 0.85rem; line-height: 1.7; color: #334155; }
.merge-warnings { max-block-size: min(9rem, 25dvh); }
.merge-rules { margin: 0.4rem 0 0; padding-left: 1.1rem; font-size: 0.78rem; line-height: 1.7; color: #64748b; }
/* 2026.11.23(sooyeon.choi) 추가 - 질의ID 접두어 */
.prefix-code { background: #f1f5f9; border: 1px solid #e2e8f0; border-radius: 4px; padding: 0 0.35rem; font-size: 0.78rem; color: #0f172a; }
.prefix-muted { color: #94a3b8; font-size: 0.75rem; }
.btn-prefix-edit { background: none; border: none; color: #64748b; cursor: pointer; padding: 0 0.25rem; font-size: 0.72rem; }
.btn-prefix-edit:hover:not(:disabled) { color: #2563eb; }
.btn-prefix-edit:disabled { opacity: 0.4; cursor: not-allowed; }
.prefix-clash { margin: 0.5rem 0 0; padding: 0.45rem 0.6rem; background: #fef2f2; border: 1px solid #fecaca; border-radius: 6px; color: #b91c1c; font-size: 0.78rem; line-height: 1.6; }
.label-hint { font-weight: 400; color: #94a3b8; font-size: 0.72rem; margin-left: 4px; }
/* 2026.07.24(sychoi) 추가 - OpenAI 키 저장 UI */
.key-saved { display: flex; align-items: center; gap: 10px; font-size: 0.82rem; color: #15803d; }
.key-saved i { margin-right: 2px; }
.key-edit { display: flex; align-items: center; gap: 8px; }
.key-edit input { flex: 1; min-width: 0; }
.link-btn { background: none; border: none; color: #2563eb; font-size: 0.78rem; cursor: pointer; padding: 0; }
.key-error { color: #b91c1c; font-size: 0.75rem; }

/* 미선택 상태 안내 (데이터셋 목록 제목 바로 아래 한 줄) */
.list-guide { display: flex; align-items: center; gap: 6px; margin-top: 0.5rem;
  font-size: 0.82rem; color: #64748b; }
.list-guide i { color: #94a3b8; }
/* 안내 문구가 있을 때 아래 표와의 간격 확보 */
.list-guide + .dataset-table-scroll { margin-top: 1.7rem; }

.data-table { margin-top: 0.9rem; }
.data-table tbody tr { cursor: pointer; }
.data-table tbody tr:hover { background: #f8fafc; }
.data-table tbody tr.selected { background: #eff6ff; }
.dataset-list-card { height: var(--evaluation-overview-card-height); min-height: var(--evaluation-overview-card-height);
  box-sizing: border-box; display: flex; flex-direction: column; flex-shrink: 0; }
.dataset-table-scroll { flex: 1; min-height: 0; margin-top: 0.9rem;
  overflow: auto; border: 1px solid #e2e8f0; border-radius: 8px; }
.dataset-table-scroll:focus-visible { outline: 2px solid #60a5fa; outline-offset: 2px; }
.dataset-table-scroll .data-table { min-width: 900px; margin-top: 0; }
.dataset-table-scroll .data-table thead th { position: sticky; top: 0; z-index: 1; background: #fff; }

.filter-row { display: flex; gap: 0.5rem; align-items: center; flex-wrap: wrap; margin-bottom: 0.9rem; }
.filter-row .spacer { flex: 1; }
.chk { font-size: 0.8rem; color: #475569; display: inline-flex; align-items: center; gap: 5px; cursor: pointer; }

.qa-list { display: flex; flex-direction: column; gap: 0.6rem; }
.qa-item { border: 1px solid #e2e8f0; border-radius: 10px; padding: 0.85rem 1rem; }
.qa-item.approved { border-left: 3px solid #22c55e; }
.qa-item.rejected { border-left: 3px solid #ef4444; opacity: 0.7; }
.qa-item.edited { border-left: 3px solid #3b82f6; }
.qa-row { display: flex; gap: 0.75rem; align-items: flex-start; }
.qa-body { flex: 1; min-width: 0; cursor: pointer; }
.qa-meta { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; margin-bottom: 5px; }
.qa-question { font-weight: 600; font-size: 0.88rem; }
.qa-answer { font-size: 0.82rem; color: #475569; margin-top: 3px; }
.qa-actions { display: flex; gap: 2px; flex-shrink: 0; }
.qa-source { margin-top: 0.7rem; padding-top: 0.7rem; border-top: 1px dashed #e2e8f0; }
.source-meta { font-size: 0.76rem; color: #64748b; margin-bottom: 0.5rem; }
.chunk-text { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.6rem 0.7rem;
  font-size: 0.76rem; white-space: pre-wrap; word-break: break-word; margin-bottom: 0.4rem; max-height: 220px; overflow-y: auto; }

/* 배지는 좁아져도 세로로 쪼개지지 않도록 */
.qa-meta > span { white-space: nowrap; }
.type-badge { font-size: 0.7rem; background: #e0e7ff; color: #4338ca; padding: 2px 7px; border-radius: 8px; }
.status-badge.generating { background: #dbeafe; color: #1d4ed8; }
.status-badge.review, .status-badge.pending { background: #fef9c3; color: #a16207; }
.status-badge.finalized, .status-badge.approved, .status-badge.edited { background: #dcfce7; color: #15803d; }
.status-badge.failed, .status-badge.rejected { background: #fee2e2; color: #b91c1c; }
.warn-badge { font-size: 0.7rem; background: #fef3c7; color: #b45309; padding: 2px 7px; border-radius: 8px; }
.rank-badge { font-size: 0.7rem; background: #f1f5f9; color: #64748b; padding: 2px 7px; border-radius: 8px; }
.behavior-badge { font-size: 0.7rem; background: #fae8ff; color: #a21caf; padding: 2px 7px; border-radius: 8px; }
.tag { font-size: 0.68rem; background: #ecfeff; color: #0e7490; padding: 2px 6px; border-radius: 8px; }

/* 2026.11.26 추가 - 검토 카드 상단(개수 + 골드셋 확정), 상태 칩, 포커스, 단축키 안내, 확정 확인 */
.card-header-actions { display: flex; align-items: center; gap: 0.9rem; flex-wrap: wrap; justify-content: flex-end; }
.status-chips { display: flex; flex-wrap: wrap; gap: 0.4rem; margin-bottom: 0.7rem; }
.status-chip { display: inline-flex; align-items: center; gap: 6px; background: #fff; border: 1px solid #cbd5e1; border-radius: 999px;
  padding: 0.3rem 0.8rem; font-size: 0.78rem; color: #475569; cursor: pointer; }
.status-chip b { font-weight: 700; color: #0f172a; }
.status-chip:hover { background: #f8fafc; }
.status-chip.on { background: #eff6ff; border-color: #60a5fa; color: #1d4ed8; }
.status-chip.on b { color: #1d4ed8; }
.status-chip.pending b { color: #a16207; }
.status-chip.rejected b { color: #b91c1c; }
.qa-item.focused { box-shadow: 0 0 0 2px #93c5fd; border-color: #60a5fa; }
/* 2026.11.26 추가 - 목록 진척 막대·관리 열·상세 위치·생성 방식 카드 */
.qa-progress-cell { display: flex; align-items: center; gap: 0.5rem; justify-content: center; }
.qa-progress { width: 72px; height: 6px; background: #e2e8f0; border-radius: 3px; overflow: hidden; flex-shrink: 0; }
.qa-progress-fill { height: 100%; background: #22c55e; }
.qa-progress-text { font-size: 0.78rem; color: #475569; white-space: nowrap; min-width: 52px; text-align: left; }
.row-actions { display: flex; gap: 6px; justify-content: center; }
.row-actions .btn-download-excel { margin: 0; }
.detail-anchor { scroll-margin-top: 0.5rem; height: 0; margin-bottom: -1.25rem; }
.mode-cards { display: grid; gap: 0.5rem; }
.mode-card { position: relative; display: flex; flex-direction: column; gap: 2px; border: 1px solid #cbd5e1; border-radius: 10px; padding: 0.6rem 0.75rem; cursor: pointer; }
.mode-card:hover { background: #f8fafc; }
.mode-card.on { border-color: #60a5fa; background: #eff6ff; box-shadow: 0 0 0 1px #60a5fa; }
.mode-card input { position: absolute; opacity: 0; pointer-events: none; }
.mode-card:focus-within { outline: 2px solid #93c5fd; outline-offset: 1px; }
.mode-title { font-size: 0.85rem; font-weight: 700; color: #0f172a; display: inline-flex; align-items: center; gap: 6px; }
.mode-title i { color: #2563eb; width: 16px; }
.mode-desc { font-size: 0.76rem; color: #475569; }
.mode-example { font-size: 0.72rem; color: #94a3b8; }
.finalize-summary { font-size: 0.88rem; line-height: 1.6; color: #334155; margin-bottom: 0.75rem; }
.finalize-warn { display: flex; gap: 0.4rem; align-items: flex-start; margin: 0; color: #92400e; }
.finalize-warn i { margin-top: 3px; }
.field-error { --dialog-message-lines: 1; color: #b91c1c; font-size: 0.75rem; }
.key-feedback { --dialog-message-lines: 2; font-size: 0.75rem; }
.finalize-feedback { align-self: center; font-size: 0.8rem; }
@media (max-width: 480px) {
  .finalize-feedback { font-size: 0.75rem; }
  .finalize-warn i { display: none; }
}
@media (max-width: 360px) {
  .finalize-feedback { --dialog-message-lines: 3; }
}
.create-dataset-dialog :deep(.modal) { width: min(560px, calc(100vw - 32px)); }
.qa-edit-overlay textarea { resize: none; }
:deep(.modal-body input.invalid) { border-color: #f87171; }

/* 2026.12.04(sooyeon.choi) 추가 - 헤더 버튼 2개(질의셋 업로드·테스트셋 생성) 간격과 높이 통일.
   .header-actions에 스타일이 없어 버튼이 서로 붙어 있었다 */
/* align-items: stretch - 패딩·테두리가 달라도 두 버튼 높이가 항상 같아진다 */
.header-actions { display: flex; align-items: stretch; justify-content: flex-end; gap: 10px; flex-wrap: wrap; }
.header-actions > button { min-height: 38px; box-sizing: border-box; }
/* 질의 로그 화면(UserPermissionsView)의 [엑셀 다운로드]와 같은 테두리 버튼 */
.header-actions .btn-outline {
  display: inline-flex; align-items: center; justify-content: center; gap: 7px;
  padding: 8px 13px; border: 1px solid #cbd5e1; border-radius: 8px;
  background: #fff; color: #334155; font-size: 13px; font-weight: 600;
  white-space: nowrap; cursor: pointer;
}
.header-actions .btn-outline:hover:not(:disabled) { background: #f8fafc; }
.header-actions .btn-outline i { color: #64748b; }

/* 2026.12.04(sooyeon.choi) 추가 - 질의셋 업로드(모달·결과 요약) */
.import-dataset-dialog :deep(.modal) {
  width: min(600px, calc(100vw - 32px));
  border-radius: 18px;
}
.import-dataset-dialog :deep(.modal-head h3) { font-size: 1.15rem; color: #0f172a; gap: 12px; }
.import-dataset-dialog :deep(.modal-head h3 i) {
  display: grid; place-items: center; width: 40px; height: 40px;
  border-radius: 12px; background: #eff6ff; font-size: 1.05rem;
}
.import-dataset-dialog :deep(.modal-body) { padding-top: 0.5rem; padding-bottom: 1.25rem; }
.import-dataset-dialog :deep(.modal-actions) {
  border-top: 1px solid #e2e8f0; background: #f8fafc; padding-top: 0.85rem; padding-bottom: 0.85rem;
}
.import-dataset-dialog .btn-primary,
.import-dataset-dialog .btn-cancel { min-height: 40px; font-weight: 600; justify-content: center; }
.import-dataset-dialog .btn-primary:hover:not(:disabled) { background: #1d4ed8; }
.import-dataset-dialog .btn-cancel:hover:not(:disabled) { background: #f1f5f9; }
.import-dataset-dialog .btn-cancel:disabled { opacity: 0.55; cursor: not-allowed; }
.import-intro { margin: 0 0 1.1rem; color: #64748b; font-size: 0.84rem; line-height: 1.5; }
.import-required { color: #dc2626; }
.import-dropzone {
  display: flex; align-items: center; min-width: 0;
  border: 1.5px dashed #b8c9e2; border-radius: 12px; background: #f8faff;
  transition: background 0.15s, border-color 0.15s;
}
.import-dropzone:hover:not(.is-disabled),
.import-dropzone.is-dragging { border-color: #2563eb; background: #eff6ff; }
.import-dropzone.is-dragging { outline: 2px solid #bfdbfe; }
.import-dropzone.has-file { border-style: solid; border-color: #bbdfd0; background: #f4fbf7; }
.import-dropzone.has-error { border-color: #fca5a5; }
.import-file-picker {
  display: flex; flex: 1; align-items: center; flex-direction: column; gap: 7px;
  min-width: 0; padding: 18px 12px; border: 0; border-radius: 11px;
  background: transparent; color: #334155; cursor: pointer; font: inherit; text-align: center;
}
.import-file-picker:disabled, .import-file-remove:disabled { cursor: not-allowed; opacity: 0.6; }
.import-file-picker:focus-visible, .import-file-remove:focus-visible,
.import-guide summary:focus-visible, .import-autofill .import-switch:focus-visible {
  outline: 2px solid #2563eb; outline-offset: 2px;
}
.import-file-icon {
  display: grid; place-items: center; width: 44px; height: 44px; flex-shrink: 0;
  background: #e0edff; border-radius: 12px; color: #2563eb; font-size: 1.25rem;
}
.import-drop-title { font-size: 0.88rem; font-weight: 600; }
.import-file-hint, .import-field-hint { font-size: 0.75rem; line-height: 1.5; color: #64748b; }
.import-browse {
  display: inline-flex; justify-content: center; align-items: center; gap: 7px;
  padding: 8px 15px; margin-top: 3px; border: 1px solid #b7cdf3; border-radius: 8px;
  background: #fff; color: #1d4ed8; font-size: 0.8rem; font-weight: 600;
}
.import-dropzone:hover:not(.is-disabled) .import-browse { background: #2563eb; border-color: #2563eb; color: white; }
.has-file .import-file-picker { flex-direction: row; gap: 12px; text-align: left; padding: 13px 12px; }
.import-file-icon.selected { background: #dcfce7; color: #15803d; }
.import-file-meta { display: flex; flex: 1; flex-direction: column; gap: 4px; min-width: 0; }
.import-file-meta strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 0.85rem; color: #0f172a; }
.import-file-meta span { font-size: 0.75rem; color: #15803d; }
.import-replace { flex-shrink: 0; font-size: 0.78rem; color: #1d4ed8; font-weight: 600; }
.import-file-remove {
  display: grid; place-items: center; width: 36px; height: 36px; flex-shrink: 0;
  margin-right: 8px; border: 0; border-radius: 8px; background: transparent; color: #64748b; cursor: pointer;
}
.import-file-remove:hover:not(:disabled) { background: #fee2e2; color: #b91c1c; }
.import-guide {
  margin: 0 0 1.1rem; padding: 0; border: 1px solid #e2e8f0; border-radius: 10px; color: #475569;
  background: #fff; font-size: 0.78rem; line-height: 1.6;
}
.import-guide summary {
  display: flex; align-items: center; gap: 8px; padding: 9px 12px;
  cursor: pointer; font-weight: 600; list-style: none; border-radius: 9px;
}
.import-guide summary::-webkit-details-marker { display: none; }
.import-guide summary i { color: #64748b; }
.import-guide summary span { margin-left: auto; font-size: 0.72rem; color: #64748b; font-weight: 400; }
.import-guide summary::after {
  content: ''; width: 7px; height: 7px; flex-shrink: 0; margin: 0 3px 3px 2px;
  border-right: 1.5px solid #64748b; border-bottom: 1.5px solid #64748b; transform: rotate(45deg);
}
.import-guide[open] summary::after { transform: rotate(225deg); margin-bottom: -3px; }
.import-guide-content { padding: 10px 12px; border-top: 1px solid #e2e8f0; }
.import-guide-content p { margin: 0; }
.import-guide-content p + p { margin-top: 6px; }
.import-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.import-fields .form-row { min-width: 0; }
.import-dataset-dialog :deep(.modal-body .form-row label) { color: #334155; font-weight: 600; }
.import-dataset-dialog :deep(.modal-body input:not([type="file"]):not([type="checkbox"])),
.import-dataset-dialog :deep(.modal-body select) { min-height: 42px; border-color: #cbd5e1; background: #fff; color: #0f172a; }
.import-dataset-dialog :deep(.modal-body input:focus-visible),
.import-dataset-dialog :deep(.modal-body select:focus-visible) { outline: 2px solid #bfdbfe; border-color: #2563eb; }
.import-dataset-dialog :deep(.modal-body input:disabled),
.import-dataset-dialog :deep(.modal-body select:disabled) { opacity: 0.65; cursor: not-allowed; }
.import-autofill {
  margin: 0.35rem 0 0; padding: 12px 14px; border: 1px solid #e2e8f0;
  background: #f8fafc; border-radius: 12px;
}
.import-autofill.enabled { background: #f6f9ff; border-color: #c7d9f7; }
.import-autofill-label { display: flex; align-items: center; gap: 9px; cursor: pointer; color: #334155; font-size: 0.86rem; }
.import-autofill-icon {
  display: grid; place-items: center; width: 29px; height: 29px; flex-shrink: 0;
  border-radius: 8px; background: #e2e8f0; color: #64748b;
}
.import-autofill.enabled .import-autofill-icon { background: #dbeafe; color: #2563eb; }
.import-autofill-label strong { flex: 1; }
.import-autofill input.import-switch {
  appearance: none; position: relative; width: 38px; height: 22px; margin: 0; padding: 0;
  border: 0; border-radius: 999px; background: #94a3b8; cursor: pointer; flex-shrink: 0;
  transition: background 0.15s;
}
.import-autofill input.import-switch::before {
  content: ''; position: absolute; width: 16px; height: 16px; top: 3px; left: 3px;
  border-radius: 50%; background: #fff; box-shadow: 0 1px 3px #0002; transition: transform 0.15s;
}
.import-autofill input.import-switch:checked { background: #2563eb; }
.import-autofill input.import-switch:checked::before { transform: translateX(16px); }
.import-autofill-hint { margin-top: 8px; font-size: 0.78rem; line-height: 1.65; color: #475569; }
.import-autofill-hint p { margin: 0; }
.import-autofill-hint .import-review-note { margin-top: 7px; color: #1e40af; font-size: 0.75rem; }
.import-autofill + .form-row { margin-top: 0.8rem; }
.import-error-list { max-height: 150px; border: 1px solid #fecaca; border-radius: 9px; background: #fff; }
.import-feedback {
  display: flex; align-items: baseline; gap: 7px; padding: 8px 10px; margin: 4px 0 0;
  border: 1px solid #fecaca; border-radius: 8px; background: #fef2f2; font-size: 0.78rem; color: #b91c1c;
}
@media (max-width: 520px) {
  .import-fields { grid-template-columns: 1fr; gap: 0; }
  .import-guide summary { gap: 5px; flex-wrap: wrap; }
  .import-guide summary span { flex: 1; text-align: right; }
  .has-file .import-file-picker { gap: 8px; }
  .import-dataset-dialog .btn-primary, .import-dataset-dialog .btn-cancel { flex: 1; }
}
.import-error-list table { font-size: 0.78rem; }
.import-summary-card .import-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 10px; margin: 0.4rem 0 0.9rem; }
.import-stat { border: 1px solid #e2e8f0; border-radius: 12px; padding: 0.7rem 0.8rem; background: #f8fafc; }
.import-stat b { display: block; font-size: 1.4rem; font-weight: 700; color: #0f172a; line-height: 1.2; }
.import-stat span { font-size: 0.78rem; color: #475569; }
.import-stat small { display: block; color: #94a3b8; font-size: 0.7rem; }
.import-stat.ok { border-color: #bbf7d0; background: #f0fdf4; }
.import-stat.ok b { color: #15803d; }
.import-stat.warn { border-color: #fde68a; background: #fffbeb; }
.import-stat.warn b { color: #b45309; }
.import-stat.bad { border-color: #fecaca; background: #fef2f2; }
.import-stat.bad b { color: #b91c1c; }
.import-note { font-size: 0.8rem; color: #475569; margin: 0.2rem 0 0.6rem; }
.import-note.warn { color: #b45309; }
.import-tables { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; margin-top: 0.6rem; }
.import-table h4 { font-size: 0.82rem; color: #334155; margin: 0 0 6px; }
.import-table table { font-size: 0.78rem; }
.import-table td.muted { color: #94a3b8; }
.imported-badge { display: inline-block; margin-left: 6px; padding: 1px 7px; border-radius: 999px;
  background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; font-size: 0.68rem; font-weight: 600; }

.icon-btn { background: none; border: 1px solid transparent; border-radius: 6px; width: 28px; height: 28px; cursor: pointer; color: #64748b; }
.icon-btn.approve:hover { color: #15803d; background: #dcfce7; }
.icon-btn.edit:hover { color: #1d4ed8; background: #dbeafe; }
.icon-btn.reject:hover { color: #b91c1c; background: #fee2e2; }

input, select, textarea { padding: 0.5rem 0.6rem; border: 1px solid #cbd5e1; border-radius: 8px;
  font-size: 0.85rem; box-sizing: border-box; font-family: inherit; }
input[type="checkbox"] { width: auto; padding: 0; border: none; flex-shrink: 0; margin-top: 3px; }
.filter-row select { min-width: 130px; }

.modal.wide { width: min(620px, 94vw); }
:deep(.modal-body .form-row) { display: flex; flex-direction: column; gap: 4px; margin-bottom: 1rem; }
:deep(.modal-body .form-row label) { font-size: 0.8rem; color: #475569; font-weight: 500; }
:deep(.modal-body input), :deep(.modal-body select), :deep(.modal-body textarea) { width: 100%; padding: 0.6rem 0.7rem; border-radius: 10px; }
:deep(.modal-body input[type="checkbox"]) { width: auto; }
.import-dataset-dialog .form-row { margin-bottom: 0.8rem; gap: 6px; }
.import-dataset-dialog .form-row:last-child { margin-bottom: 0; }
.tag-picker { display: flex; flex-wrap: wrap; gap: 0.4rem; }
.tag-chip { font-size: 0.76rem; border: 1px solid #cbd5e1; border-radius: 14px; padding: 4px 11px; cursor: pointer; color: #64748b; }
.tag-chip.on { background: #ecfeff; border-color: #67e8f9; color: #0e7490; }
.tag-chip input { display: none; }

/* 2026.11.02(woojin.jung) 수정 - 반응형(태블릿/모바일) 대응 */
@media (max-width: 1024px) {
  .dataset-table-scroll .data-table td.center { white-space: nowrap; }
  .modal.wide { width: min(620px, calc(100vw - 32px)); }
}
@media (max-width: 768px) {
  .admin-header { flex-wrap: wrap; }
  .header-left { min-width: 0; flex: 1 1 auto; }
  .card-header { flex-wrap: wrap; gap: 0.4rem 1rem; }
  .card-header .card-title { min-width: 0; overflow-wrap: anywhere; }
  .filter-row select { flex: 1 1 130px; }
  .filter-row .spacer { flex-basis: 100%; height: 0; }
  .qa-row { flex-wrap: wrap; }
  .qa-actions { width: 100%; justify-content: flex-end; }
  .icon-btn { width: 40px; height: 40px; }
  .card-header-actions { width: 100%; justify-content: space-between; }
  .key-edit { flex-wrap: wrap; }
}
/* 2026.11.26 추가 - 반응형 보완: 휴대폰은 목록·골드셋 표를 카드로, 상태 칩·확정 버튼 터치 영역 확대 */
@media (max-width: 768px) {
  .dataset-table-scroll .data-table { min-width: 0; }
  .dataset-table-scroll { border: 0; border-radius: 0; }
  .dataset-table-scroll .data-table tbody tr { border: 1px solid #e2e8f0; border-radius: 10px; margin-bottom: 0.5rem; }
  .dataset-table-scroll .data-table tbody tr.selected { border-color: #93c5fd; }
  .dataset-table-scroll .data-table.stack-table td.strong, .dataset-table-scroll .data-table.stack-table td.strong + td { min-width: 0; }
  .qa-progress-cell { justify-content: flex-start; }
  .row-actions { justify-content: flex-start; }
  .goldset-table td.stack-full .btn-secondary { width: 100%; justify-content: center; }
  .status-chip { min-height: 36px; }
  .card-header-actions .btn-primary { flex: 1 1 auto; justify-content: center; }
  .merge-bar .btn-secondary, .merge-bar .btn-merge { flex: 1 1 auto; justify-content: center; min-height: 40px; }
}
@media (max-width: 480px) {
  .header-actions .btn-primary, .header-actions .btn-outline { padding: 0.55rem 0.75rem; }
  .filter-row .btn-secondary { flex: 1 1 auto; justify-content: center; min-height: 36px; }
}
/* 2026.11.23(woojin.jung) 수정 - 반응형 점검 보완 */
@media (max-width: 1280px) {
  .dataset-table-scroll .data-table td.center { white-space: nowrap; }
  .dataset-table-scroll .data-table td.strong { min-width: 140px; }
  .dataset-table-scroll .data-table td.strong + td { min-width: 160px; }
}
@media (max-width: 768px), (max-height: 500px) {
  .dataset-list-card { height: auto; min-height: 0; }
  .dataset-table-scroll { flex: none; max-height: max(240px, 55dvh); }
}
</style>
