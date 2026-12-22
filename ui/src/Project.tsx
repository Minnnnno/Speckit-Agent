import { useEffect, useState } from 'react';
import {
  AutoGrid, Badge, Button, Card, CardBody, CardGrid, CardHead, Checkbox, Cluster, Fieldset, LinkButton, PageHeader, Progress, Radio, Row, RowList,
  SelectField, SideNav, Stack, StatCard, TextField,
} from '@sit-canvas/react';
import { api, reportUrl, type AgentName, type Live, type Me, type Person, type RequirementsDoc, type SessionState, type TraceRow } from './api';
import { AgentBadge, Apis, Build, Deploy, Prototype, useChange, type PanelProps } from './Agents';
import { Sprints } from './Sprints';
import { PRIORITY, kind } from './Requirements';
import { DevopsPage, Traceability, useLive } from './DevOps';
import { Tree, type TreeNode, type TreeStatus } from './Tree';

const TABS = ['overview', 'requirements', 'prototype', 'apis', 'code', 'deploy', 'sprints', 'trace', 'devops'] as const;
const STEPS: Tab[] = ['requirements', 'prototype', 'apis', 'code', 'deploy', 'sprints'];
export type Tab = (typeof TABS)[number];
type Go = (tab: Tab) => void;

export const tabFromUrl = (): Tab => {
  const t = window.location.pathname.split('/')[3] as Tab;
  return TABS.includes(t) ? t : 'overview';
};

/** The steps in the order the work goes, with how far each one is. */
export function ProjectNav({ state, tab, go }: { state: PanelProps['state']; tab: Tab; go: Go }) {
  const requirements = state.status === 'running' ? 'Working' : state.status === 'done' ? (state.approved ? 'Done' : 'Approve') : state.status === 'error' ? 'Stopped' : 'Your turn';
  const step = (id: Tab, n: number, label: string, status: string) => ({
    id,
    label: <><span className="intake-step">{n}</span> {label}</>,
    badge: <Badge tone={status === 'Done' ? 'success' : status === 'Stopped' ? 'danger' : status === 'Working' ? 'info' : status === 'Ready' || status === 'Waiting' ? 'neutral' : 'warning'}>{status}</Badge>,
    onSelect: () => go(id),
  });
  const agentStatus = (name: AgentName) => {
    const a = state.agents[name];
    if (a.status === 'running') return 'Working';
    if (a.status === 'error') return 'Stopped';
    if (a.status === 'done') return a.out_of_date.length ? 'Out of date' : name === 'api' && !a.approved ? 'Approve' : 'Done';
    return a.blocked ? 'Waiting' : 'Ready';
  };
  return (
    <SideNav
      label="Project steps"
      current={tab}
      sections={[
        { label: 'Project', items: [{ id: 'projects', label: 'All projects', icon: 'chevron-left', href: '/' }, { id: 'overview', label: 'Overview', icon: 'home', onSelect: () => go('overview') }] },
        {
          label: 'Steps',
          items: [step('requirements', 1, 'Requirements', requirements), ...FLOW.map((f, i) => step(f.tab, i + 2, f.title, agentStatus(f.name)))],
        },
        {
          label: 'Tracking',
          items: [
            { id: 'trace', label: 'Traceability', icon: 'network', onSelect: () => go('trace') },
            { id: 'devops', label: 'Azure DevOps', icon: 'board', badge: state.devops?.count ? <Badge tone="success">Linked</Badge> : <Badge>Not linked</Badge>, onSelect: () => go('devops') },
          ],
        },
      ]}
    />
  );
}

/** One project: every agent is a step. The step is in the address, so it can be shared and reloaded. */
export function Project({ state, onChange, me, requirements, tab, go }: PanelProps & { me: Me; requirements: React.ReactNode; tab: Tab; go: Go }) {
  const n = STEPS.indexOf(tab) + 1;
  // Only the open step is drawn, so the prototype and Swagger UI load when they are needed.
  return (
    <Stack>
      <PageHeader eyebrow={n ? `Step ${n} of ${STEPS.length}` : tab === 'trace' ? 'Traceability' : tab === 'devops' ? 'Azure DevOps' : undefined} title={state.title || 'Project'} lead={tab === 'overview' ? state.outputs?.parsed?.feature.summary : undefined} />
      {tab === 'overview' && <Overview state={state} onChange={onChange} me={me} go={go} />}
      {tab === 'requirements' && requirements}
      {tab === 'prototype' && <Prototype state={state} onChange={onChange} />}
      {tab === 'apis' && <Apis key={state.agents.api.finished} state={state} onChange={onChange} />}
      {tab === 'code' && <Build state={state} onChange={onChange} stacks={me.stacks} />}
      {tab === 'deploy' && <Deploy state={state} onChange={onChange} />}
      {tab === 'sprints' && <Sprints state={state} onChange={onChange} />}
      {tab === 'trace' && <Traceability state={state} onChange={onChange} />}
      {tab === 'devops' && <DevopsPage state={state} onChange={onChange} me={me} />}
    </Stack>
  );
}

/* ---------------------------------------------------------------- overview, for management */

const FLOW: Array<{ name: AgentName; tab: Tab; title: string; what: string }> = [
  { name: 'prototype', tab: 'prototype', title: 'Prototype', what: 'Try the idea on screen' },
  { name: 'api', tab: 'apis', title: 'API contracts', what: 'Agree the data with other departments' },
  { name: 'build', tab: 'code', title: 'Production code', what: 'Code and tests for one epic at a time' },
  { name: 'deploy', tab: 'deploy', title: 'Deploy', what: 'Try it in a sandbox: Docker, Azure or AWS' },
  { name: 'sprint', tab: 'sprints', title: 'Sprints', what: 'Plan the work and track progress' },
];

function Overview({ state, onChange, me, go }: PanelProps & { me: Me; go: Go }) {
  const d = state.outputs?.parsed;
  const epics = d?.epics ?? [];
  const { live } = useLive(state);
  return (
    <Stack>
      {d && <Figures d={d} live={live} state={state} />}
      {d && epics.length > 0 && <FlowGraph d={d} live={live} state={state} />}
      {epics.length > 0 && (
        <section>
          <Stack>
            <h2 className="sit-h2">What we are building</h2>
            <CardGrid>
              {epics.map((e) => {
                const stories = d!.user_stories.filter((u) => u.epic === e.id);
                const needs = new Set(stories.flatMap((u) => u.requirements));
                const open = d!.open_questions.filter((q) => q.blocks?.some((b) => needs.has(b))).length;
                const cards = state.board?.cards.filter((c) => c.epics.includes(e.id)) ?? [];
                const total = cards.reduce((n, c) => n + c.points, 0);
                const done = cards.filter((c) => c.status === 'Done').reduce((n, c) => n + c.points, 0);
                return (
                  <Card key={e.id} as="article">
                    <CardHead title={e.name} level={3} actions={<Badge tone={e.priority === 'P1' ? 'primary' : 'neutral'}>{PRIORITY[e.priority] ?? e.priority}</Badge>} />
                    <CardBody>
                      <Stack>
                        <p>{e.summary}</p>
                        <p className="intake-muted">{e.business_value}</p>
                        <ul className="intake-list">{stories.map((u) => <li key={u.id}>{u.id}: {u.title}</li>)}</ul>
                        {total > 0 && <Progress label={`${e.name}, points done`} value={done} max={total} />}
                        <p className="intake-muted">
                          {stories.length} user {stories.length === 1 ? 'story' : 'stories'}{total > 0 ? ` · ${Math.round((100 * done) / total)}% done` : ''}{open ? ` · ${open} open ${open === 1 ? 'question' : 'questions'}` : ''}
                        </p>
                      </Stack>
                    </CardBody>
                  </Card>
                );
              })}
            </CardGrid>
          </Stack>
        </section>
      )}
      <Card>
        <CardHead title="Steps" />
        <RowList plain>
          <Row
            title="Requirements"
            meta="Epics, user stories, requirements and the test plan"
            action={
              <Cluster>
                {state.status === 'done' ? state.approved ? <Badge tone="success" icon="check">Approved</Badge> : <Badge tone="warning" icon="help">Needs approval</Badge> : <Badge tone="info" icon="clock">{state.status === 'error' ? 'Stopped' : 'Being updated'}</Badge>}
                <Button size="sm" onClick={() => go('requirements')}>Open requirements</Button>
              </Cluster>
            }
          />
          {FLOW.map((f) => (
            <Row key={f.name} title={f.title} meta={f.what} action={<Cluster><AgentBadge agent={state.agents[f.name]} /><Button size="sm" onClick={() => go(f.tab)}>Open {f.title.toLowerCase().replace('api', 'API')}</Button></Cluster>} />
          ))}
        </RowList>
      </Card>
      {d && <Downloads state={state} />}
      <Sharing state={state} onChange={onChange} me={me} />
      <p className="intake-muted">Cost so far: about US${state.cost_usd.toFixed(2)}, by Claude Code’s own estimate.</p>
    </Stack>
  );
}

function Sharing({ state, onChange, me }: PanelProps & { me: Me }) {
  const [everyone, setEveryone] = useState<Person[]>([]);
  const [who, setWho] = useState('');
  const { busy, run, alert } = useChange(onChange);
  const mine = state.owner === me.user?.username || (!state.owner && me.user?.admin);
  useEffect(() => {
    api.people().then((r) => setEveryone(r.people), () => undefined);
  }, []);
  const others = everyone.filter((p) => !state.people.some((x) => x.username === p.username));
  return (
    <Card>
      <CardHead title="People on this project" />
      <CardBody>
        <Stack>
          {alert}
          <p>{state.people.map((p) => p.name).join(', ') || 'Only the administrator'}</p>
          <Category state={state} onChange={onChange} mine={!!mine} />
          {mine && others.length > 0 && (
            <>
              <SelectField label="Share with" help="They can see and change everything in this project." value={who} onChange={(e) => setWho(e.target.value)}>
                <option value="">Choose a person</option>
                {others.map((p) => <option key={p.username} value={p.username}>{p.name} ({p.username})</option>)}
              </SelectField>
              <Cluster><Button disabled={!who || busy} onClick={() => void run(() => api.share(state.id, who)).then(() => setWho(''))}>Share the project</Button></Cluster>
            </>
          )}
        </Stack>
      </CardBody>
    </Card>
  );
}

/* ---------------------------------------------------------------- figures and graphs for management */

function Figures({ d, live, state }: { d: RequirementsDoc; live: Live | null; state: SessionState }) {
  const fr = d.requirements.filter((r) => r.type === 'functional' || r.type === 'data').length;
  const tests = state.agents.build.report?.tests ?? [];
  const m = live?.metrics;
  const doneReqs = live?.trace?.filter((r) => r.status === 'done').length;
  return (
    <AutoGrid>
      <StatCard label="User stories" value={d.user_stories.length}><span className="intake-muted">in {d.epics?.length ?? 0} epics</span></StatCard>
      <StatCard label="Requirements" value={d.requirements.length}><span className="intake-muted">{fr} functional, {d.requirements.length - fr} non-functional</span></StatCard>
      <StatCard label="Requirements done" value={doneReqs === undefined ? 'Not tracked' : `${doneReqs} of ${d.requirements.length}`}>
        <span className="intake-muted">{doneReqs === undefined ? 'Send the project to Azure DevOps to track it' : 'From the work closed in DevOps'}</span>
      </StatCard>
      <StatCard label="Points done" value={m ? `${m.points_total - m.points_left} of ${m.points_total}` : 'Not tracked'}><span className="intake-muted">{m?.velocity ? `Velocity ${m.velocity} a sprint` : 'Velocity not known yet'}</span></StatCard>
      <StatCard label="Tests" value={d.test_plan?.length ?? 0}><span className="intake-muted">{tests.length ? `${tests.filter((x) => x.status === 'passed').length} passed in the code so far` : 'Written before the code'}</span></StatCard>
      <StatCard label="Open questions" value={d.open_questions.length} lead={d.open_questions.length > 0} />
    </AutoGrid>
  );
}


/** How far each story is: from DevOps when the project is there, otherwise from the app's own board. */
function storyStatus(id: string, live: Live | null, state: SessionState): 'done' | 'progress' | 'todo' {
  const item = live?.items?.[id];
  if (item && ['Closed', 'Resolved'].includes(item.state)) return 'done';
  const cards = state.board?.cards.filter((c) => c.stories.includes(id)) ?? [];
  const states = cards.map((c) => live?.items?.[c.id]?.state ?? c.status);
  if (states.length && states.every((s) => ['Closed', 'Done'].includes(s))) return 'done';
  if (item?.state === 'Active' || states.some((s) => ['Active', 'Closed', 'In progress', 'In review', 'Done'].includes(s))) return 'progress';
  return 'todo';
}

const TRACE_STATUS: Record<TraceRow['status'], TreeStatus> = { done: 'done', 'in progress': 'progress', 'not started': 'todo', 'no work planned': 'none' };
const STORY_STATUS: Record<string, TreeStatus> = { done: 'done', progress: 'progress', todo: 'todo' };

/** Product, epics, user stories, then their requirements: open any part to see inside. */
function FlowGraph({ d, live, state }: { d: RequirementsDoc; live: Live | null; state: SessionState }) {
  const epics = d.epics ?? [];
  const trace = new Map((live?.trace ?? []).map((r) => [r.id, r]));
  const reqs = new Map(d.requirements.map((r) => [r.id, r]));
  const roll = (s: TreeStatus[]): TreeStatus => (s.length && s.every((x) => x === 'done') ? 'done' : s.some((x) => x === 'done' || x === 'progress') ? 'progress' : 'todo');
  const epicNodes: TreeNode[] = epics.map((e) => {
    const stories: TreeNode[] = d.user_stories.filter((u) => u.epic === e.id).map((u) => ({
      id: `${e.id}/${u.id}`,
      name: `${u.id} ${u.title}`,
      sub: `${u.requirements.length} requirements`,
      detail: `${u.id}: as a ${u.as_a}, I want ${u.i_want}, so that ${u.so_that}`,
      status: STORY_STATUS[storyStatus(u.id, live, state)],
      children: u.requirements.map((id) => ({
        id: `${e.id}/${u.id}/${id}`,
        name: `${id} ${reqs.get(id)?.statement ?? ''}`,
        sub: kind(reqs.get(id)),
        detail: `${id} (${kind(reqs.get(id))}): ${reqs.get(id)?.statement ?? ''}`,
        status: trace.get(id) ? TRACE_STATUS[trace.get(id)!.status] : undefined,
      })),
    }));
    const done = stories.filter((s) => s.status === 'done').length;
    return { id: e.id, name: e.name, sub: `${done} of ${stories.length} stories done`, detail: `${e.id}: ${e.name}. ${done} of ${stories.length} user stories done.`, status: roll(stories.map((s) => s.status!)), children: stories };
  });
  const root: TreeNode = { id: 'product', root: true, name: d.feature.title, sub: `${epics.length} epics · ${d.user_stories.length} user stories`, detail: `${d.feature.title}: ${epics.length} epics, ${d.user_stories.length} user stories`, status: roll(epicNodes.map((e) => e.status!)), children: epicNodes };
  return (
    <Card>
      <CardHead title="The product at a glance" level={2} />
      <CardBody>
        <Stack>
          <p className="intake-muted">Green: done. Yellow: in progress. Grey: not started.{live?.items ? ' From Azure DevOps.' : state.board ? ' From the sprint board.' : ' Nothing has started yet.'} Open an epic to see its user stories, and a story to see its requirements.</p>
          <Tree root={root} label={`${d.feature.title}: ${epics.length} epics`} />
        </Stack>
      </CardBody>
    </Card>
  );
}

const PARTS: Array<[string, string]> = [
  ['overview', 'Overview and progress'], ['epics', 'Epics and user stories'], ['requirements', 'Functional and non-functional requirements'], ['tests', 'Test plan'],
  ['apis', 'APIs from other departments'], ['sprints', 'Sprints and velocity'], ['trace', 'Traceability'], ['questions', 'Open questions and assumptions'],
];

/** People choose what goes in, and how much, then get a Word or PowerPoint file. */
function Downloads({ state }: { state: SessionState }) {
  const [parts, setParts] = useState<string[]>(['overview', 'epics', 'requirements', 'sprints']);
  const [level, setLevel] = useState<'summary' | 'detail'>('summary');
  const toggle = (p: string) => setParts((x) => (x.includes(p) ? x.filter((y) => y !== p) : [...x, p]));
  return (
    <Card>
      <CardHead title="Download a document" level={2} />
      <CardBody>
        <Stack>
          <div className="sit-formgrid">
            <Fieldset legend="What to put in">
              {PARTS.map(([id, text]) => <Checkbox key={id} label={text} checked={parts.includes(id)} onChange={() => toggle(id)} />)}
            </Fieldset>
            <Fieldset legend="How much">
              <Radio name="level" label="Summary: the main points, for management" checked={level === 'summary'} onChange={() => setLevel('summary')} />
              <Radio name="level" label="Full detail: every story, requirement and test" checked={level === 'detail'} onChange={() => setLevel('detail')} />
            </Fieldset>
          </div>
          <Cluster>
            <LinkButton variant="primary" iconLeft="download" href={reportUrl(state.id, parts, level, 'docx')} aria-disabled={!parts.length}>Word document</LinkButton>
            <LinkButton iconLeft="download" href={reportUrl(state.id, parts, level, 'pptx')} aria-disabled={!parts.length}>PowerPoint slides</LinkButton>
          </Cluster>
          <p className="intake-muted">{state.devops?.count ? 'Progress comes from Azure DevOps, as it is now.' : 'Send the project to Azure DevOps to include progress and traceability.'}</p>
        </Stack>
      </CardBody>
    </Card>
  );
}

export function Category({ state, onChange, mine }: PanelProps & { mine: boolean }) {
  const [text, setText] = useState(state.category ?? '');
  const { busy, run, alert } = useChange(onChange);
  if (!mine) return state.category ? <p>Category: {state.category}</p> : null;
  return (
    <Stack className="sit-form">
      {alert}
      <TextField label="Category" help="Groups projects on the list, for example a school or a department." value={text} onChange={(e) => setText(e.target.value)} optional />
      <Cluster><Button size="sm" disabled={busy || text === (state.category ?? '')} onClick={() => void run(() => api.category(state.id, text))}>Save the category</Button></Cluster>
    </Stack>
  );
}
