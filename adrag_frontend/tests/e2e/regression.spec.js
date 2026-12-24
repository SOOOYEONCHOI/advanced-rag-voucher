import { test as baseTest, expect } from '@playwright/test';
import { citation, mockApi, oldHistory, posts } from './mockApi.js';

const test = baseTest.extend({
  role: ['user', { option: true }],
  authenticated: [true, { option: true }],
  state: async ({ page, baseURL, role, authenticated }, use, testInfo) => {
    const state = await mockApi(page, { baseURL, role, session: authenticated, variant: testInfo.config.metadata.projectVariant });
    await use(state);
    expect(state.pageErrors).toEqual([]);
  },
});

const topic = (page, index = 0) => page.locator('.history-item').nth(index);
const input = (page) => page.getByPlaceholder('질문을 입력하세요..');
const models = (page) => page.locator('.model-btn');
const historyMessage = (page) => page.locator('.message.assistant');

async function selectTopic(page, index = 0) {
  await topic(page, index).click();
  await expect(input(page)).toBeEnabled();
  await expect(models(page)).toBeEnabled();
}

async function openChat(page) {
  await page.goto('/chat');
  await selectTopic(page);
}

async function sendQuestion(page) {
  await input(page).fill('mock question');
  await page.getByRole('button', { name: '질문 전송' }).click();
}

async function waitForStreamEnd(page) {
  await expect(topic(page, 0)).toBeEnabled();
  await expect(topic(page, 1)).toBeEnabled();
}

const selectGpt = async (page) => {
  await models(page).click();
  await page.getByText('Mock GPT', { exact: true }).click();
};

for (const mode of ['done', 'legacy', 'truncated', 'http-error']) {
  test(`스트리밍 ${mode} 및 주제 변경 제한`, async ({ page, state }) => {
    state.streamDelay = 600;
    if (mode === 'legacy') state.events = [{ type: 'token', content: 'FINAL_ANSWER' }, '[DONE]'];
    if (mode === 'truncated') state.events = [{ type: 'token', content: 'PARTIAL_ANSWER [1]' }, { type: 'citations', data: [citation] }, { type: 'meta', log_id: 999 }];
    if (mode === 'http-error') state.streamStatus = 500;
    await openChat(page);
    await sendQuestion(page);
    await expect(topic(page, 1)).toBeDisabled();
    await topic(page, 1).dispatchEvent('click');
    await expect(topic(page, 0)).toHaveClass(/active/);
    await waitForStreamEnd(page);
    if (mode === 'truncated' || mode === 'http-error') {
      await expect(page.locator('.answer-error')).toHaveCount(1);
      await expect(page.getByText('PARTIAL_ANSWER', { exact: false })).toHaveCount(0);
      await expect(page.locator('.inline-citation')).toHaveCount(0);
      await expect(page.getByRole('button', { name: 'Like', exact: true })).toBeDisabled();
      await expect(page.getByRole('button', { name: 'Retry', exact: true })).toBeEnabled();
    } else {
      await expect(historyMessage(page)).toContainText('FINAL_ANSWER');
    }
    await selectTopic(page, 1);
    await expect(topic(page, 1)).toHaveClass(/active/);
  });
}

test('API 키 저장 실패 후 재시도 성공', async ({ page, state }) => {
  state.saveResults = [{ status: 500, hasKey: false }, { status: 200, hasKey: true }];
  await openChat(page);
  await selectGpt(page);
  // Password inputs have no implicit textbox role in browsers.
  await page.getByLabel('OpenAI API Key', { exact: true }).fill('sk-test-only');
  await page.locator('.api-key-save-btn').click();
  await expect(page.locator('.model-save-error')).toBeVisible();
  await expect(page.locator('.api-key-input')).toHaveValue('sk-test-only');
  await expect(page.locator('.api-key-saved-badge')).toHaveCount(0);
  await page.locator('.api-key-save-btn').click();
  await expect(page.locator('.model-selector-popup')).toBeHidden();
  await models(page).click();
  await expect(page.locator('.api-key-saved-badge')).toBeVisible();
  await models(page).click();
  await sendQuestion(page);
  await waitForStreamEnd(page);
  expect(posts(state, '/api/query/stream')[0]).not.toHaveProperty('openai_api_key');
});

test('성공 응답의 has_api_key가 false이면 저장 실패 처리', async ({ page, state }) => {
  state.saveResults = [{ status: 200, hasKey: false }];
  await openChat(page);
  await selectGpt(page);
  await page.locator('.api-key-input').fill('sk-test-only');
  await page.locator('.api-key-save-btn').click();
  await expect(page.locator('.model-save-error')).toBeVisible();
  await expect(page.locator('.api-key-input')).toHaveValue('sk-test-only');
  await expect(page.locator('.api-key-saved-badge')).toHaveCount(0);
});

test('기존 API 키 교체 실패 시 기존 상태와 입력을 유지', async ({ page, state }) => {
  state.modelSettings.a = { model_id: 'gpt', has_api_key: true };
  state.saveResults = [{ status: 500, hasKey: false }];
  await openChat(page);
  await models(page).click();
  await page.locator('.api-key-change-btn').click();
  await page.locator('.api-key-input').fill('sk-test-only');
  await page.locator('.api-key-save-btn').click();
  await expect(page.locator('.model-save-error')).toBeVisible();
  await expect(page.locator('.api-key-saved-badge')).toBeVisible();
  await expect(page.locator('.api-key-input')).toHaveValue('sk-test-only');
});

test('지연 저장 응답이 변경된 대화 주제에 영향을 주지 않는다', async ({ page, state }) => {
  state.saveDelay = 1000;
  await openChat(page);
  await selectGpt(page);
  await page.locator('.api-key-input').fill('sk-test-only');
  await page.locator('.api-key-save-btn').click();
  await expect(page.locator('.api-key-save-btn')).toBeDisabled();
  await selectTopic(page, 1);
  await expect.poll(() => state.modelSettings.a.has_api_key).toBe(true);
  await expect(page.locator('.selected-model-badge')).toContainText('Local-LLM');
  await selectGpt(page);
  await expect(page.locator('.api-key-input')).toBeVisible();
  await expect(page.locator('.api-key-saved-badge')).toHaveCount(0);
});

test('모델 저장 실패 후 기존 모델과 재시도 유지', async ({ page, state }) => {
  state.modelSettings.a = { model_id: 'gpt', has_api_key: true };
  state.saveResults = [{ status: 500, hasKey: false }, { status: 200, hasKey: true }];
  await openChat(page);
  await models(page).click();
  await page.getByText('Local-LLM', { exact: true }).click();
  await expect(page.locator('.model-save-error')).toBeVisible();
  await expect(page.locator('.selected-model-badge')).toContainText('Mock GPT');
  await page.getByText('Local-LLM', { exact: true }).click();
  await expect(page.locator('.model-selector-popup')).toBeHidden();
  await expect(page.locator('.selected-model-badge')).toContainText('Local-LLM');
});

for (const status of [200, 500]) {
  test(`대화 초기화 HTTP ${status}`, async ({ page, state }) => {
    state.history.a = oldHistory;
    state.resetStatus = status;
    state.resetDelay = 600;
    await openChat(page);
    await page.locator('.btn-reset-chat').click();
    await page.getByRole('button', { name: '확인', exact: true }).click();
    await expect(topic(page, 1)).toBeDisabled();
    await expect(input(page)).toBeDisabled();
    await waitForStreamEnd(page);
    expect(posts(state, '/api/query/reset')).toHaveLength(1);
    if (status === 500) {
      await expect(historyMessage(page)).toContainText('OLD_ANSWER');
      await expect(page.locator('.collection-notice.error')).toContainText('대화 초기화에 실패했습니다');
      await expect(page.locator('.inline-citation')).toHaveCount(1);
      state.resetStatus = 200;
      await page.locator('.btn-reset-chat').click();
      await page.getByRole('button', { name: '확인', exact: true }).click();
      await waitForStreamEnd(page);
    }
    await expect(historyMessage(page)).toHaveCount(0);
    await expect(page.getByText('FAQ_a', { exact: true })).toBeVisible();
  });
}

for (const role of ['admin', 'manager', 'user']) {
  test.describe(`${role} 로그인 리다이렉트`, () => {
    test.use({ role, authenticated: false });
    test('질의 로그 직접 URL에 권한별 접근', async ({ page, state }) => {
      await page.goto('/admin/query-logs?test=1');
      await page.locator('#userId').fill('mock');
      await page.locator('#password').fill('mock-pass');
      await page.locator('.btn-login').click();
      if (role === 'user') await expect(page).toHaveURL(/\/chat$/);
      else await expect(page).toHaveURL(/\/admin\/query-logs\?test=1$/);
    });
  });
}

test.describe('비로그인 접근', () => {
  test.use({ authenticated: false });

  test('외부 리다이렉트 거부', async ({ page, state }) => {
    await page.goto('/login?redirect=https%3A%2F%2Fexample.com');
    await page.locator('#userId').fill('mock');
    await page.locator('#password').fill('mock-pass');
    await page.locator('.btn-login').click();
    await expect(page).toHaveURL(/\/chat$/);
  });

  test('미등록 URL은 로그인 화면으로 이동', async ({ page, state }) => {
    await page.goto('/unknown-test?redirect=/admin/query-logs');
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.locator('#userId')).toBeVisible();
  });

  test('비밀번호 표시 버튼을 키보드로 조작', async ({ page, state }) => {
    await page.goto('/login');
    const button = page.getByRole('button', { name: '비밀번호 표시' });
    await button.focus();
    await button.press('Enter');
    await expect(page.locator('#password')).toHaveAttribute('type', 'text');
    await expect(page.getByRole('button', { name: '비밀번호 숨기기' })).toBeVisible();
  });
});

for (const role of ['admin', 'manager', 'user']) {
  test.describe(`${role} 미등록 URL`, () => {
    test.use({ role });
    test('세션의 역할에 맞는 기본 화면 이동', async ({ page, state }) => {
      await page.goto('/unknown-test');
      await expect(page).toHaveURL(role === 'admin' ? /\/admin\/users$/ : /\/chat$/);
      await expect(page.locator('#app')).not.toBeEmpty();
    });
  });
}

test('툴팁 이름 보존과 키보드 피드백', async ({ page, state }) => {
  state.history.a = oldHistory;
  await openChat(page);
  const like = page.getByRole('button', { name: 'Like', exact: true });
  await expect(like).toHaveAttribute('aria-label', 'Like');
  await expect(like).not.toHaveAttribute('title', 'Like');
  await like.focus();
  await like.press('Enter');
  await expect(like).toHaveAttribute('aria-pressed', 'true');
  await page.evaluate(() => {
    const button = document.createElement('button');
    button.id = 'dynamic-test';
    button.title = 'First name';
    document.body.appendChild(button);
    const explicit = document.createElement('button');
    explicit.id = 'explicit-test';
    explicit.title = 'Tooltip';
    explicit.setAttribute('aria-label', 'Own name');
    document.body.appendChild(explicit);
  });
  await expect(page.locator('#dynamic-test')).toHaveAttribute('aria-label', 'First name');
  await page.locator('#dynamic-test').evaluate((element) => { element.title = 'Second name'; });
  await expect(page.locator('#dynamic-test')).toHaveAttribute('aria-label', 'Second name');
  await expect(page.locator('#explicit-test')).toHaveAttribute('aria-label', 'Own name');
});

test('외부 네트워크 차단 상태에서 아이콘 CSS와 폰트를 자체 로딩', async ({ page, state, baseURL }) => {
  state.history.a = oldHistory;
  const externalRequests = [];
  page.on('request', (request) => {
    if (/^https?:/.test(request.url()) && new URL(request.url()).origin !== baseURL) externalRequests.push(request.url());
  });
  await openChat(page);
  await expect(page.locator('.fa-solid.fa-comments').first()).toBeVisible();
  await expect(page.locator('.fa-regular.fa-thumbs-up')).toBeVisible();
  const icons = await page.evaluate(async () => {
    await document.fonts.ready;
    const selectors = ['.fa-solid.fa-comments', '.fa-regular.fa-thumbs-up'];
    return {
      glyphs: selectors.map((selector) => {
        const style = getComputedStyle(document.querySelector(selector), '::before');
        return { family: style.fontFamily, content: style.content };
      }),
      loadedWeights: [...document.fonts].filter((face) => face.family.includes('Font Awesome 6 Free') && face.status === 'loaded').map((face) => face.weight),
      fontUrls: performance.getEntriesByType('resource').map((entry) => entry.name).filter((url) => /\.woff2?(?:\?|$)/i.test(url)),
    };
  });
  for (const glyph of icons.glyphs) {
    expect(glyph.family).toContain('Font Awesome 6 Free');
    expect(glyph.content).not.toBe('none');
    expect(glyph.content).not.toBe('normal');
  }
  expect(icons.loadedWeights).toEqual(expect.arrayContaining(['400', '900']));
  expect(icons.fontUrls.length).toBeGreaterThanOrEqual(2);
  expect(icons.fontUrls.every((url) => new URL(url).origin === baseURL)).toBe(true);
  expect(externalRequests).toEqual([]);
});

test('지연된 A 주제 이력이 B 주제를 덮어쓰지 않는다', async ({ page, state }) => {
  state.delays.set('/api/query/history:a:1', 800);
  state.history.a = [{ role: 'assistant', content: 'A_OLD' }];
  state.history.b = [{ role: 'assistant', content: 'B_CURRENT' }];
  await page.goto('/chat');
  await topic(page, 0).click();
  const oldHistoryResponse = page.waitForResponse((response) => response.url().includes('/api/query/history') && response.url().includes('collection_name=a'));
  await selectTopic(page, 1);
  await oldHistoryResponse;
  await expect(historyMessage(page)).toContainText('B_CURRENT');
  await expect(page.getByText('A_OLD', { exact: true })).toHaveCount(0);
});

test('A → B → A 순서가 바뀐 이력 응답 처리', async ({ page, state }) => {
  state.delays.set('/api/query/history:a:1', 1000);
  state.delays.set('/api/query/history:b:1', 800);
  state.history['a:1'] = [{ role: 'assistant', content: 'A_OLD' }];
  state.history['a:2'] = [{ role: 'assistant', content: 'A_LATEST' }];
  state.history.b = [{ role: 'assistant', content: 'B_OLD' }];
  await page.goto('/chat');
  let aResponses = 0;
  page.on('response', (response) => {
    if (response.url().includes('/api/query/history') && response.url().includes('collection_name=a')) aResponses++;
  });
  await topic(page, 0).click();
  await expect.poll(() => state.counts.get('/api/query/history:a') || 0).toBe(1);
  const oldB = page.waitForResponse((res) => res.url().includes('/api/query/history') && res.url().includes('collection_name=b'));
  await topic(page, 1).click();
  await topic(page, 0).click();
  await expect(input(page)).toBeEnabled();
  await oldB;
  await expect.poll(() => aResponses).toBe(2);
  await expect(historyMessage(page)).toContainText('A_LATEST');
  await expect(page.getByText('A_OLD', { exact: true })).toHaveCount(0);
  await expect(page.getByText('B_OLD', { exact: true })).toHaveCount(0);
});

for (const role of ['admin', 'manager']) {
  test.describe(`${role} 사용자 페이지 조회`, () => {
    test.use({ role });
    for (const total of [101, 250]) {
      test(`${total}명 조회 및 마지막 사용자 검색`, async ({ page, state }) => {
        state.total = total;
        await page.goto(role === 'admin' ? '/admin/users' : '/admin/members');
        const id = `user${total}`;
        await expect(page.getByText(id, { exact: true })).toBeVisible();
        const endpoint = role === 'admin' ? '/api/admin/users' : '/api/manager/members';
        const pages = state.calls.filter((call) => call.path === endpoint).map((call) => Number(call.params.get('page')));
        expect(pages).toEqual(total === 101 ? [1, 2] : [1, 2, 3]);
        await page.getByPlaceholder('이름 또는 아이디 검색').fill(id);
        await expect(page.locator('tbody tr')).toHaveCount(1);
      });
    }
  });
}

test.describe('관리자 운영관리자 후보와 조회 실패 복구', () => {
  test.use({ role: 'admin' });

  test('250번째 사용자를 프로젝트별 운영관리자 후보로 선택', async ({ page, state }, testInfo) => {
    await page.goto('/admin/users?dept=d');
    await expect(page.getByText('user250', { exact: true })).toBeVisible();
    const voucher = testInfo.config.metadata.projectVariant === 'voucher';
    await page.getByRole('button', { name: voucher ? /운영관리자 변경$/ : /운영관리자 관리$/ }).click();
    const select = voucher ? page.locator('.change-manager-dialog select') : page.getByLabel('운영관리자로 지정할 사용자');
    await expect(select.locator('option')).toHaveCount(250);
    await select.selectOption('user250');
    await expect(select).toHaveValue('user250');
  });

  test('후속 페이지 실패 시 이전에 조회한 목록 유지', async ({ page, state }) => {
    state.total = 101;
    await page.goto('/admin/users');
    await expect(page.getByText('user101', { exact: true })).toBeVisible();
    state.pageFailure = 2;
    await page.getByRole('button', { name: '새로고침' }).click();
    await expect(page.getByText('page load failure', { exact: true }).first()).toBeVisible();
    await expect(page.getByText('user101', { exact: true })).toBeVisible();
  });
});

for (const role of ['admin', 'manager', 'user']) {
  test.describe(`${role} 화면별 코드 로딩`, () => {
    test.use({ role });
    test('역할별 모든 화면이 빌드 산출물에서 열린다', async ({ page, state }, testInfo) => {
      test.setTimeout(45000);
      const userPages = [['/chat', 'RAG Assistant'], ['/statistics', '내 활동 현황']];
      if (testInfo.config.metadata.projectVariant === 'framework') userPages.push(['/settings/ui-integration', 'UI 연동 방식']);
      const routes = role === 'admin' ? [
        ['/admin/users', '사용자 권한 관리'], ['/admin/statistics', '통계 대시보드'],
        ['/admin/eval/datasets', '평가 데이터셋'], ['/admin/eval/runs', '평가 실행'],
        ['/admin/eval/dashboard', '평가 대시보드'], ['/admin/query-logs', '질의 로그'],
      ] : role === 'manager' ? [
        ...userPages, ['/admin', '문서 관리'], ['/admin/collections', '대화 주제 설정'],
        ['/admin/members', '부서 사용자 권한'], ['/admin/query-logs', '질의 로그'],
      ] : userPages;
      const failedAssets = [];
      page.on('response', (response) => {
        if (/\.(js|css)(?:\?|$)/.test(response.url()) && response.status() >= 400) failedAssets.push(response.url());
      });
      for (const [path, heading] of routes) {
        await page.goto(path);
        await expect(page.locator('h1')).toContainText(heading);
        expect(new URL(page.url()).pathname).toBe(path);
        expect(state.pageErrors).toEqual([]);
      }
      expect(failedAssets).toEqual([]);
    });
  });
}
