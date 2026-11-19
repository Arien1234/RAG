import { BadRequestException, Injectable, NotFoundException } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { existsSync } from 'node:fs';
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { extname, join, resolve } from 'node:path';
import { randomUUID } from 'node:crypto';
import { In, Repository } from 'typeorm';
import { repoRoot, uploadRoot } from '../config.js';
import { Conversation, DocumentRecord, KnowledgeBase, Message, User } from '../database/entities.js';
import { RagClient } from '../rag/rag.client.js';

const allowedExtensions = new Set(['.pdf', '.docx', '.txt', '.md', '.markdown', '.xlsx', '.pptx', '.html', '.htm', '.csv']);

@Injectable()
export class KnowledgeService {
  private rechunkQueue: Promise<void> = Promise.resolve();
  private rechunkStarted = new Set<string>();

  constructor(
    @InjectRepository(KnowledgeBase) private readonly bases: Repository<KnowledgeBase>,
    @InjectRepository(DocumentRecord) private readonly documents: Repository<DocumentRecord>,
    @InjectRepository(Conversation) private readonly conversations: Repository<Conversation>,
    @InjectRepository(Message) private readonly messages: Repository<Message>,
    private readonly rag: RagClient,
  ) {}

  async dashboard(user: User) {
    const bases = await this.list(user);
    const recentDocuments = await this.documents.find({
      where: { knowledgeBaseId: In(bases.map((item) => item.id).concat('00000000-0000-0000-0000-000000000000')) },
      order: { createdAt: 'DESC' },
      take: 6,
    });
    return {
      knowledgeBaseCount: bases.length,
      documentCount: bases.reduce((sum, item) => sum + item.documentCount, 0),
      chunkCount: bases.reduce((sum, item) => sum + item.chunkCount, 0),
      knowledgeBases: bases.slice(0, 4),
      documents: recentDocuments.map((item) => this.presentDocument(item)),
    };
  }

  async list(user: User) {
    const bases = await this.bases.find({ where: { ownerId: user.id }, order: { updatedAt: 'DESC' } });
    if (bases.length === 0) return [];
    const documents = await this.documents.find({ where: { knowledgeBaseId: In(bases.map((item) => item.id)) } });
    return bases.map((base) => {
      const owned = documents.filter((item) => item.knowledgeBaseId === base.id);
      return {
        ...this.presentBase(base),
        documentCount: owned.length,
        chunkCount: owned.reduce((sum, item) => sum + item.chunkCount, 0),
        processingCount: owned.filter((item) => item.status === 'pending' || item.status === 'processing').length,
      };
    });
  }

  async create(user: User, name: string, description = '') {
    const base = await this.bases.save(
      this.bases.create({
        id: randomUUID(),
        name: name.trim(),
        description: description.trim(),
        ownerId: user.id,
      }),
    );
    return { ...this.presentBase(base), documentCount: 0, chunkCount: 0, processingCount: 0 };
  }

  async get(user: User, id: string) {
    const base = await this.requireBase(user, id);
    const documents = await this.documentsFor(base.id);
    return {
      ...this.presentBase(base),
      documentCount: documents.length,
      chunkCount: documents.reduce((sum, item) => sum + item.chunkCount, 0),
      processingCount: documents.filter((item) => item.status === 'pending' || item.status === 'processing').length,
      documents,
    };
  }

  async remove(user: User, id: string) {
    const base = await this.requireBase(user, id);
    const documents = await this.documents.find({ where: { knowledgeBaseId: base.id } });
    for (const document of documents) {
      await this.deleteStoredFile(document);
      await this.rag.remove(document.id, user.id, base.id).catch(() => undefined);
    }
    const conversations = await this.conversations.find({ where: { knowledgeBaseId: base.id } });
    if (conversations.length > 0) {
      await this.messages.delete({ conversationId: In(conversations.map((item) => item.id)) });
      await this.conversations.delete({ knowledgeBaseId: base.id });
    }
    await this.documents.delete({ knowledgeBaseId: base.id });
    await this.bases.delete({ id: base.id });
    return { deleted: true };
  }

  async addFile(user: User, knowledgeBaseId: string, file: { originalname: string; size: number; buffer: Buffer }) {
    const base = await this.requireBase(user, knowledgeBaseId);
    const originalName = decodeFileName(file.originalname);
    const extension = extname(originalName).toLowerCase();
    if (!allowedExtensions.has(extension)) {
      throw new BadRequestException('支持 PDF、Word、Excel、PPT、TXT、Markdown、CSV 和 HTML');
    }
    const id = randomUUID();
    const directory = join(uploadRoot(), base.id, id);
    const storedPath = join(directory, safeName(originalName));
    await mkdir(directory, { recursive: true });
    await writeFile(storedPath, file.buffer);
    const document = await this.documents.save(
      this.documents.create({
        id,
        knowledgeBaseId: base.id,
        originalName,
        storedPath,
        sourceType: 'file',
        sourceUrl: null,
        size: file.size,
        status: 'pending',
        error: null,
        chunkCount: 0,
      }),
    );
    await this.bases.update({ id: base.id }, { updatedAt: new Date() });
    return this.startIngest(document, () =>
      this.rag.ingestFile({
        documentId: document.id,
        tenantId: user.id,
        kbId: base.id,
        sourceName: originalName,
        path: storedPath,
      }),
    );
  }

  async addUrl(user: User, knowledgeBaseId: string, url: string) {
    const base = await this.requireBase(user, knowledgeBaseId);
    const existing = await this.documents.findOne({
      where: { knowledgeBaseId: base.id, sourceType: 'url', sourceUrl: url },
      order: { createdAt: 'DESC' },
    });
    if (existing && (existing.status === 'pending' || existing.status === 'processing')) {
      return this.presentDocument(existing);
    }
    const document =
      existing ??
      (await this.documents.save(
        this.documents.create({
          id: randomUUID(),
          knowledgeBaseId: base.id,
          originalName: url,
          storedPath: null,
          sourceType: 'url',
          sourceUrl: url,
          size: 0,
          status: 'pending',
          error: null,
          chunkCount: 0,
        }),
      ));
    document.status = 'pending';
    document.error = null;
    await this.documents.save(document);
    await this.bases.update({ id: base.id }, { updatedAt: new Date() });
    const previousHash = await this.savedContentHash(document.id);
    return this.startIngest(document, () =>
      this.rag.ingestUrl({
        documentId: document.id,
        tenantId: user.id,
        kbId: base.id,
        url,
        previousHash,
      }),
    );
  }

  async rechunk(user: User, documentId: string) {
    const document = await this.requireDocument(user, documentId);
    if (document.status === 'pending' || document.status === 'processing') return this.presentDocument(document);
    document.status = 'pending';
    document.error = null;
    await this.documents.save(document);
    this.enqueueRechunk(user.id, document.id);
    return this.presentDocument(document);
  }

  async rechunkLibrary(user: User, knowledgeBaseId: string) {
    const base = await this.requireBase(user, knowledgeBaseId);
    const documents = await this.documents.find({ where: { knowledgeBaseId: base.id }, order: { createdAt: 'ASC' } });
    const targets = documents.filter((item) => item.status !== 'pending' && item.status !== 'processing');
    for (const document of targets) {
      document.status = 'pending';
      document.error = null;
    }
    if (targets.length) await this.documents.save(targets);
    for (const document of targets) this.enqueueRechunk(user.id, document.id);
    await this.bases.update({ id: base.id }, { updatedAt: new Date() });
    return { queued: targets.length };
  }

  async preview(user: User, documentId: string) {
    const document = await this.documents.findOne({ where: { id: documentId } });
    if (!document) throw new NotFoundException('没有这个文件');
    await this.requireBase(user, document.knowledgeBaseId);
    if (document.status !== 'completed') throw new BadRequestException('解析完成后再查看切分');
    const file = resolve(repoRoot, 'storage/processed', `${document.id}.json`);
    if (!existsSync(file)) throw new NotFoundException('还没有结构预览，请重新上传这份资料');
    return JSON.parse(await readFile(file, 'utf8')) as Record<string, unknown>;
  }

  async removeDocument(user: User, documentId: string) {
    const document = await this.documents.findOne({ where: { id: documentId } });
    if (!document) throw new NotFoundException('没有这个文件');
    await this.requireBase(user, document.knowledgeBaseId);
    await this.deleteStoredFile(document);
    await this.rag.remove(document.id, user.id, document.knowledgeBaseId).catch(() => undefined);
    await this.documents.delete({ id: document.id });
    return { deleted: true };
  }

  private enqueueRechunk(userId: string, documentId: string) {
    this.rechunkQueue = this.rechunkQueue.then(() => this.runRechunk(userId, documentId)).catch(() => undefined);
  }

  private async runRechunk(userId: string, documentId: string) {
    const document = await this.documents.findOne({ where: { id: documentId } });
    if (!document) return;
    try {
      if (document.sourceType === 'url') {
        if (!document.sourceUrl) throw new BadRequestException('没有原始网址，请重新采集');
        await this.rag.ingestUrl({
          documentId: document.id,
          tenantId: userId,
          kbId: document.knowledgeBaseId,
          url: document.sourceUrl,
          force: true,
        });
      } else {
        if (!document.storedPath || !existsSync(document.storedPath)) {
          throw new BadRequestException('原文件已经不在，请重新上传');
        }
        await this.rag.ingestFile({
          documentId: document.id,
          tenantId: userId,
          kbId: document.knowledgeBaseId,
          sourceName: document.originalName,
          path: document.storedPath,
        });
      }
      this.rechunkStarted.add(document.id);
      document.status = 'processing';
      document.error = null;
      await this.documents.save(document);
    } catch (error) {
      document.status = 'failed';
      document.error = error instanceof Error ? error.message : '重新切分失败';
      await this.documents.save(document);
      return;
    }
    const deadline = Date.now() + 12 * 60 * 1000;
    while (Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 1500));
      const current = await this.documents.findOne({ where: { id: documentId } });
      if (!current) return;
      try {
        const remote = await this.rag.status(current.id);
        if (!remote || remote.status === 'pending' || remote.status === 'processing') continue;
        current.status = remote.status;
        current.chunkCount = remote.chunk_count ?? 0;
        current.error = remote.error;
        this.rechunkStarted.delete(current.id);
        await this.documents.save(current);
        await this.bases.update({ id: current.knowledgeBaseId }, { updatedAt: new Date() });
        return;
      } catch {
        continue;
      }
    }
  }

  async requireBase(user: User, id: string) {
    const base = await this.bases.findOne({ where: { id, ownerId: user.id } });
    if (!base) throw new NotFoundException('没有这个知识库');
    return base;
  }

  private async requireDocument(user: User, documentId: string) {
    const document = await this.documents.findOne({ where: { id: documentId } });
    if (!document) throw new NotFoundException('没有这个文件');
    await this.requireBase(user, document.knowledgeBaseId);
    return document;
  }

  private async savedContentHash(documentId: string) {
    const file = resolve(repoRoot, 'storage/processed', `${documentId}.json`);
    if (!existsSync(file)) return null;
    try {
      const saved = JSON.parse(await readFile(file, 'utf8')) as { web?: { contentHash?: string } };
      return saved.web?.contentHash ?? null;
    } catch {
      return null;
    }
  }

  private async startIngest(document: DocumentRecord, run: () => Promise<void>) {
    try {
      await run();
      document.status = 'processing';
    } catch (error) {
      document.status = 'failed';
      document.error = error instanceof Error ? error.message : '提交解析失败';
    }
    await this.documents.save(document);
    return this.presentDocument(document);
  }

  private async documentsFor(knowledgeBaseId: string) {
    const documents = await this.documents.find({ where: { knowledgeBaseId }, order: { createdAt: 'DESC' } });
    const refreshed = await Promise.all(documents.map((document) => this.refresh(document)));
    return refreshed.map((document) => this.presentDocument(document));
  }

  private async refresh(document: DocumentRecord) {
    if (document.status === 'completed' || document.status === 'failed') return document;
    if (document.status === 'pending' && !this.rechunkStarted.has(document.id)) return document;
    try {
      const remote = await this.rag.status(document.id);
      if (!remote) return document;
      document.status = remote.status;
      document.chunkCount = remote.chunk_count ?? 0;
      document.error = remote.error;
      return await this.documents.save(document);
    } catch {
      return document;
    }
  }

  private async deleteStoredFile(document: DocumentRecord) {
    if (!document.storedPath) return;
    await rm(join(uploadRoot(), document.knowledgeBaseId, document.id), { recursive: true, force: true });
  }

  private presentBase(base: KnowledgeBase) {
    return {
      id: base.id,
      name: base.name,
      description: base.description,
      createdAt: base.createdAt,
      updatedAt: base.updatedAt,
    };
  }

  private presentDocument(document: DocumentRecord) {
    return {
      id: document.id,
      knowledgeBaseId: document.knowledgeBaseId,
      name: document.originalName,
      sourceType: document.sourceType,
      sourceUrl: document.sourceUrl,
      size: document.size,
      status: document.status,
      error: document.error,
      chunkCount: document.chunkCount,
      createdAt: document.createdAt,
    };
  }
}

function decodeFileName(name: string) {
  const decoded = Buffer.from(name, 'latin1').toString('utf8');
  return decoded.includes('\uFFFD') ? name : decoded;
}

function safeName(name: string) {
  const cleaned = name.replace(/[\\/:*?"<>|]/g, '_').trim();
  return cleaned.slice(0, 160) || 'document';
}
