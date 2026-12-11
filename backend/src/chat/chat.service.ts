import { Injectable, NotFoundException } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { randomUUID } from 'node:crypto';
import { In, Repository } from 'typeorm';
import { CitationReport, Conversation, Message, SourceRecord, User } from '../database/entities.js';
import { KnowledgeService } from '../knowledge/knowledge.service.js';
import { RagClient } from '../rag/rag.client.js';

export type ChatStreamEvent =
  | { type: 'step'; text: string }
  | { type: 'sources'; sources: SourceRecord[] }
  | { type: 'citation'; citation: CitationReport | null }
  | { type: 'delta'; text: string }
  | { type: 'message'; message: ReturnType<ChatService['presentMessage']> }
  | { type: 'done'; message: ReturnType<ChatService['presentMessage']>; stopped?: boolean }
  | { type: 'error'; message: string };

@Injectable()
export class ChatService {
  constructor(
    @InjectRepository(Conversation) private readonly conversations: Repository<Conversation>,
    @InjectRepository(Message) private readonly messages: Repository<Message>,
    private readonly knowledge: KnowledgeService,
    private readonly rag: RagClient,
  ) {}

  async list(user: User, knowledgeBaseId: string) {
    await this.knowledge.requireBase(user, knowledgeBaseId);
    const conversations = await this.conversations.find({
      where: { userId: user.id, knowledgeBaseId },
      order: { updatedAt: 'DESC' },
    });
    return conversations.map((item) => this.presentConversation(item));
  }

  async create(user: User, knowledgeBaseId: string) {
    const base = await this.knowledge.requireBase(user, knowledgeBaseId);
    const conversation = await this.conversations.save(
      this.conversations.create({
        id: randomUUID(),
        userId: user.id,
        knowledgeBaseId: base.id,
        title: '新的对话',
      }),
    );
    return { ...this.presentConversation(conversation), messages: [] };
  }

  async removeMany(user: User, ids: string[]) {
    const unique = [...new Set(ids)];
    const owned = await this.conversations.find({ where: { userId: user.id, id: In(unique) } });
    if (owned.length === 0) throw new NotFoundException('没有可删除的对话');
    const ownedIds = owned.map((item) => item.id);
    await this.messages.delete({ conversationId: In(ownedIds) });
    await this.conversations.delete({ userId: user.id, id: In(ownedIds) });
    return { deleted: ownedIds.length, ids: ownedIds };
  }

  async get(user: User, id: string) {
    const conversation = await this.requireConversation(user, id);
    const messages = await this.messages.find({ where: { conversationId: id }, order: { createdAt: 'ASC' } });
    return {
      ...this.presentConversation(conversation),
      messages: messages.map((item) => this.presentMessage(item)),
    };
  }

  async ask(
    user: User,
    id: string,
    content: string,
    emit: (event: ChatStreamEvent) => void,
    signal?: AbortSignal,
  ) {
    const conversation = await this.requireConversation(user, id);
    const question = content.trim();
    const previous = await this.messages.find({ where: { conversationId: id }, order: { createdAt: 'ASC' } });
    emit({ type: 'step', text: '理解问题' });
    const userMessage = await this.messages.save(
      this.messages.create({
        id: randomUUID(),
        conversationId: id,
        role: 'user',
        content: question,
        sources: null,
        citation: null,
      }),
    );
    emit({ type: 'message', message: this.presentMessage(userMessage) });
    if (signal?.aborted) {
      emit({ type: 'error', message: '生成已停止' });
      return;
    }
    emit({ type: 'step', text: '检索知识库' });
    const history = previous.slice(-8).map((item) => ({ role: item.role, content: item.content }));
    let answer = '';
    let sources: SourceRecord[] = [];
    let citation: CitationReport | null = null;
    let stopped = false;
    try {
      sources = await this.rag.retrieve({ tenantId: user.id, kbId: conversation.knowledgeBaseId, question });
      if (signal?.aborted) {
        stopped = true;
        emit({ type: 'step', text: '已停止生成' });
      } else {
        emit({ type: 'sources', sources });
        if (sources.length === 0) {
          emit({ type: 'step', text: '没有搜到相关资料，将拒答' });
        } else {
          emit({ type: 'step', text: `搜到 ${this.briefSources(sources)}` });
          emit({ type: 'step', text: '正在生成回答' });
        }
        const generated = await this.rag.generate({
          tenantId: user.id,
          kbId: conversation.knowledgeBaseId,
          question,
          history,
          sources,
          signal,
          onDelta: (text) => {
            answer += text;
            emit({ type: 'delta', text });
          },
        });
        answer = generated.answer || answer;
        citation = generated.citation;
        stopped = Boolean(generated.stopped);
        emit({ type: 'citation', citation });
        if (stopped) emit({ type: 'step', text: '已停止生成' });
      }
    } catch (error) {
      if (this.isAbortError(error) || signal?.aborted) {
        stopped = true;
        emit({ type: 'step', text: '已停止生成' });
        if (!answer.trim()) {
          answer = '（已停止生成）';
        }
      } else {
        answer = this.describeError(error) || '生成回答时出错，请稍后再试。';
        emit({ type: 'step', text: '生成没有完成' });
      }
    }

    if (stopped && !answer.trim()) {
      answer = '（已停止生成）';
    }
    if (!answer.trim()) {
      answer = '生成回答时出错，请稍后再试。';
    }

    const assistantMessage = await this.messages.save(
      this.messages.create({
        id: randomUUID(),
        conversationId: id,
        role: 'assistant',
        content: answer,
        sources,
        citation,
      }),
    );
    if (conversation.title === '新的对话') conversation.title = question.slice(0, 24);
    conversation.updatedAt = new Date();
    await this.conversations.save(conversation);
    emit({ type: 'done', message: this.presentMessage(assistantMessage), stopped });
  }

  private isAbortError(error: unknown) {
    if (!error || typeof error !== 'object') return false;
    const name = (error as { name?: string }).name || '';
    return name === 'AbortError';
  }

  private describeError(error: unknown) {
    if (!error || typeof error !== 'object') return '';
    const withResponse = error as { getResponse?: () => unknown; message?: unknown };
    if (typeof withResponse.getResponse === 'function') {
      const response = withResponse.getResponse();
      if (typeof response === 'string' && response.trim()) return response;
      if (response && typeof response === 'object') {
        const message = (response as { message?: unknown }).message;
        if (typeof message === 'string' && message.trim()) return message;
        if (Array.isArray(message)) return message.filter((item) => typeof item === 'string').join('；');
      }
    }
    return typeof withResponse.message === 'string' ? withResponse.message : '';
  }

  private briefSources(sources: SourceRecord[]) {
    const names = [...new Set(sources.map((item) => this.shortName(item.sourceName)))];
    if (names.length <= 2) return names.join('、');
    return `${names.slice(0, 2).join('、')} 等 ${names.length} 份`;
  }

  private shortName(name: string) {
    const clean = name.replace(/^https?:\/\//, '');
    return clean.length > 24 ? `${clean.slice(0, 24)}…` : clean;
  }

  private async requireConversation(user: User, id: string) {
    const conversation = await this.conversations.findOne({ where: { id, userId: user.id } });
    if (!conversation) throw new NotFoundException('没有这个对话');
    return conversation;
  }

  private presentConversation(conversation: Conversation) {
    return {
      id: conversation.id,
      knowledgeBaseId: conversation.knowledgeBaseId,
      title: conversation.title,
      createdAt: conversation.createdAt,
      updatedAt: conversation.updatedAt,
    };
  }

  private presentMessage(message: Message) {
    return {
      id: message.id,
      role: message.role,
      content: message.content,
      sources: (message.sources ?? []).map((source, index) => ({
        ...source,
        index: source.index ?? index + 1,
      })),
      citation: message.citation ?? null,
      createdAt: message.createdAt,
    };
  }
}
