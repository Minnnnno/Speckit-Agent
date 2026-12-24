// Bundles a production frontend into plain web pages: node ui/build_package.mjs <build/frontend> <SIT Canvas folder> <out folder>
// Writes index.html, app.js, app.css, the files in public/ and the images the code imports. Runs none of the frontend's own
// code or build settings: esbuild only reads the source. Allows React, SIT Canvas and the frontend's own files, nothing else.
// Prints what is wrong and exits 1 if it cannot.
import { createRequire } from 'node:module';
import { copyFileSync, cpSync, existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';

const frontend = resolve(process.argv[2]);
const canvas = resolve(process.argv[3]);
const out = resolve(process.argv[4]);
const modules = join(canvas, 'node_modules');
const require = createRequire(join(canvas, 'package.json'));
const esbuild = require('esbuild');

const page = existsSync(join(frontend, 'index.html')) ? readFileSync(join(frontend, 'index.html'), 'utf8') : '';
const entryPath = (page.match(/<script[^>]*type="module"[^>]*src="\/?([^"]+)"/) || [])[1] || 'src/main.tsx';
const entry = join(frontend, entryPath);
if (!existsSync(entry)) {
  console.error(`The frontend's entry ${entryPath} was not found.`);
  process.exit(1);
}

const known = {
  react: join(modules, 'react', 'index.js'),
  'react/jsx-runtime': join(modules, 'react', 'jsx-runtime.js'),
  'react/jsx-dev-runtime': join(modules, 'react', 'jsx-dev-runtime.js'),
  'react-dom': join(modules, 'react-dom', 'index.js'),
  'react-dom/client': join(modules, 'react-dom', 'client.js'),
  '@sit-canvas/react': join(canvas, 'react', 'src', 'index.ts'),
  '@sit-canvas/react/sit-canvas.css': join(canvas, 'react', 'dist', 'sit-canvas.css'),
};
const inside = (p) => resolve(p).startsWith(frontend) || resolve(p).startsWith(canvas);
const allowed = {
  name: 'allowed-imports',
  setup(build) {
    build.onResolve({ filter: /.*/ }, (args) => {
      if (args.kind === 'entry-point') return null;
      if (known[args.path]) return { path: known[args.path] };
      if (!resolve(args.importer || frontend).startsWith(frontend)) return null; // inside React or SIT Canvas
      if (args.path.startsWith('.') && inside(resolve(args.resolveDir, args.path))) return null;
      if (args.path.startsWith('/') && existsSync(join(frontend, args.path))) return { path: join(frontend, args.path) };
      return { errors: [{ text: `The frontend uses "${args.path}", which the HTML package cannot include. Only React, SIT Canvas and the frontend's own files can be bundled.` }] };
    });
  },
};

const env = { MODE: 'production', DEV: false, PROD: true, SSR: false, BASE_URL: './', VITE_DEV_TOKEN: 'html-package', VITE_API_URL: '' };
const files = Object.fromEntries(['.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp', '.ico', '.woff', '.woff2', '.ttf'].map((x) => [x, 'file']));
try {
  await esbuild.build({
    entryPoints: [entry], outfile: join(out, 'app.js'), bundle: true, format: 'iife', target: 'es2020', jsx: 'automatic', minify: true,
    loader: { ...files, '.js': 'jsx' }, assetNames: 'assets/[name]-[hash]', publicPath: '.', nodePaths: [modules],
    define: { 'process.env.NODE_ENV': '"production"', 'import.meta.env': JSON.stringify(env), ...Object.fromEntries(Object.entries(env).map(([k, v]) => [`import.meta.env.${k}`, JSON.stringify(v)])) },
    plugins: [allowed], logLevel: 'error',
  });
} catch {
  process.exit(1); // esbuild has already printed the reason
}

// The files in public/ are served from the root by Vite. Here they sit beside index.html, so their links lose the leading slash.
const pub = join(frontend, 'public');
const names = existsSync(pub) ? readdirSync(pub) : [];
if (names.length) cpSync(pub, out, { recursive: true });
const relative = (text) => names.reduce((t, n) => t.split(`"/${n}"`).join(`"${n}"`).split(`'/${n}'`).join(`'${n}'`).split(`\`/${n}\``).join(`\`${n}\``).split(`(/${n})`).join(`(${n})`), text);
writeFileSync(join(out, 'app.js'), relative(readFileSync(join(out, 'app.js'), 'utf8')));
if (existsSync(join(out, 'app.css'))) writeFileSync(join(out, 'app.css'), relative(readFileSync(join(out, 'app.css'), 'utf8')));

const title = (page.match(/<title>([^<]*)<\/title>/) || [])[1] || 'App';
const body = (page.match(/<body[^>]*>([\s\S]*)<\/body>/) || [])[1]?.replace(/<script[\s\S]*?<\/script>/g, '').trim() || '<div id="root"></div>';
writeFileSync(join(out, 'index.html'), `<!DOCTYPE html>
<html lang="en-SG">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>${title}</title>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@400;600;700&display=swap" />
  ${existsSync(join(out, 'app.css')) ? '<link rel="stylesheet" href="app.css" />' : ''}
</head>
<body>
  ${relative(body)}
  <script src="stand-in.js"></script>
  <script src="app.js"></script>
</body>
</html>
`);
console.log(`Bundled ${entryPath} into ${dirname(join(out, 'app.js'))}`);
