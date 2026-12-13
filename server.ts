import { spawn, type ChildProcess } from 'node:child_process';
import crypto from 'node:crypto';
import http from 'node:http';
import path from 'node:path';
import express from 'express';
import { createServer as createViteServer } from 'vite';

const PORT = 3000;
const PYTHON_PORT = Number(process.env.JOBHUNTER_PYTHON_PORT || 8765);
const CSRF_TOKEN = process.env.JOBHUNTER_CSRF_TOKEN || crypto.randomBytes(24).toString('hex');

let pythonProc: ChildProcess | null = null;

function startPythonBackend(): void {
  const dataDir = process.env.JOBHUNTER_DATA_DIR || path.resolve(process.cwd(), '.jobhunter_data');
  pythonProc = spawn(
    'python3',
    ['-m', 'jobhunter', '--port', String(PYTHON_PORT), '--no-browser', '--no-tray'],
    {
      cwd: process.cwd(),
      env: {
        ...process.env,
        JOBHUNTER_DATA_DIR: dataDir,
        JOBHUNTER_CSRF_TOKEN: CSRF_TOKEN,
      },
      stdio: ['ignore', 'pipe', 'pipe'],
    },
  );
  pythonProc.stderr?.on('data', (chunk) => {
    const msg = chunk.toString().trim();
    if (msg) console.error('[JobHunter Python]', msg);
  });
  pythonProc.on('exit', (code) => {
    if (code !== null && code !== 0) {
      console.error(`[JobHunter Python] exited with code ${code}`);
    }
    pythonProc = null;
  });
}

async function waitForPython(maxWaitMs = 10000): Promise<void> {
  const start = Date.now();
  while (Date.now() - start < maxWaitMs) {
    const ok = await new Promise<boolean>((resolve) => {
      const req = http.get(`http://127.0.0.1:${PYTHON_PORT}/api/ping`, (res) => {
        res.resume();
        resolve(res.statusCode === 200);
      });
      req.on('error', () => resolve(false));
      req.setTimeout(500, () => {
        req.destroy();
        resolve(false);
      });
    });
    if (ok) return;
    await new Promise((r) => setTimeout(r, 200));
  }
}

async function bootstrap(): Promise<void> {
  startPythonBackend();
  await waitForPython();

  const app = express();

  // Proxy /api/* directly to the local Python 127.0.0.1 server
  app.use('/api', (req, res) => {
    const targetPath = `/api${req.url}`;
    const isStream = req.url.startsWith('/stream');
    if (isStream) {
      req.setTimeout(0);
      res.setTimeout(0);
    }
    const headers: Record<string, string | string[] | undefined> = {
      ...req.headers,
      host: `127.0.0.1:${PYTHON_PORT}`,
      'x-jobhunter-csrf': CSRF_TOKEN,
    };
    const proxyReq = http.request(
      {
        hostname: '127.0.0.1',
        port: PYTHON_PORT,
        path: targetPath,
        method: req.method,
        headers,
      },
      (proxyRes) => {
        res.status(proxyRes.statusCode || 500);
        for (const [k, v] of Object.entries(proxyRes.headers)) {
          if (v !== undefined) res.setHeader(k, v);
        }
        if (isStream) {
          res.flushHeaders();
        }
        proxyRes.pipe(res);
      },
    );
    if (isStream) {
      proxyReq.setTimeout(0);
    }
    proxyReq.on('error', (err) => {
      if (!res.headersSent) {
        res.status(502).json({ error: `Local Python service unavailable: ${err.message}` });
      }
    });
    res.on('close', () => {
      if (!proxyReq.destroyed) {
        proxyReq.destroy();
      }
    });
    req.pipe(proxyReq);
  });

  const isProd = process.env.NODE_ENV === 'production';
  if (isProd) {
    const distDir = path.resolve(process.cwd(), 'dist');
    app.use(express.static(distDir));
    app.use((_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  } else {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`Job Hunter preview server listening on port ${PORT} -> Python 127.0.0.1:${PYTHON_PORT}`);
  });
}

process.on('SIGINT', () => {
  pythonProc?.kill();
  process.exit(0);
});
process.on('SIGTERM', () => {
  pythonProc?.kill();
  process.exit(0);
});

bootstrap().catch((err) => {
  console.error('Failed to start preview server:', err);
  process.exit(1);
});
