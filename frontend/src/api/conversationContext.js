export const MAX_CONTEXT_TURNS = 4;
export const MAX_CONTEXT_BYTES = 8192;
const encoder = new TextEncoder();
const bytes = (value) => encoder.encode(value).length;
const selection = (ids) => [...new Set(ids ?? [])].sort().join(',');

// Return a snapshot from one account/conversation and only before the retried
// turn. Server receipts, not these client checks, establish account/session scope.
export function previousTurns(conversations, conversationId, account, documentIds, beforeId = null) {
    const conversation = conversations.find(({ id }) => id === conversationId);
    if (!conversation || !Array.isArray(conversation.messages)) return [];
    const end = beforeId === null ? conversation.messages.length
        : conversation.messages.findIndex(({ id }) => id === beforeId);
    if (end < 0) return [];
    const history = [];
    for (const message of conversation.messages.slice(0, end).reverse()) {
        const turn = message.contextTurn;
        if (message.status !== 'complete' || message.partial || message.contextAccount !== account
            || message.contextConversationId !== String(conversationId) || !turn
            || typeof turn.query !== 'string' || typeof turn.answer !== 'string'
            || !turn.query.trim() || !turn.answer.trim() || !Array.isArray(turn.document_ids)
            || !/^[a-f0-9]{64}$/.test(turn.receipt) || selection(turn.document_ids) !== selection(documentIds)) continue;
        const querySize = bytes(turn.query);
        const answerSize = bytes(turn.answer);
        if (querySize > 1024 || answerSize > 2048) continue;
        const dialogue = [turn, ...history].map(({ query, answer }) => ({ query, answer }));
        if (bytes(JSON.stringify(dialogue)) > MAX_CONTEXT_BYTES) break;
        history.unshift({ query: turn.query, answer: turn.answer, document_ids: [...turn.document_ids], receipt: turn.receipt });
        if (history.length === MAX_CONTEXT_TURNS) break;
    }
    return history;
}
