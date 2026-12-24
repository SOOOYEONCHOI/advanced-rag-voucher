// 2026.07.22(sychoi) 추가 - RAG 평가: 테스트셋 생성/검토 화면 로직
import { storeToRefs } from 'pinia';
import { computed, onBeforeUnmount, ref } from 'vue';
import { useToast } from './useToast';
import { useRouter } from 'vue-router';
import { evalApi } from '../api/evalApi';
import { collectionApi } from '../api/collectionApi';
import { useAuthStore } from '../stores/authStore';

const POLL_INTERVAL_MS = 3000;

const DATASET_STATUS_LABELS = {
  generating: '생성 중', review: '검토 중', finalized: '확정됨', failed: '실패',
};
const QUESTION_TYPE_LABELS = {
  factual: '사실형', procedural: '절차형', comparative: '비교형', multihop: '멀티홉',
  // 2026.11.19(sooyeon.choi) 추가 - 단일 출처 생성(유형 구분 없음)
  law: '법령', general: '일반',
};
const REVIEW_STATUS_LABELS = {
  pending: '대기', approved: '승인', edited: '수정됨', rejected: '반려',
};
// ①축 — 기대 동작(가드레일/거절 평가 분기). 자동 생성물은 전부 'answer'이므로
// 거절 케이스는 검수자가 지정해야 KPI(거절 적합성)를 측정할 수 있다.
export const EXPECTED_BEHAVIOR_OPTIONS = [
  { value: 'answer', label: '정상 답변' },
  { value: 'not_enough_info', label: '근거 없음(거절)' },
  { value: 'guardrail', label: '가드레일 차단' },
  { value: 'permission_denied', label: '권한 차단' },
];

// ①축 — 한국어 검색 취약 세그먼트 태그 (생성기가 자동 부여, 검수자가 보정)
export const AVAILABLE_TAGS = [
  { value: 'legal_reference', label: '법령·조문' },
  { value: 'abbreviation', label: '약어' },
  { value: 'compound_term', label: '복합명사' },
  { value: 'near_miss', label: '유사문서 혼동' },
  { value: 'unanswerable', label: '답변 불가' },
];

// 2026.12.04(sooyeon.choi) 추가 - 질의셋 업로드가 붙이는 원본 유형 태그(사람이 고르는 태그는 아니므로
//   AVAILABLE_TAGS에는 넣지 않고 표시 라벨만 둔다)
export const IMPORT_TAG_LABELS = {
  'src:work_step': '작업 단계·공정 순서',
  'src:inspection_spec': '검사 기준·수치',
  'src:part_spec': '품번·규격',
  'src:with_image': '사진 포함',
  'src:no_evidence': '근거 없음',
  'src:unmapped': '유형 미지정',
};

// 질의셋 파일의 열 역할 → 화면 표시 이름(업로드 결과의 '열 인식' 표)
export const IMPORT_COLUMN_LABELS = {
  query_key: '질의ID',
  question: '질의문',
  gold_answer: '정답 답변',
  query_type: '질의 유형',
  source_doc: '근거 문서명',
  source_loc: '근거 시트명·위치',
  evidence_text: '근거 내용',
  chunk_ids: '청크ID',
  key_points: '정답 판정 핵심 요소',
  expected_image: '기대 사진',
};

const IMPORT_MAX_MB = 10;
const IMPORT_FILE_PATTERN = /\.(xlsx|csv)$/i;

export const useEvalDatasets = () => {
  const router = useRouter();
  const authStore = useAuthStore();
  const { isAdmin, displayName } = storeToRefs(authStore);

  const sidebarOpen = ref(false);
  const isLoading = ref(false);
  const loadError = ref('');

  const datasets = ref([]);
  const selectedDataset = ref(null);
  const downloadingDatasetId = ref(null);

  const qaItems = ref([]);
  const qaTotal = ref(0);
  const qaPage = ref(1);
  const qaPageSize = ref(20);
  const statusFilter = ref('');
  const typeFilter = ref('');
  const undetectedOnly = ref(false);   // self_valid_rank == null 우선 검수
  const selectedQaIds = ref([]);
  const selectedScopeTotal = ref(0);
  const isSelectingAll = ref(false);
  const editingItem = ref(null);
  let originalEdit = null;

  const showCreateModal = ref(false);
  const deleteDatasetTarget = ref(null);
  const isDeletingDataset = ref(false);
  const collections = ref([]);
  // 2026.11.19(sooyeon.choi) 수정 - 생성 방식(typed=기존 유형별 / law_article=법령 조항 / single_section=일반 문서 단일 출처)
  const emptyCreateForm = (llmModel = '') => ({
    name: '', collection_id: null, target_count: 30, llm_backend: 'vllm', llm_model: llmModel,
    generation_mode: 'typed', include_annex: false, article_ref_ratio: 30, query_id_prefix: '',
  });
  const createForm = ref(emptyCreateForm());
  const downloadingKind = ref(null); // 2026.11.19(sooyeon.choi) 추가 - 'approved' | 'testset'
  // 2026.11.18(sooyeon.choi) 추가 - vLLM에 띄워진 생성 모델 목록 (기본=챗봇 LLM, 꺼진 모델은 선택 불가)
  const genModels = ref([]);
  const genModelsLoading = ref(false);
  const defaultGenModel = () => genModels.value.find((m) => m.is_default)?.model || '';
  const loadGenModels = async () => {
    genModelsLoading.value = true;
    try {
      const { data } = await evalApi.getGenerationModels();
      genModels.value = data.items || [];
    } catch {
      genModels.value = [];
    } finally {
      genModelsLoading.value = false;
    }
    const current = genModels.value.find((m) => m.model === createForm.value.llm_model);
    if (!current || (!current.available && !current.is_default)) {
      createForm.value.llm_model = defaultGenModel();
    }
  };

  // 2026.12.04(sooyeon.choi) 추가 - 질의셋 업로드
  const importEnabled = ref(false);
  const showImportModal = ref(false);
  const isImporting = ref(false);
  const importError = ref('');
  const importErrors = ref([]);     // [{row, column, reason}] — 한 건이라도 있으면 아무것도 만들어지지 않았다
  const importSummary = ref(null);  // 업로드 결과 요약(총건수·매칭 상태별 건수·유형별 건수)
  // 2026.12.04(sooyeon.choi) 추가 - 자동 채움(질의문으로 검색해 근거를 찾고 정답 초안을 LLM이 쓴다)
  const importAutoFillEnabled = ref(false);
  const emptyImportForm = () => ({
    file: null, collection_id: null, name: '', match_threshold: '', auto_fill: true,
  });
  const importForm = ref(emptyImportForm());

  const goldsets = ref([]);
  const finalizeNote = ref('');

  // 2026.07.23(sychoi) 추가 - 다른 관리자 화면과 동일한 AppToast 알림 (useUserPermissions 패턴)
  const { toast, showToast, closeToast, runToastAction } = useToast();

  let pollTimer = null;

  const isGenerating = computed(() => selectedDataset.value?.status === 'generating');

  // 2026.11.20(sooyeon.choi) 수정 - 합본 데이터셋(확정 데이터셋 여러 개 → 한 데이터셋)
  const mergeEnabled = ref(false);
  const mergeSelection = ref([]); // 고른 순서대로 dataset_id
  const showMergeModal = ref(false);
  const mergeName = ref('');
  const isMerging = ref(false);
  const datasetConfig = (dataset) => {
    const raw = dataset?.gen_config_json;
    if (raw && typeof raw === 'object') return raw;
    try { return raw ? JSON.parse(raw) : {}; } catch { return {}; }
  };
  const isMerged = (dataset) => datasetConfig(dataset).dataset_kind === 'merged';
  const mergedSources = (dataset) => datasetConfig(dataset).merged_from || [];
  const collectionLabel = (dataset) => (isMerged(dataset)
    ? `합본 (${mergedSources(dataset).map((s) => s.law_label || s.collection_name).join(' + ')})`
    : dataset?.collection_name);
  const canMergeSelect = (dataset) => !isMerged(dataset) && dataset.status === 'finalized';
  const isMergeSelected = (dataset) => mergeSelection.value.includes(dataset.dataset_id);
  const toggleMergeSelect = (dataset) => {
    if (!canMergeSelect(dataset)) return;
    mergeSelection.value = isMergeSelected(dataset)
      ? mergeSelection.value.filter((id) => id !== dataset.dataset_id)
      : [...mergeSelection.value, dataset.dataset_id];
  };
  const clearMergeSelection = () => { mergeSelection.value = []; };
  const mergeSelectedDatasets = computed(() => mergeSelection.value
    .map((id) => datasets.value.find((d) => d.dataset_id === id))
    .filter(Boolean));
  const mergeItemTotal = computed(() => mergeSelectedDatasets.value
    .reduce((sum, d) => sum + (d.approved_count ?? 0), 0));
  const selectedIsMerged = computed(() => isMerged(selectedDataset.value));
  const openMergeModal = () => {
    if (mergeSelection.value.length < 2) return;
    mergeName.value = `시험 합본 ${mergeItemTotal.value}`;
    showMergeModal.value = true;
  };
  const submitMerge = async () => {
    if (!mergeName.value.trim() || isMerging.value) return;
    isMerging.value = true;
    try {
      const { data } = await evalApi.mergeDatasets({ name: mergeName.value.trim(), datasetIds: mergeSelection.value });
      showMergeModal.value = false;
      clearMergeSelection();
      await loadDatasets();
      const created = datasets.value.find((d) => d.dataset_id === data.dataset_id);
      if (created) await selectDataset(created);
      showToast(`합본 데이터셋을 만들었습니다(${data.item_count}문항, 확정 v1).`);
    } catch (e) {
      showToast(e.response?.data?.detail || '합본 데이터셋을 만들지 못했습니다.', 'error');
    } finally {
      isMerging.value = false;
    }
  };
  // 2026.11.23(sooyeon.choi) 추가 - 질의ID 접두어 표시·변경(합본 질의ID 충돌 해소). 서버와 같은 정리 규칙
  const normalizePrefix = (raw) => String(raw || '').replace(/[^0-9A-Za-z가-힣_-]+/g, '').replace(/^[-_]+|[-_]+$/g, '').slice(0, 20);
  const queryIdPrefix = (dataset) => normalizePrefix(datasetConfig(dataset).query_id_prefix) || 'Q';
  // 합본 모달: 고른 원본끼리 접두어가 같으면 미리 경고
  const mergePrefixClashes = computed(() => {
    const seen = {};
    mergeSelectedDatasets.value.forEach((d) => { (seen[queryIdPrefix(d)] ||= []).push(d.name); });
    return Object.entries(seen).filter(([, names]) => names.length > 1).map(([prefix, names]) => ({ prefix, names }));
  });
  const prefixTarget = ref(null);
  const prefixInput = ref('');
  const isSavingPrefix = ref(false);
  const openPrefixModal = (dataset) => {
    if (isMerged(dataset)) return;
    prefixTarget.value = dataset;
    prefixInput.value = normalizePrefix(datasetConfig(dataset).query_id_prefix);
  };
  const closePrefixModal = () => { if (!isSavingPrefix.value) prefixTarget.value = null; };
  const savePrefix = async () => {
    const target = prefixTarget.value;
    if (!target || isSavingPrefix.value) return;
    isSavingPrefix.value = true;
    try {
      const { data } = await evalApi.updateQueryIdPrefix(target.dataset_id, prefixInput.value.trim());
      prefixTarget.value = null;
      await loadDatasets();
      showToast(`질의ID 접두어를 '${data.query_id_prefix}'(으)로 바꿨습니다. 새로 내려받는 Excel부터 ${data.query_id_prefix}-001 형식입니다.`);
    } catch (e) {
      showToast(e.response?.data?.detail || '질의ID 접두어를 바꾸지 못했습니다.', 'error');
    } finally {
      isSavingPrefix.value = false;
    }
  };
  const qaTotalPages = computed(() => Math.max(1, Math.ceil(qaTotal.value / qaPageSize.value)));
  const generateProgress = computed(() => {
    const d = selectedDataset.value;
    if (!d || !d.progress_total) return 0;
    return Math.round((d.progress_done / d.progress_total) * 100);
  });

  // 미검출 필터는 서버가 지원하지 않으므로 현재 페이지 기준 클라이언트 필터
  const displayQaItems = computed(() =>
    undetectedOnly.value ? qaItems.value.filter((i) => i.self_valid_rank == null) : qaItems.value
  );

  const isAllSelected = computed(() => {
    return selectedScopeTotal.value > 0
      && selectedQaIds.value.length === selectedScopeTotal.value;
  });
  const approvedCount = computed(() => selectedDataset.value?.approved_count ?? 0);

  // 2026.11.26 추가 - 검수 상태별 문항 수(상태 칩·확정 확인용). 전용 API가 없어 상태별 목록 total만 받는다.
  const REVIEW_STATUSES = ['pending', 'approved', 'edited', 'rejected'];
  const reviewCounts = ref({ pending: 0, approved: 0, edited: 0, rejected: 0 });
  const loadReviewCounts = async () => {
    const dataset = selectedDataset.value;
    if (!dataset) return;
    try {
      const totals = await Promise.all(REVIEW_STATUSES.map((status) =>
        evalApi.listQaItems(dataset.dataset_id, { status, page: 1, pageSize: 1 })
          .then(({ data }) => data.total || 0)));
      if (selectedDataset.value?.dataset_id !== dataset.dataset_id) return;
      reviewCounts.value = Object.fromEntries(REVIEW_STATUSES.map((status, i) => [status, totals[i]]));
      // 목록 전체를 다시 불러오지 않고 승인 수(승인+수정)만 맞춘다
      const approved = reviewCounts.value.approved + reviewCounts.value.edited;
      selectedDataset.value.approved_count = approved;
      const row = datasets.value.find((d) => d.dataset_id === dataset.dataset_id);
      if (row) row.approved_count = approved;
    } catch {
      // 개수는 보조 정보라 실패해도 검수는 계속할 수 있다
    }
  };
  const datasetItemCount = computed(() => selectedDataset.value?.item_count ?? qaTotal.value);
  const undetectedCount = computed(() => qaItems.value.filter((i) => i.self_valid_rank == null).length);

  const toggleSelectAll = async () => {
    if (isAllSelected.value) {
      selectedQaIds.value = [];
      selectedScopeTotal.value = 0;
      return;
    }
    if (!selectedDataset.value) return;

    isSelectingAll.value = true;
    try {
      const pageSize = 200;
      const params = {
        status: statusFilter.value || undefined,
        type: typeFilter.value || undefined,
        page: 1,
        pageSize,
      };
      const { data: firstPage } = await evalApi.listQaItems(
        selectedDataset.value.dataset_id,
        params
      );
      const totalPages = Math.ceil((firstPage.total || 0) / pageSize);
      const remainingPages = await Promise.all(
        Array.from({ length: Math.max(0, totalPages - 1) }, (_, index) =>
          evalApi.listQaItems(selectedDataset.value.dataset_id, {
            ...params,
            page: index + 2,
          })
        )
      );
      const allItems = [
        ...(firstPage.items || []),
        ...remainingPages.flatMap(({ data }) => data.items || []),
      ];
      const filteredItems = undetectedOnly.value
        ? allItems.filter((item) => item.self_valid_rank == null)
        : allItems;
      selectedQaIds.value = filteredItems.map((item) => item.qa_id);
      selectedScopeTotal.value = selectedQaIds.value.length;
      if (!filteredItems.length) {
        showToast('선택 가능한 QA 항목이 없습니다.');
      }
    } catch (e) {
      showToast(e.response?.data?.detail || '전체 QA 항목을 선택하지 못했습니다.', 'error');
    } finally {
      isSelectingAll.value = false;
    }
  };

  const loadDatasets = async () => {
    isLoading.value = true;
    loadError.value = '';
    try {
      const { data } = await evalApi.listDatasets();
      datasets.value = data.items || [];
      mergeEnabled.value = data.merge_enabled === true; // 2026.11.20(sooyeon.choi) 수정 - 합본 버튼 표시
      importEnabled.value = data.import_enabled === true; // 2026.12.04(sooyeon.choi) 추가 - 질의셋 업로드 버튼 표시
      importAutoFillEnabled.value = data.import_auto_fill_enabled === true; // 2026.12.04(sooyeon.choi) 추가 - 자동 채움 체크박스 표시
      mergeSelection.value = mergeSelection.value.filter((id) => datasets.value.some((d) => d.dataset_id === id && canMergeSelect(d)));
      const currentId = selectedDataset.value?.dataset_id;
      const current = datasets.value.find((dataset) => dataset.dataset_id === currentId);
      const generating = current?.status === 'generating'
        ? current
        : datasets.value.find((dataset) => dataset.status === 'generating');

      // 최초 진입 또는 새 생성 요청 직후에는 생성 중인 데이터셋을 자동 선택해
      // 사용자가 목록 행을 누르지 않아도 진행률을 바로 볼 수 있게 한다.
      if (generating && generating.dataset_id !== currentId) {
        await selectDataset(generating);
      } else if (current) {
        selectedDataset.value = current;
      }
    } catch (e) {
      loadError.value = e.response?.data?.detail || '데이터셋 목록을 불러오지 못했습니다.';
    } finally {
      isLoading.value = false;
    }
  };

  const loadCollections = async () => {
    try {
      const { data } = await collectionApi.listAll();
      collections.value = data.collections || data.items || data || [];
    } catch {
      collections.value = [];
    }
  };

  const responseFilename = (contentDisposition, fallback) => {
    const utf8Match = contentDisposition?.match(/filename\*=UTF-8''([^;]+)/i);
    if (utf8Match) {
      try {
        return decodeURIComponent(utf8Match[1]);
      } catch {
        return fallback;
      }
    }
    const asciiMatch = contentDisposition?.match(/filename="?([^";]+)"?/i);
    return asciiMatch?.[1] || fallback;
  };

  const blobErrorDetail = async (error) => {
    const data = error.response?.data;
    if (!(data instanceof Blob)) return data?.detail;
    try {
      return JSON.parse(await data.text()).detail;
    } catch {
      return null;
    }
  };

  // 2026.11.19(sooyeon.choi) 수정 - 승인 QA / 시험 데이터셋 다운로드 공용
  const DOWNLOADS = {
    approved: {
      request: (id) => evalApi.downloadApprovedDataset(id),
      fallback: (id) => `eval_dataset_${id}.xlsx`,
      error: '승인 QA Excel 다운로드에 실패했습니다.',
    },
    testset: {
      request: (id) => evalApi.downloadTestset(id),
      fallback: (id) => `eval_testset_${id}.xlsx`,
      error: '시험 데이터셋 다운로드에 실패했습니다.',
    },
  };

  const downloadApprovedExcel = (dataset) => downloadDatasetExcel(dataset, 'approved');
  const downloadTestsetExcel = (dataset) => downloadDatasetExcel(dataset, 'testset');

  const downloadDatasetExcel = async (dataset, kind) => {
    if (!dataset || (dataset.approved_count ?? 0) < 1 || downloadingDatasetId.value !== null) return;
    const spec = DOWNLOADS[kind];
    downloadingDatasetId.value = dataset.dataset_id;
    downloadingKind.value = kind;
    try {
      const response = await spec.request(dataset.dataset_id);
      const blob = response.data instanceof Blob
        ? response.data
        : new Blob([response.data], { type: response.headers['content-type'] });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = responseFilename(
        response.headers['content-disposition'],
        spec.fallback(dataset.dataset_id),
      );
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (error) {
      showToast((await blobErrorDetail(error)) || spec.error, 'error');
    } finally {
      downloadingDatasetId.value = null;
      downloadingKind.value = null;
    }
  };

  const selectDataset = async (dataset) => {
    selectedDataset.value = dataset;
    qaPage.value = 1;
    selectedQaIds.value = [];
    selectedScopeTotal.value = 0;
    reviewCounts.value = { pending: 0, approved: 0, edited: 0, rejected: 0 };
    await Promise.all([loadQaItems(), loadGoldsets(), loadReviewCounts()]);
    startPollingIfGenerating();
  };

  const loadQaItems = async () => {
    if (!selectedDataset.value) return;
    try {
      const { data } = await evalApi.listQaItems(selectedDataset.value.dataset_id, {
        status: statusFilter.value || undefined,
        type: typeFilter.value || undefined,
        page: qaPage.value,
        pageSize: qaPageSize.value,
      });
      qaItems.value = (data.items || []).map((item) => ({
        ...item,
        tags_parsed: safeParse(item.tags, []),
        gold_chunk_texts_parsed: safeParse(item.gold_chunk_texts, []),
        source_meta: safeParse(item.source_meta_json, {}),
        expanded: false,
      }));
      qaTotal.value = data.total || 0;
    } catch (e) {
      loadError.value = e.response?.data?.detail || 'QA 목록을 불러오지 못했습니다.';
    }
  };

  const goToPage = async (page) => {
    const target = Math.min(Math.max(1, page), qaTotalPages.value);
    if (target === qaPage.value) return;
    qaPage.value = target;
    await loadQaItems();
  };

  const applyFilters = async () => {
    qaPage.value = 1;
    selectedQaIds.value = [];
    selectedScopeTotal.value = 0;
    await loadQaItems();
  };

  const toggleExpand = (item) => {
    item.expanded = !item.expanded;
  };

  const loadGoldsets = async () => {
    if (!selectedDataset.value) return;
    try {
      const { data } = await evalApi.listGoldsets(selectedDataset.value.dataset_id);
      goldsets.value = data.items || [];
    } catch {
      goldsets.value = [];
    }
  };

  const refreshSelectedDataset = async () => {
    if (!selectedDataset.value) return;
    try {
      const { data } = await evalApi.getDataset(selectedDataset.value.dataset_id);
      selectedDataset.value = { ...selectedDataset.value, ...data };
      // 2026.11.26 추가 - 목록 행의 생성 진행률(%)도 함께 갱신
      const row = datasets.value.find((d) => d.dataset_id === selectedDataset.value.dataset_id);
      if (row) Object.assign(row, { status: data.status, progress_done: data.progress_done, progress_total: data.progress_total });
      if (data.status !== 'generating') {
        stopPolling();
        await Promise.all([loadQaItems(), loadDatasets(), loadReviewCounts()]);
        // 2026.12.04(sooyeon.choi) 추가 - 자동 채움이 끝나면 등록 결과 요약을 그대로 띄운다
        const info = importInfo(selectedDataset.value);
        if (info.mode === 'auto_fill' && info.summary) {
          importSummary.value = {
            dataset_id: selectedDataset.value.dataset_id,
            name: selectedDataset.value.name,
            columns: info.columns || [],
            file: { filename: info.filename, sha256: info.sha256 },
            ...info.summary,
          };
        }
      }
    } catch {
      stopPolling();
    }
  };

  const startPollingIfGenerating = () => {
    stopPolling();
    if (isGenerating.value) pollTimer = setInterval(refreshSelectedDataset, POLL_INTERVAL_MS);
  };

  const stopPolling = () => {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  };

  // 2026.11.19(sooyeon.choi) 추가 - 단일 출처 생성(법령 조항 / 일반 문서) gen_config
  const singleSourceConfig = (form) => {
    if (form.generation_mode === 'typed') return {};
    const config = { generation_mode: form.generation_mode };
    const prefix = String(form.query_id_prefix || '').trim();
    if (prefix) config.query_id_prefix = prefix;
    if (form.generation_mode === 'law_article') {
      config.include_annex = Boolean(form.include_annex);
      const ratio = Number(form.article_ref_ratio);
      config.article_ref_ratio = Number.isFinite(ratio) ? Math.min(Math.max(ratio, 0), 100) / 100 : 0.3;
    }
    return config;
  };

  const createDataset = async () => {
    if (!createForm.value.name || !createForm.value.collection_id) {
      loadError.value = '이름과 컬렉션을 입력하세요.';
      return;
    }
    // 2026.07.24(sychoi) 수정 - OpenAI 키는 gen_config로 보내지 않는다.
    //   백엔드가 관리자 저장 키(평가 전용)를 리졸브한다. (미저장 시 400 → 뷰에서 선차단)
    try {
      await evalApi.createDataset({
        name: createForm.value.name,
        collection_id: createForm.value.collection_id,
        gen_config: {
          target_count: Number(createForm.value.target_count) || 30,
          llm_backend: createForm.value.llm_backend,
          // 2026.11.18(sooyeon.choi) 추가 - 선택한 vLLM 모델명(주소는 서버가 설정에서 찾음)
          ...(createForm.value.llm_backend === 'vllm' && createForm.value.llm_model
            ? { llm_model: createForm.value.llm_model } : {}),
          // 2026.11.19(sooyeon.choi) 추가 - 단일 출처 생성 설정(기존 유형별 생성은 보내지 않음)
          ...singleSourceConfig(createForm.value),
        },
      });
      showCreateModal.value = false;
      createForm.value = emptyCreateForm(defaultGenModel());
      await loadDatasets();
    } catch (e) {
      loadError.value = e.response?.data?.detail || '데이터셋 생성 요청에 실패했습니다.';
    }
  };

  // 2026.12.04(sooyeon.choi) 추가 - 질의셋 파일 업로드 → 평가 데이터셋 만들기
  const isImported = (dataset) => datasetConfig(dataset).source === 'import';
  const importInfo = (dataset) => datasetConfig(dataset).import || {};

  const setImportFile = (file) => {
    if (isImporting.value) return;
    importError.value = '';
    importErrors.value = [];
    const previousFile = importForm.value.file;
    if (previousFile && importForm.value.name === previousFile.name.replace(IMPORT_FILE_PATTERN, '').slice(0, 100)) {
      importForm.value.name = '';
    }
    if (!file) {
      importForm.value.file = null;
      return;
    }
    if (!IMPORT_FILE_PATTERN.test(file.name || '')) {
      importForm.value.file = null;
      importError.value = 'xlsx 또는 CSV 파일만 올릴 수 있습니다.';
      return;
    }
    if (file.size > IMPORT_MAX_MB * 1024 * 1024) {
      importForm.value.file = null;
      importError.value = `파일은 ${IMPORT_MAX_MB}MB 이하만 올릴 수 있습니다.`;
      return;
    }
    importForm.value.file = file;
    if (!importForm.value.name) {
      importForm.value.name = String(file.name || '').replace(IMPORT_FILE_PATTERN, '').slice(0, 100);
    }
  };

  const openImportModal = () => {
    importForm.value = emptyImportForm();
    importForm.value.auto_fill = importAutoFillEnabled.value; // 끄면 기존 '근거 표기 → 청크 ID' 방식만
    importError.value = '';
    importErrors.value = [];
    showImportModal.value = true;
    loadCollections();
  };
  const closeImportModal = () => { if (!isImporting.value) showImportModal.value = false; };
  const clearImportSummary = () => { importSummary.value = null; };
  const canImport = computed(() => Boolean(importForm.value.file && importForm.value.collection_id) && !isImporting.value);

  const submitImport = async () => {
    if (!canImport.value) {
      importError.value = '파일과 대화 주제를 고르세요.';
      return;
    }
    isImporting.value = true;
    importError.value = '';
    importErrors.value = [];
    try {
      const payload = new FormData();
      payload.append('file', importForm.value.file);
      payload.append('collection_id', importForm.value.collection_id);
      const name = String(importForm.value.name || '').trim();
      if (name) payload.append('name', name);
      // 2026.12.04(sooyeon.choi) 추가 - 자동 채움 여부. 켜면 임계값(근거 표기 대조)은 쓰지 않는다
      const useAutoFill = importAutoFillEnabled.value && importForm.value.auto_fill === true;
      if (useAutoFill) {
        payload.append('auto_fill', 'true');
      } else {
        const threshold = String(importForm.value.match_threshold ?? '').trim();
        if (threshold !== '') payload.append('match_threshold', threshold);
      }
      const { data } = await evalApi.importDataset(payload);
      showImportModal.value = false;
      importForm.value = emptyImportForm();
      // 자동 채움은 검색·LLM이 오래 걸려 백그라운드로 돈다(상태 generating → 기존 진행률 폴링)
      importSummary.value = data.status === 'generating' ? null : data;
      await loadDatasets();
      const created = datasets.value.find((d) => d.dataset_id === data.dataset_id);
      if (created) await selectDataset(created);
      if (data.status === 'generating') {
        showToast(`질의 ${data.total}건의 근거·정답을 채우고 있습니다. 진행률이 끝나면 검수할 수 있습니다.`);
      } else {
        const needsReview = (data.matched_weak || 0) + (data.unmatched || 0);
        showToast(`질의 ${data.total}건을 등록했습니다. 근거 자동 확정 ${(data.matched || 0) + (data.confirmed || 0)}건`
          + (needsReview ? `, 근거 확인 필요 ${needsReview}건` : '') + '.');
      }
    } catch (e) {
      const detail = e.response?.data?.detail;
      if (detail && typeof detail === 'object') {
        importError.value = detail.message || '질의셋 파일을 등록하지 못했습니다.';
        importErrors.value = Array.isArray(detail.errors) ? detail.errors : [];
      } else {
        importError.value = detail || '질의셋 파일을 등록하지 못했습니다.';
      }
    } finally {
      isImporting.value = false;
    }
  };

  // 2026.11.26 수정 - 검수할 때마다 데이터셋 목록 전체를 다시 불러오지 않고 상태별 개수만 갱신(화면 깜빡임 방지).
  //   성공 여부를 돌려줘 화면에서 다음 문항으로 넘어갈 수 있게 한다.
  const approveItem = async (item) => {
    try {
      await evalApi.approveQaItem(item.qa_id);
      item.review_status = 'approved';
      loadReviewCounts();
      showToast('QA 항목을 승인했습니다.');
      return true;
    } catch (e) {
      showToast(e.response?.data?.detail || '승인에 실패했습니다.', 'error');
      return false;
    }
  };
  // 2026.11.19(sooyeon.choi) 추가 - '검색 확인 필요' + 법령 조항·일반 문서 방식 문항만 같은 근거로 다시 생성
  const regeneratingQaId = ref(null);
  const canRegenerate = (item) => !selectedIsMerged.value // 2026.11.20(sooyeon.choi) 수정 - 합본은 원본에서 다시 생성
    && item.self_valid_rank == null && ['law', 'general'].includes(item.question_type);
  const regenerateLabel = (item) => (item.question_type === 'law' ? '같은 조항으로 다시 생성' : '같은 섹션으로 다시 생성');
  const regenerateItem = async (item) => {
    if (!canRegenerate(item) || regeneratingQaId.value !== null) return;
    regeneratingQaId.value = item.qa_id;
    try {
      const { data } = await evalApi.regenerateQaItem(item.qa_id);
      item.question = data.question;
      item.gold_answer = data.gold_answer;
      item.self_valid_rank = data.self_valid_rank;
      item.review_status = data.review_status;
      item.tags_parsed = data.tags || [];
      item.source_meta = data.source_meta || item.source_meta;
      loadReviewCounts();
      showToast(data.self_valid_rank == null
        ? '다시 생성했습니다. 여전히 검색 확인이 필요합니다.'
        : `다시 생성했습니다(검색 순위 ${data.self_valid_rank}위). 검수 대기로 돌아갔습니다.`);
    } catch (e) {
      showToast(e.response?.data?.detail || '다시 생성에 실패했습니다.', 'error');
    } finally {
      regeneratingQaId.value = null;
    }
  };

  // 2026.11.26 추가 - 반려 [실행 취소]: 반려 전 상태로 되돌린다(문항 내용은 그대로)
  const restoreReviewStatus = async (item, reviewStatus) => {
    try {
      await evalApi.setQaReviewStatus(item.qa_id, reviewStatus);
      item.review_status = reviewStatus;
      loadReviewCounts();
      showToast(`반려를 취소했습니다(${reviewLabel(reviewStatus)}).`);
    } catch (e) {
      showToast(e.response?.data?.detail || '반려를 취소하지 못했습니다.', 'error');
    }
  };
  const rejectItem = async (item) => {
    const previousStatus = item.review_status;
    try {
      await evalApi.rejectQaItem(item.qa_id);
      item.review_status = 'rejected';
      loadReviewCounts();
      const undo = previousStatus && previousStatus !== 'rejected'
        ? { label: '실행 취소', handler: () => restoreReviewStatus(item, previousStatus) }
        : null;
      showToast('QA 항목을 반려했습니다.', 'success', undo);
      return true;
    } catch (e) {
      showToast(e.response?.data?.detail || '반려에 실패했습니다.', 'error');
      return false;
    }
  };
  const bulkApprove = async () => {
    const count = selectedQaIds.value.length;
    if (!count) return;
    try {
      await evalApi.bulkReview(selectedQaIds.value, 'approve');
      selectedQaIds.value = [];
      selectedScopeTotal.value = 0;
      await Promise.all([loadQaItems(), loadReviewCounts()]);
      showToast(`${count}건을 일괄 승인했습니다.`);
    } catch (e) {
      showToast(e.response?.data?.detail || '일괄 승인에 실패했습니다.', 'error');
    }
  };
  const bulkReject = async () => {
    const count = selectedQaIds.value.length;
    if (!count) return;
    try {
      await evalApi.bulkReview(selectedQaIds.value, 'reject');
      selectedQaIds.value = [];
      selectedScopeTotal.value = 0;
      await Promise.all([loadQaItems(), loadReviewCounts()]);
      showToast(`${count}건을 일괄 반려했습니다.`);
    } catch (e) {
      showToast(e.response?.data?.detail || '일괄 반려에 실패했습니다.', 'error');
    }
  };

  // ①축 필드까지 편집 대상에 포함 (백엔드 PATCH /eval/items/{id}가 지원)
  const startEdit = (item) => {
    originalEdit = {
      qa_id: item.qa_id,
      question: item.question,
      gold_answer: item.gold_answer,
      expected_behavior: item.expected_behavior || 'answer',
      tags: [...(item.tags_parsed || [])],
    };
    editingItem.value = { ...originalEdit, tags: [...originalEdit.tags] };
  };
  const toggleEditTag = (tag) => {
    if (!editingItem.value) return;
    const idx = editingItem.value.tags.indexOf(tag);
    if (idx >= 0) editingItem.value.tags.splice(idx, 1);
    else editingItem.value.tags.push(tag);
  };
  const cancelEdit = () => {
    editingItem.value = null;
    originalEdit = null;
  };
  const dismissEditFromBackdrop = () => {
    const draft = editingItem.value;
    if (!draft || !originalEdit) return;

    const unchanged = (draft.question ?? '') === (originalEdit.question ?? '')
      && (draft.gold_answer ?? '') === (originalEdit.gold_answer ?? '')
      && draft.expected_behavior === originalEdit.expected_behavior
      && draft.tags.length === originalEdit.tags.length
      && draft.tags.every((tag) => originalEdit.tags.includes(tag));

    if (unchanged) cancelEdit();
  };
  const saveEdit = async () => {
    if (!editingItem.value) return;
    const { qa_id, question, gold_answer, expected_behavior, tags } = editingItem.value;
    try {
      await evalApi.updateQaItem(qa_id, { question, gold_answer, expected_behavior, tags });
      cancelEdit();
      await Promise.all([loadQaItems(), loadReviewCounts()]);
      showToast('QA 항목을 수정했습니다.');
    } catch (e) {
      showToast(e.response?.data?.detail || 'QA 수정에 실패했습니다.', 'error');
    }
  };

  // 2026.11.26 추가 - 골드셋 확정 전 확인 모달(포함·제외 문항 수 안내)
  const showFinalizeModal = ref(false);
  const isFinalizing = ref(false);
  const openFinalizeModal = async () => {
    if (!approvedCount.value) return;
    showFinalizeModal.value = true;
    await loadReviewCounts();
  };
  const closeFinalizeModal = () => {
    if (!isFinalizing.value) showFinalizeModal.value = false;
  };

  const finalizeDataset = async () => {
    if (!selectedDataset.value || isFinalizing.value) return;
    const datasetName = selectedDataset.value.name;
    isFinalizing.value = true;
    try {
      const { data } = await evalApi.finalizeDataset(selectedDataset.value.dataset_id, finalizeNote.value);
      finalizeNote.value = '';
      showFinalizeModal.value = false;
      await Promise.all([loadGoldsets(), loadDatasets()]);
      // 2026.07.23(sychoi) 수정 - window.alert → AppToast 알림으로 통일
      // 2026.07.23(sychoi) 수정 - 내부 ID(#n) 대신 '데이터셋명 + 골드셋 버전'으로 식별
      //   (loadGoldsets() 이후이므로 새 골드셋의 version을 목록에서 조회 가능)
      const created = goldsets.value.find((g) => g.goldset_id === data.goldset_id);
      const label = created
        ? `'${created.dataset_name || datasetName}' 골드셋 v${created.version}`
        : `'${datasetName}' 골드셋`;
      // 2026.08.03(sooyeon.choi) 수정 - 완료 결과와 후속 안내를 분리해 표시
      // 2026.11.25 수정 - 골드셋 버전 목록의 [평가 실행] 버튼으로 바로 이동하도록 안내
      showToast(`${label} 확정 완료.\n골드셋 버전 목록의 [평가 실행]으로 바로 평가할 수 있습니다.`);
      return data.goldset_id;
    } catch (e) {
      showToast(e.response?.data?.detail || '골드셋 확정에 실패했습니다.', 'error');
    } finally {
      isFinalizing.value = false;
    }
  };

  // 생성 중에는 삭제 차단 + 영향 범위를 명시해 확인
  const deleteDataset = (dataset) => {
    if (dataset.status === 'generating') return;
    deleteDatasetTarget.value = dataset;
  };

  const closeDeleteDatasetModal = () => {
    if (!isDeletingDataset.value) deleteDatasetTarget.value = null;
  };

  const confirmDeleteDataset = async () => {
    const dataset = deleteDatasetTarget.value;
    if (!dataset || isDeletingDataset.value) return;
    isDeletingDataset.value = true;
    try {
      await evalApi.deleteDataset(dataset.dataset_id);
      if (selectedDataset.value?.dataset_id === dataset.dataset_id) {
        selectedDataset.value = null;
        qaItems.value = [];
        goldsets.value = [];
      }
      deleteDatasetTarget.value = null;
      await loadDatasets();
      showToast(`'${dataset.name}' 데이터셋을 삭제했습니다.`);
    } catch (e) {
      showToast(e.response?.data?.detail || '데이터셋 삭제에 실패했습니다.', 'error');
    } finally {
      isDeletingDataset.value = false;
    }
  };

  const logout = async () => {
    await authStore.logoutAny();
    router.push('/login');
  };

  const safeParse = (value, fallback) => {
    if (!value) return fallback;
    try {
      return typeof value === 'string' ? JSON.parse(value) : value;
    } catch {
      return fallback;
    }
  };

  const statusLabel = (s) => DATASET_STATUS_LABELS[s] || s;
  const typeLabel = (t) => QUESTION_TYPE_LABELS[t] || t;
  const reviewLabel = (s) => REVIEW_STATUS_LABELS[s] || s;
  // 2026.12.04(sooyeon.choi) 수정 - 질의셋 업로드가 붙인 원본 유형 태그도 한국어로 보여준다
  const tagLabel = (t) => AVAILABLE_TAGS.find((x) => x.value === t)?.label || IMPORT_TAG_LABELS[t] || t;
  const behaviorLabel = (b) => EXPECTED_BEHAVIOR_OPTIONS.find((x) => x.value === b)?.label || b;
  // 2026.07.23(sychoi) 수정 - 날짜/시각 전체 표시 (예: 2026-07-23 10:24:43)
  // 저장 형식이 '2026-07-23T10:24:43+09:00'(KST)이므로 앞 19자를 잘라 T를 공백으로 치환한다.
  const formatDate = (v, len = 19) => (v || '').slice(0, len).replace('T', ' ');

  onBeforeUnmount(() => {
    stopPolling();
  });

  return {
    isAdmin, displayName, sidebarOpen, isLoading, loadError, toast, closeToast,
    datasets, selectedDataset, downloadingDatasetId, downloadingKind, isGenerating, generateProgress,
    qaItems, displayQaItems, qaTotal, qaPage, qaPageSize, qaTotalPages,
    statusFilter, typeFilter, undetectedOnly, undetectedCount,
    selectedQaIds, isAllSelected, isSelectingAll, toggleSelectAll, editingItem,
    approvedCount, datasetItemCount, showCreateModal, collections, createForm, goldsets, finalizeNote,
    genModels, genModelsLoading, loadGenModels,
    deleteDatasetTarget, isDeletingDataset,
    loadDatasets, loadCollections, selectDataset, downloadApprovedExcel, downloadTestsetExcel, loadQaItems, applyFilters, goToPage, toggleExpand,
    createDataset, approveItem, rejectItem, bulkApprove, bulkReject,
    regeneratingQaId, canRegenerate, regenerateLabel, regenerateItem,
    startEdit, toggleEditTag, saveEdit, cancelEdit, dismissEditFromBackdrop, finalizeDataset, deleteDataset,
    closeDeleteDatasetModal, confirmDeleteDataset, logout,
    // 2026.11.20(sooyeon.choi) 수정 - 합본 데이터셋
    mergeEnabled, mergeSelection, showMergeModal, mergeName, isMerging, mergeSelectedDatasets, mergeItemTotal,
    selectedIsMerged, isMerged, mergedSources, collectionLabel, canMergeSelect, isMergeSelected,
    toggleMergeSelect, clearMergeSelection, openMergeModal, submitMerge,
    // 2026.11.23(sooyeon.choi) 추가 - 질의ID 접두어 변경
    queryIdPrefix, mergePrefixClashes, prefixTarget, prefixInput, isSavingPrefix, openPrefixModal, closePrefixModal, savePrefix,
    statusLabel, typeLabel, reviewLabel, tagLabel, behaviorLabel, formatDate,
    EXPECTED_BEHAVIOR_OPTIONS, AVAILABLE_TAGS,
    // 2026.11.26 추가 - 상태별 개수·토스트 동작(실행 취소)·골드셋 확정 확인
    reviewCounts, runToastAction, showFinalizeModal, isFinalizing, openFinalizeModal, closeFinalizeModal,
    // 2026.12.04(sooyeon.choi) 추가 - 질의셋 업로드
    importEnabled, importAutoFillEnabled, showImportModal, isImporting, importError, importErrors,
    importSummary, importForm,
    canImport, setImportFile, openImportModal, closeImportModal, submitImport, clearImportSummary,
    isImported, importInfo, IMPORT_COLUMN_LABELS,
  };
};
