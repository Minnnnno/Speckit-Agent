import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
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
  Dialog,
  Dropzone,
  EmptyState,
  Fieldset,
  Footer,
  Icon,
  Menu,
  PageHeader,
  Pagination,
  SearchField,
  SelectField,
  Radio,
  Row,
  RowList,
  Spinner,
  Stack,
  Stepper,
  Switch,
  Tabs,
  TextAreaField,
  ThemeProvider,
  type HeaderBanner,
} from '@sit-canvas/react';
import { api, BOARD_NAME, boardName, SignedOut, type DevopsChoiceValue, type ProjectList, type ProjectView, type DevopsMe, type Me, type Question, type SessionItem, type SessionState } from './api';
import { DevopsChoice } from './DevOps';
import { People, SignIn } from './Account';
import { Dictate } from './Dictate';
import { Markdown } from './Markdown';
import { Project, ProjectNav, tabFromUrl, type Tab } from './Project';
import { ProjectFields, readProject } from './ProjectFields';
import { Results } from './Requirements';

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

/** The account menu also has Sign out, but people did not find it there. SIT Canvas's header has no place for a button of our own. */
function SignOutButton({ onClick }: { onClick: () => void }) {
  const [header, setHeader] = useState<Element | null>(null);
  useEffect(() => setHeader(document.querySelector('.sit-header')), []);
  return header && createPortal(<Button size="sm" className="intake-sign-out" onClick={onClick}>Sign out</Button>, header);
}

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [people, setPeople] = useState(false);
  const load = useCallback(() => void api.me().then(setMe, () => undefined), []);
  useEffect(() => {
    load();
    window.addEventListener('signed-out', load);
    return () => window.removeEventListener('signed-out', load);
  }, [load]);
  const user = me?.user;
  const signOut = () => void api.signOut().finally(() => window.location.assign('/'));
  const shell = (content: ReactNode, nav?: ReactNode) => (
    <ThemeProvider persona="staff" mode="auto" density="default">
      <AppShell
        nav={nav}
        header={
          <AppHeader
            logoSrc="/logo.png"
            logoHref="/"
            product="Spec Kit intake"
            subtitle="Idea to sprint"
            banner={banner}
            user={user && { name: user.name, initials: user.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase(), role: user.admin ? 'Administrator' : undefined }}
            accountItems={user?.admin ? [{ id: 'people', label: people ? 'Back to projects' : 'Manage people', icon: 'users', onSelect: () => setPeople(!people) }] : undefined}
            onSignIn={() => document.querySelector<HTMLInputElement>('input[name=username]')?.focus()}
            onSignOut={signOut}
          />
        }
        footer={<Footer links={[{ label: 'How it works', href: 'https://github.com/github/spec-kit' }]} />}
      >
        {user && <SignOutButton onClick={signOut} />}
        {content}
      </AppShell>
    </ThemeProvider>
  );
  if (!me) return shell(<Spinner label="Loading" showLabel size="lg" />);
  if (!user) return shell(<SignIn me={me} onSignedIn={load} />);
  return people ? shell(<People />) : <Main me={me} shell={shell} />;
}

function Main({ me, shell }: { me: Me; shell: (content: ReactNode, nav?: ReactNode) => ReactNode }) {
  const [tab, setTab] = useState<Tab>(tabFromUrl());
  const [id, setId] = useState<string | null>(sessionIdFromUrl());
  const [state, setState] = useState<SessionState | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!id) return;
    try {
      setState(await api.get(id));
      setError(null);
    } catch (e) {
      if (!(e instanceof SignedOut)) setError((e as Error).message);
    }
  }, [id]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Quick while an agent works. Otherwise now and then, to show what other people on the project changed.
  const working = state?.status === 'running' || Object.values(state?.agents ?? {}).some((a) => a.status === 'running');
  useEffect(() => {
    if (!state || state.status === 'new') return;
    const t = window.setInterval(() => document.hidden || void refresh(), working ? 2000 : 10000);
    return () => window.clearInterval(t);
  }, [state === null, state?.status, working, refresh]);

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

  useEffect(() => {
    const back = () => setTab(tabFromUrl());
    window.addEventListener('popstate', back);
    return () => window.removeEventListener('popstate', back);
  }, []);
  const go = (t: Tab) => {
    window.history.pushState(null, '', `/s/${id}/${t}`);
    setTab(t);
    window.scrollTo(0, 0);
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })); // closes the menu on a narrow screen
  };

  return shell(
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
      ) : !state.outputs ? (
        <Progress state={state} onChange={setState} title />
      ) : (
        <Project state={state} onChange={setState} me={me} tab={tab} go={go} requirements={<Progress state={state} onChange={setState} />} />
      )}
    </div>,
    state?.outputs && <ProjectNav state={state} tab={tab} go={go} />,
  );
}

/* ---------------------------------------------------------------- home */

const VIEWS: { id: ProjectView; label: string; empty: string }[] = [
  { id: 'recent', label: 'Recent projects', empty: 'The projects you, or people you share with, changed last appear here.' },
  { id: 'all', label: 'All projects', empty: 'Your projects, and those shared with you, appear here.' },
  { id: 'archived', label: 'Archived projects', empty: 'Projects you archive move here. You can restore them at any time.' },
];

type Pending = { action: 'archive' | 'restore' | 'delete'; item: SessionItem };

function Home({ onNew }: { onNew: () => void }) {
  const [view, setView] = useState<ProjectView>('recent');
  const [list, setList] = useState<ProjectList | null>(null);
  const [page, setPage] = useState(1);
  const [q, setQ] = useState('');
  const [category, setCategory] = useState('');
  const [reload, setReload] = useState(0);
  const [pending, setPending] = useState<Pending | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState('');
  useEffect(() => {
    api.list({ page, q, category, view }).then((r) => {
      setList(r);
      if (r.page !== page) setPage(r.page);
    }, () => setList(null));
  }, [page, q, category, view, reload]);

  const confirm = async () => {
    if (!pending) return;
    setBusy(true);
    setError('');
    const name = pending.item.title || 'Untitled intake';
    try {
      if (pending.action === 'delete') await api.remove(pending.item.id);
      else await api.archive(pending.item.id, pending.action === 'archive');
      setDone(pending.action === 'delete' ? `${name} was deleted.` : pending.action === 'archive' ? `${name} was archived. It is on the Archived projects tab.` : `${name} was restored to All projects.`);
      setPending(null);
      setReload((n) => n + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const items = list?.sessions ?? [];
  const current = VIEWS.find((v) => v.id === view)!;
  const panel = (
    <>
      <div className="intake-pager">
        <SearchField label="Search projects by title" placeholder="Search by title" onSearch={(v) => { setQ(v); setPage(1); }} />
        {(list?.categories.length ?? 0) > 0 && (
          <SelectField label="Category" value={category} onChange={(e) => { setCategory(e.target.value); setPage(1); }}>
            <option value="">All categories</option>
            {list!.categories.map((c) => <option key={c}>{c}</option>)}
          </SelectField>
        )}
      </div>
      {items.length === 0 ? (
        <EmptyState title={q || category ? 'No project matches' : view === 'archived' ? 'No archived projects' : 'No projects yet'} level={3}>
          {q || category ? 'Try another search or category.' : current.empty}
        </EmptyState>
      ) : (
        <RowList plain>
          {items.map((s) => (
            <Row
              key={s.id}
              title={<a className="sit-link" href={`/s/${s.id}`}>{s.title || 'Untitled intake'}</a>}
              meta={[
                view === 'recent' && s.changed ? `Changed ${when(s.changed)}` : when(s.created),
                ...(s.status === 'new' ? [] : madeFrom(s)),
                ...(s.archived ? [`Archived ${when(s.archived.at)}`] : []),
              ].join(' · ')}
              action={
                <Cluster>
                  {s.category && <Badge>{s.category}</Badge>}
                  {s.board && <Badge tone="info">{BOARD_NAME[s.board]}</Badge>}
                  <StatusBadge status={s.status} />
                  {s.mine && (
                    <Menu
                      label={`Actions for ${s.title || 'Untitled intake'}`}
                      icon="menu"
                      iconOnly
                      align="end"
                      items={[
                        s.archived
                          ? { id: 'restore', label: 'Restore', icon: 'inbox', onSelect: () => setPending({ action: 'restore', item: s }) }
                          : { id: 'archive', label: 'Archive', icon: 'inbox', onSelect: () => setPending({ action: 'archive', item: s }) },
                        { id: 'delete', label: 'Delete', icon: 'x', danger: true, onSelect: () => setPending({ action: 'delete', item: s }) },
                      ]}
                    />
                  )}
                </Cluster>
              }
            />
          ))}
        </RowList>
      )}
      {(list?.pages ?? 1) > 1 && <Pagination page={page} pageCount={list!.pages} onPageChange={setPage} label="Pages of projects" />}
    </>
  );
  const name = pending ? pending.item.title || 'Untitled intake' : '';
  return (
    <Stack>
      <PageHeader
        title="Turn an idea into requirements"
        lead="Describe what you need, or upload the documents you already have, and answer questions one at a time. You get epics, user stories, requirements and a test plan. Then other agents make a prototype, API contracts, production code and a sprint plan from them."
        actions={
          <Button variant="primary" iconRight="arrow-right" onClick={onNew}>
            Start a new project
          </Button>
        }
      />
      {done && <Alert tone="success" action={<Button variant="quiet" size="sm" onClick={() => setDone('')}>Dismiss</Button>}>{done}</Alert>}
      <Card>
        <CardHead title="Projects" actions={<span className="intake-muted">{list?.total ?? 0} {list?.total === 1 ? 'project' : 'projects'}</span>} />
        <CardBody>
          <Tabs
            label="Which projects"
            value={view}
            onChange={(id) => { setView(id as ProjectView); setPage(1); }}
            tabs={VIEWS.map((v) => ({
              id: v.id,
              label: `${v.label}${list?.counts ? ` (${list.counts[v.id]})` : ''}`,
              panel: v.id === view ? <Stack>{panel}</Stack> : null,
            }))}
          />
        </CardBody>
      </Card>
      <Dialog
        open={!!pending}
        onClose={() => { if (!busy) { setPending(null); setError(''); } }}
        variant="alert"
        size="sm"
        title={pending?.action === 'delete' ? `Delete ${name}?` : pending?.action === 'archive' ? `Archive ${name}?` : `Restore ${name}?`}
        description={
          pending?.action === 'delete'
            ? 'This removes the project for everyone it is shared with: the requirements, documents, prototype, code and sprint plan. It cannot be undone. Work already sent to a board stays there.'
            : pending?.action === 'archive'
              ? 'It moves to Archived projects, for everyone it is shared with. Nothing is deleted, and you can restore it at any time.'
              : 'It moves back to All projects and Recent projects.'
        }
        actions={
          <>
            <Button variant="secondary" autoFocus disabled={busy} onClick={() => { setPending(null); setError(''); }}>Cancel</Button>
            <Button variant="primary" disabled={busy} onClick={confirm}>
              {busy ? 'Working…' : pending?.action === 'delete' ? 'Delete for good' : pending?.action === 'archive' ? 'Archive' : 'Restore'}
            </Button>
          </>
        }
      >
        {error && <Alert tone="danger">{error}</Alert>}
      </Dialog>
    </Stack>
  );
}

function when(iso: string): string {
  return new Date(iso).toLocaleString('en-SG', { dateStyle: 'medium', timeStyle: 'short' });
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
  const [mine, setMine] = useState<DevopsMe | null>(null);
  const [choice, setChoice] = useState<DevopsChoiceValue>({ tool: 'azure', org: '', project: '', create: false });
  useEffect(() => {
    api.devopsMe().then((m) => {
      setMine(m);
      if (m.orgs.length === 1) setChoice({ tool: 'azure', org: m.orgs[0].name, project: '', create: false });
    }, () => setMine(null));
  }, []);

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

  const submit = async (ev: FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    const project = readProject(ev.currentTarget);
    if (!text.trim() && state.documents.length === 0) {
      setProblem('Add a short description of what you need, or upload at least one document.');
      requestAnimationFrame(() => summary.current?.focus());
      return;
    }
    if (choice.org && !choice.project.trim()) {
      setProblem(choice.create ? `Enter a name for the new ${BOARD_NAME[choice.tool]} project, or choose "Decide later".` : `Choose the ${BOARD_NAME[choice.tool]} project, or choose "Decide later".`);
      requestAnimationFrame(() => summary.current?.focus());
      return;
    }
    setBusy(true);
    try {
      if (choice.org && !state.devops) {
        setUploadNote(choice.create ? `Making ${choice.project.trim()} in ${choice.org}. This takes up to a minute.` : null);
        await api.link(state.id, choice);
      }
      onChange(await api.start(state.id, text, auto, project));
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
        <Fieldset legend="How long is the project?">
          <ProjectFields project={state.project} />
        </Fieldset>
        <Fieldset legend="Where does the work go: Azure DevOps, GitLab or Jira?">
          {state.devops ? (
            <p>{boardName(state.devops)}: {state.devops.org} / {state.devops.project}</p>
          ) : mine ? (
            <DevopsChoice mine={mine} onMine={setMine} value={choice} onValue={setChoice} later />
          ) : (
            <Spinner label="Loading your boards" showLabel />
          )}
          <p className="intake-muted">The epics, user stories, requirements, tasks, tests and sprints are created there once the requirements are approved.</p>
        </Fieldset>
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
            <RowList plain>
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

function Progress({ state, onChange, title }: { state: SessionState; onChange: (s: SessionState) => void; title?: boolean }) {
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
      {title && (
        <>
          <Stepper label="Intake progress" current={current} steps={steps} />
          <PageHeader
            title={state.title || 'Intake'}
            lead={state.auto ? 'Following the recommended option for every question.' : undefined}
            actions={<StatusBadge status={state.status} />}
          />
        </>
      )}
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
      {state.outputs && <Results state={state} onChange={onChange} headingRef={heading} />}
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
