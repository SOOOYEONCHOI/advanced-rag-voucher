// 2026.12.03(woojin.jung) 추가 - 질의 로그 · 피드백 보기 · 엑셀 다운로드
//   (docs/admin_UI-질의로그_피드백_20261203.html)
//   - 관리자: 전체 부서(부서 선택 가능) / 부서 운영관리자: 자기 부서 고정(서버가 범위를 강제)
//   - 피드백 보기는 별도 화면 없이 피드백 필터로 본다
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useToast } from './useToast';
import { queryLogApi } from '../api/queryLogApi';
import { feedbackReasonLabel } from '../constants/feedbackReasons';
import { useAuthStore } from '../stores/authStore';

const PAGE_SIZE = 20;
export const QUICK_RANGES = [
  { days: 1, label: '오늘' },
  { days: 7, label: '7일' },
  { days: 30, label: '30일' },
  { days: 90, label: '90일' },
];

const toDateInput = (date) => {
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
};
const daysAgo = (days) => {
  const date = new Date();
  date.setDate(date.getDate() - days);
  return toDateInput(date);
};

const getErrorMessage = async (error, fallback) => {
  let detail = error.response?.data?.detail;
  if (error.response?.data instanceof Blob) {
    try {
      detail = JSON.parse(await error.response.data.text()).detail;
    } catch {
      detail = null;
    }
  }
  return (typeof detail === 'string' ? detail : detail?.message) || fallback;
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
  return fallback;
};

export const useQueryLogs = ({ router }) => {
  const authStore = useAuthStore();
  const isAdmin = computed(() => authStore.isAdmin);
  const displayName = computed(() => authStore.displayName);
  const sidebarOpen = ref(false);

  // ── 조회 조건 ──
  const startDate = ref(daysAgo(6));
  const endDate = ref(daysAgo(0));
  const quickRange = ref(7);
  const departmentId = ref('');
  const collectionId = ref('');
  const feedback = ref('');
  const search = ref('');
  const appliedSearch = ref('');
  const page = ref(1);

  const departments = ref([]);
  const collections = ref([]);
  const myDepartment = ref(null);

  const items = ref([]);
  const total = ref(0);
  const summary = ref({ total: 0, users: 0, responded: 0, likes: 0, dislikes: 0, comments: 0 });
  const loading = ref(false);
  const loadError = ref('');

  const { toast, showToast, closeToast } = useToast();

  const dateError = computed(() => (startDate.value && endDate.value && endDate.value < startDate.value ? '종료일이 시작일보다 빠릅니다.' : ''));
  const totalPages = computed(() => Math.max(1, Math.ceil(total.value / PAGE_SIZE)));
  const responseRate = computed(() => (summary.value.total ? `${((summary.value.responded / summary.value.total) * 100).toFixed(1)}%` : '-'));
  const scopeName = computed(() => {
    if (!isAdmin.value) return myDepartment.value?.name || '소속 부서';
    return departments.value.find((d) => d.id === departmentId.value)?.name || '전체 부서';
  });

  const queryParams = () => {
    const params = { start_date: startDate.value, end_date: endDate.value };
    if (isAdmin.value && departmentId.value) params.department_id = departmentId.value;
    if (collectionId.value !== '') params.collection_id = collectionId.value;
    if (feedback.value) params.feedback = feedback.value;
    if (appliedSearch.value) params.search = appliedSearch.value;
    return params;
  };

  let requestSeq = 0;
  const loadLogs = async () => {
    if (dateError.value || !startDate.value || !endDate.value) return;
    const seq = ++requestSeq;
    loading.value = true;
    loadError.value = '';
    try {
      const { data } = await queryLogApi.list({ ...queryParams(), page: page.value, size: PAGE_SIZE });
      if (seq !== requestSeq) return;
      items.value = data.items || [];
      total.value = data.total || 0;
      summary.value = data.summary || summary.value;
    } catch (error) {
      if (seq !== requestSeq) return;
      loadError.value = await getErrorMessage(error, '질의 로그를 불러오지 못했습니다.');
    } finally {
      if (seq === requestSeq) loading.value = false;
    }
  };

  const loadOptions = async () => {
    try {
      const { data } = await queryLogApi.options();
      departments.value = data.departments || [];
      collections.value = data.collections || [];
      myDepartment.value = data.department || null;
    } catch (error) {
      loadError.value = await getErrorMessage(error, '조회 조건을 불러오지 못했습니다.');
    }
  };

  const refresh = () => Promise.all([loadOptions(), loadLogs()]);

  // 조건이 바뀌면 1페이지부터 다시 조회
  const resetAndLoad = () => {
    if (page.value !== 1) page.value = 1;
    else loadLogs();
  };
  watch([startDate, endDate, departmentId, collectionId, feedback, appliedSearch], resetAndLoad);
  watch(page, loadLogs);

  let searchTimer = null;
  watch(search, (value) => {
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      appliedSearch.value = value.trim();
    }, 350);
  });

  const setQuickRange = (days) => {
    quickRange.value = days;
    startDate.value = daysAgo(days - 1);
    endDate.value = daysAgo(0);
  };
  const onDateInput = () => {
    quickRange.value = null;
  };

  const goToPage = (target) => {
    if (target < 1 || target > totalPages.value || target === page.value) return;
    page.value = target;
  };
  // 1 … (현재-1, 현재, 현재+1) … 마지막
  const pageButtons = computed(() => {
    const last = totalPages.value;
    const current = page.value;
    const pages = new Set([1, last, current - 1, current, current + 1].filter((p) => p >= 1 && p <= last));
    const sorted = [...pages].sort((a, b) => a - b);
    const result = [];
    sorted.forEach((p, i) => {
      if (i > 0 && p - sorted[i - 1] > 1) result.push(null);
      result.push(p);
    });
    return result;
  });

  // ── 상세 모달 (목록 값 사용, 같은 페이지 안에서 이전·다음) ──
  const detailIndex = ref(-1);
  const detailItem = computed(() => items.value[detailIndex.value] || null);
  const openDetail = (index) => {
    detailIndex.value = index;
  };
  const closeDetail = () => {
    detailIndex.value = -1;
  };
  const moveDetail = (delta) => {
    const next = detailIndex.value + delta;
    if (next >= 0 && next < items.value.length) detailIndex.value = next;
  };
  watch(items, closeDetail);

  // ── 엑셀 다운로드 ──
  const showDownloadConfirm = ref(false);
  const downloading = ref(false);
  const filterLabels = computed(() => ({
    department: isAdmin.value ? (departmentId.value ? scopeName.value : '모든 부서') : `${scopeName.value} (소속 부서만)`,
    collection: collections.value.find((c) => String(c.id) === String(collectionId.value))?.name || '모든 대화 주제',
    feedback: { like: '좋아요', dislike: '별로에요', comment: '의견 있음', none: '피드백 없음' }[feedback.value] || '모든 피드백',
  }));

  const downloadExcel = async () => {
    if (downloading.value) return;
    downloading.value = true;
    try {
      const response = await queryLogApi.exportExcel(queryParams());
      const filename = responseFilename(response.headers['content-disposition'], 'query_logs.xlsx');
      const url = window.URL.createObjectURL(response.data);
      const link = document.createElement('a');
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
      showDownloadConfirm.value = false;
      showToast(`${filename} (${total.value.toLocaleString('ko-KR')}건)을 내려받았습니다.`);
    } catch (error) {
      showToast(await getErrorMessage(error, '엑셀 다운로드에 실패했습니다.'), 'error');
    } finally {
      downloading.value = false;
    }
  };

  // ── 표시용 ──
  const formatDate = (value) => (value || '').slice(0, 10); // YYYY-MM-DD
  const formatTime = (value) => (value || '').slice(11, 16);
  const formatDateTime = (value) => (value ? `${formatDate(value)} ${(value || '').slice(11, 19)}` : '-');
  const outcomeTone = (code) => (code === 'success' ? 'ok' : ['no_context', 'guardrail_blocked', 'cancelled', 'validation_error'].includes(code) ? 'warn' : 'err');
  const reasonLabel = (item, code) => feedbackReasonLabel(item.feedback, code);

  const logout = async () => {
    await authStore.logoutAny();
    router.push('/login');
  };

  onMounted(refresh);
  onBeforeUnmount(() => {
    if (searchTimer) clearTimeout(searchTimer);
  });

  return {
    QUICK_RANGES,
    isAdmin,
    displayName,
    sidebarOpen,
    logout,
    startDate,
    endDate,
    quickRange,
    setQuickRange,
    onDateInput,
    dateError,
    departmentId,
    collectionId,
    feedback,
    search,
    departments,
    collections,
    scopeName,
    items,
    total,
    summary,
    responseRate,
    loading,
    loadError,
    refresh,
    page,
    totalPages,
    pageButtons,
    goToPage,
    detailIndex,
    detailItem,
    openDetail,
    closeDetail,
    moveDetail,
    showDownloadConfirm,
    downloading,
    filterLabels,
    downloadExcel,
    toast,
    closeToast,
    formatDate,
    formatTime,
    formatDateTime,
    outcomeTone,
    reasonLabel,
  };
};
