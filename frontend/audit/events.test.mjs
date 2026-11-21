import test from 'node:test';
import assert from 'node:assert/strict';
import { readEvents } from '../src/api/events.js';

function stream(text, width = 1) {
    const bytes = new TextEncoder().encode(text);
    return new ReadableStream({
        start(controller) {
            for (let offset = 0; offset < bytes.length; offset += width) {
                controller.enqueue(bytes.slice(offset, offset + width));
            }
            controller.close();
        },
    });
}

test('fragmented UTF-8, CRLF, comments, ordered activity/delta and terminal done', async () => {
    const received = [];
    const body = ': heartbeat\r\n\r\nevent: activity\r\ndata: {"id":1,"status":"running"}\r\n\r\n'
        + 'event: delta\r\ndata: {"text":"Hello 🌊"}\r\n\r\nevent: done\r\ndata: {"answer":"Hello 🌊"}\r\n\r\n';
    const result = await readEvents(stream(body), (name, data) => received.push([name, data]));
    assert.deepEqual(result, { answer: 'Hello 🌊' });
    assert.deepEqual(received, [['activity', { id: 1, status: 'running' }], ['delta', { text: 'Hello 🌊' }]]);
});

test('server terminal error rejects with its safe message', async () => {
    await assert.rejects(readEvents(stream('event: error\ndata: {"message":"Safe failure"}\n\n'), () => {}), /Safe failure/);
});

test('truncated response rejects instead of leaving a pending answer', async () => {
    await assert.rejects(readEvents(stream('event: delta\ndata: {"text":"partial"}\n\n'), () => {}), /ended before it finished/);
});

test('malformed SSE data rejects rather than silently accepting an answer', async () => {
    await assert.rejects(readEvents(stream('event: done\ndata: invalid-json\n\n'), () => {}), SyntaxError);
});

test('multiline JSON data is assembled before parsing', async () => {
    const result = await readEvents(stream('event: done\ndata: {"answer":\ndata: "complete"}\n\n', 3), () => {});
    assert.deepEqual(result, { answer: 'complete' });
});
