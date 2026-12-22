import { useEffect, useMemo, useRef, useState } from 'react';
import { Button, Cluster, Spinner, Stack } from '@sit-canvas/react';

export type TreeStatus = 'done' | 'progress' | 'todo' | 'none';
export interface TreeNode {
  id: string;
  /** Short text on the diagram. */
  name: string;
  /** The full text, shown on hover and in the list. */
  detail?: string;
  status?: TreeStatus;
  children?: TreeNode[];
}

export const STATUS_TEXT: Record<TreeStatus, string> = { done: 'done', progress: 'in progress', todo: 'not started', none: 'no work planned' };
// Colours that read on light and dark backgrounds, and differ in lightness as well as hue.
const COLOUR: Record<TreeStatus, string> = { done: '#2e8540', progress: '#d29b00', todo: '#8a8f98', none: '#c62828' };

interface ECharts {
  setOption: (option: unknown, notMerge?: boolean) => void;
  on: (event: string, handler: (p: { data?: { id?: string } }) => void) => void;
  resize: () => void;
  dispose: () => void;
}
declare global {
  interface Window { echarts?: { init: (el: HTMLElement, theme?: string | null, opts?: Record<string, unknown>) => ECharts } }
}

let loading: Promise<NonNullable<Window['echarts']>> | null = null;
/** ECharts is large, so it loads only when a diagram is shown. The app serves it; no other website is used. */
function loadECharts() {
  loading ??= new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = '/echarts.min.js';
    s.onload = () => resolve(window.echarts!);
    s.onerror = () => { loading = null; reject(new Error('The diagram library did not load.')); };
    document.head.appendChild(s);
  });
  return loading;
}

const short = (t: string, n = 34) => (t.length > n ? `${t.slice(0, n - 1)}…` : t);

/** The ids of nodes open to a depth: the root and the level below it, to start with. */
function openTo(node: TreeNode, depth: number, out = new Set<string>()): Set<string> {
  if (depth > 0 && node.children?.length) {
    out.add(node.id);
    node.children.forEach((c) => openTo(c, depth - 1, out));
  }
  return out;
}

function allIds(node: TreeNode, out = new Set<string>()): Set<string> {
  if (node.children?.length) {
    out.add(node.id);
    node.children.forEach((c) => allIds(c, out));
  }
  return out;
}

/** How many levels are open, so each gets room for its labels. */
function visibleDepth(node: TreeNode, open: Set<string>): number {
  if (!node.children?.length || !open.has(node.id)) return 1;
  return 1 + Math.max(...node.children.map((c) => visibleDepth(c, open)));
}

/** How many rows the open tree needs, so the diagram grows instead of squeezing. */
function visibleLeaves(node: TreeNode, open: Set<string>): number {
  if (!node.children?.length || !open.has(node.id)) return 1;
  return node.children.reduce((n, c) => n + visibleLeaves(c, open), 0);
}

function toECharts(node: TreeNode, open: Set<string>): Record<string, unknown> {
  const kids = node.children ?? [];
  const colour = COLOUR[node.status ?? 'todo'];
  return {
    id: node.id,
    name: short(node.name) + (kids.length && !open.has(node.id) ? `  (+${kids.length})` : ''),
    detail: node.detail ?? node.name,
    status: node.status,
    collapsed: kids.length > 0 && !open.has(node.id),
    itemStyle: { color: kids.length && !open.has(node.id) ? colour : '#fff', borderColor: colour, borderWidth: 2 },
    children: kids.map((c) => toECharts(c, open)),
  };
}

function List({ node }: { node: TreeNode }) {
  return (
    <li>
      {node.detail ?? node.name}
      {node.status && <span className="intake-muted"> ({STATUS_TEXT[node.status]})</span>}
      {node.children?.length ? <ul>{node.children.map((c) => <List key={c.id} node={c} />)}</ul> : null}
    </li>
  );
}

/** A tree diagram: click a dot to open or close its branch, drag to move, scroll or pinch to zoom. */
export function Tree({ root, label, depth = 1 }: { root: TreeNode; label: string; depth?: number }) {
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<ECharts | null>(null);
  const [open, setOpen] = useState(() => openTo(root, depth));
  const [problem, setProblem] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [list, setList] = useState(false);
  const [view, setView] = useState(0);
  const rows = visibleLeaves(root, open);
  const height = Math.min(Math.max(rows * 30 + 40, 260), 2400);
  const width = visibleDepth(root, open) * 230 + 320; // wider than the page scrolls sideways
  const toggle = useRef<(id: string) => void>(() => undefined);
  toggle.current = (id) => setOpen((o) => { const n = new Set(o); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  // Start again from the top when the data changes shape (another project, or new items).
  const shape = useMemo(() => JSON.stringify([...allIds(root)].sort()), [root]);
  const content = JSON.stringify(root);
  useEffect(() => setOpen(openTo(root, depth)), [shape]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let alive = true;
    loadECharts().then((ec) => {
      if (!alive || !box.current) return;
      chart.current = ec.init(box.current, null, { renderer: 'svg' });
      chart.current.on('click', (p) => p.data?.id && toggle.current(p.data.id));
      setReady(true);
    }, (e: Error) => alive && setProblem(e.message));
    const resize = () => chart.current?.resize();
    window.addEventListener('resize', resize);
    return () => { alive = false; window.removeEventListener('resize', resize); chart.current?.dispose(); chart.current = null; };
  }, []);

  useEffect(() => {
    if (!ready || !chart.current) return;
    const text = getComputedStyle(document.body).color || '#1a1a1a';
    const surface = getComputedStyle(box.current!.parentElement!).backgroundColor || '#fff';
    chart.current.resize();
    chart.current.setOption({
      tooltip: {
        trigger: 'item',
        confine: true,
        formatter: (p: { data: { detail: string; status?: TreeStatus } }) => {
          const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);
          return `<div style="max-width:22rem;white-space:normal">${esc(p.data.detail)}${p.data.status ? `<br/><b>${STATUS_TEXT[p.data.status]}</b>` : ''}</div>`;
        },
      },
      series: [{
        type: 'tree',
        data: [toECharts(root, open)],
        orient: 'LR',
        top: 20, bottom: 20, left: 170, right: 250,
        symbol: 'circle', symbolSize: 12,
        expandAndCollapse: false, // we open and close branches ourselves, so the diagram can grow to fit
        roam: true,
        animationDuration: 250, animationDurationUpdate: 300,
        lineStyle: { color: '#b8bcc4', width: 1.2, curveness: 0.5 },
        label: { position: 'left', verticalAlign: 'middle', align: 'right', fontSize: 12, color: text, backgroundColor: surface, padding: [2, 4], borderRadius: 4 },
        leaves: { label: { position: 'right', verticalAlign: 'middle', align: 'left' } },
        emphasis: { focus: 'descendant' },
      }],
    }, true);
  }, [ready, content, open, height, view]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Stack>
      {problem ? <p className="intake-muted">The diagram could not be drawn: {problem}</p> : (
        <>
          {!ready && <Spinner label="Drawing the diagram" showLabel />}
          <div className="intake-tree">
            <div ref={box} style={{ height, minWidth: width }} role="img" aria-label={`${label}. Use "Show as a list" to read it.`} />
          </div>
        </>
      )}
      <Cluster>
        <Button size="sm" onClick={() => setOpen(allIds(root))}>Open all</Button>
        <Button size="sm" onClick={() => setOpen(openTo(root, depth))}>Close all</Button>
        <Button size="sm" onClick={() => setView((v) => v + 1)}>Reset the view</Button>
        <Button size="sm" onClick={() => setList(!list)}>{list ? 'Hide the list' : 'Show as a list'}</Button>
      </Cluster>
      <p className="intake-muted">Click a dot to open or close it. A filled dot has more inside. Drag to move, scroll to zoom. Hover for the full text.</p>
      {list && <ul className="intake-tree-list"><List node={root} /></ul>}
    </Stack>
  );
}
