import { useCallback, useEffect, useState, type ReactNode } from 'react';
import {
  Alert, AutoGrid, Badge, Button, Card, CardBody, CardHead, Checkbox, Cluster, Fieldset, LinkButton, Radio, SegmentedControl, SelectField,
  Spinner, Stack, StatCard, Table, TextField,
} from '@sit-canvas/react';
import { api, type DevopsChoiceValue, type DevopsMe, type DevopsProject, type Live, type LiveItem, type Me, type SessionState, type TraceRow } from './api';
import { useChange, type PanelProps } from './Agents';
import { Tree, type TreeNode, type TreeStatus } from './Tree';

const when = (t?: string) => (t ? new Date(t).toLocaleString('en-SG', { dateStyle: 'medium', timeStyle: 'short' }) : '');

/** The live project from DevOps, read again every 30 seconds while the page is open. */
export function useLive(state: SessionState) {
  const [live, setLive] = useState<Live | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const sent = !!state.devops?.count;
  const load = useCallback(async (fresh = false) => {
    if (!sent) return;
    try {
      setLive(await api.live(state.id, fresh));
      setProblem(null);
    } catch (e) {
      setProblem((e as Error).message);
    }
  }, [state.id, sent]);
  useEffect(() => {
    void load();
    const t = window.setInterval(() => document.hidden || void load(), 30000);
    return () => window.clearInterval(t);
  }, [load, state.devops?.pushed]);
  return { live, setLive, problem, reload: load };
}

/* ---------------------------------------------------------------- connecting */

export function DevopsPage({ state, onChange }: PanelProps & { me: Me }) {
  const [mine, setMine] = useState<DevopsMe | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    api.devopsMe().then(setMine, (e: Error) => setProblem(e.message));
  }, []);
  if (problem) return <Alert tone="danger" title={problem} />;
  if (!mine) return <Spinner label="Loading" showLabel />;
  return (
    <Stack>
      <p>The work for this project lives in Azure DevOps: the epics, user stories, requirements (FR and NFR), tasks, test cases and sprints. The app creates and updates them for you, with your own DevOps sign-in, so DevOps shows who changed what.</p>
      <ProjectLink state={state} onChange={onChange} mine={mine} onMine={setMine} />
      <Organisations mine={mine} onMine={setMine} />
    </Stack>
  );
}

const TOKEN_HELP = (
  <>
    Make one in DevOps under <a className="sit-link" href="https://aex.dev.azure.com/me" target="_blank" rel="noreferrer">your profile</a>, then Personal access tokens. Choose <strong>All accessible organizations</strong> to use one token everywhere. Scopes: Work Items (read and write), Project and Team (read, write and manage, to make new projects), Code (read and write), Wiki (read and write) and Test Management (read and write). The app keeps it encrypted and never shows it again.
  </>
);

/** Add a DevOps organisation: its link, and a token unless one the person saved already works there. */
export function AddOrganisation({ mine, onMine, first }: { mine: DevopsMe; onMine: (m: DevopsMe) => void; first?: boolean }) {
  const [org, setOrg] = useState('');
  const [token, setToken] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const saved = mine.orgs.some((o) => o.token);
  const optional = saved || mine.how === 'azure-cli';
  const add = async () => {
    setBusy(true);
    setProblem(null);
    try {
      onMine(await api.devopsConnect(org, token));
      setOrg('');
      setToken('');
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack className="sit-form">
      {problem && <Alert tone="danger" title={problem} />}
      <TextField label={first ? 'Your DevOps organisation' : 'Add an organisation'} help="Its link, for example https://dev.azure.com/SIT-Software-Factory" value={org} onChange={(e) => setOrg(e.target.value)} />
      <TextField
        label={<>Personal access token{saved ? <span className="intake-muted"> (only if the one you saved does not work there)</span> : optional && <span className="intake-muted"> (optional on this computer, which can use the Azure CLI sign-in)</span>}</>}
        type="password"
        autoComplete="off"
        value={token}
        onChange={(e) => setToken(e.target.value)}
        help={TOKEN_HELP}
      />
      <Cluster><Button disabled={busy || !org.trim() || (!optional && !token.trim())} onClick={() => void add()}>{busy ? 'Checking' : 'Connect'}</Button></Cluster>
    </Stack>
  );
}

function Organisations({ mine, onMine }: { mine: DevopsMe; onMine: (m: DevopsMe) => void }) {
  return (
    <Card>
      <CardHead title="Your DevOps organisations" level={2} actions={mine.connected ? <Badge tone="success" icon="check">Connected</Badge> : <Badge tone="warning">Not connected</Badge>} />
      <CardBody>
        <Stack>
          <p className="intake-muted">These are yours: other people add their own, with their own sign-in. What you can do in each depends on your permissions in DevOps.</p>
          {mine.how === 'azure-cli' && <p>Using the Azure CLI sign-in on this computer, as well. That works because the app runs on your own computer. When it runs on a server, each person connects with their own token.</p>}
          {mine.orgs.length > 0 && (
            <Table
              label="Your DevOps organisations"
              rows={mine.orgs}
              getRowId={(o) => o.name}
              columns={[
                { key: 'name', header: 'Organisation', render: (o) => <a className="sit-link" href={`https://dev.azure.com/${o.name}`} target="_blank" rel="noreferrer">{o.name}</a> },
                { key: 'how', header: 'Signed in with', render: (o) => (o.token ? 'Your token' : mine.how === 'azure-cli' ? 'The Azure CLI' : 'Your token, for all organisations') },
                { key: 'x', header: <span className="sit-sr">Remove</span>, render: (o) => o.token && <Button size="sm" onClick={() => void api.devopsDisconnect(o.name).then(onMine)}>Remove</Button> },
              ]}
            />
          )}
          <AddOrganisation mine={mine} onMine={onMine} first={!mine.orgs.length} />
        </Stack>
      </CardBody>
    </Card>
  );
}

/** Which DevOps organisation and project a project's work goes to. Used when a project starts, and on the DevOps page. */
export function DevopsChoice({ mine, onMine, value, onValue, later }: {
  mine: DevopsMe; onMine: (m: DevopsMe) => void; value: DevopsChoiceValue; onValue: (v: DevopsChoiceValue) => void; later?: boolean;
}) {
  const [projects, setProjects] = useState<DevopsProject[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const org = value.org;
  useEffect(() => {
    setProjects(null);
    setProblem(null);
    if (!org) return;
    api.devopsProjects(org).then((r) => {
      setProjects(r.projects);
      const ready = r.projects.filter((p) => p.ready);
      if (!value.create && !ready.some((p) => p.name === value.project)) onValue({ org, project: ready.length === 1 ? ready[0].name : '', create: ready.length === 0 });
    }, (e: Error) => setProblem(e.message));
  }, [org]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!mine.orgs.length || adding)
    return (
      <Stack>
        {!mine.orgs.length && <p>Connect your Azure DevOps account, so the work goes there.{later && ' You can also do this later, from the project.'}</p>}
        <AddOrganisation mine={mine} onMine={(m) => { onMine(m); setAdding(false); }} first={!mine.orgs.length} />
        {adding && <Cluster><Button size="sm" onClick={() => setAdding(false)}>Back</Button></Cluster>}
      </Stack>
    );
  const ready = projects?.filter((p) => p.ready) ?? [];
  const other = projects?.filter((p) => !p.ready) ?? [];
  return (
    <Stack className="sit-form">
      <SelectField label="DevOps organisation" value={org} onChange={(e) => e.target.value === '+' ? setAdding(true) : onValue({ org: e.target.value, project: '', create: false })}>
        <option value="">{later ? 'Decide later' : 'Choose an organisation'}</option>
        {mine.orgs.map((o) => <option key={o.name} value={o.name}>{o.name}</option>)}
        <option value="+">Another organisation…</option>
      </SelectField>
      {problem && <Alert tone="danger" title={problem} />}
      {org && !projects && !problem && <Spinner label={`Reading the projects in ${org}`} showLabel />}
      {org && projects && (
        <Fieldset legend="DevOps project">
          <Radio name="devops-project" label="A project that is there" checked={!value.create} disabled={!ready.length} onChange={() => onValue({ org, project: ready[0]?.name ?? '', create: false })} />
          {!value.create && (
            <SelectField label="Project" value={value.project} onChange={(e) => onValue({ org, project: e.target.value, create: false })}
              help={other.length ? `Not listed: ${other.map((p) => p.name).join(', ')}. They use another process, without the Requirement work item the agents need.` : undefined}>
              <option value="">Choose a project</option>
              {ready.map((p) => <option key={p.name}>{p.name}</option>)}
            </SelectField>
          )}
          <Radio name="devops-project" label="Make a new DevOps project" checked={value.create} onChange={() => onValue({ org, project: '', create: true })} />
          {value.create && (
            <TextField label="Name of the new project" value={value.project} onChange={(e) => onValue({ org, project: e.target.value, create: true })}
              help={`Agile, with a Requirement work item (Functional or Non-functional) and points on tasks. The app sets this process up in ${org} the first time.`} />
          )}
        </Fieldset>
      )}
    </Stack>
  );
}

function ProjectLink({ state, onChange, mine, onMine }: PanelProps & { mine: DevopsMe; onMine: (m: DevopsMe) => void }) {
  const d = state.devops;
  const { busy, run, alert } = useChange(onChange);
  const [choice, setChoice] = useState<DevopsChoiceValue>({ org: mine.orgs.length === 1 ? mine.orgs[0].name : '', project: '', create: false });
  const [parts, setParts] = useState<string[]>(['items', 'tests', 'sprints', 'files']);
  const sync = d?.sync;
  const ready = !!state.outputs?.parsed?.epics;
  const toggle = (p: string) => setParts((x) => (x.includes(p) ? x.filter((y) => y !== p) : [...x, p]));
  return (
    <Card>
      <CardHead title="This project in DevOps" level={2} actions={d ? <Badge tone="success">{d.org} / {d.project}</Badge> : <Badge>Not chosen</Badge>} />
      <CardBody>
        <Stack>
          {alert}
          {!d ? (
            <Stack>
              <p>Choose where this project's work goes. It is sent there straight away if the requirements are ready.</p>
              <DevopsChoice mine={mine} onMine={onMine} value={choice} onValue={setChoice} />
              {choice.org && (
                <Cluster>
                  <Button variant="primary" disabled={busy || !choice.project.trim()} onClick={() => void run(async () => {
                    const s = await api.link(state.id, choice);
                    return ready ? api.push(s.id, ['items', 'tests', 'sprints', 'files']) : s;
                  })}>{busy ? (choice.create ? 'Making the DevOps project' : 'Working') : choice.create ? 'Make it and use it' : 'Use this DevOps project'}</Button>
                </Cluster>
              )}
            </Stack>
          ) : (
            <>
              <p>
                {d.count ? `${d.count} work items are in DevOps${d.pushed ? `, last sent ${when(d.pushed)}` : ''}.` : 'Nothing has been sent yet.'} After that, the app sends changes by itself: when you approve the requirements, edit a story, plan the sprints or build code.
              </p>
              <Cluster>
                <LinkButton size="sm" href={`${d.url}/_backlogs/backlog`} target="_blank" rel="noreferrer">Backlog</LinkButton>
                <LinkButton size="sm" href={`${d.url}/_sprints`} target="_blank" rel="noreferrer">Sprints</LinkButton>
                <LinkButton size="sm" href={`${d.url}/_workitems/recentlyupdated`} target="_blank" rel="noreferrer">Work items</LinkButton>
                {d.plan_url && <LinkButton size="sm" href={d.plan_url} target="_blank" rel="noreferrer">Test plan</LinkButton>}
                {d.wiki_url && <LinkButton size="sm" href={d.wiki_url} target="_blank" rel="noreferrer">Traceability page</LinkButton>}
                {d.repo_url && <LinkButton size="sm" href={d.repo_url} target="_blank" rel="noreferrer">Project files</LinkButton>}
              </Cluster>
              {d.why && <Alert tone="warning" title="No test plan in DevOps">{d.why}</Alert>}
              {sync?.status === 'running' ? (
                <Stack>
                  <Spinner label="Sending to DevOps" showLabel />
                  <ul className="intake-activity">{sync.activity.map((a, i) => <li key={i}>{a.text}</li>)}</ul>
                </Stack>
              ) : (
                <>
                  {sync?.status === 'error' && <Alert tone="danger" title="The last send stopped">{sync.error}</Alert>}
                  <Fieldset legend="What to send">
                    <Checkbox label="Epics, user stories, requirements, tasks and test cases, with their links" checked={parts.includes('items')} disabled onChange={() => undefined} />
                    <Checkbox label="The test plan, with a suite for each epic" checked={parts.includes('tests')} onChange={() => toggle('tests')} />
                    <Checkbox label="The sprints, with each task in its sprint" checked={parts.includes('sprints')} disabled={!state.board} onChange={() => toggle('sprints')} />
                    <Checkbox label="The project files (requirements, prototype, API contracts, code) to the DevOps repository, on the software-factory branch" checked={parts.includes('files')} onChange={() => toggle('files')} />
                  </Fieldset>
                  <Cluster>
                    <Button variant="primary" disabled={busy || !ready} onClick={() => void run(() => api.push(state.id, ['items', ...parts]))}>{d.count ? 'Send the changes to DevOps' : 'Send the project to DevOps'}</Button>
                    <Button disabled={busy} onClick={() => void run(() => api.unlink(state.id))}>Stop using this DevOps project</Button>
                  </Cluster>
                  {!ready && <p className="intake-muted">Finish the requirements first.</p>}
                  <p className="intake-muted">Sending again only changes what changed in the app. Work that people moved, assigned or closed in DevOps stays as they left it. Anything removed from the requirements is closed in DevOps, not deleted.</p>
                </>
              )}
            </>
          )}
        </Stack>
      </CardBody>
    </Card>
  );
}

/* ---------------------------------------------------------------- traceability */

const TREE_STATUS: Record<TraceRow['status'], TreeStatus> = { done: 'done', 'in progress': 'progress', 'not started': 'todo', 'no work planned': 'none' };

/** Epic, user story, requirement, then the DevOps work and the tests for it. */
function traceTree(state: SessionState, rows: TraceRow[]): TreeNode {
  const d = state.outputs!.parsed!;
  const roll = (s: TreeStatus[]): TreeStatus => (!s.length ? 'todo' : s.every((x) => x === 'done') ? 'done' : s.some((x) => x === 'done' || x === 'progress') ? 'progress' : s.some((x) => x === 'none') ? 'none' : 'todo');
  const reqNode = (r: TraceRow, at: string): TreeNode => ({
    id: `${at}/${r.id}`,
    name: `${r.id} ${r.statement}`,
    sub: r.type,
    detail: `${r.id} (${r.type}): ${r.statement}`,
    status: TREE_STATUS[r.status],
    children: [
      ...r.work.map((w) => ({ id: `${at}/${r.id}/${w}`, name: `${w}`, sub: 'Work in DevOps', detail: `Work item ${w} in DevOps`, status: (r.work_done.includes(w) ? 'done' : 'todo') as TreeStatus })),
      ...r.tests.map((x) => ({ id: `${at}/${r.id}/${x}`, name: `${x}`, sub: r.tests_passed.includes(x) ? 'Test passed' : r.tests_failed.includes(x) ? 'Test failed' : 'Test not run yet', detail: `Test ${x}`, status: (r.tests_passed.includes(x) ? 'done' : r.tests_failed.includes(x) ? 'progress' : 'todo') as TreeStatus })),
    ],
  });
  const epics: TreeNode[] = (d.epics ?? []).map((e) => {
    const stories: TreeNode[] = d.user_stories.filter((u) => u.epic === e.id).map((u) => {
      const reqs = rows.filter((r) => r.stories.includes(u.id)).map((r) => reqNode(r, `${e.id}/${u.id}`));
      return { id: `${e.id}/${u.id}`, name: `${u.id} ${u.title}`, sub: `${reqs.length} requirements`, detail: `${u.id}: ${u.title}`, status: roll(reqs.map((r) => r.status!)), children: reqs };
    });
    return { id: e.id, name: e.name, sub: `${e.id} · ${stories.length} user stories`, detail: `${e.id}: ${e.name}`, status: roll(stories.map((s) => s.status!)), children: stories };
  });
  const loose = rows.filter((r) => !r.stories.length).map((r) => reqNode(r, 'none'));
  if (loose.length) epics.push({ id: 'none', name: 'For the whole product', sub: `${loose.length} requirements`, detail: 'Requirements for the whole product, such as quality and limits', status: roll(loose.map((r) => r.status!)), children: loose });
  return { id: 'product', root: true, name: d.feature.title, sub: `${rows.length} requirements`, detail: `${d.feature.title}: ${rows.length} requirements`, status: roll(epics.map((e) => e.status!)), children: epics };
}

const STATUS_TONE = { done: 'success', 'in progress': 'warning', 'not started': 'neutral', 'no work planned': 'danger' } as const;

export function Traceability({ state }: PanelProps) {
  const { live, problem, reload } = useLive(state);
  const [kind, setKind] = useState<'all' | 'FR' | 'NFR'>('all');
  if (!state.devops?.count) return <Alert tone="info" title="Send the project to Azure DevOps first">The Azure DevOps page links this project and sends it. Then this page shows which requirements are done.</Alert>;
  if (problem) return <Alert tone="danger" title={problem} action={<Button onClick={() => void reload(true)}>Try again</Button>} />;
  if (!live?.trace) return <Spinner label="Reading DevOps" showLabel />;
  const rows = live.trace.filter((r) => kind === 'all' || r.type === kind);
  const count = (k: TraceRow['status']) => live.trace!.filter((r) => r.status === k).length;
  return (
    <Stack>
      <AutoGrid>
        <StatCard label="Requirements done" value={`${count('done')} of ${live.trace.length}`} />
        <StatCard label="In progress" value={count('in progress')} />
        <StatCard label="Not started" value={count('not started')} />
        <StatCard label="No work planned" value={count('no work planned')} lead={count('no work planned') > 0}><span className="intake-muted">No task covers them</span></StatCard>
      </AutoGrid>
      <Card>
        <CardHead title="Requirement to story to work to test" level={2} actions={<Button size="sm" onClick={() => void reload(true)}>Read DevOps again</Button>} />
        <CardBody>
          <Stack>
            <p className="intake-muted">A requirement is done when all its tasks are closed in DevOps and none of its tests failed. Read {when(live.read)}.</p>
            <SegmentedControl label="Show" value={kind} onChange={setKind} options={[{ value: 'all', label: 'All' }, { value: 'FR', label: 'Functional' }, { value: 'NFR', label: 'Non-functional' }]} />
            <Table
              label="Traceability"
              rows={rows}
              getRowId={(r) => r.id}
              columns={[
                { key: 'id', header: 'Requirement', render: (r) => <>{r.devops ? <a className="sit-link" href={r.devops} target="_blank" rel="noreferrer">{r.id}</a> : r.id} <Badge>{r.type}</Badge><br />{r.statement}</> },
                { key: 'stories', header: 'User stories', render: (r) => r.stories.join(', ') || 'none' },
                { key: 'work', header: 'Work done', render: (r) => `${r.work_done.length} of ${r.work.length}` },
                { key: 'tests', header: 'Tests', render: (r) => `${r.tests_passed.length} passed${r.tests_failed.length ? `, ${r.tests_failed.length} failed` : ''} of ${r.tests.length}` },
                { key: 'status', header: 'Status', render: (r) => <Badge tone={STATUS_TONE[r.status]}>{r.status}</Badge> },
              ]}
            />
          </Stack>
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Traceability diagram" level={2} />
        <CardBody>
          <Stack>
            <p className="intake-muted">Open an epic, a user story, then a requirement, to see the work and tests behind it. Green: done. Yellow: in progress. Grey: not started. Red: no work planned. The DevOps wiki has the same as Mermaid diagrams.</p>
            <Tree root={traceTree(state, live.trace)} label="Requirements, from epics to work and tests" />
          </Stack>
        </CardBody>
      </Card>
    </Stack>
  );
}

/* ---------------------------------------------------------------- the board, from DevOps */

const TYPES = [
  { value: 'Task', label: 'Tasks' },
  { value: 'User Story', label: 'User stories' },
  { value: 'Requirement', label: 'Requirements' },
  { value: 'Test Case', label: 'Test cases' },
];
const STATES: Record<string, string[]> = {
  Task: ['New', 'Active', 'Closed'],
  'User Story': ['New', 'Active', 'Resolved', 'Closed'],
  Requirement: ['New', 'Active', 'Closed'],
  'Test Case': ['Design', 'Ready', 'Closed'],
};

export function LiveBoard({ state, below }: PanelProps & { below?: (live: Live) => ReactNode }) {
  const { live, setLive, problem, reload } = useLive(state);
  const [type, setType] = useState('Task');
  const [sprint, setSprint] = useState('all');
  const [stateFilter, setStateFilter] = useState('open');
  const [who, setWho] = useState('');
  const [saving, setSaving] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  if (problem) return <Alert tone="danger" title={`Could not read DevOps: ${problem}`} action={<Button onClick={() => void reload(true)}>Try again</Button>} />;
  if (!live?.items || !live.metrics) return <Spinner label="Reading DevOps" showLabel />;
  const m = live.metrics;
  const save = async (key: string, change: Record<string, unknown>) => {
    setSaving(key);
    setFailed(null);
    try {
      setLive(await api.devopsItem(state.id, key, change));
    } catch (e) {
      setFailed((e as Error).message);
    } finally {
      setSaving(null);
    }
  };
  const done = (i: LiveItem) => ['Closed', 'Resolved', 'Done', 'Removed'].includes(i.state);
  const rows = Object.entries(live.items)
    .map(([key, i]) => ({ key, ...i }))
    .filter((i) => i.type === type && i.state !== 'Removed')
    .filter((i) => sprint === 'all' || (sprint === 'none' ? !/\\Sprint \d+$/.test(i.iteration) : i.iteration.endsWith(`\\Sprint ${sprint}`)))
    .filter((i) => stateFilter === 'all' || (stateFilter === 'open' ? !done(i) : done(i)))
    .filter((i) => !who || (who === '-' ? !i.assignee_email : i.assignee_email === who))
    .sort((a, b) => a.key.localeCompare(b.key, undefined, { numeric: true }));
  const current = m.sprints.find((s) => s.state === 'active');
  return (
    <Stack>
      <AutoGrid>
        <StatCard label="Points done" value={`${m.points_total - m.points_left} of ${m.points_total}`} />
        <StatCard label="Velocity" value={m.velocity ?? 'Not known'}><span className="intake-muted">{m.velocity === null ? 'Known once a sprint has ended' : 'Points closed per sprint, last 3 sprints'}</span></StatCard>
        <StatCard label="Current sprint" value={current ? `Sprint ${current.number}` : 'None'}><span className="intake-muted">{current ? `${current.completed} of ${current.committed} points closed` : 'No sprint is running today'}</span></StatCard>
        <StatCard label="Forecast" value={m.on_track === null ? 'Not known' : m.on_track ? 'On track' : 'Behind'} lead={m.on_track === false}>
          <span className="intake-muted">{m.sprints_needed === null ? 'Needs a velocity' : `${m.sprints_needed} more ${m.sprints_needed === 1 ? 'sprint' : 'sprints'} at this speed`}</span>
        </StatCard>
      </AutoGrid>
      <Card>
        <CardHead title="Work in Azure DevOps" level={2} actions={<Cluster><Button size="sm" onClick={() => void reload(true)}>Read DevOps again</Button><LinkButton size="sm" href={`${state.devops!.url}/_sprints`} target="_blank" rel="noreferrer">Open in DevOps</LinkButton></Cluster>} />
        <CardBody>
          <Stack>
            {failed && <Alert tone="danger" title={failed} />}
            <p className="intake-muted">Changes here go straight to DevOps, with your sign-in. Changes made in DevOps show here within a minute. Read {when(live.read)}.</p>
            <SegmentedControl label="Kind of work" value={type} onChange={setType} options={TYPES} />
            <div className="sit-formgrid">
              <SelectField label="Sprint" value={sprint} onChange={(e) => setSprint(e.target.value)}>
                <option value="all">All sprints</option>
                {m.sprints.map((s) => <option key={s.number} value={s.number}>{`Sprint ${s.number}: ${s.start} to ${s.end}${s.state === 'active' ? ' (current)' : s.state === 'closed' ? ' (ended)' : ''}`}</option>)}
                <option value="none">Not in a sprint</option>
              </SelectField>
              <SelectField label="State" value={stateFilter} onChange={(e) => setStateFilter(e.target.value)}>
                <option value="open">Not closed</option>
                <option value="closed">Closed</option>
                <option value="all">All</option>
              </SelectField>
              <SelectField label="Assigned to" value={who} onChange={(e) => setWho(e.target.value)}>
                <option value="">Anyone</option>
                <option value="-">Nobody yet</option>
                {live.members?.map((p) => <option key={p.id} value={p.email}>{p.name}</option>)}
              </SelectField>
            </div>
            <p role="status" className="intake-muted">{rows.length} {rows.length === 1 ? 'item' : 'items'}{saving ? `. Saving ${saving}` : ''}</p>
            <Table
              label="Work items"
              rows={rows}
              getRowId={(r) => r.key}
              columns={[
                { key: 'key', header: 'Item', render: (r) => <div className="intake-item"><a className="sit-link" href={r.url} target="_blank" rel="noreferrer">#{r.devops_id}</a> {r.title}<br /><span className="intake-muted">Changed by {r.changed_by}, {when(r.changed)}</span></div> },
                {
                  key: 'state', header: 'State', render: (r) => (
                    <SelectField className="intake-cell" label={<span className="sit-sr">State of {r.key}</span>} value={r.state} disabled={saving === r.key} onChange={(e) => void save(r.key, { state: e.target.value })}>
                      {[...new Set([...(STATES[r.type] ?? []), r.state])].map((s) => <option key={s}>{s}</option>)}
                    </SelectField>
                  ),
                },
                {
                  key: 'assignee', header: 'Assigned to', render: (r) => (
                    <SelectField className="intake-cell" label={<span className="sit-sr">Who works on {r.key}</span>} value={r.assignee_email} disabled={saving === r.key} onChange={(e) => void save(r.key, { assignee: e.target.value })}>
                      <option value="">Nobody yet</option>
                      {live.members?.map((p) => <option key={p.id} value={p.email}>{p.name}</option>)}
                      {r.assignee_email && !live.members?.some((p) => p.email === r.assignee_email) && <option value={r.assignee_email}>{r.assignee}</option>}
                    </SelectField>
                  ),
                },
                ...(type === 'Task' ? [
                  {
                    key: 'iteration', header: 'Sprint', render: (r: typeof rows[number]) => {
                      const n = /\\Sprint (\d+)$/.exec(r.iteration)?.[1] ?? '';
                      return (
                        <SelectField className="intake-cell" label={<span className="sit-sr">Sprint of {r.key}</span>} value={n} disabled={saving === r.key} onChange={(e) => void save(r.key, { sprint: e.target.value ? Number(e.target.value) : null })}>
                          <option value="">None</option>
                          {m.sprints.map((s) => <option key={s.number} value={s.number}>Sprint {s.number}</option>)}
                        </SelectField>
                      );
                    },
                  },
                  {
                    key: 'points', header: 'Points', render: (r: typeof rows[number]) => (
                      <SelectField className="intake-cell intake-cell--points" label={<span className="sit-sr">Points of {r.key}</span>} value={r.points ?? 0} disabled={saving === r.key} onChange={(e) => void save(r.key, { points: Number(e.target.value) })}>
                        {[...new Set([0, 1, 2, 3, 5, 8, 13, 21, r.points ?? 0])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>{n}</option>)}
                      </SelectField>
                    ),
                  },
                ] : []),
              ]}
            />
            {type === 'Test Case' && <p className="intake-muted">Assign a test case to the person who will run it. Test results are recorded in the DevOps test plan.</p>}
          </Stack>
        </CardBody>
      </Card>
      {below?.(live)}
    </Stack>
  );
}

