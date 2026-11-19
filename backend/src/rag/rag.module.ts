import { Global, Module } from '@nestjs/common';
import { RagClient } from './rag.client.js';

@Global()
@Module({
  providers: [RagClient],
  exports: [RagClient],
})
export class RagModule {}
