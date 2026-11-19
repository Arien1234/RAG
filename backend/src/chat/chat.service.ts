import { Injectable, NotFoundException } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { randomUUID } from 'node:crypto';
import { In, Repository } from 'typeorm';
import { Conversation, Message, SourceRecord, User } from '../database/entities.js';
import { KnowledgeService } from '../knowledge/knowledge.service.js';
import { RagClient } from '../rag/rag.client.js';

export type ChatStreamEvent =
  | { type: 'step'; text: string }
  | { type: 'sources'; sources: SourceRecord[] }
  | { type: 'message'; message: ReturnType<ChatService['presentMessage']> }
  | { type: 'done'; message: ReturnType<ChatService['presentMessage']> };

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

  async ask(user: User, id: string, content: string, emit: (event: ChatStreamEvent) => void) {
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
      }),
    );
    emit({ type: 'message', message: this.presentMessage(userMessage) });
    emit({ type: 'step', text: '检索知识库' });
    const history = previous.slice(-6).map((item) => ({ role: item.role, content: item.content }));
    let answer = '生成回答时出错，请稍后再试。';
    let sources: SourceRecord[] = [];
    try {
      sources = await this.rag.retrieve({ tenantId: user.id, kbId: conversation.knowledgeBaseId, question });
      emit({ type: 'sources', sources });
      if (sources.length === 0) {
        emit({ type: 'step', text: '没有搜到相关资料' });
      } else {
        emit({ type: 'step', text: `搜到 ${this.briefSources(sources)}` });
        emit({ type: 'step', text: '正在生成回答' });
      }
      answer = await this.rag.generate({
        tenantId: user.id,
        kbId: conversation.knowledgeBaseId,
        question,
        history,
        sources,
      });
    } catch (error) {
      answer = error instanceof Error ? error.message : answer;
      emit({ type: 'step', text: '生成没有完成' });
    }
    const assistantMessage = await this.messages.save(
      this.messages.create({
        id: randomUUID(),
        conversationId: id,
        role: 'assistant',
        content: answer,
        sources,
      }),
    );
    if (conversation.title === '新的对话') conversation.title = question.slice(0, 24);
    conversation.updatedAt = new Date();
    await this.conversations.save(conversation);
    emit({ type: 'done', message: this.presentMessage(assistantMessage) });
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
      sources: message.sources ?? [],
      createdAt: message.createdAt,
    };
  }
}
