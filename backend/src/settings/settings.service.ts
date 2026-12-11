import { Injectable } from '@nestjs/common';
import { RagClient } from '../rag/rag.client.js';

@Injectable()
export class SettingsService {
  constructor(private readonly rag: RagClient) {}

  listModels() {
    return this.rag.listModels();
  }

  get() {
    return this.rag.getSettings();
  }

  update(patch: Record<string, unknown>) {
    return this.rag.updateSettings(patch);
  }
}
