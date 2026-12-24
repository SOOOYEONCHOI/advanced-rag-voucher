export const topics = [
  { collection_id: 1, collection_name: 'Topic A', qdrant_name: 'a' },
  { collection_id: 2, collection_name: 'Topic B', qdrant_name: 'b' },
];

const models = [
  { model_id: 'local', model_name: 'Local-LLM', provider: 'local', requires_api_key: false },
  { model_id: 'gpt', model_name: 'Mock GPT', provider: 'openai', requires_api_key: true },
];

export const citation = { citation_id: 1, document_name: 'Test document', page_number: 2, content: 'Test source' };
export const oldHistory = [
  { role: 'user', content: 'OLD_QUESTION' },
  { role: 'assistant', content: 'OLD_ANSWER [1]', log_id: 44, citations: [citation] },
];

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const encodeSse = (events) => events.map((event) => `data: ${typeof event === 'string' ? event : JSON.stringify(event)}\n\n`).join('');

export async function mockApi(page, { baseURL, role = 'user', session = true, variant = 'framework' }) {
  const state = {
    session,
    calls: [],
    pageErrors: [],
    history: {},
    delays: new Map(),
    failures: new Set(),
    counts: new Map(),
    modelSettings: {
      a: { model_id: 'local', has_api_key: false },
      b: { model_id: 'local', has_api_key: false },
    },
    saveResults: [],
    saveDelay: 0,
    resetStatus: 200,
    resetDelay: 0,
    streamDelay: 0,
    streamStatus: 200,
    events: [{ type: 'token', content: 'FINAL_ANSWER' }, { type: 'citations', data: [citation] }, { type: 'meta', log_id: 999 }, { type: 'done' }],
    total: 250,
    pageFailure: null,
  };

  page.on('pageerror', (error) => state.pageErrors.push(error.message));
  // Block external traffic, including CDNs, while allowing the local test SPA.
  await page.route('**/*', (route) => new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (!path.startsWith('/api/')) return route.fallback();
    const method = request.method();
    const collection = url.searchParams.get('collection_name') || '';
    const payload = ['POST', 'PUT', 'PATCH'].includes(method) ? request.postDataJSON() : null;
    const counter = `${path}:${collection}`;
    const count = (state.counts.get(counter) || 0) + 1;
    state.counts.set(counter, count);
    const key = `${counter}:${count}`;
    state.calls.push({ method, path, params: url.searchParams, payload });
    if (state.delays.has(key)) await sleep(state.delays.get(key));

    const profile = {
      user_id: 'mock', user_name: 'Mock user', role, department_id: 'd', department_name: 'Department',
      department_active: true, token_type: 'user_access', ui_type: 'standalone',
    };
    const department = { id: 'd', name: 'Department', is_active: true, user_count: state.total };
    if (variant === 'voucher') department.manager = { id: 'm', name: 'Manager' };
    else department.managers = [{ id: 'm', name: 'Manager' }];

    let data = {};
    let status = 200;
    if (state.failures.has(key)) {
      status = 500;
      data = { detail: 'delayed failure' };
    } else if (path === '/api/auth/me') {
      if (state.session) data = profile;
      else { status = 401; data = { detail: 'login required' }; }
    } else if (path === '/api/auth/session') {
      if (method === 'POST') { state.session = true; data = profile; }
      if (method === 'DELETE') state.session = false;
    } else if (path === '/api/query/collections') {
      data = { collections: topics };
    } else if (path === '/api/query/history') {
      data = { history: state.history[`${collection}:${count}`] ?? state.history[collection] ?? [] };
    } else if (path === '/api/query/start-questions') {
      data = { recommended: [`FAQ_${collection}`], popular: [] };
    } else if (path === '/api/models') {
      data = { models };
    } else if (path === '/api/user/llm-settings') {
      if (method === 'GET') data = { setting: state.modelSettings[collection] };
      else {
        await sleep(state.saveDelay);
        const result = state.saveResults.shift() || { status: 200, hasKey: true };
        status = result.status;
        if (status === 200) {
          data = { collection_name: payload.collection_name, model_id: payload.model_id, has_api_key: result.hasKey };
          state.modelSettings[payload.collection_name] = data;
        } else data = { detail: 'save failed' };
      }
    } else if (path === '/api/query/stream') {
      await sleep(state.streamDelay);
      if (state.streamStatus === 200) return route.fulfill({ status: 200, contentType: 'text/event-stream', body: encodeSse(state.events) });
      status = state.streamStatus;
      data = { detail: 'stream failed' };
    } else if (path === '/api/query/reset') {
      await sleep(state.resetDelay);
      status = state.resetStatus;
      if (status === 200) state.history[payload.collection_name] = [];
      else data = { detail: 'reset failed' };
    } else if (path.endsWith('/feedback')) {
      data = { feedback: payload.feedback };
    } else if (path === '/api/health') {
      data = { status: 'healthy' };
    } else if (path === '/api/admin/departments' || path === '/api/manager/department') {
      data = path === '/api/admin/departments' ? [department] : department;
    } else if (path === '/api/admin/summary') {
      data = { total_users: state.total, active_users: state.total, active_departments: 1, managed_departments: 1 };
    } else if (path === '/api/admin/users' || path === '/api/manager/members') {
      const pageNumber = Number(url.searchParams.get('page') || 1);
      const size = Number(url.searchParams.get('size') || 100);
      const start = (pageNumber - 1) * size;
      if (pageNumber === state.pageFailure) { status = 500; data = { detail: 'page load failure' }; }
      else {
        const items = Array.from({ length: Math.max(0, Math.min(size, state.total - start)) }, (_, index) => {
          const id = String(start + index + 1).padStart(3, '0');
          return { id: `user${id}`, name: `User ${id}`, role: 'user', department: { id: 'd', name: 'Department' }, is_active: true };
        });
        data = { items, total: state.total };
      }
    } else if (path === '/api/admin/query-logs/options') {
      data = { departments: [], collections: [], department };
    } else if (path === '/api/admin/query-logs') {
      data = { items: [], total: 0, summary: { total: 0, users: 0, responded: 0, likes: 0, dislikes: 0, comments: 0 } };
    } else if (path === '/api/user/ui-settings') {
      data = { ui_type: 'standalone' };
    } else if (path === '/api/collections' || path === '/api/ingest/collections') {
      data = { collections: [], total: 0 };
    } else if (path === '/api/ingest/documents') {
      data = { documents: [], total: 0 };
    } else if (path === '/api/ingest/options') {
      data = { excel_ingest_extensions: ['xlsx'], drawing_ingest_extensions: [] };
    } else if (method === 'GET' && (path.startsWith('/api/stats/me/') || path.startsWith('/api/admin/stats/'))) {
      data = { items: [], weeks: [], series: [], summary: {}, pagination: { total: 0, page: 1, page_size: 20 } };
    } else if (method === 'GET' && path.startsWith('/api/eval/')) {
      data = { items: [], models: [], total: 0 };
    } else {
      status = 404;
      data = { detail: 'Unmocked test API' };
    }
    return route.fulfill({ status, json: data });
  });

  return state;
}

export function posts(state, path) {
  return state.calls.filter((call) => call.method === 'POST' && call.path === path).map((call) => call.payload);
}
