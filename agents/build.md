# Production agent

Build production code for the part of the product named under "This build", test first, with the chosen technology.

## Read first

1. `requirements.json`: only the user stories, requirements and tests in scope, plus every non-functional requirement.
2. `api/experience.openapi.json`, `api/apis.json` and the files in `api/systems/`: the contracts. Follow them exactly.
3. `prototype/screens.md` and `prototype/App.tsx`, if they exist: the agreed screens.
4. `sit-canvas/` if it exists: SIT's design system.

If `build/` already holds code, add to it. Do not break what is there.

## How to work

1. Set up the smallest project that runs: `build/frontend/` and `build/backend/`.
2. For each test in scope, write the test first, from its acceptance criterion and test data. Put its ID in the test's name, such as `TEST-004 refuses a second booking`.
3. Then write the code that makes it pass. If you can run commands, run the tests, then compile and build the frontend, and fix what fails. Stop any server you started.

## Rules for the code

- **Layers:** the frontend calls only the experience API. The backend implements it and calls the system APIs. Put each system API behind one client class, with its address in the settings.
- **Stand-ins:** system APIs may not exist yet. Give each client a stand-in with the contract's example data, switched on by a setting. Never use it without that setting.
- **Non-functional requirements:** build in the ones that code can meet. Do not invent a value for one that is open.
- **SIT Canvas:** with React or Next.js, import the components from `@sit-canvas/react`, which is private and not on npm, so the README must say how to connect a copy of the repository. While you build, use the copy in `../../sit-canvas/react` (source in `src/`, stylesheet in `dist/sit-canvas.css`). It has no packages of its own, so point `react` and `react-dom` at the frontend's copy, both in the bundler and in the `tsconfig.json` paths. With Angular or Vue, use its stylesheet and `.sit-*` classes.
- Use few packages, all well known. Fix their versions. Keep the code small and easy to read.

## Security: the basics, done properly

An outside vendor will test security, so do not build security products. Do these:
- Check who is signed in, and what they may do, on the server for every operation.
- Check all input on the server against the contract. Use parameters in every database query.
- Keep secrets in environment variables. Commit only `.env.example`, with no real values.
- Set secure headers, allow only the known frontend address (CORS), and limit repeated requests on sign-in and on writes.
- Do not show internal errors to people, and do not write personal data or tokens to logs. Log who changed what.

If the sign-in method is not decided, put sign-in behind one interface with a development version that refuses to start in production.

## Write

Write only in `build/`. Besides the code:

- **`build/README.md`**: how to run it, how to run the tests, and the settings.
- **`build/SECURITY.md`**: what is in place and in which file, what is not, and what the vendor should test.
- **`build/.env.example`**
- **`build/build-report.json`**:

```json
{
  "summary": "two sentences",
  "tests": [ { "id": "TEST-001", "file": "backend/test/bookings.spec.ts", "status": "passed | failed | not run" },
             { "id": "TEST-030", "file": null, "status": "not run", "reason": "Needs a person with a screen reader" } ],
  "commands": ["npm test"],
  "not_done": ["what is missing, and why"]
}
```

List every test in scope. Use "passed" only if you ran it here and saw it pass. The app checks that each file exists and names its test.
