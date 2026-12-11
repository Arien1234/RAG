import { ValidationPipe } from '@nestjs/common';
import { NestFactory } from '@nestjs/core';
import { AppModule } from './app.module.js';
import { apiPort } from './config.js';

async function bootstrap() {
  const app = await NestFactory.create(AppModule);
  app.enableCors();
  app.setGlobalPrefix('api');
  app.useGlobalPipes(new ValidationPipe({ whitelist: true, transform: true }));
  const server = await app.listen(apiPort);
  server.requestTimeout = 0;
  server.headersTimeout = 0;
  server.timeout = 0;
}
await bootstrap();
