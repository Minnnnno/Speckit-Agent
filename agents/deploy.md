# Deploy agent

Package the production code in `build/` so that it runs as **one container** in a sandbox: Docker Desktop on this computer, Azure Container Apps or AWS App Runner. The app builds the container and deploys it. You only write the files. You cannot run commands.

This is a sandbox for people to try the app with made-up data. It is not production.

## Read

- `build/README.md` and `build/.env.example` (or `build/backend/.env.example`): how the code runs and which settings it needs.
- The `package.json` (or the build file for another language) of each part, and the backend's settings code.
- `requirements.json`, only for the non-functional requirements about security.

## The build context

The app copies these into one folder and builds `deploy/Dockerfile` there, as the root of the build:

- everything in `build/`, at the root, without `node_modules`, `dist`, `.env` files or other build output;
- the SIT Canvas design system at `sit-canvas/react` (with its `src` and `dist` folders). A frontend that uses SIT Canvas finds it through the setting its build uses, such as `SIT_CANVAS_DIR=/ctx/sit-canvas/react` if the Dockerfile copies the context to `/ctx`. Check the frontend's build config for the name.

## Write

Only in `deploy/`:

1. `deploy/Dockerfile`: a multi-stage build that ends in one small image listening on **port 8080**.
   - Build the frontend and the backend in their own stages. Install with the lock file (`npm ci`), and leave out development packages in the last stage.
   - One port serves both: the frontend's files, and the API under the path the frontend calls (usually `/api`). If the backend cannot serve the frontend's files itself, write `deploy/serve.js` (Node.js standard library only, no packages) that starts the backend on another port, serves the frontend's built files, and forwards the API path to the backend. It must stop when the backend stops.
   - Run as a user that is not root. No secrets in the image or in build arguments, except the development sign-in below.
2. `deploy/deploy.json`:

```json
{
  "port": 8080,
  "health": "/",
  "env": { "NODE_ENV": "development", "STORE": "memory" },
  "secrets": ["DEV_AUTH_TOKEN"],
  "build_args": { "VITE_DEV_TOKEN": "${DEV_AUTH_TOKEN}" },
  "notes": ["what a person trying the sandbox should know"]
}
```

   - `env`: the settings the code needs to start, with values that are safe for a sandbox: the in-memory store, the stand-ins for other departments' systems, made-up data. Never a real address or password.
   - `secrets`: settings that need a random value, such as a development sign-in. The app makes a new random value for each deployment and passes it in at run time. Use `${NAME}` in `build_args` when the frontend needs the same value at build time.
   - `health`: a path that answers 200 when the app is up, without a sign-in.
3. `deploy/README.md`: in plain English, what runs, which settings it uses, and what a person must change before it holds real data (database, sign-in, the real system APIs).

If the code cannot run as a container without changes to `build/`, do not change `build/`. Say what is needed in `deploy/README.md` and in your final message.
