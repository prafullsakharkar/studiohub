import type React from 'react';
import { useEffect, useId, useRef, useState } from 'react';
import { motion, AnimatePresence } from 'motion/react';
import { Maximize2, Minimize2, X } from 'lucide-react';
import { cn } from '@/shared/utils/cn';
import { useDialogLayer } from './useDialogLayer';

export interface ModalProps {
  id?: string;
  isOpen: boolean;
  onClose: () => void;
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  children?: React.ReactNode;
  footer?: React.ReactNode;
  size?: 'sm' | 'md' | 'lg' | 'xl' | '2xl' | '4xl' | 'full' | string;
  className?: string;
  showCloseButton?: boolean;
  /**
   * Adds a Full screen button to the header (a dialog holding a large grid). The dialog carries `data-fullscreen` then,
   * so a list inside can grow with `in-data-fullscreen:`. Escape leaves full screen first, then closes.
   */
  expandable?: boolean;
}

const sizeClasses: Record<string, string> = {
  sm: 'max-w-md',
  md: 'max-w-lg',
  lg: 'max-w-2xl',
  xl: 'max-w-4xl',
  '2xl': 'max-w-6xl',
  '4xl': 'max-w-7xl',
  full: 'max-w-[95vw] min-h-[90vh]',
};

export const Modal: React.FC<ModalProps> = ({
  id,
  isOpen,
  onClose,
  title,
  subtitle,
  children,
  footer,
  size = 'md',
  className,
  showCloseButton = true,
  expandable = false,
}) => {
  const dialogRef = useRef<HTMLDivElement>(null);
  const titleId = useId();

  const [expanded, setExpanded] = useState(false);
  const full = expandable && expanded;
  useEffect(() => {
    if (!isOpen) setExpanded(false);
  }, [isOpen]);

  useDialogLayer({ isOpen, onClose: full ? () => setExpanded(false) : onClose, containerRef: dialogRef });

  return (
    <AnimatePresence>
      {isOpen && (
        <div className={cn('fixed inset-0 z-50 flex items-center justify-center overflow-y-auto', full ? 'p-0' : 'p-4 sm:p-6')}>
          {/* Backdrop */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
            onClick={onClose}
            className="fixed inset-0 bg-slate-950/80 backdrop-blur-sm"
            aria-hidden="true"
          />

          {/* Dialog Card */}
          <motion.div
            ref={dialogRef}
            initial={{ opacity: 0, scale: 0.95, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: 10 }}
            transition={{ duration: 0.2, ease: 'easeOut' }}
            role="dialog"
            aria-modal="true"
            aria-labelledby={title ? titleId : undefined}
            tabIndex={-1}
            id={id}
            data-fullscreen={full || undefined}
            className={cn(
              'relative w-full z-10 bg-slate-900 border border-slate-800 rounded-xl shadow-2xl flex flex-col max-h-[90vh] overflow-hidden',
              sizeClasses[size] || sizeClasses.md,
              className,
              full && 'h-full max-h-none max-w-none rounded-none border-0'
            )}
          >
            {/* Header */}
            {(title || showCloseButton || expandable) && (
              <div className="flex items-start justify-between px-6 py-4 border-b border-slate-800/80 bg-slate-900/50">
                {/* A long code has no space to wrap at: without min-w-0 and break-words it pushes the whole card sideways. */}
                <div className="min-w-0 flex-1 space-y-1 break-words pr-4">
                  {title && (
                    <h3 id={titleId} className="text-lg font-semibold text-slate-100 leading-6">
                      {title}
                    </h3>
                  )}
                  {subtitle && (
                    <p className="text-xs text-slate-400 leading-relaxed">
                      {subtitle}
                    </p>
                  )}
                </div>

                {expandable && (
                  <button
                    type="button"
                    onClick={() => setExpanded((v) => !v)}
                    aria-label={full ? 'Exit full screen' : 'Full screen'}
                    title={full ? 'Exit full screen (Esc)' : 'Full screen'}
                    className="mr-1 p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition-colors shrink-0"
                  >
                    {full ? <Minimize2 className="w-5 h-5" aria-hidden /> : <Maximize2 className="w-5 h-5" aria-hidden />}
                  </button>
                )}

                {showCloseButton && (
                  <button
                    type="button"
                    onClick={onClose}
                    aria-label="Close dialog"
                    className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition-colors shrink-0"
                  >
                    <X className="w-5 h-5" />
                  </button>
                )}
              </div>
            )}

            {/* Content Body */}
            <div className="px-6 py-5 overflow-y-auto flex-1 break-words text-slate-200">
              {children}
            </div>

            {/* Footer */}
            {footer && (
              <div className="flex items-center justify-end gap-3 px-6 py-4 border-t border-slate-800/80 bg-slate-900/40">
                {footer}
              </div>
            )}
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
};

export default Modal;
