import { useEffect, useState } from 'react';
import { Badge, Button, Card, CardBody, CardGrid, CardHead, Cluster, PageHeader, Progress, Row, RowList, SelectField, SideNav, Stack } from '@sit-canvas/react';
import { api, type AgentName, type Me, type Person } from './api';
import { AgentBadge, Apis, Build, Prototype, useChange, type PanelProps } from './Agents';
import { Sprints } from './Sprints';
import { PRIORITY } from './Requirements';

const TABS = ['overview', 'requirements', 'prototype', 'apis', 'code', 'sprints'] as const;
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
      ]}
    />
  );
}

/** One project: every agent is a step. The step is in the address, so it can be shared and reloaded. */
export function Project({ state, onChange, me, requirements, tab, go }: PanelProps & { me: Me; requirements: React.ReactNode; tab: Tab; go: Go }) {
  const n = TABS.indexOf(tab);
  // Only the open step is drawn, so the prototype and Swagger UI load when they are needed.
  return (
    <Stack>
      <PageHeader eyebrow={n ? `Step ${n} of ${TABS.length - 1}` : undefined} title={state.title || 'Project'} lead={n ? undefined : state.outputs?.parsed?.feature.summary} />
      {tab === 'overview' && <Overview state={state} onChange={onChange} me={me} go={go} />}
      {tab === 'requirements' && requirements}
      {tab === 'prototype' && <Prototype state={state} onChange={onChange} />}
      {tab === 'apis' && <Apis key={state.agents.api.finished} state={state} onChange={onChange} />}
      {tab === 'code' && <Build state={state} onChange={onChange} stacks={me.stacks} />}
      {tab === 'sprints' && <Sprints state={state} onChange={onChange} />}
    </Stack>
  );
}

/* ---------------------------------------------------------------- overview, for management */

const FLOW: Array<{ name: AgentName; tab: Tab; title: string; what: string }> = [
  { name: 'prototype', tab: 'prototype', title: 'Prototype', what: 'Try the idea on screen' },
  { name: 'api', tab: 'apis', title: 'API contracts', what: 'Agree the data with other departments' },
  { name: 'build', tab: 'code', title: 'Production code', what: 'Code and tests for one epic at a time' },
  { name: 'sprint', tab: 'sprints', title: 'Sprints', what: 'Plan the work and track progress' },
];

function Overview({ state, onChange, me, go }: PanelProps & { me: Me; go: Go }) {
  const d = state.outputs?.parsed;
  const epics = d?.epics ?? [];
  return (
    <Stack>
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
