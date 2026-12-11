import { spawn } from 'node:child_process'
import { createConnection } from 'node:net'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')

const PORTS = [
  { name: 'frontend (Vite)', port: 5173 },
  { name: 'backend (Nest)', port: 3100 },
  { name: 'rag-service (FastAPI)', port: 8010 },
]

function isPortFree(port) {
  return new Promise((resolvePort) => {
    const socket = createConnection({ host: '127.0.0.1', port })
    socket.once('connect', () => {
      socket.destroy()
      resolvePort(false)
    })
    socket.once('error', () => {
      resolvePort(true)
    })
  })
}

async function assertPortsFree() {
  const busy = []
  for (const item of PORTS) {
    if (!(await isPortFree(item.port))) {
      busy.push(`${item.name} :${item.port}`)
    }
  }
  if (busy.length) {
    console.error(
      [
        '[dev] Refusing to start: required ports are already in use.',
        ...busy.map((line) => `  - ${line}`),
        'Stop the old processes (or close previous `pnpm dev`) and retry.',
      ].join('\n'),
    )
    process.exit(1)
  }
}

await assertPortsFree()

const scripts = ['dev:rag', 'dev:worker', 'dev:frontend', 'dev:backend']
const children = []
let shuttingDown = false

function shutdown(code = 0) {
  if (shuttingDown) return
  shuttingDown = true
  for (const child of children) {
    try {
      child.kill('SIGTERM')
    } catch {
      // ignore
    }
  }
  process.exit(code)
}

for (const script of scripts) {
  const child = spawn('pnpm', [script], {
    cwd: root,
    stdio: 'inherit',
    shell: true,
    env: process.env,
  })
  children.push(child)
  child.on('exit', (code, signal) => {
    if (shuttingDown) return
    if (signal) {
      console.error(`[dev] ${script} stopped by signal ${signal}`)
      shutdown(1)
      return
    }
    if (code && code !== 0) {
      console.error(`[dev] ${script} exited with code ${code}; stopping the rest of the stack.`)
      shutdown(code)
    }
  })
}

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => shutdown(0))
}
