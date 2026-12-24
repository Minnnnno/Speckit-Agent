export interface QuestionOption {
  key: string;
  label: string;
  description?: string;
}
export interface Question {
  number?: number;
  of?: number;
  area?: string;
  question: string;
  why?: string;
  options: QuestionOption[];
  recommended: string;
  recommended_reason?: string;
  suggested_answer?: string;
}
export interface Doc {
  name: string;
  bytes: number;
  type: string;
  text_copy: string | null;
  pages?: number;
  warning?: string;
}
export interface Turn {
  role: 'person' | 'agent';
  text: string;
  stage: string;
  at: string;
}
export interface Epic {
  id: string;
  name: string;
  summary: string;
  business_value: string;
  priority: string;
}
export interface Requirement {
  id: string;
  type: string;
  category?: string;
  statement: string;
  priority: string;
  status: string;
  source: string;
  acceptance: string[];
}
export interface UserStory {
  id: string;
  epic?: string;
  title: string;
  as_a: string;
  i_want: string;
  so_that: string;
  priority: string;
  acceptance_criteria: string[];
  requirements: string[];
}
export interface TechStory {
  id: string;
  title: string;
  area: string;
  description: string;
  tasks: string[];
  acceptance_criteria: string[];
  depends_on: string[];
  user_stories: string[];
  requirements: string[];
  estimate?: string;
}
export interface PlannedTest {
  id: string;
  title: string;
  level: string;
  story: string | null;
  criterion: number | null;
  requirements: string[];
  data?: string;
  expected: string;
}
export interface RequirementsDoc {
  feature: { id: string; title: string; summary: string };
  epics?: Epic[];
  requirements: Requirement[];
  user_stories: UserStory[];
  technical_stories: TechStory[];
  test_plan?: PlannedTest[];
  assumptions: Array<{ id: string; text: string }>;
  open_questions: Array<{ id: string; question: string; proposed_answer?: string; blocks?: string[] }>;
}
export interface Outputs {
  'requirements.md': string | null;
  'user-stories.md': string | null;
  'technical-stories.md': string | null;
  parsed: RequirementsDoc | null;
  check: { ok: boolean; problems: string[]; counts?: Record<string, number> };
}
export interface Answer {
  id?: string;
  area?: string;
  question: string;
  answer: string;
  state?: 'closed' | 'open' | 'automatic';
}
export interface Person {
  username: string;
  name: string;
  admin: boolean;
}
export interface ProjectSettings {
  duration_weeks: number;
  sprint_weeks: number;
  start_date?: string;
  velocity?: number | null;
}

export type AgentName = 'prototype' | 'api' | 'build' | 'sprint' | 'deploy';
export interface BuildReport {
  summary: string;
  tests: Array<{ id: string; file: string | null; status: 'passed' | 'failed' | 'not run'; reason?: string }>;
  not_done?: string[];
}
export interface Agent {
  title: string;
  status: 'not started' | 'running' | 'done' | 'error';
  blocked: string | null;
  out_of_date: string[];
  approved: boolean;
  activity: Array<{ at: string; text: string }>;
  problems?: string[];
  error?: string | null;
  finished?: string;
  cost_usd?: number;
  options?: Record<string, string>;
  token?: string;
  report?: BuildReport;
  notes?: string[];
  not_planned?: Array<{ id: string; reason: string }>;
  deployment?: Deployment | null;
  package?: HtmlPackage | null;
  removal?: { status: 'running' | 'done' | 'error'; activity: Array<{ at: string; text: string }>; error: string | null } | null;
}
export interface HtmlPackage {
  source: 'production' | 'prototype';
  token: string;
  made: string;
  notes: string[];
}
export interface Deployment {
  target: 'docker' | 'azure' | 'aws';
  url: string;
  name: string;
  region?: string;
  notes?: string[];
}
export interface SystemApi {
  id: string;
  system: string;
  department: string;
  file: string;
  purpose: string;
  data_needed: string[];
  personal_data?: string;
  questions?: string[];
}
export interface CardItem {
  id: string;
  kind: 'issue' | 'api-request' | 'nfr';
  title: string;
  area: string;
  stories: string[];
  epics: string[];
  depends_on: string[];
  points: number;
  sprint: number | null;
  status: string;
  assignee: string;
}
export interface Sprint {
  number: number;
  goal: string;
  start: string;
  end: string;
  state: 'planned' | 'active' | 'closed';
  committed?: number;
  completed?: number;
  carried_over?: string[];
  retro?: { well?: string; improve?: string; actions?: string };
  burndown: Array<{ day: string; ideal: number; left: number | null }>;
}
export interface Board {
  cards: CardItem[];
  sprints: Sprint[];
  statuses: string[];
  events: Array<{ at: string; by: string; text: string }>;
  metrics: { velocity: number | null; points_left: number; points_total: number; sprints_left: number; sprints_needed: number | null; on_track: boolean | null };
}

export type Status = 'new' | 'running' | 'waiting' | 'done' | 'error';
export interface SessionState {
  id: string;
  title: string;
  status: Status;
  mode?: 'detailed' | 'quick';
  decisions: Answer[];
  description?: string;
  stage: 'interview' | 'specify' | 'clarify' | 'outputs' | 'done' | null;
  stage_label: string;
  auto: boolean;
  question: Question | null;
  transcript: Turn[];
  activity: Array<{ at: string; text: string }>;
  documents: Doc[];
  error: string | null;
  cost_usd: number;
  outputs: Outputs | null;
  feature_dir: string | null;
  owner: string | null;
  people: Person[];
  project: ProjectSettings;
  approved: boolean;
  approvals: Record<string, { by: string; at: string }>;
  agents: Record<AgentName, Agent>;
  api_index: { system_apis: SystemApi[]; no_api_needed?: Array<{ id: string; reason: string }> } | null;
  api_status: Record<string, string>;
  board: Board | null;
  devops: DevopsLink | null;
  category?: string;
  edits: Array<{ at: string; by: string; text: string }>;
}
export interface DevopsLink {
  tool?: BoardTool;
  links?: Array<{ label: string; url: string }>;
  org: string;
  project: string;
  url: string;
  count: number;
  pushed?: string;
  plan?: number | null;
  plan_url?: string;
  why?: string;
  wiki_url?: string;
  repo_url?: string;
  sync: { status: 'running' | 'done' | 'error'; by: string; started: string; finished?: string; activity: Array<{ at: string; text: string }>; error: string | null; parts: string[] } | null;
}
/** Where the work goes: Azure DevOps, GitLab or Jira. */
export type BoardTool = 'azure' | 'gitlab' | 'jira';
export const BOARD_NAME: Record<BoardTool, string> = { azure: 'Azure DevOps', gitlab: 'GitLab', jira: 'Jira' };

/** The board a linked project uses. Projects linked before GitLab and Jira came are in Azure DevOps. */
export const boardName = (d?: { tool?: BoardTool } | null) => BOARD_NAME[d?.tool ?? 'azure'];

export interface DevopsMe {
  connected: boolean;
  how: 'token' | 'azure-cli' | null;
  name?: string | null;
  cli_allowed?: boolean;
  /** Organisations the person can use. token: they saved a token for it; otherwise found through their sign-in. */
  orgs: Array<{ name: string; token: boolean }>;
  /** GitLab and Jira sites the person connected, with the name the site knows them by. */
  sites?: Record<'gitlab' | 'jira', Array<{ name: string; user: string }>>;
}
/** Where a project's work goes. create: make a new DevOps project with that name. */
export interface DevopsChoiceValue {
  tool: BoardTool;
  /** The Azure DevOps organisation, or the GitLab or Jira site. */
  org: string;
  project: string;
  create: boolean;
}
export interface DevopsProject {
  name: string;
  /** How to show it, if not its name: a Jira project's key and name. */
  label?: string;
  /** Uses the Software Factory Agile process, which the agents need. */
  ready: boolean;
}
export interface LiveItem {
  /** The board's own number for it: a DevOps or GitLab number, or a Jira key such as SF-12. */
  devops_id: number | string;
  type: string;
  title: string;
  state: string;
  assignee: string;
  assignee_email: string;
  iteration: string;
  points: number | null;
  closed: string | null;
  changed: string;
  changed_by: string;
  url: string;
}
export interface TraceRow {
  id: string;
  type: 'FR' | 'NFR';
  statement: string;
  category?: string;
  stories: string[];
  work: string[];
  work_done: string[];
  tests: string[];
  tests_passed: string[];
  tests_failed: string[];
  status: 'done' | 'in progress' | 'not started' | 'no work planned';
  devops?: string;
}
export interface LiveSprint {
  number: number;
  start: string;
  end: string;
  goal: string;
  state: 'planned' | 'active' | 'closed';
  committed: number;
  completed: number;
  burndown: Array<{ day: string; ideal: number; left: number | null }>;
}
export interface Live {
  linked: boolean;
  sent: boolean;
  items?: Record<string, LiveItem>;
  members?: Array<{ id: string; name: string; email: string }>;
  metrics?: { sprints: LiveSprint[]; velocity: number | null; points_left: number; points_total: number; sprints_left: number; sprints_needed: number | null; on_track: boolean | null };
  trace?: TraceRow[];
  graphs?: Record<string, string>;
  read?: string;
}
export interface SessionItem {
  id: string;
  title: string;
  status: Status;
  created: string;
  category?: string;
  devops?: boolean;
  mode?: string;
  auto?: boolean;
  files?: string[];
  answers?: number;
  archived?: { at: string; by: string } | null;
  changed?: string;
  board?: BoardTool | null;
  mine?: boolean;
}
export type ProjectView = 'recent' | 'all' | 'archived';
export interface ProjectList {
  sessions: SessionItem[];
  total: number;
  page: number;
  pages: number;
  categories: string[];
  counts?: Record<ProjectView, number>;
}
export interface Me {
  user: Person | null;
  first_account: boolean;
  code_needed: boolean;
  stacks: Record<'frontend' | 'backend' | 'database', string[]>;
}

/** The sign-in ran out, or was never there. The app shows the sign-in page. */
export class SignedOut extends Error {}

async function call<T>(method: string, url: string, body?: unknown, raw?: Blob): Promise<T> {
  const res = await fetch(url, {
    method,
    headers: raw ? { 'Content-Type': 'application/octet-stream' } : body ? { 'Content-Type': 'application/json' } : undefined,
    body: raw ?? (body ? JSON.stringify(body) : undefined),
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401) {
    window.dispatchEvent(new Event('signed-out'));
    throw new SignedOut('Sign in first.');
  }
  if (!res.ok) throw new Error((data as { error?: string }).error ?? `Request failed (${res.status})`);
  return data as T;
}

const change = (id: string, action: string, body: unknown = {}) => call<SessionState>('POST', `/api/sessions/${id}/${action}`, body);

export const api = {
  me: () => call<Me>('GET', '/api/me'),
  signIn: (body: { username: string; password: string }) => call<{ user: Person }>('POST', '/api/sign-in', body),
  firstAccount: (body: { username: string; password: string; name: string; code: string }) => call<{ user: Person }>('POST', '/api/first-account', body),
  signOut: () => call('POST', '/api/sign-out', {}),
  people: () => call<{ people: Person[] }>('GET', '/api/people'),
  savePerson: (body: { username: string; password: string; name?: string; reset?: boolean }) => call<{ people: Person[] }>('POST', '/api/people', body),
  health: () => call<{ dictation: boolean }>('GET', '/api/health'),
  transcribe: (wav: Blob) => call<{ text: string }>('POST', '/api/transcribe', undefined, wav),
  create: () => call<SessionState>('POST', '/api/sessions', {}),
  get: (id: string) => call<SessionState>('GET', `/api/sessions/${id}`),
  list: (q: { page?: number; q?: string; category?: string; view?: ProjectView } = {}) =>
    call<ProjectList>('GET', `/api/sessions?${new URLSearchParams(Object.entries(q).filter(([, v]) => v !== undefined && v !== '').map(([k, v]) => [k, String(v)]))}`),
  archive: (id: string, archived: boolean) => change(id, 'archive', { archived }),
  remove: (id: string) => call<{ deleted: string }>('POST', `/api/sessions/${id}/delete`, {}),
  upload: (id: string, file: File) => call<Doc>('POST', `/api/sessions/${id}/documents?name=${encodeURIComponent(file.name)}`, undefined, file),
  start: (id: string, description: string, auto: boolean, project: ProjectSettings) => change(id, 'start', { description, auto, project }),
  answer: (id: string, answer: string) => change(id, 'answer', { answer }),
  retry: (id: string) => change(id, 'retry'),
  changeRequirements: (id: string, text: string) => change(id, 'change', { text }),
  upgrade: (id: string) => change(id, 'upgrade'),
  approve: (id: string, what: string) => change(id, 'approve', { what }),
  runAgent: (id: string, name: AgentName, options: Record<string, unknown> = {}) => change(id, `agents/${name}/run`, options),
  stopAgent: (id: string, name: AgentName) => change(id, `agents/${name}/stop`),
  apiStatus: (id: string, apiId: string, status: string) => change(id, 'api-status', { id: apiId, status }),
  project: (id: string, project: ProjectSettings) => change(id, 'project', project),
  board: (id: string, body: Record<string, unknown>) => change(id, 'board', body),
  share: (id: string, username: string) => change(id, 'share', { username }),
  category: (id: string, category: string) => change(id, 'category', { category }),
  edit: (id: string, body: { kind: 'story' | 'requirement'; item: Record<string, unknown>; remove?: boolean }) => change(id, 'edit', body),
  runDeploy: (id: string, options: { target: string; credentials?: Record<string, string>; cost_ok?: boolean; reuse?: boolean }) => change(id, 'agents/deploy/run', options),
  removeDeployment: (id: string, credentials?: Record<string, string>) => change(id, 'deploy/remove', { credentials }),
  removePackage: (id: string) => change(id, 'package/remove', {}),
  devopsMe: () => call<DevopsMe>('GET', '/api/devops'),
  devopsProjects: (org: string, tool: BoardTool = 'azure') => call<{ projects: DevopsProject[] }>('GET', `/api/devops/projects?${new URLSearchParams({ org, tool })}`),
  devopsConnect: (org: string, token: string, tool: BoardTool = 'azure', email = '') => call<DevopsMe>('POST', '/api/devops/connect', { org, token, tool, email }),
  devopsDisconnect: (org?: string, tool: BoardTool = 'azure') => call<DevopsMe>('POST', '/api/devops/disconnect', { org, tool }),
  live: (id: string, fresh = false) => call<Live>('GET', `/api/sessions/${id}/devops${fresh ? '?fresh=1' : ''}`),
  link: (id: string, choice: DevopsChoiceValue) => change(id, 'devops/link', choice),
  unlink: (id: string) => change(id, 'devops/unlink'),
  push: (id: string, parts?: string[]) => change(id, 'devops/push', { parts }),
  devopsItem: (id: string, key: string, changeTo: Record<string, unknown>) => call<Live>('POST', `/api/sessions/${id}/devops/item`, { key, change: changeTo }),
};

/** A Word or PowerPoint file of the parts chosen. */
export const reportUrl = (id: string, sections: string[], level: 'summary' | 'detail', format: 'docx' | 'pptx') =>
  `/api/sessions/${id}/report?${new URLSearchParams({ sections: sections.join(','), level, format })}`;

/** A file in the folder the agents share. */
export const projectFile = (id: string, path: string) => `/api/sessions/${id}/project/${path.split('/').map(encodeURIComponent).join('/')}`;
