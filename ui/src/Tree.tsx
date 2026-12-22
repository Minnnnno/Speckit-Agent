import { useEffect, useMemo, useRef, useState } from 'react';
import { Button, Cluster, Spinner, Stack } from '@sit-canvas/react';

export type TreeStatus = 'done' | 'progress' | 'todo' | 'none';
export interface TreeNode {
  id: string;
  /** The title in the box. */
  name: string;
  /** A second line in the box, such as "FR" or "3 of 4 stories done". */
  sub?: string;
  /** The full text, shown on hover and in the list. */
  detail?: string;
  status?: TreeStatus;
  /** The top of the diagram is drawn in the brand colour. */
  root?: boolean;
  children?: TreeNode[];
}

export const STATUS_TEXT: Record<TreeStatus, string> = { done: 'done', progress: 'in progress', todo: 'not started', none: 'no work planned' };
// A light fill and a strong edge for each status: the text stays dark and readable, and the edge carries the colour.
const FILL: Record<TreeStatus, string> = { done: '#e3f4e6', progress: '#fff3cd', todo: '#f1f2f4', none: '#fde2e1' };
const EDGE: Record<TreeStatus, string> = { done: '#2e8540', progress: '#c48a00', todo: '#8a8f98', none: '#c62828' };
const BRAND = '#d6001c';
const BOX = { w: 230, h: 50, gapX: 70, gapY: 14 };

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

const short = (t: string, n: number) => (t.length > n ? `${t.slice(0, n - 1)}…` : t);
const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);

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

function visibleDepth(node: TreeNode, open: Set<string>): number {
  if (!node.children?.length || !open.has(node.id)) return 1;
  return 1 + Math.max(...node.children.map((c) => visibleDepth(c, open)));
}

function visibleLeaves(node: TreeNode, open: Set<string>): number {
  if (!node.children?.length || !open.has(node.id)) return 1;
  return node.children.reduce((n, c) => n + visibleLeaves(c, open), 0);
}

function toECharts(node: TreeNode, open: Set<string>): Record<string, unknown> {
  const kids = node.children ?? [];
  const closed = kids.length > 0 && !open.has(node.id);
  const status = node.status ?? 'todo';
  const marker = kids.length ? (closed ? ` ▸ ${kids.length}` : ' ▾') : '';
  const fill = node.root ? BRAND : FILL[status];
  const edge = node.root ? BRAND : EDGE[status];
  return {
    id: node.id,
    name: node.name,
    value: `{t|${esc(short(node.name, 30))}}\n{s|${esc(short(node.sub ?? '', 28))}${marker}}`,
    detail: node.detail ?? node.name,
    status: node.root ? undefined : node.status,
    collapsed: closed,
    // The box is the label, drawn as a card; the symbol under it is invisible but takes the clicks.
    symbol: 'rect',
    symbolSize: [BOX.w, BOX.h],
    itemStyle: { color: 'rgba(0,0,0,0)', borderWidth: 0 },
    label: {
      backgroundColor: fill,
      borderColor: edge,
      borderWidth: closed ? 2.5 : 1.5,
      borderRadius: 8,
      shadowColor: 'rgba(0,0,0,0.14)',
      shadowBlur: closed ? 6 : 2,
      shadowOffsetY: closed ? 3 : 1,
      rich: node.root ? { t: { color: '#fff' }, s: { color: '#ffe4e6' } } : undefined,
    },
    children: kids.map((c) => toECharts(c, open)),
  };
}

function List({ node }: { node: TreeNode }) {
  return (
    <li>
      {node.detail ?? node.name}
      {node.status && !node.root && <span className="intake-muted"> ({STATUS_TEXT[node.status]})</span>}
      {node.children?.length ? <ul>{node.children.map((c) => <List key={c.id} node={c} />)}</ul> : null}
    </li>
  );
}

/** A diagram of boxes: click a box to open or close what is inside it, drag to move, scroll or pinch to zoom. */
export function Tree({ root, label, depth = 1 }: { root: TreeNode; label: string; depth?: number }) {
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<ECharts | null>(null);
  const [open, setOpen] = useState(() => openTo(root, depth));
  const [problem, setProblem] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [list, setList] = useState(false);
  const [view, setView] = useState(0);
  const levels = visibleDepth(root, open);
  const height = Math.min(Math.max(visibleLeaves(root, open) * (BOX.h + BOX.gapY) + 40, 220), 4000);
  const width = levels * (BOX.w + BOX.gapX) + 40; // wider than the page scrolls sideways
  const toggle = useRef<(id: string) => void>(() => undefined);
  toggle.current = (id) => setOpen((o) => { const n = new Set(o); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  // Start again from the top when the data changes shape (another project, or new items).
  const shape = useMemo(() => JSON.stringify([...allIds(root)].sort()), [root]);
  const content = JSON.stringify(root);
  useEffect(() => setOpen(openTo(root, depth)), [shape]); // eslint-disable-line react-hooks/exhaustive-deps

  // When a box opens a new level, scroll across so its contents are in view.
  const lastLevels = useRef(levels);
  useEffect(() => {
    const frame = box.current?.parentElement;
    if (frame && levels > lastLevels.current) window.setTimeout(() => frame.scrollTo({ left: frame.scrollWidth, behavior: 'smooth' }), 350);
    lastLevels.current = levels;
  }, [levels]);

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
    chart.current.resize();
    chart.current.setOption({
      tooltip: {
        trigger: 'item',
        confine: true,
        formatter: (p: { data: { detail: string; status?: TreeStatus } }) =>
          `<div style="max-width:24rem;white-space:normal">${esc(p.data.detail)}${p.data.status ? `<br/><b>${STATUS_TEXT[p.data.status]}</b>` : ''}</div>`,
      },
      series: [{
        type: 'tree',
        data: [toECharts(root, open)],
        orient: 'LR',
        top: BOX.h / 2 + 10, bottom: BOX.h / 2 + 10, left: BOX.w / 2 + 10, right: BOX.w / 2 + 10,
        edgeShape: 'polyline',
        edgeForkPosition: '50%',
        expandAndCollapse: false, // branches open and close here, so the diagram can grow to fit
        roam: true,
        animationDuration: 250, animationDurationUpdate: 300,
        lineStyle: { color: '#a9aeb6', width: 1.5 },
        label: {
          show: true,
          position: 'inside',
          width: BOX.w - 24,
          height: BOX.h - 14,
          padding: [7, 12],
          align: 'center',
          verticalAlign: 'middle',
          formatter: (p: { value: string }) => p.value,
          rich: {
            t: { fontSize: 12, fontWeight: 600, color: '#1d1f23', lineHeight: 18, align: 'center', width: BOX.w - 24 },
            s: { fontSize: 11, color: '#4a4f57', lineHeight: 16, align: 'center', width: BOX.w - 24 },
          },
        },
        leaves: { label: { position: 'inside' } },
        emphasis: { disabled: true },
      }],
    }, true);
  }, [ready, content, open, height, width, view]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Stack>
      <div className="intake-legend" aria-hidden="true">
        {(Object.keys(STATUS_TEXT) as TreeStatus[]).map((s) => (
          <span key={s}><i style={{ background: FILL[s], borderColor: EDGE[s] }} />{STATUS_TEXT[s]}</span>
        ))}
        <span>▸ click to open</span>
      </div>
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
      <p className="intake-muted">Click a box to open or close it. Drag to move, scroll to zoom. Hover for the full text.</p>
      {list && <ul className="intake-tree-list"><List node={root} /></ul>}
    </Stack>
  );
}
