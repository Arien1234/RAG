import { Body, Controller, Post, UseGuards } from '@nestjs/common';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { Roles } from '../auth/roles.decorator.js';
import { RolesGuard } from '../auth/roles.guard.js';
import { EvaluationService } from './evaluation.service.js';

@Controller('evaluation')
@UseGuards(JwtAuthGuard, RolesGuard)
@Roles('admin')
export class EvaluationController {
  constructor(private readonly evaluation: EvaluationService) {}

  @Post('run')
  run(@Body() body: Record<string, unknown>) {
    return this.evaluation.run(body);
  }

  @Post('compare')
  compare(@Body() body: Record<string, unknown>) {
    return this.evaluation.compare(body);
  }
}
