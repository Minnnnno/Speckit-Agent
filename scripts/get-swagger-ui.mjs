// Downloads Swagger UI (Apache-2.0) to ui/vendor, so the API page needs no other website. Safe to run again.
import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const version = '5.36.0';
const sha512 = 'Lt6/Kb0gXmLdiabLhvso4VdJP9V7qJWB0zh0gzeXUV3+CMOTzMmvpJRSXN7EAjfwixwmoi9ezDbLHiexC7lA9A==';
const files = ['swagger-ui.css', 'swagger-ui-bundle.js', 'LICENSE'];
const vendor = join(dirname(fileURLToPath(import.meta.url)), '..', 'ui', 'vendor', 'swagger-ui');

if (files.some((f) => !existsSync(join(vendor, f)))) {
  const res = await fetch(`https://registry.npmjs.org/swagger-ui-dist/-/swagger-ui-dist-${version}.tgz`);
  if (!res.ok) throw new Error(`Download failed: ${res.status}`);
  const data = Buffer.from(await res.arrayBuffer());
  if (createHash('sha512').update(data).digest('base64') !== sha512) throw new Error('The download does not match its expected hash.');
  const temp = mkdtempSync(join(tmpdir(), 'swagger-ui-'));
  writeFileSync(join(temp, 'package.tgz'), data);
  execFileSync('tar', ['-xzf', 'package.tgz', ...files.map((f) => `package/${f}`)], { cwd: temp });
  mkdirSync(vendor, { recursive: true });
  for (const f of files) copyFileSync(join(temp, 'package', f), join(vendor, f));
  rmSync(temp, { recursive: true });
}
console.log('Swagger UI is ready');
