import { Injectable } from '@nestjs/common';
import { RagClient } from '../rag/rag.client.js';

@Injectable()
export class EvaluationService {
  constructor(private readonly rag: RagClient) {}

  run(body: Record<string, unknown>) {
    return this.rag.evaluationRun(body);
  }

  compare(body: Record<string, unknown>) {
    return this.rag.evaluationCompare(body);
  }
}
