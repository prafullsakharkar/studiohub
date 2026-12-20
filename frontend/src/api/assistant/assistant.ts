/**
 * The assistant (CR-102, docs/assistant/PLAN.md): a service of its own beside the backend, which answers from what the
 * signed-in person may see in StudioHub. Pinned to docs/sync/samples/assistant/_chat_flow.json, recorded from the
 * service against this backend (assistant/live/test_live.py).
 */
import { apiClient } from '@/api/client/ApiClient';
import { mapHttpError } from '@/api/errors/errorMapper';
import { refreshAccessToken } from '@/core/auth/sessionRefresh';
import { createQueryKeys } from '@/shared/data/queryKeys';
import type { SheetLine } from '@/shared/utils/sheet';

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

/**
 * A change waiting for the person's Confirm (phase 4). `offered` waits; the others are where it ended: `changed` means the
 * record moved on first and nothing was written; `partly` that some of it was made and the rest not, as `result` says.
 */
export type CardState = 'offered' | 'done' | 'partly' | 'refused' | 'changed' | 'cancelled' | 'expired' | 'unknown';

export interface Card {
  change: string;
  title: string;
  /** What changes: its value now (`null` for something new, such as logged time) and after. With several records, a row is a record. */
  rows: [label: string, now: Value, after: Value][];
  /** With several records: the ones Confirm leaves as they are, and why; absent from cards kept from before. */
  left_out?: [code: string, reason: string][];
  /** With several steps: the row each starts at, and what it does; absent from cards kept from before. */
  headings?: [row: number, text: string][];
  /** What to look at before Confirm: a value the person did not write, or a step StudioHub can only check later. */
  notes?: string[];
  link: string;
  state: CardState;
  /** The sentence that says where it ended. */
  result: string | null;
}

/** A paragraph (one line), numbered steps, or points. */
export type GuideBlock = [kind: 'text' | 'steps' | 'points', lines: string[]];

export interface Answer {
  text: string;
  table: AnswerTable | null;
  link: string | null;
  fields: [label: string, value: Value, kind: ValueKind][];
  /** False when the request could not be answered: not found, not understood, not possible. */
  answered: boolean;
  /** Only beside a table of two rows or more; absent from answers kept from before phase 3. */
  chart?: Chart | null;
  /** A page of the user guide, with the names on screen between `**`; absent from answers kept from before phase 5. */
  guide?: GuideBlock[];
  /** The page's title, when the answer is a question back and the page only stands beside it. */
  guide_title?: string | null;
  /** What `link` opens, when it is not a record's own page. */
  link_name?: string | null;
  /** A change to confirm; absent from answers kept from before phase 4. */
  card?: Card | null;
  /** The name of the file that came with the question. */
  file?: string | null;
  /** What was looked up, step by step, when one action was not enough; absent from answers kept from before. */
  looked_up?: string[];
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
  /** A spreadsheet's lines, read in the browser (`readSheet`); the service checks them and never shows them to the model. */
  file?: SheetFile;
}

export interface SheetFile {
  name: string;
  rows: SheetLine[];
}

/** The most records a file may hold: one request to StudioHub, made whole or not at all. */
export const MOST_FILE_ROWS = 500;

export type Step = 'choosing' | 'reading' | 'looking';

/** What the service is doing. `ahead`: how many questions have to end first, while this one waits for its turn. */
export interface Progress {
  step: Step;
  ahead?: number;
  /** While `looking`, when one action was not enough: the kind of record or the figure being looked up. */
  what?: string;
}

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
  ahead?: number;
  what?: string;
  answer?: Answer;
  conversation_id?: string;
  /** With a card: the one id that confirms it. Given once, to this page; a reloaded conversation has none. */
  proposal_id?: string;
  error?: string;
}

/** Reads the answer line by line; the last line is the answer or an error. */
async function readLines(response: Response, onStep: (progress: Progress) => void): Promise<Line> {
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
      if (last.step) onStep({ step: last.step, ahead: last.ahead, what: last.what });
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
export async function ask(
  question: Question,
  options: { signal: AbortSignal; onStep: (progress: Progress) => void },
): Promise<{ answer: Answer; conversationId: string; proposalId?: string }> {
  const { signal, onStep } = options;
  try {
    for (let again = true; ; again = false) {
      const response = await apiClient.raw('POST', `${BASE}/chat`, question, { signal, silent: true });
      const last = await readLines(response, onStep);
      if (last.answer && last.conversation_id) return { answer: last.answer, conversationId: last.conversation_id, proposalId: last.proposal_id };
      if (last.error !== 'sign_in_needed' || !again) throw new AskError(last.error ?? 'failed');
      await refreshAccessToken();
    }
  } catch (error) {
    if (signal.aborted) throw error;
    throw new AskError(codeOf(error));
  }
}

/** Why a card could not be decided: never offered to this person, decided already, or more than 10 minutes old. */
export type Undecided = 'gone' | 'used' | 'expired';

/**
 * Confirms or cancels a card. The answer carries the card where it ended; when the record changed first, a new card
 * and its `proposalId` come instead. Rejects with an `AskError` whose code is an `Undecided` or a failure's.
 */
export async function decide(proposalId: string, choice: 'confirm' | 'cancel'): Promise<{ answer: Answer; proposalId?: string }> {
  try {
    const result = await apiClient.post<{ answer: Answer; proposal_id?: string }>(`${BASE}/changes/${encodeURIComponent(proposalId)}/${choice}`, undefined, {
      silent: true,
      retry: 0,
      // Hundreds of records take StudioHub many seconds; the assistant itself waits up to a minute for it.
      timeout: 90_000,
    });
    return { answer: result.answer, proposalId: result.proposal_id };
  } catch (error) {
    const { status } = mapHttpError(error);
    throw new AskError(({ 404: 'gone', 409: 'used', 410: 'expired' } as Record<number, Undecided>)[status] ?? codeOf(error));
  }
}
