"""The clickable HTML package: the production frontend as plain web pages, with no server and no database.

The app bundles the frontend itself, with esbuild, the same way it builds the prototype: no code the agents wrote is run
while it is built, so this works on the shared server too. The API calls never leave the browser: a small stand-in,
stand-in.js, answers each one with the example data from the experience API contract. So every screen shows example
data, and nothing a person enters is saved. If the frontend cannot be bundled this way (it uses packages other than
React and SIT Canvas), the package holds the clickable prototype instead.
"""
from __future__ import annotations

import io
import json
import re
import secrets
import shutil
import subprocess
import zipfile
from pathlib import Path
from urllib.parse import urlparse

import contracts

LIMITS = [
    "It runs in the browser only. There is no server and no database.",
    "Every screen shows the example data from the API contract. Nothing you type or change is saved: reload the page and it is gone.",
    "There is no sign-in, and no connection to SIT systems.",
    "Open index.html from the zip in a browser, or share the zip. Anyone who has it can open it, so do not put real data in it.",
]


class PackageError(Exception):
    pass


def stand_in_script(project: Path) -> str:
    """JavaScript that answers the frontend's API calls from the contract's examples."""
    doc = None
    f = project / "api" / "experience.openapi.json"
    if f.exists():
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            doc = None
    table, base = [], "/api"
    if doc:
        server = ((doc.get("servers") or [{}])[0] or {}).get("url") or "/api"
        base = (urlparse(server).path or "/api").rstrip("/") or "/api"
        for template, item in (doc.get("paths") or {}).items():
            sample = re.sub(r"\{[^}]+\}", "1", template)
            for method in ("get", "post", "put", "patch", "delete"):
                if method in (item or {}):
                    try:
                        status, body = contracts.stand_in(doc, method, sample)
                    except (KeyError, TypeError, AttributeError):
                        status, body = 200, None
                    table.append({"m": method.upper(), "p": template.strip("/").split("/"), "s": status, "b": body})
    table.sort(key=lambda r: sum(x.startswith("{") for x in r["p"]))  # exact paths win
    data = json.dumps({"base": base, "routes": table}, ensure_ascii=False).replace("</", "<\\/")
    return """// Answers the app's API calls in the browser, from the API contract's example data. Nothing is saved.
(function () {
  var C = %s;
  var real = window.fetch ? window.fetch.bind(window) : null;
  function find(method, parts) {
    var path = false;
    for (var i = 0; i < C.routes.length; i++) {
      var r = C.routes[i];
      if (r.p.length !== parts.length) continue;
      var ok = true;
      for (var j = 0; j < parts.length; j++) if (r.p[j] !== parts[j] && !(r.p[j].charAt(0) === '{' && parts[j])) { ok = false; break; }
      if (!ok) continue;
      path = true;
      if (r.m === method) return r;
    }
    return path ? { s: 405, b: { error: 'The contract has no such method here.' } } : null;
  }
  window.fetch = function (input, init) {
    var url = typeof input === 'string' ? input : input && input.url ? input.url : String(input);
    var method = ((init && init.method) || (input && input.method) || 'GET').toUpperCase();
    var path;
    try { path = new URL(url, location.href).pathname; } catch (e) { path = url; }
    var at = path.indexOf(C.base);
    if (at < 0) return real ? real(input, init) : Promise.reject(new TypeError('No network in the HTML package'));
    var parts = path.slice(at + C.base.length).replace(/^\\/+|\\/+$/g, '').split('/').map(decodeURIComponent);
    if (parts.length === 1 && parts[0] === '') parts = [];
    var hit = find(method, parts) || { s: 404, b: { error: 'The contract has no such path.' } };
    var empty = hit.b === null || hit.b === undefined || hit.s === 204 || hit.s === 205;
    return new Promise(function (done) {
      setTimeout(function () {
        done(new Response(empty ? null : JSON.stringify(hit.b), { status: hit.s, headers: { 'Content-Type': 'application/json' } }));
      }, 120);
    });
  };
})();
""" % data


def make(project: Path, out: Path, node: str | None, canvas: Path, bundler: Path, log) -> dict:
    """Write the package into out. Returns what the page shows about it."""
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    frontend = project / "build" / "frontend"
    why = ""
    if not node:
        raise PackageError("Node.js was not found, so the package cannot be built.")
    if (frontend / "src").exists():
        log("Bundling the production frontend into plain web pages")
        r = subprocess.run([node, str(bundler), str(frontend), str(canvas), str(out)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300, stdin=subprocess.DEVNULL)
        if r.returncode == 0:
            (out / "stand-in.js").write_text(stand_in_script(project), encoding="utf-8")
            return {"source": "production", "notes": LIMITS}
        why = (r.stdout + r.stderr).strip()[-600:]
        log("The production frontend could not be bundled on its own, so the package holds the prototype")
        shutil.rmtree(out)
        out.mkdir(parents=True)
    site = project / "prototype" / "site"
    if not (site / "index.html").exists():
        raise PackageError("The production frontend could not be bundled" + (f": {why}" if why else "") + ". There is no prototype to package instead either.")
    shutil.copytree(site, out, dirs_exist_ok=True)
    notes = ["This package holds the clickable prototype, because the production frontend uses packages the app cannot bundle on its own"
             + (f" ({why.splitlines()[-1][:200]})" if why else "") + ".",
             "The prototype keeps its own example data in the browser. Nothing is saved when the page is reloaded.", *LIMITS[2:]]
    return {"source": "prototype", "notes": notes}


def zip_bytes(folder: Path, name: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                z.write(f, f"{name}/{f.relative_to(folder).as_posix()}")
        z.writestr(f"{name}/READ ME.txt", "Open index.html in a web browser.\n\nWhat this is not:\n" + "\n".join(f"- {x}" for x in LIMITS) + "\n")
    return out.getvalue()


def new_token() -> str:
    return secrets.token_urlsafe(24)
