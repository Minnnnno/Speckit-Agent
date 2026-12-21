import { useState, type ReactNode } from 'react';
import { Alert, Badge, Button, Card, CardBody, CardHead, Cluster, LinkButton, Row, RowList, SelectField, Spinner, Stack, Table } from '@sit-canvas/react';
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
export function AgentPanel({ state, onChange, name, title, lead, runLabel, options, optionsForm, approval, children }: PanelProps & {
  name: AgentName;
  title: string;
  lead: string;
  runLabel: string;
  options?: Record<string, string>;
  optionsForm?: ReactNode;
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
                  <Button variant={done && !agent.out_of_date.length ? 'secondary' : 'primary'} disabled={busy} onClick={() => void run(() => api.runAgent(state.id, name, options))}>
                    {agent.status === 'not started' ? runLabel : 'Run the agent again'}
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
  return (
    <AgentPanel
      state={state}
      onChange={onChange}
      name="prototype"
      title="Clickable prototype"
      lead="Screens made with SIT Canvas and example data, so people can try the idea before it is built. The functional requirements decide what is shown."
      runLabel="Make the prototype"
      approval="Approve the prototype"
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
