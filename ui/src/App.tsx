import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import {
  Accordion,
  Alert,
  AppHeader,
  AppShell,
  Badge,
  Button,
  Card,
  CardBody,
  CardHead,
  Cluster,
  Dropzone,
  EmptyState,
  Fieldset,
  Footer,
  Icon,
  LinkButton,
  PageHeader,
  Radio,
  Row,
  RowList,
  Spinner,
  Stack,
  Stepper,
  Switch,
  Table,
  Tabs,
  TextAreaField,
  ThemeProvider,
  type HeaderBanner,
} from '@sit-canvas/react';
import { api, type Answer, type Question, type RequirementsDoc, type SessionState } from './api';
import { Dictate } from './Dictate';
import { Markdown } from './Markdown';

const banner: HeaderBanner = { audience: 'staff', photo: '/banner.jpg', focus: '50% 40%' };

const STEPS = {
  detailed: [{ label: 'Describe' }, { label: 'Interview' }, { label: 'Write spec' }, { label: 'Outputs' }],
  quick: [{ label: 'Describe' }, { label: 'Draft spec' }, { label: 'Clarify' }, { label: 'Outputs' }],
};
const STAGES = { detailed: ['interview', 'specify', 'outputs'], quick: ['specify', 'clarify', 'outputs'] };

function sessionIdFromUrl(): string | null {
  const m = /^\/s\/([\w-]+)/.exec(window.location.pathname);
  return m ? m[1] : null;
}

export default function App() {
  return (
    <ThemeProvider persona="staff" mode="auto" density="default">
      <AppShell
        header={<AppHeader logoSrc="/logo.png" logoHref="/" product="Spec Kit intake" subtitle="Requirements" banner={banner} />}
        footer={<Footer links={[{ label: 'How it works', href: 'https://github.com/github/spec-kit' }]} />}
      >
        <Main />
      </AppShell>
    </ThemeProvider>
  );
}

function Main() {
  const [id, setId] = useState<string | null>(sessionIdFromUrl());
  const [state, setState] = useState<SessionState | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!id) return;
    try {
      setState(await api.get(id));
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!state || state.status !== 'running') return;
    const t = window.setInterval(() => void refresh(), 1500);
    return () => window.clearInterval(t);
  }, [state, refresh]);

  const newSession = async () => {
    setError(null);
    try {
      const s = await api.create();
      window.history.pushState(null, '', `/s/${s.id}`);
      setId(s.id);
      setState(s);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <div className="sit-container intake-page">
      {error && (
        <Alert tone="danger" title="Something went wrong">
          {error}
        </Alert>
      )}
      {!id || !state ? (
        <Home onNew={newSession} />
      ) : state.status === 'new' ? (
        <StartForm state={state} onChange={setState} />
      ) : (
        <Progress state={state} onChange={setState} />
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- home */

function Home({ onNew }: { onNew: () => void }) {
  const [items, setItems] = useState<Array<{ id: string; title: string; status: string; created: string; mode?: string; auto?: boolean; files?: string[]; answers?: number }>>([]);
  useEffect(() => {
    api.list().then((r) => setItems(r.sessions), () => setItems([]));
  }, []);
  return (
    <Stack>
      <PageHeader
        title="Turn an idea into requirements"
        lead="Describe what you need, or upload the documents you already have. You answer questions one at a time, or choose a quick draft. Then you get user stories, technical stories and requirements."
        actions={
          <Button variant="primary" iconRight="arrow-right" onClick={onNew}>
            Start a new intake
          </Button>
        }
      />
      <Card>
        <CardHead title="Recent intakes" />
        {items.length === 0 ? (
          <CardBody>
            <EmptyState title="No intakes yet" level={3}>
              Your intakes will appear here.
            </EmptyState>
          </CardBody>
        ) : (
          <RowList>
            {items.map((s) => (
              <Row
                key={s.id}
                title={<a className="sit-link" href={`/s/${s.id}`}>{s.title || 'Untitled intake'}</a>}
                meta={[new Date(s.created).toLocaleString('en-SG', { dateStyle: 'medium', timeStyle: 'short' }), ...(s.status === 'new' ? [] : madeFrom(s))].join(' · ')}
                action={<Cluster><StatusBadge status={s.status} /></Cluster>}
              />
            ))}
          </RowList>
        )}
      </Card>
    </Stack>
  );
}

/** How an intake was made, so that intakes with the same title can be told apart. */
function madeFrom(s: { mode?: string; auto?: boolean; files?: string[]; answers?: number }): string[] {
  if (!s.files) return []; // an older server that does not send these yet
  const how = s.auto ? 'Quick draft' : s.mode === 'detailed' ? `Interview, ${s.answers} ${s.answers === 1 ? 'answer' : 'answers'}` : 'Short interview';
  const files = s.files.length === 0 ? 'No files' : s.files.length <= 2 ? s.files.join(' + ') : `${s.files.length} files`;
  return [how, files];
}

function StatusBadge({ status }: { status: string }) {
  if (status === 'done') return <Badge tone="success" icon="check">Finished</Badge>;
  if (status === 'waiting') return <Badge tone="warning" icon="help">Needs your answer</Badge>;
  if (status === 'running') return <Badge tone="info" icon="clock">Working</Badge>;
  if (status === 'error') return <Badge tone="danger" icon="alert">Stopped</Badge>;
  return <Badge>Not started</Badge>;
}

/* ---------------------------------------------------------------- start */

function StartForm({ state, onChange }: { state: SessionState; onChange: (s: SessionState) => void }) {
  const [text, setText] = useState('');
  const [auto, setAuto] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dictating, setDictating] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [uploadNote, setUploadNote] = useState<string | null>(null);
  const summary = useRef<HTMLDivElement>(null);

  const upload = async (files: File[]) => {
    setProblem(null);
    for (const f of files) {
      setUploadNote(`Uploading ${f.name}`);
      try {
        await api.upload(state.id, f);
      } catch (e) {
        setProblem(`${f.name}: ${(e as Error).message}`);
      }
    }
    setUploadNote(files.length ? `${files.length === 1 ? 'File' : 'Files'} added.` : null);
    onChange(await api.get(state.id));
  };

  const submit = async (ev: FormEvent) => {
    ev.preventDefault();
    if (!text.trim() && state.documents.length === 0) {
      setProblem('Add a short description of what you need, or upload at least one document.');
      requestAnimationFrame(() => summary.current?.focus());
      return;
    }
    setBusy(true);
    try {
      onChange(await api.start(state.id, text, auto));
    } catch (e) {
      setProblem((e as Error).message);
      requestAnimationFrame(() => summary.current?.focus());
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate>
      <Stack className="sit-form">
        <Stepper label="Intake progress" current={0} steps={auto ? STEPS.quick : STEPS.detailed} />
        <PageHeader title="What do you need?" lead="Say it in your own words. A paragraph is enough. You can also upload notes, a brief or a form." />
        {problem && (
          <div ref={summary} tabIndex={-1}>
            <Alert tone="danger" title="There is a problem">
              <a className="sit-link" href="#f-desc">{problem}</a>
            </Alert>
          </div>
        )}
        <TextAreaField
          id="f-desc"
          label="Describe the service or change"
          help="Who is it for, what should they be able to do, and why? If you uploaded documents, this can be left empty."
          rows={7}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <Dictate label="Dictate" onActive={setDictating} onText={(t) => setText((p) => (p ? `${p} ${t}` : t))} />

        <Stack>
          <Dropzone
            title="Drop documents here"
            hint="PDF, Word, Markdown, text, CSV or images, up to 25 MB each. Claude reads them before drafting."
            accept=".pdf,.docx,.md,.txt,.csv,.png,.jpg,.jpeg"
            multiple
            onFiles={(f) => void upload(f)}
          />
          <span role="status" className="intake-muted">{uploadNote}</span>
          {state.documents.length > 0 && (
            <RowList>
              {state.documents.map((d) => (
                <Row
                  key={d.name}
                  title={d.name}
                  meta={`${d.type.toUpperCase()} · ${Math.max(1, Math.round(d.bytes / 1024))} KB${d.text_copy ? ' · text extracted' : ''}${d.pages ? ` · ${d.pages} ${d.pages === 1 ? 'page' : 'pages'}` : ''}${d.warning ? ` · ${d.warning}` : ''}`}
                  action={<Badge tone="success" icon="check">Added</Badge>}
                />
              ))}
            </RowList>
          )}
        </Stack>

        <Switch
          label="Quick draft: follow all recommended options. Claude answers its own questions, so expect more guesses. Leave this off for the detailed interview, which gives the most accurate user stories."
          checked={auto}
          onChange={(e) => setAuto(e.target.checked)}
        />
        <Cluster>
          <Button type="submit" variant="primary" iconRight="arrow-right" disabled={busy || dictating}>
            {busy ? 'Starting' : auto ? 'Draft the specification' : 'Start the interview'}
          </Button>
        </Cluster>
      </Stack>
    </form>
  );
}

/* ---------------------------------------------------------------- progress */

function Progress({ state, onChange }: { state: SessionState; onChange: (s: SessionState) => void }) {
  const mode = state.mode ?? 'quick';
  const steps = STEPS[mode];
  const current = Math.max(1, STAGES[mode].indexOf(state.stage ?? '') + 1);
  const heading = useRef<HTMLHeadingElement>(null);
  const prev = useRef(state.status);
  useEffect(() => {
    if (prev.current !== state.status && (state.status === 'waiting' || state.status === 'done')) heading.current?.focus();
    prev.current = state.status;
  }, [state.status]);

  return (
    <Stack>
      <Stepper label="Intake progress" current={state.status === 'done' ? steps.length : current} steps={steps} />
      <PageHeader
        title={state.title || 'Intake'}
        lead={state.auto && state.status !== 'done' ? 'Following the recommended option for every question.' : undefined}
        actions={<StatusBadge status={state.status} />}
      />
      {state.status === 'running' && (
        <Card>
          <CardBody>
            <Stack>
              <Spinner label={state.stage_label || 'Working'} showLabel size="lg" />
              <p className="intake-muted">
                {state.stage === 'interview'
                  ? 'Your answers are saved as you go. You can leave this page and come back.'
                  : 'Each step takes a minute or two. You can leave this page and come back.'}
              </p>
              <ActivityList state={state} />
            </Stack>
          </CardBody>
        </Card>
      )}
      {state.status === 'error' && (
        <Alert
          tone="danger"
          title="This step stopped"
          action={
            <Button variant="primary" onClick={async () => onChange(await api.retry(state.id))}>
              Try the step again
            </Button>
          }
        >
          {state.error}
        </Alert>
      )}
      {state.status === 'waiting' && state.question && (
        <QuestionCard key={state.transcript.length} state={state} question={state.question} headingRef={heading} onChange={onChange} />
      )}
      {state.status === 'done' && state.outputs && <Results state={state} headingRef={heading} />}
      <Conversation state={state} />
    </Stack>
  );
}

function ActivityList({ state }: { state: SessionState }) {
  const items = state.activity.slice(-8);
  return (
    <ul className="intake-activity" aria-label="Recent activity">
      {items.map((a, i) => (
        <li key={`${a.at}-${i}`}>
          <Icon name="check" size="sm" /> {a.text}
        </li>
      ))}
    </ul>
  );
}

function QuestionCard({
  state,
  question,
  headingRef,
  onChange,
}: {
  state: SessionState;
  question: Question;
  headingRef: React.RefObject<HTMLHeadingElement | null>;
  onChange: (s: SessionState) => void;
}) {
  const [choice, setChoice] = useState<string>(question.recommended && question.options.some((o) => o.key === question.recommended) ? question.recommended : '');
  const [own, setOwn] = useState('');
  const [dictating, setDictating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const rec = question.options.find((o) => o.key === question.recommended);
  const recText = rec ? `${rec.key}: ${rec.label}` : question.suggested_answer;

  const interview = state.stage === 'interview';

  const send = async (answer: string) => {
    setBusy(true);
    setProblem(null);
    try {
      onChange(await api.answer(state.id, answer));
    } catch (e) {
      setProblem((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Card>
      <div className="sit-card__head">
        <h2 className="sit-card__title" ref={headingRef} tabIndex={-1}>
          {question.number ? `Question ${question.number}${question.of ? ` of about ${question.of}` : ''}` : 'A question for you'}
          {question.area ? `: ${question.area}` : ''}
        </h2>
      </div>
      <CardBody>
        <Stack>
          {/* The read-back puts its summary in the message, not in the question itself. */}
          {interview && <Markdown text={state.transcript[state.transcript.length - 1]?.text ?? ''} baseLevel={3} />}
          <p className="intake-question">{question.question}</p>
          {question.why && <p className="intake-muted">Why it matters: {question.why}</p>}
          {recText && (
            <Alert tone="info" title={`Recommended: ${recText}`}>
              {question.recommended_reason}
            </Alert>
          )}
          {interview ? (
            <InterviewAnswer question={question} busy={busy} onSend={(a) => void send(a)} />
          ) : (
            <>
          <Cluster>
            <Button variant="primary" iconLeft="check" disabled={busy} onClick={() => void send('recommended')}>
              Use the recommended answer
            </Button>
            <Button variant="secondary" disabled={busy} onClick={() => void send('accept_all')}>
              Accept recommended for all remaining questions
            </Button>
          </Cluster>
          <Accordion
            headingLevel={3}
            items={[
              {
                id: 'choose',
                title: 'Choose a different answer',
                content: (
                  <Stack>
                    {question.options.length > 0 && (
                      <Fieldset legend="Options">
                        {question.options.map((o) => (
                          <Radio
                            key={o.key}
                            name="answer"
                            label={`${o.key}. ${o.label}${o.description ? `: ${o.description}` : ''}${o.key === question.recommended ? ' (recommended)' : ''}`}
                            checked={choice === o.key}
                            onChange={() => setChoice(o.key)}
                          />
                        ))}
                        <Button variant="primary" disabled={busy || !choice} onClick={() => void send(choice)}>
                          Use option {choice || '…'}
                        </Button>
                      </Fieldset>
                    )}
                    <TextAreaField id="f-own" label="Or write your own answer" rows={3} value={own} onChange={(e) => setOwn(e.target.value)} optional />
                    <Dictate label="Dictate an answer" onActive={setDictating} onText={(t) => setOwn((p) => (p ? `${p} ${t}` : t))} />
                    <Cluster>
                      <Button disabled={busy || dictating || !own.trim()} onClick={() => void send(own)}>
                        Send my answer
                      </Button>
                    </Cluster>
                  </Stack>
                ),
              },
            ]}
          />
            </>
          )}
          {problem && <Alert tone="danger">{problem}</Alert>}
        </Stack>
      </CardBody>
    </Card>
  );
}

/** The detailed interview: nothing is chosen in advance, so an answer is always the person's own decision. */
function InterviewAnswer({ question, busy, onSend }: { question: Question; busy: boolean; onSend: (answer: string) => void }) {
  const [choice, setChoice] = useState('');
  const [own, setOwn] = useState('');
  const [dictating, setDictating] = useState(false);
  const off = busy || dictating;
  const text = own.trim();
  const answer = choice && text ? `Option ${choice}. ${text}` : text || choice;
  return (
    <Stack>
      {question.options.length > 0 && (
        <Fieldset legend="Choose an answer">
          {question.options.map((o) => (
            <Radio
              key={o.key}
              name="answer"
              label={`${o.key}. ${o.label}${o.description ? `: ${o.description}` : ''}`}
              checked={choice === o.key}
              onChange={() => setChoice(o.key)}
            />
          ))}
        </Fieldset>
      )}
      <TextAreaField
        id="f-own"
        label={question.options.length ? 'Add detail, or write your own answer' : 'Your answer'}
        rows={3}
        value={own}
        onChange={(e) => setOwn(e.target.value)}
        optional={question.options.length > 0}
      />
      <Dictate label="Dictate an answer" onActive={setDictating} onText={(t) => setOwn((p) => (p ? `${p} ${t}` : t))} />
      <Cluster>
        <Button variant="primary" disabled={off || !answer} onClick={() => onSend(answer)}>
          Send my answer
        </Button>
        {question.options.length === 0 && question.suggested_answer && (
          <Button disabled={off} onClick={() => onSend('recommended')}>
            Use the suggested answer
          </Button>
        )}
        <Button disabled={off} onClick={() => onSend('not_decided')}>
          I don’t know yet
        </Button>
        <Button disabled={off} onClick={() => onSend('finish')}>
          Stop here and write the stories
        </Button>
      </Cluster>
      <p className="intake-muted">“I don’t know yet” keeps the question open, so nothing is guessed. If you stop here, the questions not yet asked may be filled with assumptions, which are marked.</p>
    </Stack>
  );
}

function Conversation({ state }: { state: SessionState }) {
  const turns = state.transcript.filter((t) => t.role === 'agent');
  if (!turns.length) return null;
  return (
    <Accordion
      headingLevel={2}
      items={[
        {
          id: 'log',
          title: `What Spec Kit said (${turns.length} ${turns.length === 1 ? 'message' : 'messages'})`,
          content: (
            <Stack>
              {state.transcript.map((t, i) =>
                t.role === 'person' ? (
                  <p key={i} className="intake-you">
                    <strong>You:</strong> {t.text}
                  </p>
                ) : (
                  <Card key={i}>
                    <CardBody>
                      <Markdown text={t.text} baseLevel={4} />
                    </CardBody>
                  </Card>
                ),
              )}
            </Stack>
          ),
        },
      ]}
    />
  );
}

/* ---------------------------------------------------------------- results */

function Results({ state, headingRef }: { state: SessionState; headingRef: React.RefObject<HTMLHeadingElement | null> }) {
  const o = state.outputs!;
  const d = o.parsed;
  const dl = (name: string) => `/api/sessions/${state.id}/download/${name}`;
  return (
    <Stack>
      <h2 className="sit-h2" ref={headingRef} tabIndex={-1}>
        Your requirements are ready
      </h2>
      {o.check.ok ? (
        <Alert tone="success" title="All checks passed">
          Every user story has acceptance criteria and at least one technical story, and every reference points to something that exists.
        </Alert>
      ) : (
        <Alert tone="warning" title="Some checks need a look">
          <ul className="intake-list">{o.check.problems.slice(0, 8).map((p) => <li key={p}>{p}</li>)}</ul>
        </Alert>
      )}
      {d && (
        <p className="intake-muted">
          {d.requirements.length} requirements · {d.user_stories.length} user stories · {d.technical_stories.length} technical stories · {d.open_questions.length} open questions · cost about US${state.cost_usd.toFixed(2)}
        </p>
      )}
      <Tabs
        label="Outputs"
        tabs={[
          { id: 'stories', label: 'User stories', panel: d ? <UserStories d={d} /> : <Markdown text={o['user-stories.md'] ?? ''} /> },
          { id: 'tech', label: 'Technical stories', panel: d ? <TechStories d={d} /> : <Markdown text={o['technical-stories.md'] ?? ''} /> },
          { id: 'reqs', label: 'Requirements', panel: d ? <Requirements d={d} /> : <Markdown text={o['requirements.md'] ?? ''} /> },
          ...(state.decisions.length ? [{ id: 'answers', label: 'Your answers', panel: <Answers answers={state.decisions} /> }] : []),
          {
            id: 'files',
            label: 'Files',
            panel: (
              <Stack>
                <p>requirements.md and requirements.json are for other tools to read. The story files are for people.</p>
                <RowList>
                  {[
                    ['requirements.md', 'For computers: fixed layout, stable IDs, JSON embedded'],
                    ['requirements.json', 'For computers: the same content as JSON'],
                    ['user-stories.md', 'For business users'],
                    ['technical-stories.md', 'For the delivery team'],
                    ['spec.md', 'The Spec Kit specification it was built from'],
                    ...(state.decisions.some((a) => a.id) ? [['clarifications.md', 'Every question and your answer']] : []),
                  ].map(([n, m]) => (
                    <Row key={n} title={n} meta={m} action={<LinkButton size="sm" href={dl(n)} iconLeft="download">Download {n}</LinkButton>} />
                  ))}
                </RowList>
                <p className="intake-muted">Saved in the session folder under {state.feature_dir}/intake.</p>
              </Stack>
            ),
          },
        ]}
      />
    </Stack>
  );
}

function Answers({ answers }: { answers: Answer[] }) {
  const state = { closed: 'Answered', open: 'Still open', automatic: 'Accepted automatically' };
  return (
    <Stack>
      {answers.map((a, i) => (
        <Card key={a.id ?? i}>
          <CardBody>
            <Stack>
              <p>
                <strong>{[a.id, a.area].filter(Boolean).join(' · ')}</strong> {a.question}
              </p>
              <p>{a.answer}</p>
              {a.state && (
                <Cluster>
                  <Badge tone={a.state === 'closed' ? 'success' : 'warning'}>{state[a.state]}</Badge>
                </Cluster>
              )}
            </Stack>
          </CardBody>
        </Card>
      ))}
    </Stack>
  );
}

function withArticle(role: string): string {
  const r = role.replace(/^as\s+/i, '').trim();
  if (/^(a|an|the)\s/i.test(r)) return r;
  return `${/^[aeiou]/i.test(r) ? 'an' : 'a'} ${r}`;
}

function UserStories({ d }: { d: RequirementsDoc }) {
  const pri: Record<string, string> = { P1: 'Must have', P2: 'Should have', P3: 'Nice to have' };
  return (
    <Stack>
      <p>{d.feature.summary}</p>
      {d.user_stories.map((u) => (
        <Card key={u.id} as="article">
          <CardHead title={`${u.id}: ${u.title}`} level={3} actions={<Badge tone={u.priority === 'P1' ? 'primary' : 'neutral'}>{pri[u.priority] ?? u.priority}</Badge>} />
          <CardBody>
            <Stack>
              <p>
                As {withArticle(u.as_a)}, I want {u.i_want.replace(/^i want\s+/i, '')}, so that {u.so_that.replace(/^so that\s+/i, '').replace(/\.$/, '')}.
              </p>
              <h4 className="intake-md-h">How we will know it works</h4>
              <ul className="intake-list">{u.acceptance_criteria.map((a) => <li key={a}>{a}</li>)}</ul>
            </Stack>
          </CardBody>
        </Card>
      ))}
      {d.assumptions.length > 0 && (
        <Card>
          <CardHead title="Things we assumed" level={3} />
          <CardBody>
            <ul className="intake-list">{d.assumptions.map((a) => <li key={a.id}>{a.text}</li>)}</ul>
          </CardBody>
        </Card>
      )}
      {d.open_questions.length > 0 && (
        <Card>
          <CardHead title="Questions still open" level={3} />
          <CardBody>
            <ul className="intake-list">{d.open_questions.map((q) => <li key={q.id}>{q.question}{q.proposed_answer ? ` Proposed: ${q.proposed_answer}` : ''}</li>)}</ul>
          </CardBody>
        </Card>
      )}
    </Stack>
  );
}

function TechStories({ d }: { d: RequirementsDoc }) {
  return (
    <Stack>
      {d.technical_stories.map((t) => (
        <Card key={t.id} as="article">
          <CardHead title={`${t.id}: ${t.title}`} level={3} actions={<Badge tone="info">{t.area}{t.estimate ? ` · ${t.estimate}` : ''}</Badge>} />
          <CardBody>
            <Stack>
              <p>{t.description}</p>
              {t.tasks.length > 0 && (
                <>
                  <h4 className="intake-md-h">Tasks</h4>
                  <ul className="intake-list">{t.tasks.map((x) => <li key={x}>{x}</li>)}</ul>
                </>
              )}
              <h4 className="intake-md-h">Done when</h4>
              <ul className="intake-list">{t.acceptance_criteria.map((x) => <li key={x}>{x}</li>)}</ul>
              <p className="intake-muted">
                Delivers {t.user_stories.join(', ') || 'no user story'} · Requirements {t.requirements.join(', ') || 'none'}
                {t.depends_on.length ? ` · Depends on ${t.depends_on.join(', ')}` : ''}
              </p>
            </Stack>
          </CardBody>
        </Card>
      ))}
    </Stack>
  );
}

function Requirements({ d }: { d: RequirementsDoc }) {
  const tone = (s: string) => (s === 'decided' ? 'success' : s === 'open' ? 'warning' : 'neutral') as 'success' | 'warning' | 'neutral';
  return (
    <Table
      label="Requirements"
      getRowId={(r) => r.id}
      rows={d.requirements}
      columns={[
        { key: 'id', header: 'ID' },
        { key: 'statement', header: 'Requirement' },
        { key: 'type', header: 'Type' },
        { key: 'priority', header: 'Priority' },
        { key: 'status', header: 'Status', render: (r) => <Badge tone={tone(r.status)}>{r.status}</Badge> },
        { key: 'source', header: 'Source' },
      ]}
    />
  );
}
