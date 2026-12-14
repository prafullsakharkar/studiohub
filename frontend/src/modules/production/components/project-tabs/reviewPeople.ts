/**
 * Who approves on a project (CR-94): its VFX supervisor, CG supervisor and coordinator. Set on the project's Reviewers
 * tab and on its edit form, both with `PATCH projects/{id}/` (the write names `supervisor`, the read `supervisor_id`).
 */
export const REVIEW_PEOPLE = [
  { field: 'supervisor', label: 'VFX supervisor', hint: "Reviews shots and sequences, and assets while there is no CG supervisor. Pass to supervisor sends them a shot's task." },
  { field: 'cg_supervisor', label: 'CG supervisor', hint: "Reviews assets. Pass to supervisor sends them an asset's task." },
  { field: 'coordinator', label: 'Coordinator', hint: 'Told, with the supervisors, when a submit finds no reviewer.' },
] as const;
export type ReviewPersonField = (typeof REVIEW_PEOPLE)[number]['field'];
