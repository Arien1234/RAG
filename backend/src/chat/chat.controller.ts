import { Body, Controller, Get, Param, Post, Query, Res, UseGuards } from '@nestjs/common';
import { ArrayMaxSize, ArrayMinSize, IsArray, IsString, IsUUID, MaxLength, MinLength } from 'class-validator';
import type { Response } from 'express';
import { CurrentUser } from '../auth/current-user.js';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { User } from '../database/entities.js';
import { ChatService } from './chat.service.js';

class CreateConversationDto {
  @IsUUID()
  knowledgeBaseId: string;
}

class AskDto {
  @IsString()
  @MinLength(1)
  @MaxLength(4000)
  content: string;
}

class DeleteConversationsDto {
  @IsArray()
  @ArrayMinSize(1)
  @ArrayMaxSize(50)
  @IsUUID('4', { each: true })
  ids: string[];
}

@Controller('conversations')
@UseGuards(JwtAuthGuard)
export class ChatController {
  constructor(private readonly chat: ChatService) {}

  @Get()
  list(@CurrentUser() user: User, @Query('knowledgeBaseId') knowledgeBaseId: string) {
    return this.chat.list(user, knowledgeBaseId);
  }

  @Post()
  create(@CurrentUser() user: User, @Body() body: CreateConversationDto) {
    return this.chat.create(user, body.knowledgeBaseId);
  }

  @Post('batch-delete')
  removeMany(@CurrentUser() user: User, @Body() body: DeleteConversationsDto) {
    return this.chat.removeMany(user, body.ids);
  }

  @Get(':id')
  get(@CurrentUser() user: User, @Param('id') id: string) {
    return this.chat.get(user, id);
  }

  @Post(':id/messages')
  async ask(@CurrentUser() user: User, @Param('id') id: string, @Body() body: AskDto, @Res() res: Response) {
    res.setHeader('Content-Type', 'application/x-ndjson; charset=utf-8');
    res.setHeader('Cache-Control', 'no-cache, no-transform');
    res.setHeader('X-Accel-Buffering', 'no');
    res.flushHeaders();
    const emit = (event: object) => {
      res.write(`${JSON.stringify(event)}\n`);
    };
    try {
      await this.chat.ask(user, id, body.content, emit);
    } catch (error) {
      const message = error instanceof Error ? error.message : '回答没有生成';
      emit({ type: 'error', message });
    }
    res.end();
  }
}
