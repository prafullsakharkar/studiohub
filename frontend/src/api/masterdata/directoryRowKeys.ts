/**
 * Exhaustive field list for the hand-written `TeamMembership` row type in `directory.ts`. It lives outside
 * `__tests__` because tsconfig excludes tests from `tsc`: `Record<keyof T, true>` only fails to compile when this
 * file is compiled. The contract test then compares the list with the captured responses.
 */
import type { Person, Team, TeamMembership } from './directory';

export const TEAM_MEMBERSHIP_KEYS: Record<keyof TeamMembership, true> = {
  created_at: true,
  id: true,
  person: true,
  person_department_name: true,
  person_name: true,
  person_office_name: true,
  person_status: true,
  team: true,
  team_name: true,
  updated_at: true,
};

/** Every field a team row has, `member_count` (CR-33) included. */
export const TEAM_KEYS: Record<keyof Team, true> = {
  capacity: true,
  code: true,
  color: true,
  created_at: true,
  current_project_code: true,
  department: true,
  description: true,
  focus_discipline: true,
  id: true,
  lead: true,
  member_count: true,
  name: true,
  updated_at: true,
};

/** Every field a person row has for a holder of `masterdata.person.view_sensitive`, `employee_code` (CR-105) included. */
export const PERSON_KEYS: Record<keyof Person, true> = {
  availability_status: true,
  created_at: true,
  date_of_birth: true,
  department: true,
  department_name: true,
  description: true,
  email: true,
  employee_code: true,
  full_name: true,
  id: true,
  name: true,
  nationality: true,
  office: true,
  office_name: true,
  phone: true,
  role: true,
  security_clearance: true,
  seniority: true,
  skills: true,
  status: true,
  team: true,
  team_name: true,
  timezone: true,
  updated_at: true,
  user: true,
};
