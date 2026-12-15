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
export interface Requirement {
  id: string;
  type: string;
  statement: string;
  priority: string;
  status: string;
  source: string;
  acceptance: string[];
}
export interface UserStory {
  id: string;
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
export interface RequirementsDoc {
  feature: { id: string; title: string; summary: string };
  requirements: Requirement[];
  user_stories: UserStory[];
  technical_stories: TechStory[];
  assumptions: Array<{ id: string; text: string }>;
  open_questions: Array<{ id: string; question: string; proposed_answer?: string }>;
  decisions?: Array<{ id: string; question: string; answer: string; how: string }>;
}
export interface Outputs {
  'requirements.md': string | null;
  'requirements.json': string | null;
  'user-stories.md': string | null;
  'technical-stories.md': string | null;
  'spec.md': string | null;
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
export type Status = 'new' | 'running' | 'waiting' | 'done' | 'error';
export interface SessionState {
  id: string;
  title: string;
  status: Status;
  mode?: 'detailed' | 'quick';
  decisions: Answer[];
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
}

async function call<T>(method: string, url: string, body?: unknown, raw?: Blob): Promise<T> {
  const res = await fetch(url, {
    method,
    headers: raw ? { 'Content-Type': 'application/octet-stream' } : body ? { 'Content-Type': 'application/json' } : undefined,
    body: raw ?? (body ? JSON.stringify(body) : undefined),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((data as { error?: string }).error ?? `Request failed (${res.status})`);
  return data as T;
}

export const api = {
  health: () => call<{ dictation: boolean }>('GET', '/api/health'),
  transcribe: (wav: Blob) => call<{ text: string }>('POST', '/api/transcribe', undefined, wav),
  create: () => call<SessionState>('POST', '/api/sessions', {}),
  get: (id: string) => call<SessionState>('GET', `/api/sessions/${id}`),
  list: () => call<{ sessions: Array<Pick<SessionState, 'id' | 'title' | 'status' | 'stage' | 'mode' | 'auto'> & { created: string; files?: string[]; answers?: number }> }>('GET', '/api/sessions'),
  upload: (id: string, file: File) => call<Doc>('POST', `/api/sessions/${id}/documents?name=${encodeURIComponent(file.name)}`, undefined, file),
  start: (id: string, description: string, auto: boolean) => call<SessionState>('POST', `/api/sessions/${id}/start`, { description, auto }),
  answer: (id: string, answer: string) => call<SessionState>('POST', `/api/sessions/${id}/answer`, { answer }),
  retry: (id: string) => call<SessionState>('POST', `/api/sessions/${id}/retry`, {}),
};
