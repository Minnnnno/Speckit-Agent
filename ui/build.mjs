// Bundles the UI with the esbuild, React and SIT Canvas source that already live in the SIT Canvas repo,
// so this app installs nothing of its own. Set SIT_CANVAS to point at another checkout.
import { createRequire } from 'node:module';
import { copyFileSync, mkdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const canvas = resolve(process.env.SIT_CANVAS ?? 'C:/Work/SIT-Canvas');
const require = createRequire(join(canvas, 'package.json'));
const esbuild = require('esbuild');
const dist = join(here, 'dist');
mkdirSync(dist, { recursive: true });

await esbuild.build({
  entryPoints: [join(here, 'src', 'main.tsx')],
  outfile: join(dist, 'app.js'),
  bundle: true,
  format: 'esm',
  target: 'es2020',
  jsx: 'automatic',
  minify: true,
  sourcemap: true,
  alias: { '@sit-canvas/react': join(canvas, 'react', 'src', 'index.ts') },
  nodePaths: [join(canvas, 'node_modules')],
  define: { 'process.env.NODE_ENV': '"production"' },
  logLevel: 'info',
});

copyFileSync(join(canvas, 'react', 'dist', 'sit-canvas.css'), join(dist, 'sit-canvas.css'));
copyFileSync(join(canvas, 'assets', 'sit-logo.png'), join(dist, 'logo.png'));
copyFileSync(join(canvas, 'assets', 'banner', 'staff.jpg'), join(dist, 'banner.jpg'));
copyFileSync(join(here, 'src', 'app.css'), join(dist, 'app.css'));
for (const f of ['index.html', 'api-docs.html', 'api-docs.js']) copyFileSync(join(here, f), join(dist, f));
for (const f of ['swagger-ui.css', 'swagger-ui-bundle.js']) copyFileSync(join(here, 'vendor', 'swagger-ui', f), join(dist, f));
copyFileSync(join(here, 'vendor', 'echarts', 'echarts.min.js'), join(dist, 'echarts.min.js'));
console.log('UI built in', dist);
