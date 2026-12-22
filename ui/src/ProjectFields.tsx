import { useState } from 'react';
import { TextField } from '@sit-canvas/react';
import type { ProjectSettings } from './api';

/** How long the project and each sprint take. The sprint agent plans from these. */
export function ProjectFields({ project }: { project: ProjectSettings }) {
  const [weeks, setWeeks] = useState(String(project.duration_weeks));
  const [sprint, setSprint] = useState(String(project.sprint_weeks));
  const count = Math.ceil(Number(weeks) / Number(sprint));
  return (
    <>
      <div className="sit-formgrid">
        <TextField label="Project length, in weeks" name="duration_weeks" type="number" min={1} max={104} required value={weeks} onChange={(e) => setWeeks(e.target.value)} />
        <TextField label="Sprint length, in weeks" name="sprint_weeks" type="number" min={1} max={6} required value={sprint} onChange={(e) => setSprint(e.target.value)} />
        <TextField label="First day of sprint 1" name="start_date" type="date" required defaultValue={project.start_date} />
        <TextField label="Team velocity, in points a sprint" name="velocity" type="number" min={1} max={500} defaultValue={project.velocity ?? ''} optional help="If you know it. Once sprints end, the measured velocity is used instead." />
      </div>
      <p className="intake-muted" role="status">{Number.isFinite(count) && count > 0 ? `That makes ${count} ${count === 1 ? 'sprint' : 'sprints'}.` : ''}</p>
    </>
  );
}

export function readProject(form: HTMLFormElement): ProjectSettings {
  const v = new FormData(form);
  const velocity = String(v.get('velocity') ?? '').trim();
  return { duration_weeks: Number(v.get('duration_weeks')), sprint_weeks: Number(v.get('sprint_weeks')), start_date: String(v.get('start_date')), velocity: velocity ? Number(velocity) : null };
}
