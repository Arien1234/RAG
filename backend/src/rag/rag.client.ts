import { BadGatewayException, Injectable } from '@nestjs/common';
import { internalToken, ragServiceUrl } from '../config.js';
import { CitationReport, SourceRecord } from '../database/entities.js';

export interface RemoteStatus {
  status: 'pending' | 'processing' | 'completed' | 'failed';
  chunk_count: number;
  error: string | null;
  source_name?: string;
}

interface RemoteSource {
  document_id: string;
  source_name: string;
  page_number: number | null;
  section: string | null;
  content: string;
  score: number;
  chunk_id?: string | null;
  parent_id?: string | null;
}

interface RemoteCitation {
  grounded?: boolean;
  cited_indices?: number[];
  invalid_indices?: number[];
  mapped?: Array<{
    index: number;
    document_id: string;
    source_name: string;
    page_number: number | null;
    section: string | null;
    chunk_id?: string | null;
    excerpt: string;
  }>;
}

interface RemoteAnswer {
  answer: string;
  sources: RemoteSource[];
  citation?: RemoteCitation;
  refuse?: boolean;
}

@Injectable()
export class RagClient {
  async ingestFile(input: { documentId: string; tenantId: string; kbId: string; sourceName: string; path: string }) {
    await this.request('/v1/ingest', {
      method: 'POST',
      body: JSON.stringify({
        document_id: input.documentId,
        tenant_id: input.tenantId,
        kb_id: input.kbId,
        source_name: input.sourceName,
        path: input.path,
      }),
    });
  }

  async ingestUrl(input: {
    documentId: string;
    tenantId: string;
    kbId: string;
    url: string;
    previousHash?: string | null;
    force?: boolean;
  }) {
    await this.request('/v1/ingest-url', {
      method: 'POST',
      body: JSON.stringify({
        document_id: input.documentId,
        tenant_id: input.tenantId,
        kb_id: input.kbId,
        url: input.url,
        previous_hash: input.previousHash ?? null,
        force: input.force ?? false,
      }),
    });
  }

  async status(documentId: string): Promise<RemoteStatus | null> {
    const response = await this.raw(`/v1/documents/${documentId}`);
    if (response.status === 404) return null;
    if (!response.ok) throw new BadGatewayException(await this.errorMessage(response));
    return (await response.json()) as RemoteStatus;
  }

  async remove(documentId: string, tenantId: string, kbId: string) {
    const params = new URLSearchParams({ tenant_id: tenantId, kb_id: kbId });
    const response = await this.raw(`/v1/documents/${documentId}?${params.toString()}`, { method: 'DELETE' });
    if (!response.ok && response.status !== 404) {
      throw new BadGatewayException(await this.errorMessage(response));
    }
  }

  async listModels() {
    return this.request('/v1/models', { method: 'GET' }) as Promise<{
      models: Array<{ name: string; size?: number; modified_at?: string }>;
      current: Record<string, unknown>;
    }>;
  }

  async getSettings() {
    return this.request('/v1/settings', { method: 'GET' }) as Promise<Record<string, unknown>>;
  }

  async updateSettings(patch: Record<string, unknown>) {
    const body = Object.fromEntries(Object.entries(patch).filter(([, value]) => value !== undefined));
    return this.request('/v1/settings', {
      method: 'PUT',
      body: JSON.stringify(body),
    }) as Promise<Record<string, unknown>>;
  }

  async retrieve(input: { tenantId: string; kbId: string; question: string }): Promise<SourceRecord[]> {
    const result = (await this.request('/v1/retrieve', {
      method: 'POST',
      body: JSON.stringify({
        tenant_id: input.tenantId,
        kb_id: input.kbId,
        question: input.question,
        history: [],
      }),
    })) as { sources: RemoteAnswer['sources'] };
    return result.sources.map((source, index) => this.presentSource(source, index));
  }

  async generate(input: {
    tenantId: string;
    kbId: string;
    question: string;
    history: Array<{ role: string; content: string }>;
    sources: SourceRecord[];
    onDelta?: (text: string) => void;
    signal?: AbortSignal;
  }): Promise<{ answer: string; citation: CitationReport | null; refuse: boolean; stopped?: boolean }> {
    const body = JSON.stringify({
      tenant_id: input.tenantId,
      kb_id: input.kbId,
      question: input.question,
      history: input.history,
      sources: input.sources.map((source, index) => ({
        document_id: source.documentId,
        source_name: source.sourceName,
        page_number: source.pageNumber,
        section: source.section,
        content: source.content,
        score: source.score,
        chunk_id: source.chunkId ?? null,
        parent_id: source.parentId ?? null,
        index: source.index ?? index + 1,
      })),
    });
    const response = await this.raw('/v1/generate/stream', { method: 'POST', body, signal: input.signal });
    if (!response.ok) throw new BadGatewayException(await this.errorMessage(response));
    if (!response.body) throw new BadGatewayException('检索服务没有返回正文');

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let answer = '';
    let finalAnswer = '';
    let refuse = false;
    let citation: CitationReport | null = null;
    const consume = (event: {
      type?: string;
      text?: string;
      answer?: string;
      refuse?: boolean;
      citation?: RemoteCitation;
    }) => {
      if (event.type === 'error' && event.text) throw new BadGatewayException(event.text);
      if (event.type === 'delta' && event.text) {
        answer += event.text;
        input.onDelta?.(event.text);
      }
      if (event.type === 'meta') {
        if (typeof event.answer === 'string' && event.answer.trim()) finalAnswer = event.answer.trim();
        refuse = Boolean(event.refuse);
        if (event.citation) citation = this.presentCitation(event.citation);
      }
    };
    try {
      while (true) {
        if (input.signal?.aborted) {
          try {
            await reader.cancel();
          } catch {
            /* ignore */
          }
          break;
        }
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() ?? '';
        for (const line of lines) {
          if (!line.trim()) continue;
          consume(JSON.parse(line));
        }
      }
      if (buffer.trim()) consume(JSON.parse(buffer));
    } catch (error) {
      if (this.isAbortError(error) || input.signal?.aborted) {
        const partial = (finalAnswer || answer).trim();
        if (!partial) throw error;
        return { answer: partial, citation, refuse, stopped: true };
      }
      throw error;
    }
    const cleaned = (finalAnswer || answer).trim();
    if (input.signal?.aborted) {
      if (!cleaned) throw this.abortError();
      return { answer: cleaned, citation, refuse, stopped: true };
    }
    if (!cleaned) throw new BadGatewayException('聊天模型没有返回内容');
    return { answer: cleaned, citation, refuse };
  }

  private isAbortError(error: unknown) {
    if (!error || typeof error !== 'object') return false;
    const name = (error as { name?: string }).name || '';
    return name === 'AbortError' || name === 'TimeoutError';
  }

  private abortError() {
    const error = new Error('生成已停止');
    error.name = 'AbortError';
    return error;
  }

  async evaluationRun(body: Record<string, unknown>) {
    return this.request('/v1/evaluation/run', { method: 'POST', body: JSON.stringify(body) });
  }

  async evaluationCompare(body: Record<string, unknown>) {
    return this.request('/v1/evaluation/compare', { method: 'POST', body: JSON.stringify(body) });
  }

  async chat(input: {
    tenantId: string;
    kbId: string;
    question: string;
    history: Array<{ role: string; content: string }>;
  }): Promise<{ answer: string; sources: SourceRecord[] }> {
    const result = (await this.request('/v1/chat', {
      method: 'POST',
      body: JSON.stringify({
        tenant_id: input.tenantId,
        kb_id: input.kbId,
        question: input.question,
        history: input.history,
      }),
    })) as RemoteAnswer;
    return {
      answer: result.answer,
      sources: result.sources.map((source, index) => this.presentSource(source, index)),
    };
  }

  private presentSource(source: RemoteSource, index = 0): SourceRecord {
    return {
      documentId: source.document_id,
      sourceName: source.source_name,
      pageNumber: source.page_number,
      section: source.section,
      content: source.content,
      score: source.score,
      chunkId: source.chunk_id ?? null,
      parentId: source.parent_id ?? null,
      index: index + 1,
    };
  }

  private presentCitation(citation: RemoteCitation): CitationReport {
    return {
      grounded: citation.grounded,
      citedIndices: citation.cited_indices,
      invalidIndices: citation.invalid_indices,
      mapped: (citation.mapped || []).map((item) => ({
        index: item.index,
        documentId: item.document_id,
        sourceName: item.source_name,
        pageNumber: item.page_number,
        section: item.section,
        chunkId: item.chunk_id ?? null,
        excerpt: item.excerpt,
      })),
    };
  }

  private async request(path: string, init: RequestInit) {
    const response = await this.raw(path, init);
    if (!response.ok) throw new BadGatewayException(await this.errorMessage(response));
    return response.json();
  }

  private async raw(path: string, init: RequestInit = {}) {
    try {
      // qwen3.5:9b on CPU can exceed 3 minutes for first load + long answers
      const timeout = AbortSignal.timeout(600_000);
      const signal =
        init.signal && typeof AbortSignal.any === 'function'
          ? AbortSignal.any([timeout, init.signal])
          : (init.signal ?? timeout);
      return await fetch(`${ragServiceUrl}${path}`, {
        ...init,
        headers: {
          'Content-Type': 'application/json',
          'X-Internal-Token': internalToken,
          ...init.headers,
        },
        signal,
      });
    } catch (error) {
      const name = error instanceof Error ? error.name : '';
      const message = error instanceof Error ? error.message : String(error);
      const cause = error instanceof Error ? (error as Error & { cause?: { code?: string; message?: string } }).cause : undefined;
      const detail = [cause?.code, cause?.message].filter(Boolean).join(' ');
      if (name === 'AbortError' && !/timeout/i.test(message)) {
        throw error;
      }
      if (name === 'TimeoutError' || /aborted due to timeout/i.test(message)) {
        throw new BadGatewayException('本地模型生成超时。已按本机内存限制关闭思考并缩小上下文，请再试一次。');
      }
      if (/fetch failed/i.test(message)) {
        throw new BadGatewayException(
          detail
            ? `连不上检索服务（${detail}）。多半是内存不够把连接撑断了，已改为 qwen3.5:9b 小上下文直出，请再问一次。`
            : '连不上检索服务。多半是内存不够把连接撑断了，已改为 qwen3.5:9b 小上下文直出，请再问一次。',
        );
      }
      throw new BadGatewayException(detail || message || '检索服务暂时不可用');
    }
  }

  private async errorMessage(response: Response): Promise<string> {
    const text = await response.text();
    try {
      const parsed = JSON.parse(text) as { detail?: unknown; message?: unknown };
      const detail = parsed.detail ?? parsed.message;
      if (typeof detail === 'string' && detail.trim()) return detail;
    } catch {
      return text || '检索服务暂时不可用';
    }
    return text || '检索服务暂时不可用';
  }
}
