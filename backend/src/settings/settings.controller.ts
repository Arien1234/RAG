import { Body, Controller, Get, Put, UseGuards } from '@nestjs/common';
import { IsNumber, IsOptional, IsString, Max, MaxLength, Min, MinLength } from 'class-validator';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { SettingsService } from './settings.service.js';

class UpdateSettingsDto {
  @IsOptional()
  @IsString()
  @MinLength(1)
  @MaxLength(120)
  chatModel?: string;

  @IsOptional()
  @IsNumber()
  @Min(0)
  @Max(1.5)
  temperature?: number;

  @IsOptional()
  @IsNumber()
  @Min(2048)
  @Max(8192)
  numCtx?: number;

  @IsOptional()
  @IsString()
  @MinLength(1)
  @MaxLength(20)
  keepAlive?: string;

  @IsOptional()
  @IsNumber()
  @Min(300)
  @Max(3000)
  chunkSize?: number;

  @IsOptional()
  @IsNumber()
  @Min(0)
  @Max(800)
  chunkOverlap?: number;

  @IsOptional()
  @IsNumber()
  @Min(3)
  @Max(8)
  retrievalTopK?: number;

  @IsOptional()
  @IsNumber()
  @Min(1)
  @Max(3)
  rerankTopK?: number;
}

@Controller('settings')
@UseGuards(JwtAuthGuard)
export class SettingsController {
  constructor(private readonly settings: SettingsService) {}

  @Get('models')
  models() {
    return this.settings.listModels();
  }

  @Get()
  get() {
    return this.settings.get();
  }

  @Put()
  update(@Body() body: UpdateSettingsDto) {
    return this.settings.update({
      chat_model: body.chatModel,
      temperature: body.temperature,
      num_ctx: body.numCtx,
      keep_alive: body.keepAlive,
      chunk_size: body.chunkSize,
      chunk_overlap: body.chunkOverlap,
      retrieval_top_k: body.retrievalTopK,
      rerank_top_k: body.rerankTopK,
    });
  }
}
