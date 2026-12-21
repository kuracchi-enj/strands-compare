import { performance } from 'node:perf_hooks';
import { Agent } from '@strands-agents/sdk';
import { BedrockModel } from '@strands-agents/sdk/models/bedrock';

const start = performance.now();
const model = new BedrockModel({
  modelId: process.env.BENCH_MODEL_ID || 'amazon.nova-lite-v1:0',
  region: process.env.AWS_REGION || 'us-east-1',
});
const agent = new Agent({ model, tools: [], printer: false });
const init_ms = performance.now() - start;
let firstRequest = true;

export async function handler(event: { mode: 'init' | 'invoke' }): Promise<{
  language: 'typescript';
  mode: 'init' | 'invoke';
  init_ms: number;
  invocation_ms: number | null;
  response: string | null;
  cold_start: boolean;
}> {
  if (event.mode !== 'init' && event.mode !== 'invoke') {
    throw new Error('mode must be init or invoke');
  }
  const cold_start = firstRequest;
  firstRequest = false;
  let invocation_ms: number | null = null;
  let response: string | null = null;
  if (event.mode === 'invoke') {
    agent.messages = [];
    const before = performance.now();
    const result = await agent.invoke('Reply with exactly the word OK.');
    invocation_ms = performance.now() - before;
    response = result.toString();
  }
  return { language: 'typescript', mode: event.mode, init_ms, invocation_ms, response, cold_start };
}
