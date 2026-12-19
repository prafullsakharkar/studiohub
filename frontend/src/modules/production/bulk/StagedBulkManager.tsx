import { useQuery } from '@tanstack/react-query';
import { ArrowRight, Layers } from 'lucide-react';
import { useMemo, useState } from 'react';
import { serverMessage } from '@/api/errors/serverMessage';
import { useCan } from '@/core/permissions/useCan';
import { BulkImportGrid } from '@/shared/components/bulk/BulkImportGrid';
import type { GridColumn } from '@/shared/components/bulk/BulkImportGrid';
import { BulkOperationEngine } from '@/shared/components/bulk/BulkOperationEngine';
import { BulkOperationPreview } from '@/shared/components/bulk/BulkOperationPreview';
import { BulkOperationResult } from '@/shared/components/bulk/BulkOperationResult';
import { BulkValidationSummary } from '@/shared/components/bulk/BulkValidationSummary';
import { ExistingEntityResolver } from '@/shared/components/bulk/ExistingEntityResolver';
import { SoftDeletedEntityRecovery } from '@/shared/components/bulk/SoftDeletedEntityRecovery';
import type { BulkOperationResponse, BulkOperationSummary, EntityResolutionItem, EntityResolutionState, ResolutionUserAction } from '@/shared/components/bulk/types';
import { Button } from '@/shared/components/Button';
import { Modal } from '@/shared/components/Modal';
import { mergeBulkResponses } from '@/shared/components/bulk/mergeResponses';
import { useBulkEntity } from '@/shared/hooks/useBulkEntity';
import { withProjectPrefix, projectCodePrefix } from '../codePrefix';
import { PROJECT_QUERY_KEYS } from '../hooks/useProjects';
import { fileRow, readRows, rowReports, toCreateItems, toUpdateItems } from './rows';
import type { SheetRow } from './rows';
import { SheetUpload, TemplateDownload, UploadAgain } from './SheetUpload';
import { columnsFor } from './specs';
import type { BulkSpec } from './specs';
import { exampleRows, templateParents } from './template';

interface StagedBulkManagerProps {
  spec: BulkSpec;
  projectId: string;
  projectCode: string;
  episodic: boolean;
  onClose: () => void;
}

type Step = 'GRID' | 'VALIDATING' | 'RECOVERY_PROMPT' | 'RESOLVE' | 'PREVIEW' | 'EXECUTING' | 'RESULT';
type Item = EntityResolutionItem<object> & { data: Record<string, unknown>; /** The fields an update of this row sets (code and the filled-in cells of the update columns). */ update: Record<string, unknown>; row: SheetRow; /** Its update has passed the dry run, so the preview need not ask again. */ checked?: boolean };

const title = (word: string) => `${word[0].toUpperCase()}${word.slice(1)}`;

/**
 * "Bulk add" for episodes, sequences, assets and tasks, in the steps of the shot manager (`ShotBulkManager`): fill the grid
 * (upload a CSV or Excel file, paste, or Load Template) → Validate → archived rows: recover or skip → Resolve (the breakdown: new, soft-deleted,
 * active existing, batch duplicates, errors; per row create, skip or recover) → Preview → Execute → Result.
 *
 * Validate finds a code twice in the batch, asks the backend which codes exist or are archived (`check-existence`),
 * and dry-runs the new rows (`bulk-create` with `dry_run`) so a row the backend would refuse (an unknown parent, a bad
 * status) is an error here, before anything is stored. Execute stores row by row, as the shot manager does.
 *
 * A row that is active existing can be set to "Update Existing Entity": its filled-in cells (not the code or the create-only
 * columns) are sent to `bulk-update` by code, dry-run when the preview is asked for, so what the backend refuses is an error
 * before anything is stored; an empty cell leaves the field as it is. A row of an uploaded file starts that way, checked with
 * the rest at Validate: a file is how many records are changed at once. A typed or pasted one starts on Skip.
 */
export const StagedBulkManager: React.FC<StagedBulkManagerProps> = ({ spec, projectId, projectCode, episodic, onClose }) => {
  const Noun = title(spec.noun);
  const columns = useMemo(() => columnsFor(spec, { episodic, mode: 'create' }), [spec, episodic]);
  const gridColumns: GridColumn[] = columns.map((c) => ({
    key: c.header,
    label: c.label,
    type: c.options ? 'select' : c.type === 'number' ? 'number' : 'text',
    options: c.options ? [...c.options] : undefined,
    required: c.required,
    placeholder: c.type === 'date' ? 'YYYY-MM-DD' : undefined,
  }));
  const updateColumns = useMemo(() => columnsFor(spec, { episodic, mode: 'update' }), [spec, episodic]);
  const { checkExistence, bulkCreate, bulkUpdate, isBulkCreating } = useBulkEntity<object>({
    service: spec.staged,
    queryKeyAll: spec.queryKey,
    projectQueryKeyAll: PROJECT_QUERY_KEYS.all,
    labels: { singular: Noun, plural: spec.plural, creationNoun: 'Creation' },
  });
  // Load Template: example rows built on the project's own parents (see template.ts).
  const parents = useQuery({
    queryKey: ['bulk-template', spec.noun, projectId, episodic],
    queryFn: ({ signal }) => templateParents(spec, projectId, episodic, signal),
    staleTime: 60_000,
  });

  const canUpdate = useCan(spec.updatePermission, { projectId });

  const [step, setStep] = useState<Step>('GRID');
  const [rows, setRows] = useState<SheetRow[]>([]);
  const [problems, setProblems] = useState<string[]>([]);
  const [items, setItems] = useState<Item[]>([]);
  const [activeFilter, setActiveFilter] = useState<EntityResolutionState | 'ALL'>('ALL');
  const [response, setResponse] = useState<BulkOperationResponse<object> | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  const take = (text: string) => {
    const read = readRows(text, columns);
    setProblems(read.problems);
    if (!read.problems.length) setRows(read.rows);
  };
  const uploaded = (next: SheetRow[]) => {
    setProblems([]);
    setFailure(null);
    setRows(next);
    setStep('GRID');
  };

  const updateItem = (it: Item) => ({ ...it.update, code: it.code });
  /** Which of these updates the backend would refuse, and why. Nothing is stored. */
  const refusedUpdates = async (updating: Item[]): Promise<Map<Item, string[]>> => {
    if (updating.length === 0) return new Map();
    const dryRun = await spec.routes.update(projectId, updating.map(updateItem), { dry_run: true, atomic: false });
    const reports = rowReports(dryRun, updateColumns);
    return new Map(
      updating.flatMap((it, index) => (reports[index]?.outcome === 'error' ? [[it, reports[index].messages.length ? reports[index].messages : ['The backend refused this update.']] as const] : []))
    );
  };
  const refuse = (it: Item, errors: string[]): Item => ({ ...it, state: 'INVALID', userAction: 'skip', errors });

  const validate = async () => {
    // Every new code starts with the project's: `SQ0010` in project TST is `TST_SQ0010` (one already typed with it is kept).
    // A row of a file without a code is kept, and refused below: it must not go missing in silence.
    const filled = rows.filter((r) => String(r.code ?? '').trim() || fileRow(r) !== undefined).map((r): SheetRow => ({ ...r, code: withProjectPrefix(projectCode, r.code) }));
    if (filled.length === 0) return;
    setFailure(null);
    setStep('VALIDATING');
    try {
      const wire = toCreateItems(filled, columns);
      const edits = toUpdateItems(filled, updateColumns);
      const { items: analyzed } = BulkOperationEngine.analyzeRequestDuplicates(filled, (r) => String(r.code ?? ''));
      let next: Item[] = analyzed.map((it, index) => ({
        ...it,
        name: String(filled[index].name ?? filled[index].title ?? ''),
        proposedData: { name: filled[index].name ?? filled[index].title },
        data: wire[index].data,
        update: edits[index],
        row: filled[index],
        fileRow: fileRow(filled[index]),
      }));
      const whenExists = (it: Item): ResolutionUserAction => (canUpdate && it.fileRow !== undefined ? 'update_existing' : 'skip');

      const fresh = next.filter((it) => it.state === 'NEW');
      if (fresh.length > 0) {
        const existence = await checkExistence({ project_id: projectId, codes: fresh.map((it) => it.code) });
        next = next.map((it) => {
          if (it.state !== 'NEW') return it;
          const match = existence.items.find((s) => s.code.toUpperCase() === it.code);
          if (!match || match.state === 'NEW') return it;
          return {
            ...it,
            state: match.state,
            existingEntity: match.existing_entity,
            message: match.message,
            userAction: match.state === 'SOFT_DELETED' ? 'recover' : match.state === 'EXISTS' ? whenExists(it) : 'skip',
          };
        });
      }

      // The new rows as the backend would create them: its refusals become errors now, not after Execute.
      const toCheck = next.filter((it) => it.state === 'NEW');
      if (toCheck.length > 0) {
        const dryRun = await spec.routes.create(
          projectId,
          toCheck.map((it) => ({ code: it.code, action: 'create', data: it.data })),
          { dry_run: true, atomic: false }
        );
        const reports = rowReports(dryRun, columns);
        const verdict = new Map(toCheck.map((it, index) => [it, { report: reports[index], status: dryRun.results[index]?.status }]));
        next = next.map((it) => {
          const v = verdict.get(it);
          if (!v?.report || v.report.outcome !== 'error') return it;
          if (v.status === 'exists') return { ...it, state: 'EXISTS', userAction: whenExists(it), message: v.report.messages.join(' ') };
          return refuse(it, v.report.messages.length ? v.report.messages : ['The backend refused this row.']);
        });
      }

      const refused = await refusedUpdates(next.filter((it) => it.userAction === 'update_existing'));
      next = next.map((it) => (refused.has(it) ? refuse(it, refused.get(it) as string[]) : it.userAction === 'update_existing' ? { ...it, checked: true } : it));

      setItems(next);
      setActiveFilter('ALL');
      setStep(next.some((it) => it.state === 'SOFT_DELETED') ? 'RECOVERY_PROMPT' : 'RESOLVE');
    } catch (error) {
      setFailure(serverMessage(error));
      setStep('GRID');
    }
  };

  const refusedFromFile = items.filter((it) => it.fileRow !== undefined && (it.state === 'INVALID' || it.state === 'DUPLICATE_IN_REQUEST')).length;
  const count = (state: string) => items.filter((it) => it.state === state).length;
  const summary: BulkOperationSummary = {
    total: items.length,
    newCount: count('NEW'),
    softDeletedCount: count('SOFT_DELETED'),
    existingCount: count('EXISTS'),
    duplicateCount: count('DUPLICATE_IN_REQUEST'),
    invalidCount: count('INVALID'),
    createdCount: 0,
    recoveredCount: 0,
    skippedCount: 0,
    updatedCount: 0,
    failedCount: 0,
  };

  // A code twice in the file has one row that counts; the other stays out whatever is chosen for the code.
  const setAction = (code: string, action: ResolutionUserAction) =>
    setItems((prev) => prev.map((it) => (it.code === code && it.state !== 'DUPLICATE_IN_REQUEST' && it.state !== 'INVALID' ? { ...it, userAction: action } : it)));
  const archived = (decide: (it: Item) => ResolutionUserAction) => {
    setItems((prev) => prev.map((it) => (it.state === 'SOFT_DELETED' ? { ...it, userAction: decide(it) } : it)));
    setStep('RESOLVE');
  };

  const [checking, setChecking] = useState(false);
  /** To the preview; first, a dry run of the rows set to update, so the backend's refusals are errors now. */
  const review = async () => {
    const updating = items.filter((it) => it.userAction === 'update_existing' && !it.checked);
    if (updating.length === 0) {
      setStep('PREVIEW');
      return;
    }
    setFailure(null);
    setChecking(true);
    try {
      const refused = await refusedUpdates(updating);
      if (refused.size === 0) {
        setStep('PREVIEW');
        return;
      }
      setItems((prev) => prev.map((it) => (refused.has(it) ? refuse(it, refused.get(it) as string[]) : it)));
      setFailure(`${refused.size} row${refused.size === 1 ? '' : 's'} cannot be updated; ${refused.size === 1 ? 'it is' : 'they are'} under Validation Errors and will be skipped. Review again to continue.`);
    } catch (error) {
      setFailure(serverMessage(error));
    } finally {
      setChecking(false);
    }
  };

  const execute = async () => {
    setFailure(null);
    setStep('EXECUTING');
    try {
      const sent = items
        .filter((it) => it.userAction === 'create' || it.userAction === 'recover' || it.userAction === 'skip')
        .map((it) => ({ code: it.code, action: it.userAction, data: it.userAction === 'create' ? it.data : {} }));
      const updating = items.filter((it) => it.userAction === 'update_existing');
      const created = sent.length > 0 ? await bulkCreate({ project_id: projectId, items: sent }) : undefined;
      // The create call is stored by now: a failing update call is reported per row, not as a failed run.
      const updated = updating.length > 0 ? await updateRows(updating) : undefined;
      const parts = [created, updated].filter((part): part is BulkOperationResponse<object> => Boolean(part));
      setResponse(parts.length === 1 ? parts[0] : mergeBulkResponses(...parts));
      setStep('RESULT');
    } catch (error) {
      setFailure(serverMessage(error));
      setStep('PREVIEW');
    }
  };

  const updateRows = async (updating: Item[]): Promise<BulkOperationResponse<object>> => {
    try {
      return await bulkUpdate({ project_id: projectId, items: updating.map(updateItem), dry_run: false, atomic: false } as never);
    } catch (error) {
      const message = serverMessage(error);
      const results = updating.map((it, index) => ({ index, code: it.code, success: false, actionTaken: 'failed', error: message }));
      return { summary: { total: results.length, failedCount: results.length } as BulkOperationSummary, results, partial_success: false };
    }
  };

  const retryFailed = (codes: string[]) => {
    const wanted = new Set(codes.map((c) => c.toUpperCase()));
    const failed = rows.filter((r) => wanted.has(withProjectPrefix(projectCode, r.code)));
    setRows(failed.length > 0 ? failed : rows);
    setStep('GRID');
  };

  return (
    <Modal
      isOpen
      onClose={onClose}
      size="xl"
      className="max-w-5xl"
      expandable
      title={
        <span className="flex flex-wrap items-center gap-3">
          <span className="w-9 h-9 shrink-0 rounded-xl bg-indigo-500/20 border border-indigo-500/30 flex items-center justify-center text-indigo-400">
            <Layers className="w-5 h-5" aria-hidden="true" />
          </span>
          Bulk {Noun} Creation & Staging
          <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-indigo-500/10 text-indigo-300 border border-indigo-500/30">Project: {projectCode}</span>
        </span>
      }
      subtitle={<span className="font-mono">Paste or upload {spec.plural}, validate duplicate codes, detect archived and existing {spec.plural}, and create them.</span>}
    >
      <div className="space-y-5">
        {failure && (
          <p role="alert" className="text-sm text-rose-300">
            {failure}
          </p>
        )}

        {(step === 'GRID' || step === 'VALIDATING') && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-slate-300 font-mono">
                Columns: {columns.map((c) => `${c.header}${c.required ? ' (required)' : ''}`).join(', ')}. Parents are written by code. Each new code gets {projectCodePrefix(projectCode)} in front of what you type.
              </p>
            </div>
            <div className="flex flex-wrap items-start gap-2">
              <SheetUpload columns={columns} onRows={uploaded} />
              {parents.data && <TemplateDownload noun={spec.plural} columns={columns} rows={exampleRows(spec, columns, parents.data)} />}
              <p className="self-center text-xs text-slate-400">CSV or Excel (.xlsx). New codes are added; codes that exist {canUpdate ? 'are updated with the cells you fill in' : 'are left as they are'}.</p>
            </div>
            {problems.length > 0 && (
              <ul role="alert" className="list-disc pl-5 text-xs text-rose-300">
                {problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            )}
            <BulkImportGrid columns={gridColumns} rows={rows} onChange={setRows} onPaste={take} sampleRows={parents.data ? exampleRows(spec, columns, parents.data) : undefined} />
            <div className="flex items-center justify-between pt-4 border-t border-slate-800">
              <Button size="sm" variant="ghost" onClick={onClose}>
                Cancel
              </Button>
              <Button size="sm" variant="primary" onClick={validate} disabled={rows.length === 0 || step === 'VALIDATING'} className="flex items-center gap-1.5">
                {step === 'VALIDATING' ? (
                  <span>Validating…</span>
                ) : (
                  <>
                    <span>Validate &amp; Resolve</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </>
                )}
              </Button>
            </div>
          </div>
        )}

        {step === 'RECOVERY_PROMPT' && (
          <SoftDeletedEntityRecovery
            entityType={Noun}
            items={items}
            onRecoverSelected={(codes: string[]) => archived((it) => (codes.includes(it.code) ? 'recover' : 'skip'))}
            onRecoverAll={() => archived(() => 'recover')}
            onSkipAll={() => archived(() => 'skip')}
            onCancel={() => setStep('GRID')}
          />
        )}

        {step === 'RESOLVE' && (
          <div className="space-y-4">
            {refusedFromFile > 0 && <UploadAgain refused={refusedFromFile} total={items.length} columns={columns} onRows={uploaded} />}
            <BulkValidationSummary summary={summary} activeFilter={activeFilter} onFilterChange={setActiveFilter} />
            <ExistingEntityResolver items={items} activeFilter={activeFilter} onActionChange={setAction} onRemoveItem={(code: string) => setItems((prev) => prev.filter((it) => it.code !== code))} />
            <div className="flex items-center justify-between pt-4 border-t border-slate-800">
              <Button size="sm" variant="secondary" onClick={() => setStep('GRID')}>
                Back to Grid
              </Button>
              <Button size="sm" variant="primary" onClick={review} disabled={items.length === 0 || checking} className="flex items-center gap-1.5">
                <span>{checking ? 'Checking updates…' : 'Review Execution Preview'}</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </Button>
            </div>
          </div>
        )}

        {(step === 'PREVIEW' || step === 'EXECUTING') && (
          <BulkOperationPreview entityType={Noun} items={items} onBack={() => setStep('RESOLVE')} onExecute={execute} isExecuting={step === 'EXECUTING' || isBulkCreating} />
        )}

        {step === 'RESULT' && response && <BulkOperationResult entityType={Noun} response={response} onRetryFailed={retryFailed} onDone={onClose} />}
      </div>
    </Modal>
  );
};
