import { useState, type FormEvent } from 'react';
import { Alert, AutoGrid, Badge, Button, Card, CardBody, CardHead, Cluster, Dialog, Progress, SegmentedControl, SelectField, Stack, StatCard, Table, TextAreaField } from '@sit-canvas/react';
import { api, type Board, type CardItem, type LiveSprint, type SessionState, type Sprint } from './api';
import { AgentPanel, Files, useChange, type PanelProps } from './Agents';
import { ProjectFields, readProject } from './ProjectFields';
import { LiveBoard } from './DevOps';

const day = (d: string) => new Date(`${d}T00:00`).toLocaleDateString('en-SG', { day: 'numeric', month: 'short' });
const sum = (cards: CardItem[]) => cards.reduce((n, c) => n + c.points, 0);

export function Sprints({ state, onChange }: PanelProps) {
  const agent = state.agents.sprint;
  const board = state.board;
  const { busy, run, alert } = useChange(onChange);
  const started = board?.sprints.some((s) => s.state !== 'planned');
  return (
    <Stack>
      {!started && agent.status !== 'running' && (
        <Card>
          <CardHead title="Project dates" />
          <CardBody>
            <form
              onSubmit={(ev: FormEvent<HTMLFormElement>) => {
                ev.preventDefault();
                const project = readProject(ev.currentTarget);
                void run(() => api.project(state.id, project));
              }}
            >
              <Stack>
                {alert}
                <ProjectFields project={state.project} />
                {board && <p className="intake-muted">If you change the dates, the plan below is removed and must be made again.</p>}
                <Cluster><Button type="submit" disabled={busy}>Save the dates</Button></Cluster>
              </Stack>
            </form>
          </CardBody>
        </Card>
      )}
      <AgentPanel
        state={state}
        onChange={onChange}
        name="sprint"
        title="Sprint plan"
        lead="Puts the issues and API requests into sprints, with a goal for each sprint. If you run it again later, work that has started stays where it is."
        runLabel="Plan the sprints"
      >
        {!!agent.notes?.length && <Alert tone="info" title="Notes from the sprint agent"><ul className="intake-list">{agent.notes.map((n) => <li key={n}>{n}</li>)}</ul></Alert>}
      </AgentPanel>
      {state.devops?.count ? (
        <LiveBoard state={state} onChange={onChange} below={(live) => <LiveSprints sprints={live.metrics?.sprints ?? []} />} />
      ) : board && (
        <>
          {state.devops && <Alert tone="info" title="This project is linked to Azure DevOps">Send it from the Azure DevOps page. Then this board shows the work as it is in DevOps.</Alert>}
          <BoardView board={board} state={state} onChange={onChange} />
        </>
      )}
    </Stack>
  );
}

/* ---------------------------------------------------------------- board */

type Level = 'issues' | 'stories' | 'epics';
interface Item { id: string; title: string; status: string; note: string; points: number; card?: CardItem }

/** A story or epic is done when all its issues are, and in progress once any has moved. */
export function rollUp(cards: CardItem[]): string {
  if (cards.length && cards.every((c) => c.status === 'Done')) return 'Done';
  if (cards.length && cards.every((c) => c.status === 'Done' || c.status === 'In review')) return 'In review';
  return cards.some((c) => c.status !== 'To do') ? 'In progress' : 'To do';
}

function BoardView({ board, state, onChange }: PanelProps & { board: Board }) {
  const current = board.sprints.find((s) => s.state === 'active') ?? board.sprints.find((s) => s.state === 'planned') ?? board.sprints[board.sprints.length - 1];
  const [where, setWhere] = useState(String(current.number));
  const [level, setLevel] = useState<Level>('issues');
  const [epic, setEpic] = useState('');
  const [open, setOpen] = useState<string | null>(null);
  const [finishing, setFinishing] = useState(false);
  const { busy, run, alert } = useChange(onChange);
  const reqs = state.outputs?.parsed;
  const epicName = (id: string) => reqs?.epics?.find((e) => e.id === id)?.name ?? id;

  const sprint = board.sprints.find((s) => String(s.number) === where);
  const cards = board.cards.filter((c) => (where === 'all' || (where === 'backlog' ? c.sprint === null : c.sprint === sprint?.number)) && (!epic || c.epics.includes(epic)));
  const save = (body: Record<string, unknown>) => run(() => api.board(state.id, body));
  const move = (id: string, change: Partial<CardItem>) => save({ action: 'card', id, change });

  const group = (all: Array<{ id: string; title: string }>, of: (c: CardItem) => string[]): Item[] =>
    all.flatMap((x) => {
      const mine = cards.filter((c) => of(c).includes(x.id));
      return mine.length ? [{ ...x, status: rollUp(mine), points: sum(mine), note: `${mine.filter((c) => c.status === 'Done').length} of ${mine.length} issues done` }] : [];
    });
  const items: Item[] =
    level === 'issues'
      ? cards.map((c) => ({ id: c.id, title: c.title, status: c.status, points: c.points, note: c.epics.map(epicName).join(', ') || (c.kind === 'api-request' ? 'API request' : 'Shared work'), card: c }))
      : level === 'stories'
        ? group(reqs?.user_stories ?? [], (c) => c.stories)
        : group((reqs?.epics ?? []).map((e) => ({ id: e.id, title: e.name })), (c) => c.epics);
  const opened = board.cards.find((c) => c.id === open);

  return (
    <>
      <Metrics board={board} />
      <Card>
        <CardHead title="Board" />
        <CardBody>
          <Stack>
            {alert}
            <div className="sit-formgrid">
              <SelectField label="Sprint" value={where} onChange={(e) => setWhere(e.target.value)}>
                {board.sprints.map((s) => <option key={s.number} value={s.number}>{`Sprint ${s.number}: ${day(s.start)} to ${day(s.end)}${s.state === 'active' ? ' (current)' : s.state === 'closed' ? ' (finished)' : ''}`}</option>)}
                <option value="backlog">Backlog: not in a sprint</option>
                <option value="all">All work</option>
              </SelectField>
              <SelectField label="Epic" value={epic} onChange={(e) => setEpic(e.target.value)}>
                <option value="">All epics</option>
                {reqs?.epics?.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
              </SelectField>
            </div>
            <SegmentedControl label="Show" value={level} onChange={setLevel} options={[{ value: 'epics', label: 'Epics' }, { value: 'stories', label: 'User stories' }, { value: 'issues', label: 'Issues' }]} />
            {level !== 'issues' && <p className="intake-muted">These move by themselves when their issues move.</p>}
            {sprint && (
              <Cluster>
                <p><strong>Goal:</strong> {sprint.goal || 'not set'} ({sum(cards)} points)</p>
                {sprint.state === 'planned' && <Button size="sm" variant="primary" disabled={busy} onClick={() => void save({ action: 'start', sprint: sprint.number })}>Start sprint {sprint.number}</Button>}
                {sprint.state === 'active' && <Button size="sm" variant="primary" disabled={busy} onClick={() => setFinishing(true)}>Finish sprint {sprint.number}</Button>}
              </Cluster>
            )}
            {sprint?.state === 'closed' && !!sprint.carried_over?.length && <p className="intake-muted">Carried over to the next sprint: {sprint.carried_over.join(', ')}</p>}
            <div className="intake-board" role="region" aria-label="Board" tabIndex={0}>
              {board.statuses.map((status) => {
                const mine = items.filter((i) => i.status === status);
                return (
                  <section
                    key={status}
                    aria-label={status}
                    onDragOver={(e) => level === 'issues' && e.preventDefault()}
                    onDrop={(e) => {
                      const id = e.dataTransfer.getData('text/plain');
                      if (level === 'issues' && cards.some((c) => c.id === id && c.status !== status)) void move(id, { status });
                    }}
                  >
                    <h3 className="intake-md-h">{status} ({mine.length})</h3>
                    {mine.map((i) => (
                      <div key={i.id} draggable={!!i.card} onDragStart={(e) => e.dataTransfer.setData('text/plain', i.id)}>
                        <Card>
                          <CardBody>
                            <Stack>
                              <p><strong>{i.id}</strong> {i.title}</p>
                              <p className="intake-muted">{i.note}{i.card?.kind === 'api-request' ? '' : ` · ${i.points} points`}{i.card?.assignee ? ` · ${state.people.find((p) => p.username === i.card!.assignee)?.name ?? i.card.assignee}` : ''}</p>
                              {i.card && <Cluster><Button size="sm" onClick={() => setOpen(i.id)}>Open {i.id}</Button></Cluster>}
                            </Stack>
                          </CardBody>
                        </Card>
                      </div>
                    ))}
                  </section>
                );
              })}
            </div>
          </Stack>
        </CardBody>
      </Card>
      {sprint && <SprintRecord key={sprint.number} sprint={sprint} onSave={(retro) => save({ action: 'retro', sprint: sprint.number, retro })} busy={busy} />}
      <EpicProgress board={board} state={state} />
      <Files
        state={state}
        files={[
          ['sprints/sprint-plan.md', 'Every sprint, with its goal, work and points'],
          ['sprints/velocity.md', 'Points committed and completed, and the forecast'],
          ...board.sprints.filter((s) => s.state !== 'planned').map((s): [string, string] => [`sprints/sprint-${s.number}-report.md`, `Sprint ${s.number}: result, burndown and retrospective`]),
        ]}
      />
      <Dialog open={!!opened} onClose={() => setOpen(null)} title={opened ? `${opened.id}: ${opened.title}` : ''} actions={<Button variant="primary" onClick={() => setOpen(null)}>Close</Button>}>
        {opened && <CardDetails card={opened} board={board} state={state} alert={alert} onSave={(change) => void move(opened.id, change)} />}
      </Dialog>
      <Dialog
        open={finishing}
        onClose={() => setFinishing(false)}
        variant="alert"
        title={`Finish sprint ${sprint?.number}?`}
        description="Cards that are not done move to the next sprint. You cannot open the sprint again."
        actions={
          <>
            <Button autoFocus onClick={() => setFinishing(false)}>Keep it open</Button>
            <Button variant="primary" onClick={() => { setFinishing(false); void save({ action: 'finish', sprint: sprint?.number }); }}>Finish the sprint</Button>
          </>
        }
      />
    </>
  );
}

function CardDetails({ card, board, state, alert, onSave }: { card: CardItem; board: Board; state: SessionState; alert: React.ReactNode; onSave: (change: Partial<CardItem>) => void }) {
  const locked = board.sprints.find((s) => s.number === card.sprint)?.state === 'closed';
  const waiting = card.depends_on.filter((d) => board.cards.find((c) => c.id === d)?.status !== 'Done');
  return (
    <Stack>
      {alert}
      {locked && <p className="intake-muted">This sprint is finished, so the card cannot change.</p>}
      {waiting.length > 0 && <Alert tone="warning" title={`Waits for ${waiting.join(', ')}`} />}
      <SelectField label="Status" disabled={locked} value={card.status} onChange={(e) => onSave({ status: e.target.value })}>
        {board.statuses.map((s) => <option key={s}>{s}</option>)}
      </SelectField>
      <SelectField label="Sprint" disabled={locked} value={card.sprint ?? ''} onChange={(e) => onSave({ sprint: e.target.value ? Number(e.target.value) : null })}>
        <option value="">Backlog: not in a sprint</option>
        {board.sprints.filter((s) => s.state !== 'closed' || s.number === card.sprint).map((s) => <option key={s.number} value={s.number}>Sprint {s.number}</option>)}
      </SelectField>
      <SelectField label="Who is doing it" help="To add someone, share the project on the Overview page." disabled={locked} value={card.assignee} onChange={(e) => onSave({ assignee: e.target.value })}>
        <option value="">Nobody yet</option>
        {state.people.map((p) => <option key={p.username} value={p.username}>{p.name}</option>)}
      </SelectField>
      {card.kind === 'issue' && (
        <SelectField label="Points" disabled={locked} value={card.points} onChange={(e) => onSave({ points: Number(e.target.value) })}>
          {[...new Set([0, 1, 2, 3, 5, 8, 13, 21, card.points])].sort((a, b) => a - b).map((n) => <option key={n}>{n}</option>)}
        </SelectField>
      )}
      <p className="intake-muted">{card.stories.length ? `Delivers ${card.stories.join(', ')}` : 'Serves the whole product'}{card.depends_on.length ? ` · Depends on ${card.depends_on.join(', ')}` : ''}</p>
    </Stack>
  );
}

/* ---------------------------------------------------------------- tracking */

function Metrics({ board }: { board: Board }) {
  const m = board.metrics;
  return (
    <AutoGrid>
      <StatCard label="Points done" value={`${m.points_total - m.points_left} of ${m.points_total}`} />
      <StatCard label="Velocity" value={m.velocity ?? 'Not known'}><span className="intake-muted">{m.velocity === null ? 'Finish a sprint to measure it' : 'Points per sprint, average of the last 3'}</span></StatCard>
      <StatCard label="Sprints left" value={m.sprints_left} />
      <StatCard label="Forecast" value={m.on_track === null ? 'Not known' : m.on_track ? 'On track' : 'Behind'} lead={m.on_track === false}>
        <span className="intake-muted">{m.sprints_needed === null ? 'Needs a velocity' : `${m.sprints_needed} more ${m.sprints_needed === 1 ? 'sprint' : 'sprints'} at this speed`}</span>
      </StatCard>
    </AutoGrid>
  );
}

function SprintRecord({ sprint, onSave, busy }: { sprint: Sprint; onSave: (retro: Record<string, string>) => Promise<boolean>; busy: boolean }) {
  const [saved, setSaved] = useState(false);
  return (
    <>
      <Card>
        <CardHead title={`Burndown for sprint ${sprint.number}`} level={3} actions={sprint.committed !== undefined ? <Badge>{sprint.committed} committed{sprint.completed !== undefined ? `, ${sprint.completed} completed` : ''}</Badge> : undefined} />
        <CardBody><Burndown sprint={sprint} /></CardBody>
      </Card>
      {sprint.state !== 'planned' && (
        <Card>
          <CardHead title={`Retrospective for sprint ${sprint.number}`} level={3} />
          <CardBody>
            <form
              onSubmit={async (ev: FormEvent<HTMLFormElement>) => {
                ev.preventDefault();
                setSaved(await onSave(Object.fromEntries(new FormData(ev.currentTarget)) as Record<string, string>));
              }}
            >
              <Stack className="sit-form">
                <TextAreaField label="What went well" name="well" rows={2} defaultValue={sprint.retro?.well} optional />
                <TextAreaField label="What to improve" name="improve" rows={2} defaultValue={sprint.retro?.improve} optional />
                <TextAreaField label="Actions for the next sprint" name="actions" rows={2} defaultValue={sprint.retro?.actions} optional />
                <Cluster><Button type="submit" disabled={busy}>Save the notes</Button><span role="status" className="intake-muted">{saved ? 'Saved to the sprint report.' : ''}</span></Cluster>
              </Stack>
            </form>
          </CardBody>
        </Card>
      )}
    </>
  );
}

/** The burndown of each sprint, from what is closed in DevOps. */
function LiveSprints({ sprints }: { sprints: LiveSprint[] }) {
  const pick = sprints.find((s) => s.state === 'active') ?? sprints.find((s) => s.state === 'planned') ?? sprints[sprints.length - 1];
  const [n, setN] = useState(pick ? String(pick.number) : '');
  const sprint = sprints.find((s) => String(s.number) === n);
  if (!sprints.length) return null;
  return (
    <Card>
      <CardHead title="Burndown" level={3} actions={sprint ? <Badge>{sprint.committed} points, {sprint.completed} closed</Badge> : undefined} />
      <CardBody>
        <Stack>
          <SelectField label="Sprint" value={n} onChange={(e) => setN(e.target.value)}>
            {sprints.map((s) => <option key={s.number} value={s.number}>{`Sprint ${s.number}: ${day(s.start)} to ${day(s.end)}${s.state === 'active' ? ' (current)' : s.state === 'closed' ? ' (ended)' : ''}`}</option>)}
          </SelectField>
          {sprint && <p><strong>Goal:</strong> {sprint.goal || 'not set'}</p>}
          {sprint && <Burndown sprint={sprint} />}
          {sprints.some((s) => s.state === 'closed') && <Table label="Velocity" rows={sprints.filter((s) => s.state === 'closed')} getRowId={(s) => String(s.number)}
            columns={[{ key: 'number', header: 'Sprint' }, { key: 'committed', header: 'Planned points', numeric: true }, { key: 'completed', header: 'Closed points', numeric: true }]} />}
        </Stack>
      </CardBody>
    </Card>
  );
}

/** SIT Canvas's LineChart cannot draw a line that stops at today, so the burndown has its own small chart. */
function Burndown({ sprint }: { sprint: Pick<Sprint, 'state' | 'burndown'> }) {
  const [table, setTable] = useState(false);
  const data = sprint.burndown;
  const W = 640, H = 240, L = 40, R = 16, T = 12, B = 28;
  const top = 2 * Math.ceil(Math.max(2, ...data.map((d) => Math.max(d.ideal, d.left ?? 0))) / 2); // even, so the middle label is a whole number
  const x = (i: number) => L + ((W - L - R) * i) / Math.max(1, data.length - 1);
  const y = (v: number) => T + (H - T - B) * (1 - v / top);
  const path = (values: Array<[number, number]>) => values.map(([i, v], n) => `${n ? 'L' : 'M'}${x(i)} ${y(v)}`).join('');
  const real = data.flatMap((d, i): Array<[number, number]> => (d.left === null ? [] : [[i, d.left]]));
  const last = real[real.length - 1];
  const every = Math.ceil(data.length / 8);
  if (sprint.state === 'planned') return <p className="intake-muted">The burndown starts when the sprint starts.</p>;
  return (
    <Stack>
      {table ? (
        <Table label="Burndown" rows={data} getRowId={(d) => d.day} columns={[{ key: 'day', header: 'Day' }, { key: 'left', header: 'Points left', numeric: true, render: (d) => d.left ?? '' }, { key: 'ideal', header: 'Ideal', numeric: true }]} />
      ) : (
        <svg className="intake-burndown" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Burndown: ${last?.[1] ?? 0} points left of ${data[0].ideal}, against an ideal of ${data[last?.[0] ?? 0].ideal}`}>
          {[0, top / 2, top].map((v) => <g key={v}><line className="grid" x1={L} x2={W - R} y1={y(v)} y2={y(v)} /><text x={L - 6} y={y(v) + 4} textAnchor="end">{Math.round(v)}</text></g>)}
          {data.map((d, i) => (i % every === 0 ? <text key={d.day} x={x(i)} y={H - 8} textAnchor={i ? 'middle' : 'start'}>{d.day}</text> : null))}
          <path className="ideal" d={path(data.map((d, i) => [i, d.ideal]))} />
          <path className="left" d={path(real)} />
          {last && <circle className="now" cx={x(last[0])} cy={y(last[1])} r={4} />}
        </svg>
      )}
      <Cluster>
        {!table && <span className="intake-muted">Solid line: points left. Dashed line: ideal.</span>}
        <Button size="sm" onClick={() => setTable(!table)}>{table ? 'Show as a chart' : 'Show as a table'}</Button>
      </Cluster>
    </Stack>
  );
}

export function EpicProgress({ board, state }: { board: Board; state: SessionState }) {
  const rows = (state.outputs?.parsed?.epics ?? []).map((e) => {
    const cards = board.cards.filter((c) => c.epics.includes(e.id));
    return { id: e.id, name: e.name, total: sum(cards), done: sum(cards.filter((c) => c.status === 'Done')) };
  });
  return (
    <Card>
      <CardHead title="Progress by epic" level={3} />
      <CardBody>
        <Stack>
          {rows.map((r) => (
            <div key={r.id}>
              <p>{r.name}: {r.done} of {r.total} points done</p>
              <Progress label={`${r.name}, points done`} value={r.done} max={Math.max(1, r.total)} />
            </div>
          ))}
          <p className="intake-muted">An issue that serves two epics counts in both.</p>
        </Stack>
      </CardBody>
    </Card>
  );
}
