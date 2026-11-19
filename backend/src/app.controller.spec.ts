import { Test, TestingModule } from '@nestjs/testing';
import { AppController } from './app.controller.js';

describe('AppController', () => {
  let appController: AppController;

  beforeEach(async () => {
    const module: TestingModule = await Test.createTestingModule({
      controllers: [AppController],
    }).compile();

    appController = module.get(AppController);
  });

  it('reports health', () => {
    expect(appController.health()).toEqual({ status: 'ok', service: 'rag-backend' });
  });
});
