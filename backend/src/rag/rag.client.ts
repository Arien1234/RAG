import { BadGatewayException, Injectable } from '@nestjs/common';
import { internalToken, ragServiceUrl } from '../config.js';
import { SourceRecord } from '../database/entities.js';

export interface RemoteStatus {
  status: 'pending' | 'processing' | 'completed' | 'failed';
  chunk_count: number;
  error: string | null;
  source_name?: string;
}

interface RemoteAnswer {
  answer: string;
  sources: Array<{
    document_id: string;
    source_name: string;
    page_number: number | null;
    section: string | null;
    content: string;
    score: number;
  }>;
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
    return result.sources.map((source) => this.presentSource(source));
  }

  async generate(input: {
    tenantId: string;
    kbId: string;
    question: string;
    history: Array<{ role: string; content: string }>;
    sources: SourceRecord[];
  }): Promise<string> {
    const result = (await this.request('/v1/generate', {
      method: 'POST',
      body: JSON.stringify({
        tenant_id: input.tenantId,
        kb_id: input.kbId,
        question: input.question,
        history: input.history,
        sources: input.sources.map((source) => ({
          document_id: source.documentId,
          source_name: source.sourceName,
          page_number: source.pageNumber,
          section: source.section,
          content: source.content,
          score: source.score,
        })),
      }),
    })) as { answer: string };
    return result.answer;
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
      sources: result.sources.map((source) => this.presentSource(source)),
    };
  }

  private presentSource(source: RemoteAnswer['sources'][number]): SourceRecord {
    return {
      documentId: source.document_id,
      sourceName: source.source_name,
      pageNumber: source.page_number,
      section: source.section,
      content: source.content,
      score: source.score,
    };
  }

  private async request(path: string, init: RequestInit) {
    const response = await this.raw(path, init);
    if (!response.ok) throw new BadGatewayException(await this.errorMessage(response));
    return response.json();
  }

  private raw(path: string, init: RequestInit = {}) {
    return fetch(`${ragServiceUrl}${path}`, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        'X-Internal-Token': internalToken,
        ...init.headers,
      },
      signal: AbortSignal.timeout(180_000),
    });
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
