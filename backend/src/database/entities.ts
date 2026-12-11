import { Column, CreateDateColumn, Entity, Index, PrimaryColumn, UpdateDateColumn } from 'typeorm';

export interface SourceRecord {
  documentId: string;
  sourceName: string;
  pageNumber: number | null;
  section: string | null;
  content: string;
  score: number;
  chunkId?: string | null;
  parentId?: string | null;
  index?: number;
}

export interface CitationReport {
  grounded?: boolean;
  citedIndices?: number[];
  invalidIndices?: number[];
  mapped?: Array<{
    index: number;
    documentId: string;
    sourceName: string;
    pageNumber: number | null;
    section: string | null;
    chunkId?: string | null;
    excerpt: string;
  }>;
}

@Entity({ name: 'users' })
export class User {
  @PrimaryColumn('uuid')
  id: string;

  @Column({ unique: true })
  username: string;

  @Column({ name: 'password_hash' })
  passwordHash: string;

  @Column({ name: 'display_name' })
  displayName: string;

  @Column({ default: 'user' })
  role: 'admin' | 'user';

  @Column({ default: true })
  active: boolean;

  @CreateDateColumn({ name: 'created_at' })
  createdAt: Date;
}

@Entity({ name: 'knowledge_bases' })
export class KnowledgeBase {
  @PrimaryColumn('uuid')
  id: string;

  @Column()
  name: string;

  @Column({ type: 'text', default: '' })
  description: string;

  @Index()
  @Column({ name: 'owner_id', type: 'uuid' })
  ownerId: string;

  @CreateDateColumn({ name: 'created_at' })
  createdAt: Date;

  @UpdateDateColumn({ name: 'updated_at' })
  updatedAt: Date;
}

@Entity({ name: 'documents' })
export class DocumentRecord {
  @PrimaryColumn('uuid')
  id: string;

  @Index()
  @Column({ name: 'knowledge_base_id', type: 'uuid' })
  knowledgeBaseId: string;

  @Column({ name: 'original_name' })
  originalName: string;

  @Column({ name: 'stored_path', type: 'text', nullable: true })
  storedPath: string | null;

  @Column({ name: 'source_type', default: 'file' })
  sourceType: 'file' | 'url';

  @Column({ name: 'source_url', type: 'text', nullable: true })
  sourceUrl: string | null;

  @Column({ type: 'int', default: 0 })
  size: number;

  @Column({ default: 'pending' })
  status: 'pending' | 'processing' | 'completed' | 'failed';

  @Column({ type: 'text', nullable: true })
  error: string | null;

  @Column({ name: 'chunk_count', type: 'int', default: 0 })
  chunkCount: number;

  @CreateDateColumn({ name: 'created_at' })
  createdAt: Date;
}

@Entity({ name: 'conversations' })
export class Conversation {
  @PrimaryColumn('uuid')
  id: string;

  @Index()
  @Column({ name: 'user_id', type: 'uuid' })
  userId: string;

  @Index()
  @Column({ name: 'knowledge_base_id', type: 'uuid' })
  knowledgeBaseId: string;

  @Column({ default: '新的对话' })
  title: string;

  @CreateDateColumn({ name: 'created_at' })
  createdAt: Date;

  @UpdateDateColumn({ name: 'updated_at' })
  updatedAt: Date;
}

@Entity({ name: 'messages' })
export class Message {
  @PrimaryColumn('uuid')
  id: string;

  @Index()
  @Column({ name: 'conversation_id', type: 'uuid' })
  conversationId: string;

  @Column()
  role: 'user' | 'assistant';

  @Column({ type: 'text' })
  content: string;

  @Column({ type: 'jsonb', nullable: true })
  sources: SourceRecord[] | null;

  @Column({ type: 'jsonb', nullable: true })
  citation: CitationReport | null;

  @CreateDateColumn({ name: 'created_at' })
  createdAt: Date;
}
