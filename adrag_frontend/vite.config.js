import { defineConfig, loadEnv } from 'vite';
import vue from '@vitejs/plugin-vue';

export default defineConfig(({ mode }) => {
  const { API_PROXY_TARGET } = loadEnv(mode, process.cwd(), 'API_PROXY_TARGET');

  return {
    plugins: [vue()],
    build: {
      outDir: 'dist',
    },
    server: {
      port: 3001,
      open: true, // 개발 서버 시작 시 브라우저 자동 열기
      proxy: {
        '/api': {
          target: API_PROXY_TARGET,
          changeOrigin: true,
        },
      },
    },
  };
});
