// Checks and bundles a prototype: node ui/build_prototype.mjs <project>/prototype <SIT Canvas folder>
// Reads App.tsx and writes site/ (index.html, app.js, the SIT Canvas stylesheet and images). Prints what is wrong and exits 1 if it fails.
import { createRequire } from 'node:module';
import { spawnSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const folder = resolve(process.argv[2]);
const canvas = resolve(process.argv[3]);
const site = join(folder, 'site');
const modules = join(canvas, 'node_modules');
const require = createRequire(join(canvas, 'package.json'));
const esbuild = require('esbuild');

const config = join(folder, 'tsconfig.json');
writeFileSync(config, JSON.stringify({
  compilerOptions: {
    target: 'ES2020', lib: ['ES2020', 'DOM', 'DOM.Iterable'], module: 'ESNext', moduleResolution: 'Bundler', jsx: 'react-jsx',
    strict: true, skipLibCheck: true, noEmit: true, typeRoots: [join(modules, '@types')], types: [],
    paths: {
      '@sit-canvas/react': [join(canvas, 'react', 'src', 'index.ts')],
      react: [join(modules, '@types', 'react')],
      'react/jsx-runtime': [join(modules, '@types', 'react', 'jsx-runtime')],
    },
  },
  include: ['*.tsx', '*.ts'],
}, null, 2));
const types = spawnSync(process.execPath, [join(modules, 'typescript', 'bin', 'tsc'), '-p', config, '--pretty', 'false'], { cwd: folder, encoding: 'utf8' });
if (types.status !== 0) {
  console.error(types.stdout || types.stderr || String(types.error));
  process.exit(1);
}

// Only React, SIT Canvas and the prototype's own files may be bundled.
const allowed = {
  name: 'allowed-imports',
  setup(build) {
    build.onResolve({ filter: /.*/ }, (args) => {
      if (args.kind === 'entry-point' || !resolve(args.importer || folder).startsWith(folder)) return null;
      if (['react', 'react/jsx-runtime', 'react-dom/client', '@sit-canvas/react'].includes(args.path)) return null;
      if (args.path.startsWith('.') && resolve(args.resolveDir, args.path).startsWith(folder)) return null;
      return { errors: [{ text: `"${args.path}" cannot be used. Import only react, @sit-canvas/react and your own files.` }] };
    });
  },
};

rmSync(site, { recursive: true, force: true });
mkdirSync(site, { recursive: true });
try {
  await esbuild.build({
    stdin: {
      contents: "import { createRoot } from 'react-dom/client';\nimport App from './App';\ncreateRoot(document.getElementById('root')!).render(<App />);",
      resolveDir: folder, loader: 'tsx', sourcefile: join(folder, 'start.tsx'),
    },
    outfile: join(site, 'app.js'), bundle: true, format: 'iife', target: 'es2020', jsx: 'automatic', minify: true,
    alias: { '@sit-canvas/react': join(canvas, 'react', 'src', 'index.ts') }, nodePaths: [modules],
    define: { 'process.env.NODE_ENV': '"production"' }, plugins: [allowed], logLevel: 'error',
  });
} catch {
  rmSync(site, { recursive: true, force: true }); // esbuild has already printed the reason
  process.exit(1);
}
const css = join(canvas, 'react', 'dist', 'sit-canvas.css');
if (!existsSync(css)) throw new Error('The SIT Canvas stylesheet is not built. Run setup.ps1.');
copyFileSync(css, join(site, 'sit-canvas.css'));
copyFileSync(join(canvas, 'assets', 'sit-logo.png'), join(site, 'logo.png'));
copyFileSync(join(canvas, 'assets', 'banner', 'staff.jpg'), join(site, 'banner.jpg'));
writeFileSync(join(site, 'index.html'), `<!DOCTYPE html>
<html lang="en-SG">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Prototype</title>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@400;600;700&display=swap" />
  <link rel="stylesheet" href="sit-canvas.css" />
</head>
<body>
  <div id="root"></div>
  <script src="app.js"></script>
</body>
</html>
`);
