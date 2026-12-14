<template>
  <!-- 2026.12.03(woojin.jung) 추가 - 질의 로그 · 피드백 보기 · 엑셀 다운로드 (docs/admin_UI-질의로그_피드백_20261203.html)
       관리자는 전체 부서, 부서 운영관리자는 자기 부서 고정(서버가 범위를 강제). 피드백 보기는 피드백 필터로 본다. -->
  <div class="admin-layout">
    <AdminSidebar :isOpen="sidebarOpen" activePage="query-logs" :isAdmin="isAdmin" :displayName="displayName" @close="sidebarOpen = false" @logout="logout" />

    <main class="admin-main">
      <PageHeader
        title="질의 로그"
        :description="isAdmin ? '전체 사용자의 질의 · 답변 · 피드백을 조회하고 엑셀로 내려받습니다.' : `${scopeName} 사용자의 질의 · 답변 · 피드백을 조회하고 엑셀로 내려받습니다.`"
        @openSidebar="sidebarOpen = true"
      >
        <template #actions>
          <div class="header-actions">
            <button class="btn btn-outline" type="button" :disabled="loading || total === 0 || !!dateError" @click="showDownloadConfirm = true">
              <i class="fa-solid fa-file-excel"></i>
              엑셀 다운로드
            </button>
            <button class="icon-button" type="button" aria-label="새로고침" :disabled="loading" @click="refresh">
              <i class="fa-solid fa-rotate-right" :class="{ spin: loading }"></i>
            </button>
          </div>
        </template>
      </PageHeader>

      <section class="admin-content">
        <div v-if="loadError" class="notice error">
          <i class="fa-solid fa-circle-exclamation"></i>
          {{ loadError }}
        </div>

        <section class="card">
          <!-- 요약: 피드백 필터를 뺀 같은 조건 기준 -->
          <div class="dept-head">
            <div class="dept-head-top">
              <h3>
                <i class="fa-solid" :class="isAdmin && !departmentId ? 'fa-layer-group' : 'fa-building'"></i>
                {{ scopeName }}
                <small>{{ formatDate(startDate) }} ~ {{ formatDate(endDate) }}</small>
              </h3>
            </div>
            <div class="dept-facts">
              <div class="dept-fact">
                <span>질의</span><strong>{{ summary.total.toLocaleString('ko-KR') }}건</strong>
                <small> · 사용자 {{ summary.users.toLocaleString('ko-KR') }}명</small>
              </div>
              <div class="dept-fact">
                <span>피드백</span><strong>{{ summary.responded.toLocaleString('ko-KR') }}건</strong>
                <small> · 응답률 {{ responseRate }}</small>
              </div>
              <div class="dept-fact">
                <span>좋아요 / 별로에요</span>
                <strong><span class="fb-like-text">{{ summary.likes.toLocaleString('ko-KR') }}</span> / <span class="fb-dislike-text">{{ summary.dislikes.toLocaleString('ko-KR') }}</span></strong>
              </div>
              <div class="dept-fact">
                <span>의견 남김</span><strong>{{ summary.comments.toLocaleString('ko-KR') }}건</strong>
              </div>
            </div>
          </div>

          <!-- 조회 조건 -->
          <div class="log-filters">
            <div class="date-range">
              <input v-model="startDate" class="input" type="date" :max="endDate" aria-label="시작일" @input="onDateInput" />
              <span>~</span>
              <input v-model="endDate" class="input" type="date" :min="startDate" aria-label="종료일" @input="onDateInput" />
            </div>
            <div class="quick-range" role="group" aria-label="빠른 기간 선택">
              <button v-for="range in QUICK_RANGES" :key="range.days" type="button" :class="{ on: quickRange === range.days }" @click="setQuickRange(range.days)">
                {{ range.label }}
              </button>
            </div>
            <select v-if="isAdmin" v-model="departmentId" class="select" aria-label="부서">
              <option value="">모든 부서</option>
              <option v-for="department in departments" :key="department.id" :value="department.id">{{ department.name }}</option>
            </select>
            <span v-else class="fixed-dept" title="소속 부서의 질의만 볼 수 있습니다."><i class="fa-solid fa-building"></i> {{ scopeName }} <i class="fa-solid fa-lock"></i></span>
            <select v-model="collectionId" class="select" aria-label="대화 주제">
              <option value="">모든 대화 주제</option>
              <option v-for="collection in collections" :key="collection.id" :value="collection.id">{{ collection.name }}</option>
            </select>
            <select v-model="feedback" class="select" aria-label="피드백">
              <option value="">모든 피드백</option>
              <option value="like">좋아요</option>
              <option value="dislike">별로에요</option>
              <option value="comment">의견 있음</option>
              <option value="none">피드백 없음</option>
            </select>
            <input v-model="search" class="input search" type="search" placeholder="아이디 · 이름 · 질의 내용 검색" aria-label="검색" />
          </div>
          <div v-if="dateError" class="notice error date-error"><i class="fa-solid fa-circle-exclamation"></i> {{ dateError }}</div>

          <div v-if="!loading && items.length === 0" class="empty-state">
            <i class="fa-regular fa-folder-open"></i>
            조건에 맞는 질의가 없습니다. 기간을 넓히거나 필터를 바꿔 보세요.
          </div>
          <div v-else class="table-wrap">
            <table class="log-table">
              <thead>
                <tr>
                  <th>질의 일시</th>
                  <th>사용자</th>
                  <th v-if="isAdmin">부서</th>
                  <th>대화 주제</th>
                  <th>질의 · 답변</th>
                  <th>처리결과</th>
                  <th>피드백</th>
                  <th>관리</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(item, index) in items" :key="item.log_id" :class="{ 'row-dislike': item.feedback === 'dislike' }">
                  <td data-label="질의 일시">
                    <div class="log-time">{{ formatDate(item.created_at) }}<small>{{ formatTime(item.created_at) }}</small></div>
                  </td>
                  <td data-label="사용자">
                    <div>
                      <div class="user-name">{{ item.user_name || item.user_id }}</div>
                      <div v-if="item.user_name" class="user-id">{{ item.user_id }}</div>
                    </div>
                  </td>
                  <td v-if="isAdmin" data-label="부서">
                    <span v-if="item.department_name" class="department"><i class="fa-solid fa-building"></i> {{ item.department_name }}</span>
                    <span v-else class="department empty">미지정</span>
                  </td>
                  <td data-label="대화 주제"><span class="topic-badge">{{ item.collection_name || '-' }}</span></td>
                  <td class="qa-cell" data-label="질의 · 답변">
                    <div>
                      <div class="qa-q" :title="item.query_text">{{ item.query_text }}</div>
                      <div v-if="item.answer_text" class="qa-a">{{ item.answer_text }}</div>
                    </div>
                  </td>
                  <td data-label="처리결과"><span class="outcome" :class="outcomeTone(item.outcome_code)">{{ item.outcome_label }}</span></td>
                  <td data-label="피드백">
                    <div v-if="item.feedback">
                      <span class="fb" :class="item.feedback">
                        <i class="fa-solid" :class="item.feedback === 'like' ? 'fa-thumbs-up' : 'fa-thumbs-down'"></i>
                        {{ item.feedback === 'like' ? '좋아요' : '별로에요' }}
                      </span>
                      <div v-if="item.feedback_reasons.length" class="reason-chips">
                        <span v-for="code in item.feedback_reasons" :key="code" class="reason-chip">{{ reasonLabel(item, code) }}</span>
                      </div>
                      <div v-if="item.feedback_comment" class="fb-comment" :title="item.feedback_comment"><span class="fb-comment-label">의견:</span> {{ item.feedback_comment }}</div>
                    </div>
                    <span v-else class="fb none">—</span>
                  </td>
                  <td class="td-actions">
                    <div class="row-actions">
                      <button class="table-btn primary" type="button" @click="openDetail(index)">상세</button>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div v-if="total > 0" class="log-foot">
            <span>총 {{ total.toLocaleString('ko-KR') }}건 · 20건씩</span>
            <div v-if="totalPages > 1" class="pager">
              <button type="button" :disabled="page <= 1 || loading" @click="goToPage(page - 1)">이전</button>
              <template v-for="(p, i) in pageButtons" :key="p === null ? `gap-${i}` : p">
                <span v-if="p === null" class="gap">…</span>
                <button v-else type="button" :class="{ on: p === page }" :disabled="loading" @click="goToPage(p)">{{ p }}</button>
              </template>
              <button type="button" :disabled="page >= totalPages || loading" @click="goToPage(page + 1)">다음</button>
            </div>
          </div>
        </section>
      </section>
    </main>

    <!-- 상세 모달 -->
    <AdminDialog
      v-if="detailItem"
      labelled-by="log-detail-title"
      ref="detailDialogRef"
      class="log-detail"
      style="--admin-dialog-width: 760px; --admin-dialog-body-size: clamp(14rem, 55dvh, 29rem)"
      close-on-backdrop
      @close="closeDetail"
    >
      <template #heading>
        <div>
          <h2 id="log-detail-title">질의 상세</h2>
          <p>{{ formatDateTime(detailItem.created_at) }} · log #{{ detailItem.log_id }}</p>
        </div>
      </template>
      <dl class="detail-meta">
        <div><dt>사용자</dt><dd>{{ detailItem.user_name ? `${detailItem.user_name} (${detailItem.user_id})` : detailItem.user_id }}</dd></div>
        <div><dt>부서</dt><dd>{{ detailItem.department_name || '미지정' }}</dd></div>
        <div><dt>대화 주제</dt><dd>{{ detailItem.collection_name || '-' }}</dd></div>
        <div><dt>처리결과</dt><dd><span class="outcome" :class="outcomeTone(detailItem.outcome_code)">{{ detailItem.outcome_label }}</span></dd></div>
        <div><dt>응답시간</dt><dd>{{ detailItem.response_time_s != null ? `${detailItem.response_time_s.toFixed(1)}초` : '-' }}</dd></div>
        <div><dt>모델</dt><dd>{{ detailItem.model_id || '-' }}</dd></div>
      </dl>
      <div class="detail-block">
        <h4><i class="fa-solid fa-user"></i> 질의</h4>
        <div class="detail-text q">{{ detailItem.query_text }}</div>
      </div>
      <div class="detail-block">
        <h4><i class="fa-solid fa-robot"></i> 답변</h4>
        <div class="detail-text">{{ detailItem.answer_text || '(답변 없음)' }}</div>
      </div>
      <div class="detail-block">
        <h4><i class="fa-solid fa-comment-dots"></i> 피드백</h4>
        <div v-if="detailItem.feedback" class="fb-box" :class="detailItem.feedback">
          <div class="fb-head">
            <span class="fb" :class="detailItem.feedback">
              <i class="fa-solid" :class="detailItem.feedback === 'like' ? 'fa-thumbs-up' : 'fa-thumbs-down'"></i>
              {{ detailItem.feedback === 'like' ? '좋아요' : '별로에요' }}
            </span>
            <small>{{ formatDateTime(detailItem.feedback_at) }}</small>
          </div>
          <div v-if="detailItem.feedback_reasons.length" class="reason-chips">
            <span v-for="code in detailItem.feedback_reasons" :key="code" class="reason-chip">{{ reasonLabel(detailItem, code) }}</span>
          </div>
          <blockquote v-if="detailItem.feedback_comment"><span class="fb-comment-label">의견:</span> {{ detailItem.feedback_comment }}</blockquote>
        </div>
        <div v-else class="detail-text muted">피드백이 없습니다.</div>
      </div>
      <template #actions>
        <span class="detail-pos">이 페이지 {{ detailIndex + 1 }} / {{ items.length }}</span>
        <button class="btn btn-outline" type="button" :disabled="detailIndex <= 0" @click="moveDetail(-1)"><i class="fa-solid fa-chevron-left"></i> 이전</button>
        <button class="btn btn-outline" type="button" :disabled="detailIndex >= items.length - 1" @click="moveDetail(1)">다음 <i class="fa-solid fa-chevron-right"></i></button>
        <button class="btn btn-primary" type="button" @click="closeDetail">닫기</button>
      </template>
    </AdminDialog>

    <!-- 엑셀 다운로드 확인 -->
    <AdminDialog
      v-if="showDownloadConfirm"
      labelled-by="log-download-title"
      close-on-backdrop
      :close-disabled="downloading"
      @close="showDownloadConfirm = false"
    >
      <template #heading>
        <div>
          <h2 id="log-download-title">엑셀로 내려받을까요?</h2>
          <p>지금 화면의 조회 조건 그대로 내려받습니다.</p>
        </div>
      </template>
      <dl class="dl-list">
        <dt>기간</dt><dd>{{ formatDate(startDate) }} ~ {{ formatDate(endDate) }}</dd>
        <dt>부서</dt><dd>{{ filterLabels.department }}</dd>
        <dt>대화 주제</dt><dd>{{ filterLabels.collection }}</dd>
        <dt>피드백</dt><dd>{{ filterLabels.feedback }}</dd>
        <template v-if="search.trim()"><dt>검색어</dt><dd>{{ search.trim() }}</dd></template>
        <dt>건수</dt><dd>{{ total.toLocaleString('ko-KR') }}건</dd>
      </dl>
      <div class="dl-note">
        <ul>
          <li>한 번에 최대 <b>50,000건</b>까지 내려받을 수 있습니다. 넘으면 기간을 나눠 주세요.</li>
          <li>엑셀 셀 한 칸에 들어가는 글자 수에 제한이 있어, 아주 긴 답변은 잘려서 저장됩니다.</li>
        </ul>
      </div>
      <template #actions>
        <button class="btn btn-outline" type="button" :disabled="downloading" @click="showDownloadConfirm = false">취소</button>
        <button class="btn btn-primary" type="button" :disabled="downloading" @click="downloadExcel">
          <i class="fa-solid" :class="downloading ? 'fa-spinner fa-spin' : 'fa-download'"></i>
          {{ downloading ? '만드는 중…' : '내려받기' }}
        </button>
      </template>
    </AdminDialog>

    <AppToast :message="toast.message" :type="toast.type" admin-position @close="closeToast" />
  </div>
</template>

<script>
import { ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import AdminDialog from '../components/AdminDialog.vue';
import AdminSidebar from '../components/AdminSidebar.vue';
import AppToast from '../components/AppToast.vue';
import PageHeader from '../components/PageHeader.vue';
import { useQueryLogs } from '../composables/useQueryLogs';

export default {
  components: { AdminDialog, AdminSidebar, AppToast, PageHeader },
  setup() {
    const queryLogs = useQueryLogs({ router: useRouter() });
    const detailDialogRef = ref(null);

    watch(queryLogs.detailIndex, () => {
      detailDialogRef.value?.resetBodyScroll();
    }, { flush: 'post' });

    return { ...queryLogs, detailDialogRef };
  },
};
</script>

<style scoped>
/* 공통 레이아웃 · 카드 · 표 · 모달: UserPermissionsView.vue 와 같은 값 */
* {
  box-sizing: border-box;
}

.admin-layout {
  --admin-dialog-actions-align: center;
  --admin-dialog-mobile-actions-wrap: wrap;
  display: flex;
  height: 100dvh;
  overflow: hidden;
  background: #f1f5f9;
  color: #0f172a;
  font-family: Inter, 'Apple SD Gothic Neo', 'Noto Sans KR', sans-serif;
}

.admin-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.admin-content {
  flex: 1;
  padding: 24px 32px 40px;
  overflow-y: auto;
}

.header-actions,
.row-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.card {
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.dept-head {
  padding: 16px 18px;
  border-bottom: 1px solid #f1f5f9;
}

.dept-head-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.dept-head h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  color: #0f172a;
  font-size: 16px;
}

.dept-head h3 > i {
  color: #64748b;
}

.dept-head h3 small {
  color: #94a3b8;
  font-family: Consolas, monospace;
  font-size: 11px;
  font-weight: 500;
}

.dept-facts {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-top: 12px;
}

.dept-fact {
  padding: 10px 12px;
  border-radius: 8px;
  color: #64748b;
  background: #f8fafc;
  font-size: 12px;
}

.dept-fact > span {
  display: block;
  margin-bottom: 4px;
}

.dept-fact strong {
  color: #0f172a;
  font-size: 13px;
}

.dept-fact small {
  color: #64748b;
  font-size: 12px;
}

.fb-like-text {
  color: #5b8def;
}

.fb-dislike-text {
  color: #e57373;
}

.input,
.select {
  height: 38px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  color: #334155;
  background: #fff;
  outline: none;
}

.input {
  padding: 0 12px;
}

.select {
  min-width: 140px;
  padding: 0 32px 0 11px;
}

.input:focus,
.select:focus {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.1);
}

.table-wrap {
  overflow-x: auto;
}

table {
  width: 100%;
  min-width: 1000px;
  border-collapse: collapse;
}

th,
td {
  padding: 14px 16px;
  border-bottom: 1px solid #e2e8f0;
  text-align: left;
  vertical-align: top;
  font-size: 13px;
}

th {
  color: #475569;
  background: #f8fafc;
  font-weight: 600;
  white-space: nowrap;
}

tbody tr:hover {
  background: #f8fafc;
}

tbody tr:last-child td {
  border-bottom: 0;
}

.user-name {
  font-weight: 700;
  white-space: nowrap;
}

.user-id {
  margin-top: 3px;
  color: #94a3b8;
  font-size: 12px;
  white-space: nowrap;
}

.department {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 9px;
  border-radius: 999px;
  color: #1e40af;
  background: #eff6ff;
  font-weight: 600;
  font-size: 12px;
  white-space: nowrap;
}

.department.empty {
  color: #92400e;
  background: #fffbeb;
}

.topic-badge {
  display: inline-flex;
  align-items: center;
  padding: 3px 8px;
  border-radius: 999px;
  color: #475569;
  background: #f1f5f9;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.empty-state {
  padding: 40px 20px;
  color: #94a3b8;
  font-size: 13px;
  text-align: center;
}

.empty-state i {
  display: block;
  margin-bottom: 8px;
  color: #cbd5e1;
  font-size: 22px;
}

.btn,
.icon-button,
.table-btn {
  border: 0;
  cursor: pointer;
  font: inherit;
}

.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 38px;
  padding: 8px 13px;
  border-radius: 8px;
  font-weight: 600;
  font-size: 13px;
}

.btn-primary {
  color: #fff;
  background: #2563eb;
}

.btn-outline {
  border: 1px solid #cbd5e1;
  color: #334155;
  background: #fff;
}

.icon-button {
  display: inline-grid;
  width: 38px;
  height: 38px;
  place-items: center;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  color: #64748b;
  background: #fff;
}

.table-btn {
  padding: 7px 9px;
  border: 1px solid #bfdbfe;
  border-radius: 7px;
  color: #1d4ed8;
  background: #eff6ff;
  font-size: 12px;
  white-space: nowrap;
}

button:disabled {
  cursor: not-allowed;
  opacity: 0.58;
}

.notice {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 12px 14px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.55;
}

.notice.error {
  margin: 0 0 14px;
  border: 1px solid #fecaca;
  color: #b91c1c;
  background: #fff1f2;
}

.notice.date-error {
  margin: 0 18px 14px;
}

.spin {
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

/* ── 질의 로그 전용 ── */
.log-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 14px 18px;
  border-bottom: 1px solid #f1f5f9;
}

.log-filters .search {
  flex: 1 1 220px;
  min-width: 0;
}

.date-range {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.date-range .input {
  width: 145px;
}

.date-range span {
  color: #94a3b8;
  font-size: 12px;
}

.quick-range {
  display: inline-flex;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.quick-range button {
  padding: 8px 10px;
  border: 0;
  border-right: 1px solid #e2e8f0;
  color: #475569;
  background: #fff;
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}

.quick-range button:last-child {
  border-right: 0;
}

.quick-range button.on {
  color: #1d4ed8;
  background: #eff6ff;
  font-weight: 700;
}

.fixed-dept {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 38px;
  padding: 0 11px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  color: #334155;
  background: #f8fafc;
  font-size: 12.5px;
  font-weight: 600;
}

.fixed-dept .fa-lock {
  color: #94a3b8;
  font-size: 11px;
}

.log-time {
  color: #334155;
  font-size: 12.5px;
  white-space: nowrap;
}

.log-time small {
  display: block;
  color: #94a3b8;
  font-size: 11px;
}

.qa-cell {
  min-width: 280px;
  max-width: 520px;
}

.qa-q,
.qa-a {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
}

.qa-q {
  color: #0f172a;
  font-weight: 600;
  -webkit-line-clamp: 1;
}

.qa-a {
  margin-top: 3px;
  color: #64748b;
  font-size: 12px;
  line-height: 1.5;
  -webkit-line-clamp: 2;
}

.outcome {
  display: inline-flex;
  align-items: center;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
}

.outcome.ok {
  color: #15803d;
  background: #f0fdf4;
}

.outcome.warn {
  color: #b45309;
  background: #fffbeb;
}

.outcome.err {
  color: #b91c1c;
  background: #fef2f2;
}

.fb {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}

.fb.like {
  color: #5b8def;
}

.fb.dislike {
  color: #e57373;
}

.fb.none {
  color: #cbd5e1;
  font-weight: 500;
}

.reason-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 5px;
}

.reason-chip {
  padding: 2px 7px;
  border-radius: 999px;
  color: #475569;
  background: #f1f5f9;
  font-size: 11px;
  white-space: nowrap;
}

.fb-comment {
  display: -webkit-box;
  max-width: 220px;
  margin-top: 5px;
  overflow: hidden;
  color: #475569;
  font-size: 11.5px;
  line-height: 1.45;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.fb-comment-label {
  color: #334155;
  font-weight: 600;
}

.log-table tr.row-dislike td:first-child {
  box-shadow: inset 3px 0 0 #fca5a5;
}

.log-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 18px;
  border-top: 1px solid #f1f5f9;
  color: #64748b;
  font-size: 12.5px;
}

.pager {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.pager button {
  min-width: 30px;
  height: 30px;
  padding: 0 8px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  color: #334155;
  background: #fff;
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}

.pager button.on {
  border-color: #2563eb;
  color: #fff;
  background: #2563eb;
  font-weight: 700;
}

.pager .gap {
  color: #94a3b8;
}

/* 상세 모달 */

.detail-meta {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px 16px;
  margin: 0 0 16px;
  padding: 12px 14px;
  border-radius: 10px;
  background: #f8fafc;
}

.detail-meta div {
  min-width: 0;
}

.detail-meta dt {
  margin-bottom: 2px;
  color: #94a3b8;
  font-size: 11px;
}

.detail-meta dd {
  margin: 0;
  color: #0f172a;
  font-size: 13px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.detail-block {
  margin-bottom: 14px;
}

.detail-block h4 {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0 0 6px;
  color: #475569;
  font-size: 12.5px;
}

.detail-text {
  padding: 12px 14px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  color: #1e293b;
  font-size: 13px;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.detail-text.q {
  border-color: #bfdbfe;
  background: #eff6ff;
  font-weight: 600;
}

.detail-text.muted {
  color: #94a3b8;
}

.fb-box {
  padding: 12px 14px;
  border: 1px solid #bfdbfe;
  border-radius: 10px;
  background: #eff6ff;
}

.fb-box.dislike {
  border-color: #fecaca;
  background: #fef2f2;
}

.fb-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.fb-head small {
  color: #94a3b8;
  font-size: 11px;
}

.fb-box blockquote {
  margin: 8px 0 0;
  padding: 8px 10px;
  border-left: 3px solid #cbd5e1;
  border-radius: 0 6px 6px 0;
  color: #334155;
  background: #fff;
  font-size: 12.5px;
  line-height: 1.55;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.fb-box.dislike blockquote {
  border-left-color: #fca5a5;
}

.detail-pos {
  margin-right: auto;
  color: #94a3b8;
  font-size: 12px;
}

/* 다운로드 확인 모달 */
.dl-list {
  display: grid;
  grid-template-columns: 80px 1fr;
  gap: 8px 12px;
  margin: 0 0 14px;
  font-size: 13px;
}

.dl-list dt {
  color: #64748b;
}

.dl-list dd {
  margin: 0;
  color: #0f172a;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.dl-note {
  padding: 9px 11px;
  border: 1px solid #fde68a;
  border-radius: 8px;
  color: #92400e;
  background: #fffbeb;
  font-size: 12px;
  line-height: 1.55;
}

.dl-note ul {
  margin: 0;
  padding-left: 16px;
}

/* 반응형: UserPermissionsView 와 같이 휴대폰 너비에서는 행을 카드로 쌓는다 */
@media (max-width: 1100px) {
  .dept-facts {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 768px) {
  .admin-layout :deep(.page-header) {
    flex-wrap: wrap;
  }

  .admin-content {
    padding: 16px 16px 32px;
  }

  .log-filters .select,
  .log-filters .search,
  .fixed-dept {
    width: 100%;
  }

  .date-range {
    width: 100%;
  }

  .date-range .input {
    flex: 1;
    width: auto;
    min-width: 0;
  }

  .detail-meta {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .table-wrap table {
    min-width: 0;
  }

  .table-wrap thead {
    display: none;
  }

  .table-wrap tbody tr {
    display: block;
    padding: 14px 16px;
    border-bottom: 1px solid #e2e8f0;
  }

  .table-wrap tbody td {
    display: block;
    padding: 4px 0;
    border-bottom: 0;
  }

  .table-wrap tbody td[data-label] {
    display: grid;
    grid-template-columns: 84px minmax(0, 1fr);
    column-gap: 10px;
    align-items: start;
  }

  .table-wrap tbody td[data-label]::before {
    padding-top: 3px;
    color: #94a3b8;
    font-size: 12px;
    content: attr(data-label);
  }

  .table-wrap tbody td[data-label] > * {
    grid-column: 2;
    justify-self: start;
  }

  .qa-cell {
    min-width: 0;
    max-width: none;
  }

  .log-table tr.row-dislike td:first-child {
    box-shadow: none;
  }

  .log-table tr.row-dislike {
    box-shadow: inset 3px 0 0 #fca5a5;
  }

  .table-wrap tbody td.td-actions .row-actions {
    justify-content: flex-end;
    padding-top: 6px;
  }

  .log-foot {
    flex-direction: column;
    align-items: flex-start;
  }

  .detail-pos {
    flex-basis: 100%;
  }

  .btn,
  .icon-button,
  .table-btn,
  .input,
  .select {
    min-height: 40px;
  }
}
</style>
