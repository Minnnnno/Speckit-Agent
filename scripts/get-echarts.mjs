// Downloads Apache ECharts (Apache-2.0) to ui/vendor, so the diagrams need no other website. Safe to run again.
import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const version = '6.1.0';
const sha512 = 'q0yaFPggC9FUdsWH4blavRWFmxdrIodbkoKNAjJudAI6CA9gNPxHtV2RcZNEepZVlk4yvBYkOkbk6HIVpIyHZA==';
const files = ['dist/echarts.min.js', 'LICENSE', 'NOTICE'];
const vendor = join(dirname(fileURLToPath(import.meta.url)), '..', 'ui', 'vendor', 'echarts');

if (files.some((f) => !existsSync(join(vendor, f.split('/').pop())))) {
  const res = await fetch(`https://registry.npmjs.org/echarts/-/echarts-${version}.tgz`);
  if (!res.ok) throw new Error(`Download failed: ${res.status}`);
  const data = Buffer.from(await res.arrayBuffer());
  if (createHash('sha512').update(data).digest('base64') !== sha512) throw new Error('The download does not match its expected hash.');
  const temp = mkdtempSync(join(tmpdir(), 'echarts-'));
  writeFileSync(join(temp, 'package.tgz'), data);
  execFileSync('tar', ['-xzf', 'package.tgz', ...files.map((f) => `package/${f}`)], { cwd: temp });
  mkdirSync(vendor, { recursive: true });
  for (const f of files) copyFileSync(join(temp, 'package', f), join(vendor, f.split('/').pop()));
  rmSync(temp, { recursive: true });
}
console.log('ECharts is ready');
