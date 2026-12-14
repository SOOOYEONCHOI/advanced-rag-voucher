// 2026.12.03(woojin.jung) 추가 - 질의 로그 조회 · 피드백 보기 · 엑셀 다운로드 (관리자: 전체 / 부서 운영관리자: 서버가 자기 부서로 고정)
import { authConfig, http } from './http';

export const queryLogApi = {
  options() {
    return http.get('/admin/query-logs/options', authConfig());
  },

  list(params = {}) {
    return http.get('/admin/query-logs', authConfig({ params }));
  },

  exportExcel(params = {}) {
    return http.get('/admin/query-logs/export', authConfig({ params, responseType: 'blob', timeout: 300000 }));
  },
};
