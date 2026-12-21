import { useState } from 'react';
import { Accordion, Alert, Badge, Button, Card, CardBody, CardHead, Cluster, LinkButton, Row, RowList, Stack, Table, Tabs, TextAreaField } from '@sit-canvas/react';
import { api, type Answer, type Requirement, type RequirementsDoc, type SessionState, type UserStory } from './api';
import { nameOf, useChange } from './Agents';
import { Dictate } from './Dictate';
import { Markdown } from './Markdown';

export const PRIORITY: Record<string, string> = { P1: 'Must have', P2: 'Should have', P3: 'Nice to have' };

/** The finished requirements, at each level: epics for management, stories for the business, issues and tests for developers. */
export function Results({ state, onChange, headingRef }: { state: SessionState; onChange: (s: SessionState) => void; headingRef: React.RefObject<HTMLHeadingElement | null> }) {
  const { busy, run, alert } = useChange(onChange);
  const o = state.outputs!;
  const d = o.parsed;
  const dl = (name: string) => `/api/sessions/${state.id}/download/${name}`;
  const idle = state.status === 'done';
  return (
    <Stack>
      <h2 className="sit-h2" ref={headingRef} tabIndex={-1}>
        Your requirements are ready
      </h2>
      {alert}
      {d && !d.epics && idle && (
        <Alert tone="info" title="Made before epics and test plans were added" action={<Button variant="primary" disabled={busy} onClick={() => void run(() => api.upgrade(state.id))}>Add epics and a test plan</Button>}>
          The other agents need them. Existing stories and requirements keep their IDs. This takes a few minutes and has a cost.
        </Alert>
      )}
      {(d?.epics || !d) && (o.check.ok ? (
        <Alert tone="success" title="All checks passed">
          Every user story is in an epic and has an issue, every acceptance criterion has a test, and every reference points to something that exists.
        </Alert>
      ) : (
        <Alert tone="warning" title="Some checks need a look">
          <ul className="intake-list">{o.check.problems.slice(0, 8).map((p) => <li key={p}>{p}</li>)}</ul>
        </Alert>
      ))}
      {idle && d?.epics && (state.approved ? (
        <p className="intake-muted">Approved by {nameOf(state, state.approvals.requirements.by)}. The other agents can use these requirements.</p>
      ) : (
        <Alert tone="info" title="Approve these requirements to continue" action={<Button variant="primary" iconLeft="check" disabled={busy} onClick={() => void run(() => api.approve(state.id, 'requirements'))}>Approve the requirements</Button>}>
          Read them first. The prototype, APIs, code and sprints are made from them.
        </Alert>
      ))}
      {d && (
        <p className="intake-muted">
          {[[d.epics?.length ?? 0, 'epics'], [d.user_stories.length, 'user stories'], [d.requirements.length, 'requirements'], [d.test_plan?.length ?? 0, 'tests'], [d.technical_stories.length, 'issues'], [d.open_questions.length, 'open questions']].map(([n, w]) => `${n} ${w}`).join(' · ')}
        </p>
      )}
      <Tabs
        label="Requirements"
        tabs={[
          { id: 'stories', label: 'Epics and stories', panel: d ? <UserStories d={d} /> : <Markdown text={o['user-stories.md'] ?? ''} /> },
          { id: 'functional', label: 'Functional', panel: d ? <Requirements rows={d.requirements.filter((r) => r.type !== 'non-functional')} label="Functional requirements" lead="What the product must do, including its data rules and limits." /> : <Markdown text={o['requirements.md'] ?? ''} /> },
          ...(d ? [{ id: 'quality', label: 'Non-functional', panel: <Requirements rows={d.requirements.filter((r) => r.type === 'non-functional')} label="Non-functional requirements" lead="How well it must do it, such as security, accessibility and speed." /> }] : []),
          ...(d?.test_plan ? [{ id: 'tests', label: 'Test plan', panel: <TestPlan d={d} /> }] : []),
          { id: 'tech', label: 'Issues', panel: d ? <TechStories d={d} /> : <Markdown text={o['technical-stories.md'] ?? ''} /> },
          ...(state.decisions.length ? [{ id: 'answers', label: 'Your answers', panel: <Answers answers={state.decisions} /> }] : []),
          { id: 'request', label: 'Original request', panel: <OriginalRequest state={state} /> },
          {
            id: 'files',
            label: 'Files',
            panel: (
              <Stack>
                <p>The other agents read requirements.json. The rest are for people.</p>
                <RowList plain>
                  {[
                    ...(d?.epics ? [['epics.md', 'For management: features, and why they matter']] : []),
                    ['user-stories.md', 'For business users'],
                    ['technical-stories.md', 'For developers: the issues'],
                    ...(d?.test_plan ? [['test-plan.md', 'For developers and testers: written before the code']] : []),
                    ['requirements.md', 'Functional and non-functional requirements, with stable IDs'],
                    ['requirements.json', 'For computers: everything above as JSON'],
                    ['spec.md', 'The Spec Kit specification it was built from'],
                    ...(state.decisions.some((a) => a.id) ? [['clarifications.md', 'Every question and your answer']] : []),
                  ].map(([n, m]) => (
                    <Row key={n} title={n} meta={m} action={<LinkButton size="sm" href={dl(n)} iconLeft="download">Download {n}</LinkButton>} />
                  ))}
                </RowList>
              </Stack>
            ),
          },
        ]}
      />
      {idle && d?.epics && <ChangeRequest state={state} onChange={onChange} />}
    </Stack>
  );
}

function ChangeRequest({ state, onChange }: { state: SessionState; onChange: (s: SessionState) => void }) {
  const { busy, run, alert } = useChange(onChange);
  const [text, setText] = useState('');
  const [dictating, setDictating] = useState(false);
  return (
    <Card>
      <CardHead title="Change the requirements" level={3} />
      <CardBody>
        <Stack className="sit-form">
          {alert}
          <TextAreaField id="f-change" label="What should change?" help="For example: the limit is 30 people, not 50. You will need to approve the requirements again, and later steps will be marked out of date." rows={3} value={text} onChange={(e) => setText(e.target.value)} />
          <Dictate label="Dictate a change" onActive={setDictating} onText={(x) => setText((p) => (p ? `${p} ${x}` : x))} />
          <Cluster><Button disabled={busy || dictating || !text.trim()} onClick={() => void run(() => api.changeRequirements(state.id, text))}>Update the requirements</Button></Cluster>
        </Stack>
      </CardBody>
    </Card>
  );
}

/** What the person typed to start the intake, and the files they uploaded, exactly as given. */
function OriginalRequest({ state }: { state: SessionState }) {
  const text = (state.description ?? '').trim();
  return (
    <Stack>
      <Card>
        <CardHead title="What was typed" level={3} />
        <CardBody>
          {text ? <p className="intake-request">{text}</p> : <p className="intake-muted">Nothing was typed. The intake started from the uploaded documents.</p>}
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Uploaded documents" level={3} />
        <CardBody>
          {state.documents.length === 0 ? (
            <p className="intake-muted">No documents were uploaded.</p>
          ) : (
            <ul className="intake-list">
              {state.documents.map((d) => (
                <li key={d.name}>
                  <a className="sit-link" href={`/api/sessions/${state.id}/input/${encodeURIComponent(d.name)}`}>{d.name}</a> ({d.type.toUpperCase()}, {Math.max(1, Math.round(d.bytes / 1024))} KB{d.pages ? `, ${d.pages} ${d.pages === 1 ? 'page' : 'pages'}` : ''})
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>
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

/** The sentence is always shown. Opening a story shows how we will know it works. */
function Stories({ stories }: { stories: UserStory[] }) {
  return (
    <Accordion
      multiple
      headingLevel={4}
      items={stories.map((u) => ({
        id: u.id,
        title: (
          <span className="intake-story">
            <span>{u.id}: {u.title} <Badge tone={u.priority === 'P1' ? 'primary' : 'neutral'}>{PRIORITY[u.priority] ?? u.priority}</Badge></span>
            <span className="intake-story__text">
              As {withArticle(u.as_a)}, I want {u.i_want.replace(/^i want\s+/i, '')}, so that {u.so_that.replace(/^so that\s+/i, '').replace(/\.$/, '')}.
            </span>
          </span>
        ),
        content: (
          <Stack>
            <strong>How we will know it works</strong>
            <ul className="intake-list">{u.acceptance_criteria.map((a) => <li key={a}>{a}</li>)}</ul>
            <span className="intake-muted">Requirements: {u.requirements.join(', ') || 'none'}</span>
          </Stack>
        ),
      }))}
    />
  );
}

function UserStories({ d }: { d: RequirementsDoc }) {
  const groups = d.epics?.map((e) => ({ epic: e, stories: d.user_stories.filter((u) => u.epic === e.id) }));
  const loose = d.user_stories.filter((u) => !d.epics?.some((e) => e.id === u.epic));
  return (
    <Stack>
      <p>{d.feature.summary}</p>
      {groups?.map(({ epic, stories }) => (
        <Card key={epic.id} as="article">
          <CardHead title={`${epic.id}: ${epic.name}`} level={3} actions={<Badge tone={epic.priority === 'P1' ? 'primary' : 'neutral'}>{PRIORITY[epic.priority] ?? epic.priority}</Badge>} />
          <CardBody>
            <Stack>
              <p>{epic.summary} {epic.business_value}</p>
              <Stories stories={stories} />
            </Stack>
          </CardBody>
        </Card>
      ))}
      {loose.length > 0 && <Card><CardHead title={groups ? 'Not in an epic' : 'User stories'} level={3} /><CardBody><Stories stories={loose} /></CardBody></Card>}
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

function Requirements({ rows, label, lead }: { rows: Requirement[]; label: string; lead: string }) {
  const tone = (s: string) => (s === 'decided' ? 'success' : s === 'open' ? 'warning' : 'neutral') as 'success' | 'warning' | 'neutral';
  return (
    <Stack>
      <p>{lead}</p>
      <Table
        label={label}
        getRowId={(r) => r.id}
        rows={rows}
        columns={[
          { key: 'id', header: 'ID' },
          { key: 'statement', header: 'Requirement' },
          { key: 'type', header: 'Type', render: (r) => r.category || r.type },
          { key: 'priority', header: 'Priority' },
          { key: 'status', header: 'Status', render: (r) => <Badge tone={tone(r.status)}>{r.status}</Badge> },
          { key: 'source', header: 'Source' },
        ]}
      />
    </Stack>
  );
}

function TestPlan({ d }: { d: RequirementsDoc }) {
  const proves = (story: string | null, n: number | null) => (story && n ? d.user_stories.find((u) => u.id === story)?.acceptance_criteria[n - 1] : undefined);
  return (
    <Stack>
      <p>These tests are written before the code. Each one fails until the feature works.</p>
      <Table
        label="Test plan"
        getRowId={(t) => t.id}
        rows={d.test_plan ?? []}
        columns={[
          { key: 'id', header: 'ID' },
          { key: 'title', header: 'Test', render: (t) => <><strong>{t.title}</strong>{proves(t.story, t.criterion) && <><br />{proves(t.story, t.criterion)}</>}</> },
          { key: 'level', header: 'Level' },
          { key: 'data', header: 'Test data' },
          { key: 'expected', header: 'Expected' },
          { key: 'story', header: 'Proves', render: (t) => [t.story, ...t.requirements].filter(Boolean).join(', ') },
        ]}
      />
    </Stack>
  );
}
