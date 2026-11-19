import { createParamDecorator, ExecutionContext } from '@nestjs/common';
import { User } from '../database/entities.js';

export const CurrentUser = createParamDecorator((_: unknown, context: ExecutionContext): User => {
  return context.switchToHttp().getRequest<{ user: User }>().user;
});
