import { useState, type ReactNode } from 'react';
import { Alert, Badge, Button, Card, CardBody, CardHead, Checkbox, Cluster, Fieldset, LinkButton, Radio, Row, RowList, SelectField, Spinner, Stack, Table, TextField } from '@sit-canvas/react';
import { api, projectFile, type Agent, type AgentName, type Me, type SessionState } from './api';

export interface PanelProps {
  state: SessionState;
  onChange: (s: SessionState) => void;
}

/** Runs a change on the server, and keeps the message if it fails. */
export function useChange(onChange: (s: SessionState) => void) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const run = async (work: () => Promise<SessionState>) => {
    setBusy(true);
    setProblem(null);
    try {
      onChange(await work());
      return true;
    } catch (e) {
      setProblem((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, run, alert: problem && <Alert tone="danger" title={problem} /> };
}

export const nameOf = (state: SessionState, username: string) => state.people.find((p) => p.username === username)?.name ?? username;

const INPUT_NAMES: Record<string, string> = { requirements: 'requirements', prototype: 'prototype', api: 'API contracts' };

export function AgentBadge({ agent }: { agent: Agent }) {
  if (agent.status === 'running') return <Badge tone="info" icon="clock">Working</Badge>;
  if (agent.status === 'error') return <Badge tone="danger" icon="alert">Stopped</Badge>;
  if (agent.status === 'done' && agent.out_of_date.length) return <Badge tone="warning" icon="alert">Out of date</Badge>;
  if (agent.status === 'done') return agent.approved ? <Badge tone="success" icon="check">Approved</Badge> : <Badge tone="success" icon="check">Finished</Badge>;
  return <Badge>{agent.blocked ? 'Waiting for an earlier step' : 'Ready to start'}</Badge>;
}

/** The same controls for every agent: what it does, run, stop, progress, problems and approval. */
export function AgentPanel({ state, onChange, name, title, lead, runLabel, againLabel, options, optionsForm, runDisabled, afterRun, approval, children }: PanelProps & {
  name: AgentName;
  title: string;
  lead: string;
  runLabel: string;
  /** The button once the agent has run. */
  againLabel?: string;
  options?: Record<string, unknown>;
  optionsForm?: ReactNode;
  runDisabled?: boolean;
  afterRun?: () => void;
  approval?: string;
  children?: ReactNode;
}) {
  const agent = state.agents[name];
  const { busy, run, alert } = useChange(onChange);
  const done = agent.status === 'done';
  return (
    <Stack>
      <Card>
        <CardHead title={title} actions={<AgentBadge agent={agent} />} />
        <CardBody>
          <Stack>
            <p>{lead}</p>
            {alert}
            {agent.status === 'error' && <Alert tone="danger" title="The agent stopped">{agent.error}</Alert>}
            {done && agent.out_of_date.length > 0 && (
              <Alert tone="warning" title="This is out of date">
                The {agent.out_of_date.map((k) => INPUT_NAMES[k]).join(' and ')} changed after this was made. Run the agent again to update it.
              </Alert>
            )}
            {done && !!agent.problems?.length && (
              <Alert tone="warning" title="Some checks need a look">
                <ul className="intake-list">{agent.problems.slice(0, 8).map((p) => <li key={p}>{p}</li>)}</ul>
              </Alert>
            )}
            {agent.status === 'running' ? (
              <>
                <Spinner label={`${agent.title} is working`} showLabel size="lg" />
                <ul className="intake-activity" aria-label="Recent activity">{agent.activity.map((a, i) => <li key={`${a.at}-${i}`}>{a.text}</li>)}</ul>
                <Cluster><Button disabled={busy} onClick={() => void run(() => api.stopAgent(state.id, name))}>Stop the agent</Button></Cluster>
              </>
            ) : agent.blocked ? (
              <p className="intake-muted">{agent.blocked}</p>
            ) : (
              <>
                {optionsForm}
                <Cluster>
                  <Button variant={done && !agent.out_of_date.length ? 'secondary' : 'primary'} disabled={busy || runDisabled} onClick={() => void run(() => api.runAgent(state.id, name, options)).then((ok) => ok && afterRun?.())}>
                    {agent.status === 'not started' ? runLabel : againLabel ?? 'Run the agent again'}
                  </Button>
                  {approval && done && !agent.approved && !agent.out_of_date.length && (
                    <Button variant="primary" iconLeft="check" disabled={busy} onClick={() => void run(() => api.approve(state.id, name))}>{approval}</Button>
                  )}
                </Cluster>
              </>
            )}
            {done && <p className="intake-muted">Finished {new Date(agent.finished!).toLocaleString('en-SG', { dateStyle: 'medium', timeStyle: 'short' })}. Cost about US${(agent.cost_usd ?? 0).toFixed(2)} in total.{agent.approved && ` Approved by ${nameOf(state, state.approvals[name].by)}.`}</p>}
          </Stack>
        </CardBody>
      </Card>
      {done && children}
    </Stack>
  );
}

export function Files({ state, files }: { state: SessionState; files: Array<[path: string, what: string]> }) {
  return (
    <Card>
      <CardHead title="Files" level={3} />
      <RowList plain>
        {files.map(([path, what]) => {
          const name = path.split('/').pop()!;
          return <Row key={path} title={name} meta={what} action={<LinkButton size="sm" href={projectFile(state.id, path)} iconLeft="download">Download {name}</LinkButton>} />;
        })}
      </RowList>
    </Card>
  );
}

/* ---------------------------------------------------------------- prototype */

export function Prototype({ state, onChange }: PanelProps) {
  const url = `/preview/${state.id}/${state.agents.prototype.token}/`;
  const d = state.outputs?.parsed;
  const last = (state.agents.prototype.options as { screens?: string[] } | undefined)?.screens;
  const [chosen, setChosen] = useState<string[]>(() => last ?? d?.user_stories.map((u) => u.id) ?? []);
  const flip = (ids: string[], on: boolean) => setChosen((c) => (on ? [...new Set([...c, ...ids])] : c.filter((x) => !ids.includes(x))));
  return (
    <AgentPanel
      state={state}
      onChange={onChange}
      name="prototype"
      title="Clickable prototype"
      lead="Screens made with SIT Canvas and example data, so people can try the idea before it is built. The functional requirements decide what is shown. Choose which stories get a screen: fewer screens cost less and are quicker."
      runLabel="Make the prototype"
      approval="Approve the prototype"
      options={{ screens: chosen }}
      runDisabled={!chosen.length}
      optionsForm={d?.epics && (
        <Fieldset legend={`Screens to make (${chosen.length} of ${d.user_stories.length})`}>
          {d.epics.map((e) => {
            const ids = d.user_stories.filter((u) => u.epic === e.id).map((u) => u.id);
            return (
              <div key={e.id} className="intake-pick">
                <Checkbox label={<strong>{e.id}: {e.name}</strong>} checked={ids.every((i) => chosen.includes(i))} onChange={(ev) => flip(ids, ev.target.checked)} />
                <div className="intake-pick__stories">
                  {d.user_stories.filter((u) => u.epic === e.id).map((u) => <Checkbox key={u.id} label={`${u.id}: ${u.title}`} checked={chosen.includes(u.id)} onChange={(ev) => flip([u.id], ev.target.checked)} />)}
                </div>
              </div>
            );
          })}
          {!chosen.length && <p className="intake-muted">Choose at least one story.</p>}
        </Fieldset>
      )}
    >
      <Card>
        <CardHead title="Try it" level={3} actions={<LinkButton size="sm" href={url} target="_blank" rel="noreferrer">Open in a new tab</LinkButton>} />
        <CardBody>
          <iframe className="intake-frame" title="Clickable prototype" src={url} sandbox="allow-scripts allow-forms" />
        </CardBody>
      </Card>
      <Files state={state} files={[['prototype/screens.md', 'Each screen, with the requirements it covers. The next agents read this.']]} />
    </AgentPanel>
  );
}

/* ---------------------------------------------------------------- APIs */

const REQUEST_STATES = ['To request', 'Requested', 'Agreed', 'Live'];

export function Apis({ state, onChange }: PanelProps) {
  const systems = state.api_index?.system_apis ?? [];
  const contracts = [{ file: 'experience.openapi.json', name: 'Experience API: what the frontend calls' }, ...systems.map((a) => ({ file: a.file, name: `${a.id}: ${a.system}` }))];
  const [file, setFile] = useState(contracts[0].file);
  const { run, alert } = useChange(onChange);
  return (
    <AgentPanel
      state={state}
      onChange={onChange}
      name="api"
      title="API contracts"
      lead="The frontend calls one experience API made for its screens. The backend behind it calls the system APIs that other departments own. Make the prototype first if you want one, because its screens shape the API."
      runLabel="Write the API contracts"
      approval="Approve the contracts"
    >
      <Card>
        <CardHead title="APIs to request from other departments" level={3} actions={<LinkButton size="sm" href={projectFile(state.id, 'api/api-requests.md')} iconLeft="download">Download the request document</LinkButton>} />
        <CardBody>
          <Stack>
            {alert}
            {systems.length === 0 ? (
              <p>No other system is needed.</p>
            ) : (
              <Table
                label="APIs to request"
                rows={systems}
                getRowId={(a) => a.id}
                columns={[
                  { key: 'id', header: 'ID' },
                  { key: 'system', header: 'System', render: (a) => <><strong>{a.system}</strong><br />{a.purpose}</> },
                  { key: 'department', header: 'Department' },
                  { key: 'data_needed', header: 'Data we need', render: (a) => <ul className="intake-list">{a.data_needed.map((d) => <li key={d}>{d}</li>)}</ul> },
                  {
                    key: 'status',
                    header: 'Status',
                    render: (a) => (
                      <SelectField className="intake-status" label={<span className="sit-sr">Status of {a.system}</span>} value={state.api_status[a.id] ?? REQUEST_STATES[0]} onChange={(e) => void run(() => api.apiStatus(state.id, a.id, e.target.value))}>
                        {REQUEST_STATES.map((s) => <option key={s}>{s}</option>)}
                      </SelectField>
                    ),
                  },
                ]}
              />
            )}
          </Stack>
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Contracts in Swagger UI" level={3} actions={<LinkButton size="sm" href={projectFile(state.id, `api/${file}`)} iconLeft="download">Download this contract</LinkButton>} />
        <CardBody>
          <Stack>
            <SelectField label="Contract" value={file} onChange={(e) => setFile(e.target.value)}>
              {contracts.map((c) => <option key={c.file} value={c.file}>{c.name}</option>)}
            </SelectField>
            <p className="intake-muted">Use Execute to try an operation. The app answers with the example data in the contract, not with real data.</p>
            <iframe key={file + state.agents.api.finished} className="intake-frame intake-frame--light" title="Swagger UI" src={`/api-docs?project=${state.id}&file=${encodeURIComponent(file)}`} />
          </Stack>
        </CardBody>
      </Card>
    </AgentPanel>
  );
}

/* ---------------------------------------------------------------- production code */

export function Build({ state, onChange, stacks }: PanelProps & { stacks: Me['stacks'] }) {
  const epics = state.outputs?.parsed?.epics ?? [];
  const last = state.agents.build.options;
  const [choice, setChoice] = useState<Record<string, string>>(() => ({
    epic: last?.epic ?? epics[0]?.id ?? 'all',
    frontend: last?.frontend ?? stacks.frontend[0],
    backend: last?.backend ?? stacks.backend[0],
    database: last?.database ?? stacks.database[0],
  }));
  const pick = (key: string, label: string, help?: string, names?: Array<[string, string]>) => (
    <SelectField label={label} help={help} value={choice[key]} onChange={(e) => setChoice((c) => ({ ...c, [key]: e.target.value }))}>
      {(names ?? stacks[key as keyof Me['stacks']].map((s): [string, string] => [s, s])).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
    </SelectField>
  );
  const report = state.agents.build.report;
  const tone = { passed: 'success', failed: 'danger', 'not run': 'neutral' } as const;
  return (
    <AgentPanel
      state={state}
      onChange={onChange}
      name="build"
      title="Production code"
      lead="Code and tests for the epic you choose. It follows the API contracts, the non-functional requirements and the test plan, with the basic security measures. An engineer must review it, and the security vendor must test it, before it goes live."
      runLabel="Build the code"
      options={choice}
      optionsForm={
        <div className="sit-formgrid">
          {pick('epic', 'What to build', 'One epic at a time costs less and is easier to review.', [...epics.map((e): [string, string] => [e.id, `${e.id}: ${e.name}`]), ['all', 'Everything']])}
          {pick('frontend', 'Frontend')}
          {pick('backend', 'Backend')}
          {pick('database', 'Database')}
        </div>
      }
    >
      {report && (
        <Card>
          <CardHead title="What was built" level={3} actions={<LinkButton size="sm" variant="primary" href={`/api/sessions/${state.id}/code.zip`} iconLeft="download">Download the code</LinkButton>} />
          <CardBody>
            <Stack>
              <p>{report.summary}</p>
              {!!report.not_done?.length && <><h4 className="intake-md-h">Not done</h4><ul className="intake-list">{report.not_done.map((n) => <li key={n}>{n}</li>)}</ul></>}
              <h4 className="intake-md-h">Tests</h4>
              <p className="intake-muted">These results are the agent’s own report. Run the tests yourself before you rely on them.</p>
              <Table
                label="Tests"
                rows={report.tests}
                getRowId={(t) => t.id}
                columns={[
                  { key: 'id', header: 'Test' },
                  { key: 'status', header: 'Result', render: (t) => <Badge tone={tone[t.status]}>{t.status}</Badge> },
                  { key: 'file', header: 'File or reason', render: (t) => t.file ?? t.reason },
                ]}
              />
            </Stack>
          </CardBody>
        </Card>
      )}
      <Files state={state} files={[['build/README.md', 'How to run it'], ['build/SECURITY.md', 'What is in place, and what the vendor should test']]} />
    </AgentPanel>
  );
}

/* ---------------------------------------------------------------- deploy */

const TARGETS = [
  { id: 'html', label: 'A clickable HTML package', help: 'Free and quick. Web pages that open in any browser, with no server: share the link or the zip. There is no database, so it shows example data and saves nothing.' },
  { id: 'docker', label: 'Docker Desktop on this computer', help: 'Free. Only people on this computer can open it.' },
  { id: 'azure', label: 'Azure Container Apps', help: 'Anyone with the address can open it. Costs a little in your Azure subscription while it runs.' },
  { id: 'aws', label: 'AWS App Runner', help: 'Anyone with the address can open it. Costs a little in your AWS account while it runs. Needs Docker and the AWS CLI on this computer.' },
] as const;
const FIELDS: Record<string, Array<[string, string, boolean, string?]>> = {
  azure: [['tenant_id', 'Tenant ID', false], ['client_id', 'Client ID of the service principal', false], ['client_secret', 'Client secret', true],
    ['subscription_id', 'Subscription ID', false], ['region', 'Region', false, 'For example southeastasia']],
  aws: [['access_key_id', 'Access key ID', false], ['secret_access_key', 'Secret access key', true], ['region', 'Region', false, 'For example ap-southeast-1']],
  docker: [],
  html: [],
};

function Credentials({ target, values, onChange }: { target: string; values: Record<string, string>; onChange: (v: Record<string, string>) => void }) {
  if (!FIELDS[target].length) return null;
  return (
    <Fieldset legend={target === 'azure' ? 'Azure service principal' : 'AWS access key'}>
      <p className="intake-muted">Used for this deployment only. The app does not save them, and takes them out of every message. Use an account made for sandboxes, with as few rights as it needs.</p>
      <div className="sit-formgrid">
        {FIELDS[target].map(([key, text, secret, help]) => (
          <TextField key={key} label={text} help={help} type={secret ? 'password' : 'text'} autoComplete="off" value={values[key] ?? ''} onChange={(e) => onChange({ ...values, [key]: e.target.value })} required />
        ))}
      </div>
    </Fieldset>
  );
}

export function Deploy({ state, onChange }: PanelProps) {
  const agent = state.agents.deploy;
  const last = agent.options?.target as string | undefined;
  const [target, setTarget] = useState<string>(last ?? 'html');
  const html = target === 'html';
  const cloud = target === 'azure' || target === 'aws';
  const [creds, setCreds] = useState<Record<string, string>>({});
  const [costOk, setCostOk] = useState(false);
  const [reuse, setReuse] = useState(agent.status === 'done' || agent.status === 'error');
  const filled = FIELDS[target].every(([k]) => (creds[k] ?? '').trim());
  return (
    <Stack>
      <AgentPanel
        state={state}
        onChange={onChange}
        name="deploy"
        title="Deploy to a sandbox"
        lead="Lets people try the real app with made-up data. A clickable HTML package is the quickest: the screens only, with example data and no database. A container runs the whole app, frontend and backend, in a sandbox. Neither is production: there is no real database, sign-in or connection to SIT systems."
        runLabel={html ? 'Make the package' : 'Deploy'}
        againLabel={html ? 'Make the package' : undefined}
        options={{ target, credentials: cloud ? creds : undefined, cost_ok: costOk, reuse }}
        runDisabled={!filled || (cloud && !costOk)}
        afterRun={() => setCreds({})}
        optionsForm={
          <Stack>
            <Fieldset legend="Where to deploy">
              {TARGETS.map((t) => <Radio key={t.id} name="target" label={`${t.label}. ${t.help}`} checked={target === t.id} onChange={() => setTarget(t.id)} />)}
            </Fieldset>
            <Credentials target={target} values={creds} onChange={setCreds} />
            {html && (
              <Alert tone="info" title="What the HTML package cannot do">
                It has no server and no database. Every screen shows the example data from the API contract, and nothing anyone types is saved. Use it to click through the screens, not to test data.
              </Alert>
            )}
            {cloud && <Checkbox label="I understand that this may cost money in my cloud account until I remove the sandbox." checked={costOk} onChange={(e) => setCostOk(e.target.checked)} />}
            {!html && (agent.status === 'done' || agent.status === 'error') && (
              <Checkbox label="Use the container files the agent already wrote (quicker, no cost for Claude). Untick this if the code changed." checked={reuse} onChange={(e) => setReuse(e.target.checked)} />
            )}
          </Stack>
        }
      >
        <Files state={state} files={[['deploy/README.md', 'What runs, and what to change before it holds real data'], ['deploy/Dockerfile', 'How the container is built']]} />
      </AgentPanel>
      {agent.package && <PackageCard state={state} onChange={onChange} />}
      {agent.deployment && <Sandbox state={state} onChange={onChange} />}
    </Stack>
  );
}

function PackageCard({ state, onChange }: PanelProps) {
  const pkg = state.agents.deploy.package!;
  const { busy, run, alert } = useChange(onChange);
  const url = `/package/${state.id}/${pkg.token}/`;
  return (
    <Card>
      <CardHead title="The clickable HTML package" level={3} actions={<Badge tone="success">Ready</Badge>} />
      <CardBody>
        <Stack>
          {alert}
          <p>
            {pkg.source === 'production' ? 'The production frontend, as plain web pages.' : 'The clickable prototype, as plain web pages.'} Made{' '}
            {new Date(pkg.made).toLocaleString('en-SG', { dateStyle: 'medium', timeStyle: 'short' })}. Make it again after the code changes.
          </p>
          <Cluster>
            <LinkButton variant="primary" href={url} target="_blank" rel="noreferrer" iconRight="arrow-right">Open it</LinkButton>
            <LinkButton href={`/api/sessions/${state.id}/package.zip`} iconLeft="download">Download the zip</LinkButton>
            <Button variant="quiet" disabled={busy} onClick={() => void run(() => api.removePackage(state.id))}>Remove the package</Button>
          </Cluster>
          <ul className="intake-list">{pkg.notes.map((n) => <li key={n}>{n}</li>)}</ul>
          <p className="intake-muted">Anyone with the link can open it, without signing in. Remove the package to turn the link off.</p>
        </Stack>
      </CardBody>
    </Card>
  );
}

function Sandbox({ state, onChange }: PanelProps) {
  const agent = state.agents.deploy;
  const dep = agent.deployment!;
  const removal = agent.removal;
  const [creds, setCreds] = useState<Record<string, string>>({});
  const { busy, run, alert } = useChange(onChange);
  const where = TARGETS.find((t) => t.id === dep.target)!.label;
  return (
    <Card>
      <CardHead title="The sandbox" level={3} actions={<Badge tone="success">Running</Badge>} />
      <CardBody>
        <Stack>
          {alert}
          <p>On {where}{dep.region ? ` (${dep.region})` : ''}: <a className="sit-link" href={dep.url} target="_blank" rel="noreferrer">{dep.url}</a></p>
          {!!dep.notes?.length && <ul className="intake-list">{dep.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
          {removal?.status === 'running' ? (
            <Stack><Spinner label="Removing the sandbox" showLabel /><ul className="intake-activity">{removal.activity.map((a, i) => <li key={i}>{a.text}</li>)}</ul></Stack>
          ) : (
            <>
              {removal?.status === 'error' && <Alert tone="danger" title="The sandbox was not removed">{removal.error}</Alert>}
              <Credentials target={dep.target} values={creds} onChange={setCreds} />
              <Cluster>
                <Button disabled={busy || !FIELDS[dep.target].every(([k]) => (creds[k] ?? '').trim())} onClick={() => void run(() => api.removeDeployment(state.id, dep.target === 'docker' ? undefined : creds)).then((ok) => ok && setCreds({}))}>
                  Remove the sandbox
                </Button>
              </Cluster>
              <p className="intake-muted">{dep.target === 'docker' ? 'Stops the container and removes its image.' : 'Deletes everything the app made for it in the cloud, so it costs nothing more.'}</p>
            </>
          )}
        </Stack>
      </CardBody>
    </Card>
  );
}
