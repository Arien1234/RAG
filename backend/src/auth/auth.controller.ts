import { Body, Controller, Get, Post, UseGuards } from '@nestjs/common';
import { IsString, MaxLength, MinLength } from 'class-validator';
import { User } from '../database/entities.js';
import { AuthService } from './auth.service.js';
import { CurrentUser } from './current-user.js';
import { JwtAuthGuard } from './jwt-auth.guard.js';

class LoginDto {
  @IsString()
  @MinLength(1)
  @MaxLength(80)
  username: string;

  @IsString()
  @MinLength(1)
  @MaxLength(200)
  password: string;
}

@Controller('auth')
export class AuthController {
  constructor(private readonly auth: AuthService) {}

  @Post('login')
  login(@Body() body: LoginDto) {
    return this.auth.login(body.username, body.password);
  }

  @Get('me')
  @UseGuards(JwtAuthGuard)
  me(@CurrentUser() user: User) {
    return this.auth.present(user);
  }
}
