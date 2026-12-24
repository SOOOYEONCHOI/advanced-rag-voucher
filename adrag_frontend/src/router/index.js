// 2026.04.01(sooyeon.choi) 수정 - 멀티컬렉션 관리 기능 추가
// 2026.04.09(sooyeon.choi) 수정 - 통합 로그인 및 네비게이션 가드 추가
// 2026.06.17(sooyeon.choi) 수정: /admin/login 라우트를 제거하고 /login으로 통합
import { createRouter, createWebHistory } from 'vue-router';
import { ADMIN_HOME_PATH, resolveLoginRedirect } from './loginRedirect';
import { useAuthStore } from '../stores/authStore';
import LoginView from '../views/LoginView.vue';

// 인증 화면 이후 필요한 화면의 코드와 스타일을 해당 경로에서 로딩한다.
const ChatView = () => import('../views/ChatView.vue');
const AdminView = () => import('../views/AdminView.vue');
const CollectionSettingsView = () => import('../views/CollectionSettingsView.vue');
const UserPermissionsView = () => import('../views/UserPermissionsView.vue');
const StatisticsView = () => import('../views/StatisticsView.vue');
const AdminStatisticsView = () => import('../views/AdminStatisticsView.vue');
// 2026.07.22(sychoi) 추가 - RAG 평가 실행 화면
const EvalRunView = () => import('../views/EvalRunView.vue');
// 2026.07.22(sychoi) 추가 - RAG 평가 테스트셋 생성/검수 화면
const EvalDatasetView = () => import('../views/EvalDatasetView.vue');
// 2026.07.22(sychoi) 추가 - RAG 평가 추이/비교 대시보드
const EvalDashboardView = () => import('../views/EvalDashboardView.vue');
// 2026.12.03(woojin.jung) 추가 - 질의 로그 · 피드백 보기 · 엑셀 다운로드
const QueryLogView = () => import('../views/QueryLogView.vue');

export { ADMIN_HOME_PATH };

const routes = [
  { path: '/', redirect: '/login' },
  { path: '/chat', component: ChatView, meta: { requiresUserAuth: true } },
  { path: '/statistics', component: StatisticsView, meta: { requiresUserAuth: true } },
  { path: '/login', name: 'login', component: LoginView, meta: { public: true } },
  // 문서 관리·대화 주제 설정·부서 사용자 권한: 부서 운영관리자 전용 관리 화면
  // 2026.11.20(woojin.jung) 수정 - 일반 사용자 → 부서 운영관리자(일반 사용자는 접근 거부 안내)
  { path: '/admin', component: AdminView, meta: { requiresManagerAuth: true } },
  { path: '/admin/statistics', component: AdminStatisticsView, meta: { requiresAdminAuth: true } },
  { path: '/admin/collections', component: CollectionSettingsView, meta: { requiresManagerAuth: true } },
  // 2026.11.20(woojin.jung) 추가 - 부서 사용자 권한: 관리자 사용자 권한 화면을 자기 부서로 고정해 재사용
  { path: '/admin/members', component: UserPermissionsView, props: { mode: 'manager' }, meta: { requiresManagerAuth: true } },
  // 사용자 권한: 관리자 전용
  { path: '/admin/users', component: UserPermissionsView, meta: { requiresAdminAuth: true } },
  // 2026.07.22(sychoi) 추가 - RAG 평가 (관리자 전용)
  { path: '/admin/eval/datasets', component: EvalDatasetView, meta: { requiresAdminAuth: true } },
  { path: '/admin/eval/runs', component: EvalRunView, meta: { requiresAdminAuth: true } },
  { path: '/admin/eval/dashboard', component: EvalDashboardView, meta: { requiresAdminAuth: true } },
  // 2026.12.03(woojin.jung) 추가 - 질의 로그: 관리자(전체) · 부서 운영관리자(자기 부서, 서버가 범위 강제)
  { path: '/admin/query-logs', component: QueryLogView, meta: { requiresAdminOrManagerAuth: true } },
  { path: '/:pathMatch(.*)*', redirect: { name: 'login', query: {}, hash: '' } },
];

const router = createRouter({
  history: createWebHistory(),
  routes,
});

router.beforeEach(async (to, _from, next) => {
  const auth = useAuthStore();
  if (to.name === 'login') {
    const hasSession = await auth.syncUser();
    return hasSession ? next(resolveLoginRedirect(router, auth.role, to.query.redirect)) : next();
  }

  if (!auth.sessionReady && (to.meta.requiresAdminAuth || to.meta.requiresUserAuth || to.meta.requiresManagerAuth || to.meta.requiresAdminOrManagerAuth)) {
    await auth.syncUser();
  }
  const hasAdmin = auth.isAdmin;
  const hasUser = auth.hasUser;

  // 관리자는 사용자 권한과 관리자 통계 화면만 사용
  if (hasAdmin && to.path === '/chat') return next(ADMIN_HOME_PATH);

  // 관리자 전용 페이지
  if (to.meta.requiresAdminAuth) {
    if (hasAdmin) return next();
    if (hasUser) return next({ path: '/chat', query: { access_denied: '1' } });
    return next({ path: '/login', query: { redirect: to.fullPath } });
  }

  // 일반 사용자 전용 페이지
  if (to.meta.requiresUserAuth) {
    if (hasUser) return next();
    if (hasAdmin) return next(ADMIN_HOME_PATH);
    return next({ path: '/login', query: { redirect: to.fullPath } });
  }

  // 부서 운영관리자 전용 페이지 (역할은 로그인·/auth/me 응답 값, 실제 권한은 서버가 다시 검사)
  if (to.meta.requiresManagerAuth) {
    if (hasAdmin) return next(ADMIN_HOME_PATH);
    if (auth.isManager) return next();
    if (hasUser) return next({ path: '/chat', query: { access_denied: 'manager' } });
    return next({ path: '/login', query: { redirect: to.fullPath } });
  }

  // 2026.12.03(woojin.jung) 추가 - 관리자 · 부서 운영관리자 공용 페이지(질의 로그)
  if (to.meta.requiresAdminOrManagerAuth) {
    if (hasAdmin || auth.isManager) return next();
    if (hasUser) return next({ path: '/chat', query: { access_denied: 'manager' } });
    return next({ path: '/login', query: { redirect: to.fullPath } });
  }

  next();
});

export default router;
