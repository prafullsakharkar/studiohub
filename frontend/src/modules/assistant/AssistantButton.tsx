import { MessageCircle } from 'lucide-react';
import type React from 'react';
import { useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AssistantPanel } from './AssistantPanel';
import { useAssistantOffered } from './hooks';

/**
 * The header's way into the assistant. The panel stays mounted once opened, so closing it, or opening a record from
 * an answer, loses neither the conversation nor an answer that is on its way.
 */
export const AssistantButton: React.FC = () => {
  const offered = useAssistantOffered();
  const [open, setOpen] = useState(false);
  const [opened, setOpened] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  if (!offered) return null;

  const close = () => {
    setOpen(false);
    button.current?.focus();
  };
  return (
    <>
      <button
        ref={button}
        type="button"
        onClick={() => {
          setOpened(true);
          setOpen(!open);
        }}
        aria-expanded={open}
        aria-label="Assistant"
        title="Ask about your projects, shots, tasks and versions"
        className="p-1.5 rounded-lg text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors shrink-0 cursor-pointer"
      >
        <MessageCircle className="w-4 h-4" aria-hidden="true" />
      </button>
      {opened && createPortal(<AssistantPanel open={open} onClose={close} />, document.body)}
    </>
  );
};
