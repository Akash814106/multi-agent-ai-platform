import test from 'node:test';
import assert from 'node:assert/strict';
import { previousTurns, MAX_CONTEXT_BYTES, MAX_CONTEXT_TURNS } from '../src/api/conversationContext.js';
import { streamChat } from '../src/api/chatStream.js';

function message(id, conversationId = 'chat-a', account = 'account-a', overrides = {}) {
    return { id, status: 'complete', contextAccount: account, contextConversationId: conversationId,
        contextTurn: { query: `Question ${id}`, answer: `Answer ${id}`, document_ids: [], receipt: 'a'.repeat(64) },
        ...overrides };
}

test('only the active conversation and account supply previous turns', () => {
    const conversations = [{ id: 'chat-a', messages: [message('first'), message('foreign', 'chat-a', 'account-b')] },
        { id: 'chat-b', messages: [message('other-session', 'chat-b')] }];
    const result = previousTurns(conversations, 'chat-a', 'account-a', []);
    assert.deepEqual(result.map(turn => turn.query), ['Question first']);
    assert.deepEqual(previousTurns(conversations, 'new-chat', 'account-a', []), []);
    assert.deepEqual(previousTurns(conversations, 'chat-b', 'account-a', []).map(turn => turn.query), ['Question other-session']);
});

test('retry excludes its own answer and all later turns', () => {
    const messages = [message('one'), message('retry'), message('later')];
    assert.deepEqual(previousTurns([{ id: 'chat-a', messages }], 'chat-a', 'account-a', [], 'retry').map(t => t.query), ['Question one']);
    assert.deepEqual(previousTurns([{ id: 'chat-a', messages }], 'chat-a', 'account-a', [], 'missing'), []);
});

test('pending, failed, partial, unsigned and legacy turns never enter context', () => {
    const messages = [message('ok'), message('pending', 'chat-a', 'account-a', { status: 'pending' }),
        message('failed', 'chat-a', 'account-a', { status: 'error' }),
        message('partial', 'chat-a', 'account-a', { partial: true }),
        { id: 'legacy', query: 'Old', answer: 'Unsigned', status: 'complete' },
        message('unsigned', 'chat-a', 'account-a', { contextTurn: { query: 'Q', answer: 'A', document_ids: [] } })];
    assert.deepEqual(previousTurns([{ id: 'chat-a', messages }], 'chat-a', 'account-a', []).map(t => t.query), ['Question ok']);
});

test('recent turn count is capped and chronology preserved', () => {
    const messages = Array.from({ length: 8 }, (_, index) => message(String(index)));
    const result = previousTurns([{ id: 'chat-a', messages }], 'chat-a', 'account-a', []);
    assert.equal(result.length, MAX_CONTEXT_TURNS);
    assert.deepEqual(result.map(t => t.query), ['Question 4', 'Question 5', 'Question 6', 'Question 7']);
});

test('total UTF-8 budget uses bytes and accepts its exact boundary', () => {
    const messages = Array.from({ length: 4 }, (_, index) => message(String(index), 'chat-a', 'account-a', {
        contextTurn: { query: '🌊'.repeat(256), answer: 'é'.repeat(480), document_ids: [], receipt: 'b'.repeat(64) },
    }));
    const dialogue = () => messages.map(({ contextTurn: { query, answer } }) => ({ query, answer }));
    const remaining = MAX_CONTEXT_BYTES - new TextEncoder().encode(JSON.stringify(dialogue())).length;
    messages.at(-1).contextTurn.answer += 'a'.repeat(remaining);
    let result = previousTurns([{ id: 'chat-a', messages }], 'chat-a', 'account-a', []);
    assert.equal(result.length, 4);
    assert.equal(new TextEncoder().encode(JSON.stringify(result.map(({ query, answer }) => ({ query, answer })))).length, MAX_CONTEXT_BYTES);
    for (const row of messages) row.contextTurn.answer = 'a'.repeat(2048);
    result = previousTurns([{ id: 'chat-a', messages }], 'chat-a', 'account-a', []);
    assert.equal(result.length, 2);
});

test('document selection changes exclude previous document answers', () => {
    const docA = 'a'.repeat(64), docB = 'b'.repeat(64);
    const row = message('doc');
    row.contextTurn.document_ids = [docA, docB];
    const conversations = [{ id: 'chat-a', messages: [row] }];
    assert.equal(previousTurns(conversations, 'chat-a', 'account-a', [docB, docA]).length, 1);
    assert.deepEqual(previousTurns(conversations, 'chat-a', 'account-a', [docA]), []);
    assert.deepEqual(previousTurns(conversations, 'chat-a', 'account-a', []), []);
});

test('refresh preserves valid receipts and snapshots cannot change during a request', () => {
    const conversations = JSON.parse(JSON.stringify([{ id: 'chat-a', messages: [message('one')] }]));
    const result = previousTurns(conversations, 'chat-a', 'account-a', []);
    conversations[0].messages[0].contextTurn.query = 'Changed after send';
    conversations[0].messages[0].contextTurn.document_ids.push('c'.repeat(64));
    assert.equal(result[0].query, 'Question one');
    assert.deepEqual(result[0].document_ids, []);
    assert.deepEqual(Object.keys(result[0]).sort(), ['answer', 'document_ids', 'query', 'receipt']);
});

test('stream transport sends the context snapshot and returns terminal receipt and sources', async (t) => {
    let sent;
    const turn = message('one').contextTurn;
    const activity = [];
    t.mock.method(globalThis, 'fetch', async (url, options) => {
        sent = { url, ...options };
        return new Response('event: delta\ndata: {"text":"Short answer"}\n\n'
            + 'event: done\ndata: ' + JSON.stringify({ answer: 'Short answer', context_turn: turn, sources: [] }) + '\n\n',
        { headers: { 'Content-Type': 'text/event-stream' } });
    });
    const result = await streamChat('Shorten that', 'mock-token', new AbortController().signal,
        (name, data) => activity.push([name, data]), [], { conversationId: 'chat-a', history: [turn] });
    assert.deepEqual(JSON.parse(sent.body), { query: 'Shorten that', document_ids: [], conversation_id: 'chat-a', history: [turn] });
    assert.equal(sent.headers.Authorization, 'Bearer mock-token');
    assert.deepEqual(result.contextTurn, turn);
    assert.deepEqual(result.sources, []);
    assert.deepEqual(activity, [['delta', { text: 'Short answer' }]]);
});

test('older transport callers remain supported without a context object', async (t) => {
    let body;
    t.mock.method(globalThis, 'fetch', async (url, options) => {
        body = JSON.parse(options.body);
        return new Response('event: done\ndata: {"answer":"OK"}\n\n', { headers: { 'Content-Type': 'text/event-stream' } });
    });
    const result = await streamChat('Hello', 'mock-token', new AbortController().signal, () => {});
    assert.deepEqual(body, { query: 'Hello', document_ids: [] });
    assert.equal(result.answer, 'OK');
});

test('invalid history responses remain terminal, safe user-facing validation errors', async (t) => {
    t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ detail: 'Conversation history could not be verified.' }),
        { status: 422, headers: { 'Content-Type': 'application/json' } }));
    await assert.rejects(streamChat('Continue', 'mock-token', new AbortController().signal, () => {}), /could not be verified/);
});
