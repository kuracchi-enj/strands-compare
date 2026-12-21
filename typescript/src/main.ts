import { performance } from 'node:perf_hooks';
import { Agent, tool } from '@strands-agents/sdk';
import { BedrockModel } from '@strands-agents/sdk/models/bedrock';
import { z } from 'zod';

type Mode = 'init' | 'invoke' | 'tool';

function parseArgs(args: string[]): { mode: Mode; iterations: number } {
  let mode: Mode | undefined;
  let iterations = 1;
  for (let i = 0; i < args.length; i += 2) {
    const value = args[i + 1];
    if (args[i] === '--mode' && (value === 'init' || value === 'invoke' || value === 'tool')) {
      mode = value;
    } else if (args[i] === '--iterations' && value !== undefined && /^\d+$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) > 0) {
      iterations = Number(value);
    } else {
      throw new Error('Usage: node dist/main.js --mode init|invoke|tool [--iterations N]');
    }
  }
  if (!mode) throw new Error('Usage: node dist/main.js --mode init|invoke|tool [--iterations N]');
  return { mode, iterations };
}

async function main(): Promise<void> {
  const { mode, iterations } = parseArgs(process.argv.slice(2));
  const start = performance.now();
  const model = new BedrockModel({
    modelId: process.env.BENCH_MODEL_ID || 'amazon.nova-lite-v1:0',
    region: process.env.AWS_REGION || 'us-east-1',
  });
  let callbackCount = 0;
  const tools = mode === 'tool' ? [tool({
    name: 'add',
    description: 'Add two numbers.',
    inputSchema: z.object({ a: z.number().int(), b: z.number().int() }),
    callback: ({ a, b }) => {
      callbackCount++;
      return a + b;
    },
  })] : [];
  const agent = new Agent({ model, tools, printer: false });
  const init_ms = performance.now() - start;
  const invocations_ms: number[] = [];
  const responses: string[] = [];
  const tool_calls: number[] = [];
  if (mode !== 'init') {
    const prompt = mode === 'invoke'
      ? 'Reply with exactly the word OK.'
      : 'Use the add tool to add 17 and 25. Reply with the result.';
    for (let i = 0; i < iterations; i++) {
      agent.messages = [];
      const countBefore = callbackCount;
      const before = performance.now();
      const result = await agent.invoke(prompt);
      invocations_ms.push(performance.now() - before);
      responses.push(result.toString());
      tool_calls.push(callbackCount - countBefore);
    }
  }
  console.log(JSON.stringify({ language: 'typescript', mode, init_ms, invocations_ms, responses, tool_calls }));
}

main().catch((error: unknown) => {
  console.error(error);
  process.exitCode = 1;
});
