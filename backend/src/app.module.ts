import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import './config.js';
import { AuthModule } from './auth/auth.module.js';
import { AppController } from './app.controller.js';
import { ChatModule } from './chat/chat.module.js';
import { Conversation, DocumentRecord, KnowledgeBase, Message, User } from './database/entities.js';
import { KnowledgeModule } from './knowledge/knowledge.module.js';
import { RagModule } from './rag/rag.module.js';
import { SettingsModule } from './settings/settings.module.js';
import { UsersModule } from './users/users.module.js';
import { EvaluationModule } from './evaluation/evaluation.module.js';

@Module({
  imports: [
    TypeOrmModule.forRoot({
      type: 'postgres',
      host: '127.0.0.1',
      port: 5432,
      username: process.env.POSTGRES_USER,
      password: process.env.POSTGRES_PASSWORD,
      database: process.env.POSTGRES_DB,
      entities: [User, KnowledgeBase, DocumentRecord, Conversation, Message],
      synchronize: process.env.APP_ENV !== 'production',
      logging: false,
    }),
    RagModule,
    AuthModule,
    UsersModule,
    KnowledgeModule,
    ChatModule,
    SettingsModule,
    EvaluationModule,
  ],
  controllers: [AppController],
})
export class AppModule {}
