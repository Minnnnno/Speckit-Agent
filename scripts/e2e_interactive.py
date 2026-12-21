"""Interactive-mode check: auto off, stop at the first question, screenshot it, answer 'recommended' once,
then 'accept all recommended'. Needs the server running and Chrome for screenshots.

  python scripts/e2e_interactive.py
"""
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from e2e import ROOT, call, sign_in  # noqa: E402

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SHOTS = ROOT / "findings" / "screens"


def shot(sid: str, name: str, height: int = 1400):
    SHOTS.mkdir(parents=True, exist_ok=True)
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size=1280,{height}",
                    "--virtual-time-budget=5000", f"--screenshot={SHOTS / name}", f"http://127.0.0.1:8765/s/{sid}"],
                   capture_output=True, timeout=60)


def wait(sid: str, t0: float) -> dict:
    last = None
    while True:
        time.sleep(8)
        _, st = call("GET", f"/api/sessions/{sid}")
        msg = f"{st['status']:8} {st['stage']} | {st['activity'][-1]['text'] if st['activity'] else ''}"
        if msg != last:
            print(f"{int(time.time() - t0):5}s {msg}", flush=True)
            last = msg
        if st["status"] in ("done", "error", "waiting"):
            return st


def main():
    sign_in()
    t0 = time.time()
    _, s = call("POST", "/api/sessions", {})
    sid = s["id"]
    desc = ("Alumni want to update their contact details and job information online, so the alumni office can keep "
            "records current and invite them to industry events. Today they email the office.")
    call("POST", f"/api/sessions/{sid}/start", {"description": desc, "auto": False})
    log = [f"# Interactive run `sessions/{sid}`", "", f"Description: {desc}", ""]
    answered = 0
    while True:
        st = wait(sid, t0)
        if st["status"] != "waiting":
            break
        q = st["question"]
        log.append(f"- [{st['stage']}] Q: {q.get('question')}")
        log.append(f"  - options: {', '.join(o['key'] + '. ' + o['label'] for o in q.get('options', [])) or '(short answer)'}")
        log.append(f"  - recommended: {q.get('recommended')}: {q.get('recommended_reason', '')}")
        if answered == 0:
            shot(sid, "03-question.png", 1600)
            call("POST", f"/api/sessions/{sid}/answer", {"answer": "recommended"})
            log.append("  - answered: Use the recommended answer")
        else:
            shot(sid, "04-question-2.png", 1600)
            call("POST", f"/api/sessions/{sid}/answer", {"answer": "accept_all"})
            log.append("  - answered: Accept recommended for all remaining questions")
        answered += 1
    if st["status"] == "done":
        shot(sid, "05-results.png", 2600)
    log += ["", f"Final status: **{st['status']}** after {int(time.time() - t0)} s, cost about US${st['cost_usd']:.2f}",
            f"Questions shown to the person: {answered}"]
    if st.get("error"):
        log.append(f"Error: {st['error']}")
    if st.get("outputs"):
        log.append(f"Checks: ok={st['outputs']['check']['ok']} counts={st['outputs']['check'].get('counts')}")
        log += [f"- problem: {p}" for p in st["outputs"]["check"]["problems"]]
    out = ROOT / "findings" / f"interactive-{sid}.md"
    out.write_text("\n".join(log) + "\n", encoding="utf-8")
    print("\n".join(log))
    print("report:", out)


if __name__ == "__main__":
    main()
