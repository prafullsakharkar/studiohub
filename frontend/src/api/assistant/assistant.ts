/**
 * The assistant (CR-102, docs/assistant/PLAN.md): a service of its own beside the backend, which answers from what the
 * signed-in person may see in StudioHub. Pinned to docs/sync/samples/assistant/_chat_flow.json, recorded from the
 * service against this backend (assistant/live/test_live.py).
 */
import { apiClient } from '@/api/client/ApiClient';
import { mapHttpError } from '@/api/errors/errorMapper';
import { refreshAccessToken } from '@/core/auth/sessionRefresh';
import { createQueryKeys } from '@/shared/data/queryKeys';

const BASE = '/assistant/v1';

/** How the screen writes a value: `link` opens the row's record, `frame` is a frame number (no thousands separator). */
export type ValueKind = 'text' | 'number' | 'date' | 'datetime' | 'frame' | 'link';
export type Value = string | number | null;

export interface AnswerTable {
  columns: [key: string, heading: string, kind: ValueKind][];
  rows: Record<string, Value>[];
  /** How many there are; the rows may be the first of them only. */
  total: number;
}

/** How the table is drawn beside the sentence: bars by name, or a line along the weeks. */
export type Chart = 'bar' | 'line';

export interface Answer {
  text: string;
  table: AnswerTable | null;
  link: string | null;
  fields: [label: string, value: Value, kind: ValueKind][];
  /** False when the request could not be answered: not found, not understood, not possible. */
  answered: boolean;
  /** Only beside a table of two rows or more; absent from answers kept from before phase 3. */
  chart?: Chart | null;
}

export interface Conversation {
  id: string;
  title: string;
  updated_at: string;
}

export interface Message {
  id: number;
  question: string;
  answer: Answer;
  created_at: string;
}

export interface Question {
  message: string;
  conversation_id: string | null;
  project_id: string | null;
}

export type Step = 'choosing' | 'reading';

/** A question that got no answer. `code` is the service's own, or what the failed request amounts to. */
export class AskError extends Error {
  constructor(readonly code: string) {
    super(code);
    this.name = 'AskError';
  }
}

export const assistantKeys = {
  ...createQueryKeys('assistant'),
  offered: ['assistant', 'offered'] as const,
  conversations: ['assistant', 'conversations'] as const,
};

/**
 * Whether the service is there for this person. Only its empty 204 counts: where it is not installed, the web server
 * answers any address with the application's own page.
 */
export async function isOffered(signal?: AbortSignal): Promise<boolean> {
  try {
    return (await apiClient.raw('GET', `${BASE}/me`, undefined, { signal, silent: true, timeout: 10_000, retry: 0 })).status === 204;
  } catch {
    return false;
  }
}

export const listConversations = async (signal?: AbortSignal): Promise<Conversation[]> =>
  (await apiClient.get<{ results: Conversation[] }>(`${BASE}/conversations`, { signal, silent: true })).results;

export const getConversation = async (id: string, signal?: AbortSignal): Promise<Message[]> =>
  (await apiClient.get<{ messages: Message[] }>(`${BASE}/conversations/${id}`, { signal, silent: true })).messages;

export const deleteConversation = (id: string): Promise<unknown> => apiClient.delete(`${BASE}/conversations/${id}`, { silent: true });

interface Line {
  step?: Step;
  answer?: Answer;
  conversation_id?: string;
  error?: string;
}

/** Reads the answer line by line; the last line is the answer or an error. */
async function readLines(response: Response, onStep: (step: Step) => void): Promise<Line> {
  const reader = response.body?.getReader();
  if (!reader) throw new AskError('failed');
  const decoder = new TextDecoder();
  let waiting = '';
  let last: Line = {};
  for (;;) {
    const { done, value } = await reader.read();
    waiting += decoder.decode(value, { stream: !done });
    const lines = waiting.split('\n');
    waiting = done ? '' : (lines.pop() ?? '');
    for (const line of lines) {
      if (!line.trim()) continue;
      last = JSON.parse(line) as Line;
      if (last.step) onStep(last.step);
    }
    if (done) return last;
  }
}

const codeOf = (error: unknown): string => {
  if (error instanceof AskError) return error.code;
  if (error instanceof SyntaxError) return 'failed';
  const { status } = mapHttpError(error);
  return { 400: 'invalid', 401: 'sign_in_needed', 403: 'not_offered', 404: 'hidden', 413: 'too_long' }[status] ?? 'unreachable';
};

/**
 * Asks one question. The person's token can run out while the model works, so a question the service could not finish
 * for that reason is asked once more with a new one. Rejects with an `AskError`, or with the abort when `signal` ends it.
 */
export async function ask(question: Question, options: { signal: AbortSignal; onStep: (step: Step) => void }): Promise<{ answer: Answer; conversationId: string }> {
  const { signal, onStep } = options;
  try {
    for (let again = true; ; again = false) {
      const response = await apiClient.raw('POST', `${BASE}/chat`, question, { signal, silent: true });
      const last = await readLines(response, onStep);
      if (last.answer && last.conversation_id) return { answer: last.answer, conversationId: last.conversation_id };
      if (last.error !== 'sign_in_needed' || !again) throw new AskError(last.error ?? 'failed');
      await refreshAccessToken();
    }
  } catch (error) {
    if (signal.aborted) throw error;
    throw new AskError(codeOf(error));
  }
}
