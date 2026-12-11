import {
  BadRequestException,
  ConflictException,
  Injectable,
  NotFoundException,
} from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { hash } from 'bcryptjs';
import { randomUUID } from 'node:crypto';
import { Repository } from 'typeorm';
import { AuthService } from '../auth/auth.service.js';
import { User } from '../database/entities.js';

@Injectable()
export class UsersService {
  constructor(
    @InjectRepository(User) private readonly users: Repository<User>,
    private readonly auth: AuthService,
  ) {}

  async list() {
    const rows = await this.users.find({ order: { createdAt: 'ASC' } });
    return rows.map((item) => this.auth.present(item));
  }

  async create(input: {
    username: string;
    password: string;
    displayName: string;
    role?: 'admin' | 'user';
  }) {
    const username = input.username.trim();
    if (!username) throw new BadRequestException('用户名不能为空');
    const exists = await this.users.findOne({ where: { username } });
    if (exists) throw new ConflictException('用户名已存在');
    const user = await this.users.save(
      this.users.create({
        id: randomUUID(),
        username,
        displayName: input.displayName.trim() || username,
        role: input.role === 'admin' ? 'admin' : 'user',
        active: true,
        passwordHash: await hash(input.password, 10),
      }),
    );
    return this.auth.present(user);
  }

  async update(
    id: string,
    patch: {
      displayName?: string;
      password?: string;
      role?: 'admin' | 'user';
      active?: boolean;
    },
    actorId: string,
  ) {
    const user = await this.users.findOne({ where: { id } });
    if (!user) throw new NotFoundException('没有这个用户');
    if (patch.displayName !== undefined) {
      user.displayName = patch.displayName.trim() || user.displayName;
    }
    if (patch.role !== undefined) user.role = patch.role;
    if (patch.active !== undefined) {
      if (user.id === actorId && patch.active === false) {
        throw new BadRequestException('不能停用当前登录账号');
      }
      user.active = patch.active;
    }
    if (patch.password) user.passwordHash = await hash(patch.password, 10);

    const otherAdmins = await this.users
      .createQueryBuilder('u')
      .where('u.role = :role', { role: 'admin' })
      .andWhere('u.active = true')
      .andWhere('u.id != :id', { id: user.id })
      .getCount();
    if (!(user.role === 'admin' && user.active) && otherAdmins === 0) {
      throw new BadRequestException('至少保留一名可用管理员');
    }

    await this.users.save(user);
    return this.auth.present(user);
  }
}
