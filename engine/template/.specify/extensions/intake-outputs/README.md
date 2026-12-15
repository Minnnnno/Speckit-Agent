# intake-outputs (local Spec Kit extension)

Adds one command, `/speckit-intake-outputs-generate`. It reads the current feature's `spec.md`, plus any files in `input-docs/`, and writes these files to `specs/<feature>/intake/`:

- `requirements.json`: the source of truth. Its schema is `speckit-intake/requirements@1`.
- `requirements.md`: a fixed layout that a computer reads, with the JSON embedded.
- `user-stories.md`: for business users.
- `technical-stories.md`: for the delivery team, traced back to requirement IDs.

Install it into a Spec Kit project:

```
specify extension add --dev <path-to>/extensions/intake-outputs
```

`setup.ps1` installs it into `engine/template` for you.
