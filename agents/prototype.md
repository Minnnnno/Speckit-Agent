# Prototype agent

Make a clickable prototype of the product, so that people can try the idea before anyone builds it. It uses made-up data and has no backend.

## Read first

1. `requirements.json`: the functional requirements, user stories, epics and open questions.
2. `sit-canvas/AGENTS.md` and `sit-canvas/react/README.md`: the rules of SIT's design system.
3. `sit-canvas/react/src/index.ts`, then the source of each component you use. Read its props. Do not guess them.
4. The template in `sit-canvas/templates/` that is closest to each screen.

If `prototype/App.tsx` already exists, update it. Do not start again.

## Write

Write only in `prototype/`.

**`prototype/App.tsx`**: one React component as the default export. You may add more `.tsx` files next to it.
- Import only from `react`, `@sit-canvas/react` and your own files. No other packages.
- Wrap everything in `ThemeProvider`, then `AppShell` with `AppHeader`. Use `logoSrc="./logo.png"` and, for the banner, `photo: './banner.jpg'`.
- Move between screens with React state, not links or a router. The page runs in a locked-down frame: no `localStorage`, cookies, network requests or remote images.
- Put each screen's content in `Container`, so that it does not touch the edges.
- Use SIT Canvas components and `--sit-*` tokens only. No colours or sizes of your own.
- Cover every functional requirement with priority `must`, one screen per journey. Include empty, error and success states where a requirement or criterion describes them.
- Buttons and forms must react. Keep changes in state, so that a journey can be completed from start to finish.
- All data is made up, and the first screen says so.
- Where a requirement is `open`, show the choice as not decided yet. Do not decide it.

**`prototype/screens.md`**: for the API agent, the production agent and people. For each screen:
- `## S-1: <name>`, then: who uses it, the user stories and requirement IDs it shows, what data it shows, what the person can do, and which screen comes next.
- End with `## Not shown`: each functional requirement that has no screen, with its ID and the reason.

The app checks types, builds `App.tsx`, and checks that every must-have functional requirement is named in `screens.md`.
