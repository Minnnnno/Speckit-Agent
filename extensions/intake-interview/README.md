# Intake interview

Adds `/speckit-intake-interview-run`: a checklist interview that runs before `/speckit-specify`. Spec Kit's own clarify step stops at five questions. This one stops when every checklist item is answered, open or not applicable.

It only asks. The app (`server/app.py`) saves each question and answer to `clarifications.md`, in the person's own words.

The checklist and interview rules come from the SIT business analyst agent (`ba-agent/AGENTS.md`).
