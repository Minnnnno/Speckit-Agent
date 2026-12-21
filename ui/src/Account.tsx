import { useEffect, useState, type FormEvent } from 'react';
import { Alert, Button, Card, CardBody, CardHead, Cluster, PageHeader, Row, RowList, Stack, TextField } from '@sit-canvas/react';
import { api, type Me, type Person } from './api';

const read = (form: HTMLFormElement) => Object.fromEntries(new FormData(form)) as Record<string, string>;

/** Sign in, or make the first account on a new installation. */
export function SignIn({ me, onSignedIn }: { me: Me; onSignedIn: () => void }) {
  const first = me.first_account;
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (ev: FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    const v = read(ev.currentTarget);
    setBusy(true);
    setProblem(null);
    try {
      if (first) await api.firstAccount({ username: v.username, password: v.password, name: v.name, code: v.code ?? '' });
      else await api.signIn({ username: v.username, password: v.password });
      onSignedIn();
    } catch (e) {
      setProblem((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="sit-container intake-page">
      <form onSubmit={submit}>
        <Stack className="sit-form">
          <PageHeader
            title={first ? 'Create the first account' : 'Sign in'}
            lead={first ? 'This account manages the others. These accounts are for this app only, until SIT single sign-on is connected.' : 'Use the account that your administrator made for you.'}
          />
          {problem && <Alert tone="danger" title={problem} />}
          {first && <TextField label="Your name" name="name" autoComplete="name" required />}
          <TextField label="Username" name="username" autoComplete="username" autoCapitalize="none" required />
          <TextField label="Password" name="password" type="password" autoComplete={first ? 'new-password' : 'current-password'} help={first ? 'At least 10 characters. Do not use your SIT password.' : undefined} required />
          {first && me.code_needed && <TextField label="Setup code" name="code" help="It is shown in the window where the app runs." autoComplete="off" required />}
          <Cluster>
            <Button type="submit" variant="primary" disabled={busy}>{first ? 'Create the account' : 'Sign in'}</Button>
          </Cluster>
        </Stack>
      </form>
    </div>
  );
}

/** For the administrator: add people, or give someone a new password. */
export function People() {
  const [people, setPeople] = useState<Person[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  useEffect(() => {
    api.people().then((r) => setPeople(r.people), (e: Error) => setProblem(e.message));
  }, []);

  const save = (reset: boolean) => async (ev: FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    const form = ev.currentTarget;
    const v = read(form);
    setProblem(null);
    setDone(null);
    try {
      setPeople((await api.savePerson({ username: v.username, password: v.password, name: v.name, reset })).people);
      setDone(reset ? `${v.username} has a new password.` : `${v.name} can now sign in. Give them the password in person.`);
      form.reset();
    } catch (e) {
      setProblem((e as Error).message);
    }
  };

  return (
    <div className="sit-container intake-page">
      <Stack>
        <PageHeader title="People" lead="People see only the projects they make, and the ones shared with them." />
        {problem && <Alert tone="danger" title={problem} />}
        {done && <Alert tone="success" title={done} />}
        <Card>
          <CardHead title="Accounts" />
          <RowList plain>{people.map((p) => <Row key={p.username} title={p.name} meta={`${p.username}${p.admin ? ' · administrator' : ''}`} />)}</RowList>
        </Card>
        <Card>
          <CardHead title="Add a person" />
          <CardBody>
            <form onSubmit={save(false)}>
              <Stack className="sit-form">
                <TextField label="Name" name="name" required />
                <TextField label="Username" name="username" autoCapitalize="none" autoComplete="off" required />
                <TextField label="First password" name="password" type="password" help="At least 10 characters." autoComplete="new-password" required />
                <Cluster><Button type="submit" variant="primary">Add the person</Button></Cluster>
              </Stack>
            </form>
          </CardBody>
        </Card>
        <Card>
          <CardHead title="Reset a password" />
          <CardBody>
            <form onSubmit={save(true)}>
              <Stack className="sit-form">
                <TextField label="Username" name="username" autoCapitalize="none" autoComplete="off" help="You can use this for your own account too. The person is signed out everywhere." required />
                <TextField label="New password" name="password" type="password" autoComplete="new-password" required />
                <Cluster><Button type="submit">Reset the password</Button></Cluster>
              </Stack>
            </form>
          </CardBody>
        </Card>
      </Stack>
    </div>
  );
}
