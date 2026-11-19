export interface UserProfile {
  id: string
  username: string
  displayName: string
}

export interface KnowledgeBase {
  id: string
  name: string
  description: string
  documentCount: number
  chunkCount: number
  processingCount: number
  createdAt: string
  updatedAt: string
}

export interface OutlineNode {
  text: string
  level: number
  page: number | null
  children: OutlineNode[]
}

export interface WebLink {
  text: string
  href: string
  section: string | null
}

export interface ChunkPreview {
  index: number
  section: string | null
  page: number | null
  kind: string
  content: string
  headingPath?: string[]
  links?: WebLink[]
}

export interface DocumentPreview {
  sourceName: string
  counts: {
    heading: number
    paragraph: number
    list: number
    table: number
    code: number
    page: number
  }
  outline: OutlineNode[]
  chunks: ChunkPreview[]
  web?: {
    url: string
    canonicalUrl: string
    title: string
    contentHash: string
    crawledAt: string
    links: WebLink[]
  }
}

export interface LibraryDocument {
  id: string
  knowledgeBaseId: string
  name: string
  sourceType: 'file' | 'url'
  sourceUrl: string | null
  size: number
  status: 'pending' | 'processing' | 'completed' | 'failed'
  error: string | null
  chunkCount: number
  createdAt: string
}

export interface KnowledgeBaseDetail extends KnowledgeBase {
  documents: LibraryDocument[]
}

export interface DashboardData {
  knowledgeBaseCount: number
  documentCount: number
  chunkCount: number
  knowledgeBases: KnowledgeBase[]
  documents: LibraryDocument[]
}

export interface Source {
  documentId: string
  sourceName: string
  pageNumber: number | null
  section: string | null
  content: string
  score: number
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  sources: Source[]
  createdAt: string
}

export interface Conversation {
  id: string
  knowledgeBaseId: string
  title: string
  createdAt: string
  updatedAt: string
  messages?: ChatMessage[]
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await request(path, init)
  return response.json() as Promise<T>
}

export async function apiStream(path: string, init: RequestInit = {}) {
  return request(path, init)
}

export async function readNdjson<T>(response: Response, onEvent: (event: T) => void) {
  if (!response.body) return
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''
    for (const line of lines) {
      if (line.trim()) onEvent(JSON.parse(line) as T)
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer) as T)
}

async function request(path: string, init: RequestInit) {
  const headers = new Headers(init.headers)
  const token = localStorage.getItem('rag.token')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (!(init.body instanceof FormData) && !headers.has('Content-Type') && init.body) {
    headers.set('Content-Type', 'application/json')
  }
  const response = await fetch(path, { ...init, headers })
  if (response.status === 401 && path !== '/api/auth/login') {
    localStorage.removeItem('rag.token')
    if (location.pathname !== '/login') location.assign('/login')
  }
  if (!response.ok) throw new ApiError(response.status, await readError(response))
  return response
}

async function readError(response: Response) {
  try {
    const payload = (await response.json()) as { message?: unknown }
    if (Array.isArray(payload.message)) return payload.message.join('；')
    if (typeof payload.message === 'string' && payload.message.trim()) return payload.message
  } catch {
    return '请求没有完成'
  }
  return '请求没有完成'
}

export function formatWhen(value: string) {
  return new Date(value).toLocaleString('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function formatSize(size: number) {
  if (!size) return '网页'
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

export function sourceLabel(source: Source) {
  const parts = [source.sourceName]
  if (source.pageNumber) parts.push(`第 ${source.pageNumber} 页`)
  if (source.section) parts.push(source.section)
  return parts.join(' · ')
}
