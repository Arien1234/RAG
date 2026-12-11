import {
  BadRequestException,
  Body,
  Controller,
  Get,
  Param,
  Post,
  Query,
  Req,
  Res,
  UseGuards,
} from '@nestjs/common';
import { ArrayMaxSize, ArrayMinSize, IsArray, IsString, IsUUID, MaxLength, MinLength } from 'class-validator';
import type { Request, Response } from 'express';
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
  list(@CurrentUser() user: User, @Query('knowledgeBaseId') knowledgeBaseId?: string) {
    if (!knowledgeBaseId?.trim()) {
      throw new BadRequestException('缺少 knowledgeBaseId');
    }
    return this.chat.list(user, knowledgeBaseId.trim());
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
  async ask(
    @CurrentUser() user: User,
    @Param('id') id: string,
    @Body() body: AskDto,
    @Req() req: Request,
    @Res() res: Response,
  ) {
    res.setHeader('Content-Type', 'application/x-ndjson; charset=utf-8');
    res.setHeader('Cache-Control', 'no-cache, no-transform');
    res.setHeader('Connection', 'keep-alive');
    res.setHeader('X-Accel-Buffering', 'no');
    res.flushHeaders();

    const abort = new AbortController();
    const onClose = () => {
      if (!abort.signal.aborted) abort.abort();
    };
    req.on('close', onClose);
    req.on('aborted', onClose);

    const emit = (event: object) => {
      if (res.writableEnded || abort.signal.aborted) return;
      try {
        res.write(`${JSON.stringify(event)}\n`);
        const flushable = res as Response & { flush?: () => void };
        flushable.flush?.();
      } catch {
        onClose();
      }
    };

    try {
      await this.chat.ask(user, id, body.content, emit, abort.signal);
    } catch (error) {
      const message = error instanceof Error ? error.message : '回答没有生成';
      if (!abort.signal.aborted) emit({ type: 'error', message });
    } finally {
      req.off('close', onClose);
      req.off('aborted', onClose);
      if (!res.writableEnded) res.end();
    }
  }
}
