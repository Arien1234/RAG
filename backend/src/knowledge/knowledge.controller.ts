import {
  BadRequestException,
  Body,
  Controller,
  Delete,
  Get,
  Param,
  Post,
  UploadedFile,
  UseGuards,
  UseInterceptors,
} from '@nestjs/common';
import { IsOptional, IsString, IsUrl, MaxLength, MinLength } from 'class-validator';
import { FileInterceptor } from '@nestjs/platform-express';
import { memoryStorage } from 'multer';
import { User } from '../database/entities.js';
import { CurrentUser } from '../auth/current-user.js';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { KnowledgeService } from './knowledge.service.js';

class CreateKnowledgeBaseDto {
  @IsString()
  @MinLength(1)
  @MaxLength(80)
  name: string;

  @IsOptional()
  @IsString()
  @MaxLength(400)
  description?: string;
}

class CreateUrlDto {
  @IsUrl({ protocols: ['http', 'https'], require_protocol: true })
  url: string;
}

interface UploadFile {
  originalname: string;
  size: number;
  buffer: Buffer;
}

@Controller()
@UseGuards(JwtAuthGuard)
export class KnowledgeController {
  constructor(private readonly knowledge: KnowledgeService) {}

  @Get('dashboard')
  dashboard(@CurrentUser() user: User) {
    return this.knowledge.dashboard(user);
  }

  @Get('knowledge-bases')
  list(@CurrentUser() user: User) {
    return this.knowledge.list(user);
  }

  @Post('knowledge-bases')
  create(@CurrentUser() user: User, @Body() body: CreateKnowledgeBaseDto) {
    return this.knowledge.create(user, body.name, body.description);
  }

  @Get('knowledge-bases/:id')
  get(@CurrentUser() user: User, @Param('id') id: string) {
    return this.knowledge.get(user, id);
  }

  @Delete('knowledge-bases/:id')
  remove(@CurrentUser() user: User, @Param('id') id: string) {
    return this.knowledge.remove(user, id);
  }

  @Post('knowledge-bases/:id/documents')
  @UseInterceptors(
    FileInterceptor('file', {
      storage: memoryStorage(),
      limits: { fileSize: 32 * 1024 * 1024 },
    }),
  )
  upload(@CurrentUser() user: User, @Param('id') id: string, @UploadedFile() file?: UploadFile) {
    if (!file) throw new BadRequestException('请选择文件');
    return this.knowledge.addFile(user, id, file);
  }

  @Post('knowledge-bases/:id/urls')
  addUrl(@CurrentUser() user: User, @Param('id') id: string, @Body() body: CreateUrlDto) {
    return this.knowledge.addUrl(user, id, body.url);
  }

  @Post('knowledge-bases/:id/rechunk')
  rechunkLibrary(@CurrentUser() user: User, @Param('id') id: string) {
    return this.knowledge.rechunkLibrary(user, id);
  }

  @Post('documents/:id/rechunk')
  rechunk(@CurrentUser() user: User, @Param('id') id: string) {
    return this.knowledge.rechunk(user, id);
  }

  @Get('documents/:id/preview')
  preview(@CurrentUser() user: User, @Param('id') id: string) {
    return this.knowledge.preview(user, id);
  }

  @Delete('documents/:id')
  removeDocument(@CurrentUser() user: User, @Param('id') id: string) {
    return this.knowledge.removeDocument(user, id);
  }
}
