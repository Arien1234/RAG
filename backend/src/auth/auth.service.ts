import { Injectable, OnModuleInit, UnauthorizedException } from '@nestjs/common';
import { JwtService } from '@nestjs/jwt';
import { InjectRepository } from '@nestjs/typeorm';
import { compare, hash } from 'bcryptjs';
import { randomUUID } from 'node:crypto';
import { Repository } from 'typeorm';
import { User } from '../database/entities.js';

@Injectable()
export class AuthService implements OnModuleInit {
  constructor(
    @InjectRepository(User) private readonly users: Repository<User>,
    private readonly jwt: JwtService,
  ) {}

  async onModuleInit(): Promise<void> {
    const count = await this.users.count();
    if (count === 0) {
      const username = process.env.ADMIN_USERNAME ?? 'admin';
      const password = process.env.ADMIN_PASSWORD ?? 'Admin@2026';
      await this.users.save(
        this.users.create({
          id: randomUUID(),
          username,
          displayName: '管理员',
          role: 'admin',
          active: true,
          passwordHash: await hash(password, 10),
        }),
      );
      return;
    }
    // Ensure bootstrap admin keeps admin role after schema evolve.
    const adminUsername = process.env.ADMIN_USERNAME ?? 'admin';
    await this.users.update({ username: adminUsername }, { role: 'admin', active: true }).catch(() => undefined);
  }

  async login(username: string, password: string) {
    const user = await this.users.findOne({ where: { username } });
    const matches = user ? await compare(password, user.passwordHash) : false;
    if (!user || !matches || !user.active) {
      throw new UnauthorizedException('用户名或密码不正确');
    }
    const accessToken = await this.jwt.signAsync({
      sub: user.id,
      username: user.username,
      role: user.role,
    });
    return { accessToken, user: this.present(user) };
  }

  present(user: User) {
    return {
      id: user.id,
      username: user.username,
      displayName: user.displayName,
      role: user.role,
      active: user.active,
    };
  }
}
