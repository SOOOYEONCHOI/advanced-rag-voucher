import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve, sep } from 'node:path';
import { build, preview } from 'vite';

export default async function setupBuildServer() {
  const port = Number(process.env.ADRAG_E2E_PORT || 31927);
  const outDir = await mkdtemp(join(tmpdir(), 'werag-e2e-build-'));
  let server;

  async function cleanup() {
    if (server) {
      await new Promise((resolveClose) => {
        server.httpServer.close(resolveClose);
        server.httpServer.closeAllConnections();
      });
    }
    if (resolve(outDir).startsWith(resolve(tmpdir()) + sep)) {
      await rm(outDir, { recursive: true, force: true });
    }
  }

  try {
    await build({ mode: 'production', build: { outDir, emptyOutDir: true }, logLevel: 'warn' });
    // Serve the compiled SPA without the configured API proxy. Tests mock all API calls.
    server = await preview({
      configFile: false,
      build: { outDir },
      preview: { host: '127.0.0.1', port, strictPort: true, open: false },
    });
  } catch (error) {
    await cleanup();
    throw error;
  }

  return cleanup;
}
