import { spawn } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const scripts = ['dev:rag', 'dev:worker', 'dev:frontend', 'dev:backend']
const children = scripts.map((script) => {
  const child = spawn('pnpm', [script], {
    cwd: root,
    stdio: 'inherit',
    shell: true,
    env: process.env,
  })
  child.on('exit', (code, signal) => {
    if (signal) process.kill(process.pid, signal)
    else process.exit(code ?? 1)
  })
  return child
})

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => {
    for (const child of children) child.kill(signal)
  })
}
