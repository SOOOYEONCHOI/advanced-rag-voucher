import { describe, expect, it } from 'vitest';
import { createMemoryHistory, createRouter } from 'vue-router';
import { resolveLoginRedirect } from '../../src/router/loginRedirect';

const component = { render: () => null };
const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    { path: '/chat', component, meta: { requiresUserAuth: true } },
    { path: '/admin/users', component, meta: { requiresAdminAuth: true } },
    { path: '/admin/members', component, meta: { requiresManagerAuth: true } },
    { path: '/admin/query-logs', component, meta: { requiresAdminOrManagerAuth: true } },
    { path: '/:pathMatch(.*)*', component },
  ],
});

describe('로그인 후 권한별 리다이렉트', () => {
  it.each([
    ['admin', '/admin/query-logs?feedback=like', '/admin/query-logs?feedback=like'],
    ['manager', '/admin/query-logs?feedback=like', '/admin/query-logs?feedback=like'],
    ['user', '/admin/query-logs', '/chat'],
    ['manager', '/admin/members', '/admin/members'],
    ['user', '/admin/members', '/chat'],
    ['admin', '/chat', '/admin/users'],
    ['manager', 'https://example.com', '/chat'],
    ['admin', '//example.com', '/admin/users'],
    ['user', '/unknown-path', '/chat'],
  ])('%s 역할에서 %s → %s', (role, redirect, expected) => {
    expect(resolveLoginRedirect(router, role, redirect)).toBe(expected);
  });
});
