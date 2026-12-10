import { Columns3, LayoutGrid, List } from 'lucide-react';
import type React from 'react';
import type { ListViewMode } from './listViewMode';

const VIEWS: Array<{ mode: ListViewMode; label: string; icon: React.ReactNode }> = [
  { mode: 'table', label: 'Table view', icon: <List className="w-3.5 h-3.5" /> },
  { mode: 'cards', label: 'Card view', icon: <LayoutGrid className="w-3.5 h-3.5" /> },
  { mode: 'board', label: 'Board view', icon: <Columns3 className="w-3.5 h-3.5" /> },
];

/** The Table / Card / Board switch of a list screen; Board only when the screen has one. */
export const ListViewToggle: React.FC<{ mode: ListViewMode; onChange: (mode: ListViewMode) => void; board?: boolean }> = ({ mode, onChange, board = false }) => (
  <div role="group" aria-label="View" className="inline-flex rounded-lg border border-slate-800 overflow-hidden">
    {VIEWS.filter((view) => board || view.mode !== 'board').map((view, index) => (
      <button key={view.mode} type="button" aria-label={view.label} aria-pressed={mode === view.mode} onClick={() => onChange(view.mode)} className={`px-2 py-1.5 ${index > 0 ? 'border-l border-slate-800 ' : ''}${mode === view.mode ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200'}`}>
        {view.icon}
      </button>
    ))}
  </div>
);
