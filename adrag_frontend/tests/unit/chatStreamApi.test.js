import { afterEach, describe, expect, it, vi } from 'vitest';
import { chatStreamApi, parseSSEStream } from '../../src/api/chatStreamApi';

const encoder = new TextEncoder();
const event = (value) => `data: ${JSON.stringify(value)}\n\n`;

function responseWithChunks(chunks) {
  return new Response(new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(typeof chunk === 'string' ? encoder.encode(chunk) : chunk);
      controller.close();
    },
  }), { status: 200 });
}

async function collect(reader) {
  const events = [];
  for await (const item of parseSSEStream(reader)) events.push(item);
  return events;
}

afterEach(() => vi.unstubAllGlobals());

describe('SSE 스트리밍 처리', () => {
  it('분리된 UTF-8 문자와 이벤트를 정확히 읽는다', async () => {
    const token = encoder.encode(event({ type: 'token', content: '안전' }));
    const split = token.findIndex((byte) => byte >= 0x80) + 1;
    const response = responseWithChunks([token.slice(0, split), token.slice(split), 'data: [DONE]']);
    expect(await collect(response.body.getReader())).toEqual([{ type: 'token', content: '안전' }, { type: 'done' }]);
  });

  it('CRLF와 여러 data 줄을 읽는다', async () => {
    const response = responseWithChunks(['data: {"type":\r\ndata: "done"}\r\n\r\n']);
    expect(await collect(response.body.getReader())).toEqual([{ type: 'done' }]);
  });

  it('잘못된 JSON 이벤트를 오류로 변환한다', async () => {
    const response = responseWithChunks(['data: invalid\n\n']);
    expect(await collect(response.body.getReader())).toEqual([expect.objectContaining({ type: 'error' })]);
  });

  it.each([event({ type: 'done' }), 'data: [DONE]\n\n'])('완료 이벤트를 수신하면 정상 종료한다', async (doneEvent) => {
    const token = { type: 'token', content: 'answer' };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(responseWithChunks([event(token), doneEvent])));
    const onEvent = vi.fn();
    await chatStreamApi.send({ query: 'test' }, { onEvent });
    expect(onEvent.mock.calls.map(([value]) => value)).toEqual([token, { type: 'done' }]);
  });

  it('완료 이벤트 없는 스트림을 실패로 처리한다', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(responseWithChunks([event({ type: 'token', content: 'partial' })])));
    await expect(chatStreamApi.send({ query: 'test' })).rejects.toThrow();
  });

  it('HTTP 오류를 호출자에게 전달한다', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: 'failed' }), { status: 500 })));
    await expect(chatStreamApi.send({ query: 'test' })).rejects.toThrow('failed');
  });
});
