import { useQueryClient } from '@tanstack/react-query';
import { History, MessageSquarePlus, Paperclip, Send, Square, X } from 'lucide-react';
import type React from 'react';
import { useEffect, useRef, useState } from 'react';
import { type Answer, AskError, ask, assistantKeys, type Conversation, decide, getConversation, MOST_FILE_ROWS, type Progress, type SheetFile, type Step } from '@/api/assistant/assistant';
import { ConfirmDialog } from '@/components/system/ConfirmDialog';
import { formatDateTime } from '@/core/locale/studioLocale';
import { useToolbarProject } from '@/core/production/useActiveProjectScope';
import { Button } from '@/shared/components/Button';
import { RowActionButton } from '@/shared/components/RowActionButton';
import { readSheet, SHEET_TYPES, SheetProblem } from '@/shared/utils/sheet';
import { AnswerView } from './AnswerView';
import { useConversations, useDeleteConversation } from './hooks';
import { ResizeHandle } from './ResizeHandle';

const LONGEST = 2000;
const EXAMPLES = ['My tasks in progress', 'How many tasks are overdue per department?', 'Versions waiting for my review', 'How do I submit my work for review?'];
/** What is sent with a file when nothing is written. */
const ABOUT_FILE = 'Create or update the records in this file';
const STEPS: Record<Step, string> = { choosing: 'Working out what you need', reading: 'Reading StudioHub', looking: 'Looking further' };

/** What went wrong, and what the person can do about it. */
const FAILURES: Record<string, string> = {
  model_busy: 'The assistant is answering other people. Ask again in a moment.',
  model_timeout: 'That took too long. Ask again, or ask for less at once.',
  model_unavailable: 'The assistant is not running at the moment. StudioHub itself works as usual.',
  unreachable: 'The assistant could not be reached. Check your connection and ask again.',
  studiohub_unavailable: 'StudioHub did not answer in time. Ask again in a moment.',
  sign_in_needed: 'Your session ended. Sign in again, then ask again.',
  sign_in_unfinished: 'Finish signing in first, then ask again.',
  not_offered: 'The assistant is not available for your account.',
  hidden: 'This conversation was deleted. Start a new one.',
  too_long: 'That message is too long. Shorten it and ask again.',
  file_too_long: 'That file holds too much for one question. Split it into several files.',
};
const OTHERWISE = 'Something went wrong, and the question was not answered. Ask again.';
/** Why Confirm or Cancel did nothing more. */
const UNDECIDED: Record<string, string> = {
  gone: 'This card can no longer be confirmed. Ask again to make the change.',
  used: 'This change is still being made. Open the conversation again in a moment to see where it ended.',
  expired: 'This card is more than 10 minutes old, so nothing was changed. Ask again for a new one.',
};
/** No answer came back: the change may have been made. Pressing again is safe, and shows where it ended. */
const NO_ANSWER = 'No answer came back, so the change may or may not have been made. Press Confirm again to find out: it is never made twice.';

interface Exchange {
  key: number;
  question: string;
  answer?: Answer;
  /** The file sent with it, kept on this page to ask again. */
  file?: SheetFile;
  /** The id that confirms the answer's card, kept on this page only. */
  proposalId?: string;
  deciding?: boolean;
  /** An `AskError` code, or `stopped` when the person ended it. */
  failure?: string;
}

const Working: React.FC<Progress & { file: boolean }> = ({ step, ahead, what, file }) => (
  <p role="status" className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
    <span className="w-1.5 h-1.5 rounded-full bg-cyan-500 animate-pulse" aria-hidden="true" />
    {ahead ? `Waiting: ${ahead} ${ahead === 1 ? 'question' : 'questions'} ahead of yours` : file ? 'Checking the file with StudioHub' : step === 'looking' && what ? `Looking up ${what.replace(/_/g, ' ')}` : STEPS[step]}…
  </p>
);

const Past: React.FC<{ current: string | null; onOpen: (one: Conversation) => void; onDeleted: (id: string) => void }> = ({ current, onOpen, onDeleted }) => {
  const past = useConversations(true);
  const remove = useDeleteConversation();
  const [deleting, setDeleting] = useState<Conversation | null>(null);
  const rows = past.data ?? [];
  return (
    <div className="flex-1 overflow-y-auto custom-scrollbar p-3 space-y-1">
      {past.isPending && <p className="p-2 text-xs text-slate-500 dark:text-slate-400">Loading…</p>}
      {past.isError && <p className="p-2 text-xs text-rose-600 dark:text-rose-400">Your conversations could not be loaded. Close this list and open it again.</p>}
      {past.isSuccess && rows.length === 0 && <p className="p-2 text-xs text-slate-500 dark:text-slate-400">No conversations yet.</p>}
      <ul aria-label="Conversations" className="space-y-1">
        {rows.map((one) => (
          <li key={one.id} className={`flex items-center gap-2 rounded-lg px-2 py-1.5 hover:bg-slate-100 dark:hover:bg-slate-800/60 ${one.id === current ? 'bg-slate-100 dark:bg-slate-800/60' : ''}`}>
            <button type="button" onClick={() => onOpen(one)} className="min-w-0 flex-1 text-left cursor-pointer">
              <span className="block truncate text-xs text-slate-900 dark:text-slate-100">{one.title}</span>
              <span className="block text-[11px] text-slate-500 dark:text-slate-400">{formatDateTime(one.updated_at)}</span>
            </button>
            <RowActionButton label="Delete" tone="danger" aria-label={`Delete ${one.title}`} onClick={() => setDeleting(one)} />
          </li>
        ))}
      </ul>
      {rows.length > 0 && <p className="px-2 pt-2 text-[11px] text-slate-500 dark:text-slate-400">Only you can see these. Each is deleted 30 days after its last message.</p>}
      <ConfirmDialog
        isOpen={deleting !== null}
        title="Delete conversation"
        message={`Delete "${deleting?.title}"? This cannot be undone.`}
        confirmLabel="Delete"
        destructive
        onClose={() => setDeleting(null)}
        onConfirm={async () => {
          if (!deleting) return;
          await remove.mutateAsync(deleting.id);
          onDeleted(deleting.id);
        }}
      />
    </div>
  );
};

const FileName: React.FC<{ name: string }> = ({ name }) => (
  <span className="flex min-w-0 items-center gap-1.5 text-xs text-slate-600 dark:text-slate-300">
    <Paperclip className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
    <span className="truncate">{name}</span>
  </span>
);

/** The chat itself, on the right of whatever page is open; the page stays usable beside it. */
export const AssistantPanel: React.FC<{ open: boolean; onClose: () => void }> = ({ open, onClose }) => {
  const project = useToolbarProject();
  const client = useQueryClient();
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [conversation, setConversation] = useState<string | null>(null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [draft, setDraft] = useState('');
  const [listing, setListing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [attached, setAttached] = useState<SheetFile | null>(null);
  /** What is wrong with a chosen file, or what of it was not read. */
  const [fileNote, setFileNote] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const running = useRef<AbortController | null>(null);
  const nextKey = useRef(0);
  const input = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => () => running.current?.abort(), []);
  // The running timer and the welcome box float on the right too: they move beside the panel (`assistant-open:`).
  useEffect(() => {
    if (!open) return;
    document.body.dataset.assistant = 'open';
    return () => {
      delete document.body.dataset.assistant;
    };
  }, [open]);
  useEffect(() => {
    if (open && !listing) input.current?.focus();
  }, [open, listing]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: these are what moves the end of the conversation
  useEffect(() => {
    if (open && !listing) end.current?.scrollIntoView?.({ block: 'end' });
  }, [exchanges, progress, open, listing]);

  const detach = () => {
    setAttached(null);
    setFileNote(null);
  };

  const attach = async (file: File) => {
    detach();
    try {
      const { lines, sheet, unread } = await readSheet(file);
      // The header is a line too.
      if (lines.length > MOST_FILE_ROWS + 1) throw new SheetProblem(`${file.name} has ${lines.length - 1} rows, and I can take ${MOST_FILE_ROWS} at a time. Split it into several files.`);
      setAttached({ name: file.name, rows: lines });
      if (unread.length > 0) setFileNote(`Only the first sheet, “${sheet}”, was read; not ${unread.map((name) => `“${name}”`).join(', ')}.`);
      input.current?.focus();
    } catch (error) {
      setFileNote(error instanceof SheetProblem ? error.message : 'That file could not be read. Try again.');
    }
  };

  /** Ends what is running and shows another conversation; a late answer to the old one is then ignored. */
  const show = (id: string | null, shown: Exchange[]) => {
    running.current?.abort();
    running.current = null;
    setProgress(null);
    setConversation(id);
    setExchanges(shown);
    setNotice(null);
    setListing(false);
    detach();
  };

  const send = async (text: string, file: SheetFile | null = null) => {
    const message = text.trim() || (file ? ABOUT_FILE : '');
    if (!message || running.current) return;
    const controller = new AbortController();
    running.current = controller;
    const key = nextKey.current++;
    const settle = (result: Partial<Exchange>) => setExchanges((all) => all.map((one) => (one.key === key ? { ...one, ...result } : one)));
    setExchanges((all) => [...all, { key, question: message, file: file ?? undefined }]);
    setDraft('');
    detach();
    setNotice(null);
    setProgress({ step: file ? 'reading' : 'choosing' });
    try {
      const { answer, conversationId, proposalId } = await ask(
        { message, conversation_id: conversation, project_id: project, ...(file ? { file } : {}) },
        { signal: controller.signal, onStep: (next) => running.current === controller && setProgress(next) },
      );
      if (running.current !== controller) return;
      settle({ answer, proposalId });
      // Only something to add in words (which project, what the file holds): the same file goes with the next message.
      if (file && !answer.answered && !answer.table) setAttached(file);
      setConversation(conversationId);
      void client.invalidateQueries({ queryKey: assistantKeys.conversations });
    } catch (error) {
      if (running.current !== controller) return;
      settle({ failure: controller.signal.aborted ? 'stopped' : error instanceof AskError ? (file && error.code === 'too_long' ? 'file_too_long' : error.code) : 'failed' });
    }
    running.current = null;
    setProgress(null);
  };

  /** Confirm or Cancel on a card: pressed once, then the card shows where it ended. */
  const decideOn = async (one: Exchange, choice: 'confirm' | 'cancel') => {
    const { key, proposalId, answer } = one;
    if (!proposalId || !answer?.card || one.deciding) return;
    const settle = (result: Partial<Exchange>) => setExchanges((all) => all.map((each) => (each.key === key ? { ...each, ...result } : each)));
    settle({ deciding: true });
    try {
      const decided = await decide(proposalId, choice);
      settle({ answer: decided.answer, proposalId: decided.proposalId, deciding: false });
      const state = decided.answer.card?.state;
      // The page beside the chat shows the change too.
      void client.invalidateQueries(state === 'done' || state === 'partly' ? undefined : { queryKey: assistantKeys.conversations });
    } catch (error) {
      const code = error instanceof AskError ? error.code : 'failed';
      const result = UNDECIDED[code] ?? (choice === 'confirm' ? NO_ANSWER : (FAILURES[code] ?? OTHERWISE));
      // Only a refusal of the card itself ends it; after a failure on the way, the card may still be confirmed.
      const ended = code in UNDECIDED;
      settle({ deciding: false, proposalId: ended ? undefined : proposalId, answer: ended ? { ...answer, card: { ...answer.card, state: 'expired', result } } : answer });
      if (!ended) setNotice(result);
    }
  };

  const openPast = async (one: Conversation) => {
    show(one.id, []);
    const controller = new AbortController();
    running.current = controller;
    setProgress({ step: 'reading' });
    try {
      const messages = await getConversation(one.id, controller.signal);
      if (running.current !== controller) return;
      setExchanges(messages.map(({ question, answer }) => ({ key: nextKey.current++, question, answer })));
    } catch {
      if (running.current !== controller) return;
      setConversation(null);
      setNotice('That conversation could not be opened. It may have been deleted.');
    }
    running.current = null;
    setProgress(null);
  };

  const last = exchanges.at(-1);
  return (
    <section
      aria-label="Assistant"
      hidden={!open}
      onKeyDown={(event) => {
        // A dialog opened from here closes alone.
        if (event.key === 'Escape' && !event.defaultPrevented && !(event.target as Element).closest('[role="dialog"]')) onClose();
      }}
      className={`${open ? 'flex' : 'hidden'} fixed right-0 top-14 bottom-0 z-[34] w-full sm:w-(--assistant-width) flex-col border-l border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 shadow-2xl`}
    >
      <ResizeHandle />
      <header className="flex items-center justify-between gap-2 px-4 py-2.5 border-b border-slate-200 dark:border-slate-800">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-white">{listing ? 'Conversations' : 'Assistant'}</h2>
        <div className="flex items-center gap-1.5">
          <RowActionButton label="New conversation" icon={MessageSquarePlus} onClick={() => show(null, [])} />
          <RowActionButton label={listing ? 'Back to the conversation' : 'Conversations'} icon={History} aria-pressed={listing} onClick={() => setListing(!listing)} />
          <RowActionButton label="Close assistant" icon={X} onClick={onClose} />
        </div>
      </header>

      {listing ? (
        <Past current={conversation} onOpen={(one) => void openPast(one)} onDeleted={(id) => id === conversation && show(null, [])} />
      ) : (
        <>
          <div className="flex-1 overflow-y-auto custom-scrollbar p-4 space-y-5" aria-live="polite">
            {notice && <p className="text-xs text-amber-700 dark:text-amber-400">{notice}</p>}
            {exchanges.length === 0 && progress === null && (
              <div className="space-y-3">
                <p className="text-sm text-slate-700 dark:text-slate-300">Ask about the projects, shots, tasks and versions you can see in StudioHub, or how something is done here. To create or update many records at once, upload a CSV or Excel file. Counts and lists use the project chosen in the toolbar.</p>
                <ul className="space-y-1.5" aria-label="Examples">
                  {EXAMPLES.map((example) => (
                    <li key={example}>
                      <Button variant="outline" size="sm" onClick={() => void send(example)}>
                        {example}
                      </Button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {exchanges.map((one) => (
              <div key={one.key} className="space-y-2.5">
                {(one.file ?? one.answer?.file) && (
                  <p className="ml-auto flex w-fit max-w-[85%]">
                    <FileName name={one.file?.name ?? one.answer?.file ?? ''} />
                  </p>
                )}
                <p className="ml-auto w-fit max-w-[85%] rounded-xl bg-slate-100 dark:bg-slate-800 px-3 py-2 text-sm text-slate-900 dark:text-slate-100 whitespace-pre-wrap break-words">
                  <span className="sr-only">You: </span>
                  {one.question}
                </p>
                {one.answer && <AnswerView answer={one.answer} proposalId={one.proposalId} deciding={one.deciding} onDecide={(choice) => void decideOn(one, choice)} />}
                {one.failure === 'stopped' && <p className="text-xs text-slate-500 dark:text-slate-400">Stopped.</p>}
                {one.failure && one.failure !== 'stopped' && (
                  <div role="alert" className="space-y-2 text-sm text-rose-700 dark:text-rose-300">
                    <p>{FAILURES[one.failure] ?? OTHERWISE}</p>
                    {one === last && one.failure !== 'not_offered' && one.failure !== 'hidden' && (
                      <Button variant="outline" size="xs" onClick={() => void send(one.question, one.file)}>
                        Ask again
                      </Button>
                    )}
                  </div>
                )}
              </div>
            ))}
            {progress && <Working {...progress} file={last?.file !== undefined} />}
            <div ref={end} />
          </div>

          <form
            className="border-t border-slate-200 dark:border-slate-800 p-3"
            onSubmit={(event) => {
              event.preventDefault();
              void send(draft, attached);
            }}
          >
            {fileNote && (
              <p role="alert" className="mb-2 text-xs text-amber-700 dark:text-amber-400">
                {fileNote}
              </p>
            )}
            {attached && (
              <div className="mb-2 flex items-center justify-between gap-2 rounded-lg border border-slate-200 dark:border-slate-800 px-2.5 py-1">
                <FileName name={attached.name} />
                <RowActionButton label="Remove file" aria-label={`Remove ${attached.name}`} icon={X} onClick={detach} />
              </div>
            )}
            <div className="flex items-end gap-2">
              <RowActionButton label="Upload a CSV or Excel file" icon={Paperclip} className="h-9 w-9" disabled={progress !== null} onClick={() => picker.current?.click()} />
              <input
                ref={picker}
                type="file"
                accept={SHEET_TYPES}
                aria-label="CSV or Excel file"
                className="sr-only"
                tabIndex={-1}
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = ''; // the same file, corrected, can be chosen again
                  if (file) void attach(file);
                }}
              />
              <textarea
                ref={input}
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return;
                  event.preventDefault();
                  void send(draft, attached);
                }}
                rows={2}
                maxLength={LONGEST}
                aria-label="Your question"
                placeholder={attached ? 'What to do with the file, such as “create these shots”' : 'Ask about your work'}
                className="flex-1 resize-none rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-cyan-500/60"
              />
              {progress ? (
                <RowActionButton label="Stop" icon={Square} className="h-9 w-9" onClick={() => running.current?.abort()} />
              ) : (
                <RowActionButton type="submit" label="Send" icon={Send} className="h-9 w-9" disabled={!draft.trim() && !attached} />
              )}
            </div>
          </form>
        </>
      )}
    </section>
  );
};
