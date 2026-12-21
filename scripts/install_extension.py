"""Copies an edited local extension into engine/template. Use it after you change a file in extensions/.

  python scripts/install_extension.py intake-outputs

Does what `specify extension add --dev --force` does for an extension that is already installed, without needing the Spec Kit CLI.
"""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "engine" / "template"


def install(name: str):
    source, target = ROOT / "extensions" / name, TEMPLATE / ".specify" / "extensions" / name
    if not target.exists():
        sys.exit(f"{name} is not installed yet. Run setup.ps1 first.")
    version = re.search(r'^  version: "(.+)"', (source / "extension.yml").read_text(encoding="utf-8"), re.M).group(1)
    for f in source.rglob("*"):
        if f.is_file():
            shutil.copyfile(f, target / f.relative_to(source))
    for command in (source / "commands").glob("*.md"):
        _, front, body = command.read_text(encoding="utf-8").split("---\n", 2)
        description = re.search(r'^description: "(.*)"', front, re.M).group(1)
        skill = command.stem.replace(".", "-")
        body = re.sub(r"__SPECKIT_COMMAND_([A-Z_]+)__", lambda m: "/speckit-" + m.group(1).lower().replace("_", "-"), body)
        text = (f"---\nname: {skill}\ndescription: {description}\ncompatibility: Requires spec-kit project structure with .specify/ directory\n"
                f"metadata:\n  author: speckit-intake (local)\n  source: {name}:commands/{command.name}\n  version: {version}\n"
                f"user-invocable: true\ndisable-model-invocation: false\n---\n{body.rstrip()}")
        for folder in (TEMPLATE / ".claude" / "skills" / skill, target / ".specify-dev" / "agent-commands" / "claude" / skill):
            (folder / "SKILL.md").write_text(text, encoding="utf-8", newline="\r\n")
    print(f"Installed {name} {version}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for extension in sys.argv[1:]:
        install(extension)
