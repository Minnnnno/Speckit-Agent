"""Deploys the production code to a sandbox: Docker Desktop on this computer, Azure Container Apps or AWS App Runner.

The deploy agent writes deploy/Dockerfile and deploy/deploy.json. This module builds and runs them. Cloud credentials
are given for one deployment only: they are kept in memory, passed to the Azure or AWS command line in its own
environment and its own empty settings folder, taken out of every message, and never written to disk or to the
project's state.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Callable

TARGETS = {"docker": "Docker Desktop on this computer", "azure": "Azure Container Apps", "aws": "AWS App Runner", "html": "A clickable HTML package"}
FIELDS = {
    "azure": ["tenant_id", "client_id", "client_secret", "subscription_id", "region"],
    "aws": ["access_key_id", "secret_access_key", "region"],
    "docker": [],
    "html": [],
}
SKIP = {"node_modules", "dist", ".git", "__pycache__", ".venv", "venv", "target", "bin", "obj", ".next", "coverage"}
Log = Callable[[str], None]


class DeployError(Exception):
    """A message for the person, with no secrets in it."""


def name_for(session_id: str) -> str:
    """Short, lower case, and the same every time for one project, so a second deployment replaces the first."""
    return "sf-" + re.sub(r"[^a-z0-9]", "", session_id.lower())[-12:]


def clean_credentials(target: str, given: dict | None) -> dict:
    if target not in TARGETS:
        raise DeployError("Choose where to deploy.")
    given = given or {}
    out = {k: str(given.get(k) or "").strip() for k in FIELDS[target]}
    missing = [k.replace("_", " ") for k, v in out.items() if not v]
    if missing:
        raise DeployError(f"Enter the {', '.join(missing)}.")
    if any(len(v) > 300 or "\n" in v for v in out.values()):
        raise DeployError("One of the values is too long. Paste it again.")
    if "region" in out and not re.fullmatch(r"[a-z0-9-]{3,30}", out["region"]):
        raise DeployError("The region looks wrong. Use a name such as southeastasia (Azure) or ap-southeast-1 (AWS).")
    return out


def tool(name: str) -> str | None:
    found = shutil.which(name) or shutil.which(name + ".cmd") or shutil.which(name + ".exe")
    extra = {"az": [r"C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd"], "aws": [r"C:\Program Files\Amazon\AWSCLIV2\aws.exe"],
             "docker": [str(Path.home() / "AppData/Local/Programs/DockerDesktop/resources/bin/docker.exe"), r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"]}
    return found or next((p for p in extra.get(name, []) if Path(p).exists()), None)


def docker_ready() -> str | None:
    """Why Docker cannot be used, or None if it can."""
    d = tool("docker")
    if not d:
        return "Docker is not installed. Install Docker Desktop first."
    r = subprocess.run([d, "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    return None if r.returncode == 0 else "Docker Desktop is not running. Start it, wait until it says it is running, then try again."


class Runner:
    """Runs one command at a time, with the secrets taken out of what it says."""

    def __init__(self, log: Log, hide: list[str], env: dict | None = None):
        self.log, self.hide, self.env = log, [h for h in hide if h and len(h) >= 4], {**os.environ, **(env or {})}

    def scrub(self, text: str) -> str:
        for h in self.hide:
            text = text.replace(h, "***")
        return text

    def __call__(self, args: list[str], what: str, timeout: int = 1800, ok: bool = False, stdin: str | None = None, cwd: Path | None = None) -> str:
        self.log(what)
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", env=self.env, timeout=timeout,
                           input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL, cwd=cwd)
        if r.returncode and not ok:
            raise DeployError(f"{what} failed: {self.scrub((r.stderr or r.stdout).strip())[-1500:]}")
        return r.stdout.strip()


# --------------------------------------------------------------------------- the build context

def read_config(project: Path) -> dict:
    try:
        cfg = json.loads((project / "deploy" / "deploy.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise DeployError(f"deploy/deploy.json is missing or is not valid JSON ({e}).") from None
    if not isinstance(cfg.get("port"), int) or not isinstance(cfg.get("env", {}), dict) or not isinstance(cfg.get("secrets", []), list):
        raise DeployError("deploy/deploy.json needs a whole-number port, an env object and a secrets list.")
    return cfg


def check_files(project: Path) -> list[str]:
    """For the agent: what is missing or wrong in deploy/."""
    problems = [f"deploy/{f} is missing" for f in ("Dockerfile", "deploy.json", "README.md") if not (project / "deploy" / f).exists()]
    if not problems:
        try:
            cfg = read_config(project)
            if cfg["port"] != 8080:
                problems.append("deploy.json: the port must be 8080")
            bad = [k for k in cfg.get("env", {}) if not re.fullmatch(r"[A-Z][A-Z0-9_]*", k)] + [k for k in cfg.get("secrets", []) if not re.fullmatch(r"[A-Z][A-Z0-9_]*", str(k))]
            if bad:
                problems.append(f"deploy.json: these setting names are not valid: {', '.join(map(str, bad))}")
        except DeployError as e:
            problems.append(str(e))
    return problems


def context(project: Path, into: Path) -> Path:
    """build/ at the root, SIT Canvas at sit-canvas/react, and the Dockerfile."""
    shutil.rmtree(into, ignore_errors=True)
    into.mkdir(parents=True)
    for at, dirs, files in os.walk(project / "build"):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for f in files:
            if f.startswith(".env") and f != ".env.example":
                continue
            src = Path(at) / f
            dst = into / src.relative_to(project / "build")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    canvas = project / "sit-canvas" / "react"
    if canvas.exists():
        shutil.copytree(canvas, into / "sit-canvas" / "react", ignore=shutil.ignore_patterns("node_modules"))
    shutil.copytree(project / "deploy", into / "deploy", dirs_exist_ok=True)
    shutil.copy2(project / "deploy" / "Dockerfile", into / "Dockerfile")
    (into / ".dockerignore").write_text("**/node_modules\n**/.env\n**/.env.*\n!**/.env.example\n", encoding="utf-8")
    return into


def values(cfg: dict) -> tuple[dict, dict, list[str]]:
    """The settings for this deployment: env, build arguments, and the random values to hide from messages."""
    made = {k: secrets.token_urlsafe(24) for k in cfg.get("secrets", [])}
    env = {**{k: str(v) for k, v in cfg.get("env", {}).items()}, **made}
    args = {k: re.sub(r"\$\{([A-Z0-9_]+)\}", lambda m: made.get(m.group(1), env.get(m.group(1), "")), str(v)) for k, v in (cfg.get("build_args") or {}).items()}
    return env, args, []  # sandbox values are not cloud secrets: people need the sign-in to try the app


def build_image(ctx: Path, tag: str, build_args: dict, log: Log) -> None:
    d = tool("docker")
    run = Runner(log, [])
    run([d, "build", "-t", tag, *[x for k, v in build_args.items() for x in ("--build-arg", f"{k}={v}")], str(ctx)], "Building the container", timeout=1800)


def free_port(start: int = 8081) -> int:
    for port in range(start, start + 200):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise DeployError("No free port was found for the sandbox.")


def wait_up(url: str, timeout: int = 120) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                if r.status < 500:
                    return True
        except Exception:  # noqa: BLE001  not up yet
            pass
        time.sleep(3)
    return False


# --------------------------------------------------------------------------- the targets

def deploy(target: str, project: Path, session_id: str, creds: dict, work: Path, log: Log) -> dict:
    """Returns what the page shows and what is needed to remove it later. Never holds a secret."""
    cfg = read_config(project)
    ctx = context(project, work / "context")
    env, build_args, _ = values(cfg)
    name = name_for(session_id)
    health = cfg.get("health") or "/"
    if target == "docker":
        why = docker_ready()
        if why:
            raise DeployError(why)
        d = tool("docker")
        run = Runner(log, [])
        build_image(ctx, f"{name}:latest", build_args, log)
        run([d, "rm", "-f", name], "Removing the previous sandbox", ok=True)
        port = free_port()
        env_args = [x for k, v in env.items() for x in ("-e", f"{k}={v}")]
        run([d, "run", "-d", "--name", name, "--restart", "unless-stopped", "-p", f"127.0.0.1:{port}:{cfg['port']}", *env_args, f"{name}:latest"], "Starting the container")
        url = f"http://localhost:{port}"
        up = wait_up(url + health)
        if not up:
            logs = run([d, "logs", "--tail", "30", name], "Reading the container's messages", ok=True)
            raise DeployError(f"The container started but does not answer. Its last messages:\n{logs[-1500:]}")
        return {"target": target, "url": url, "name": name, "notes": cfg.get("notes", [])}
    if target == "azure":
        return _azure(ctx, cfg, env, build_args, name, creds, work, log)
    if target == "aws":
        return _aws(ctx, cfg, env, build_args, name, creds, work, log)
    raise DeployError("Choose where to deploy.")


def _azure_runner(creds: dict, work: Path, log: Log) -> tuple[Runner, str]:
    az = tool("az")
    if not az:
        raise DeployError("The Azure CLI is not installed on the computer that runs this app.")
    folder = work / "azure-cli"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    run = Runner(log, list(creds.values()), {"AZURE_CONFIG_DIR": str(folder), "AZURE_CORE_COLLECT_TELEMETRY": "no", "AZURE_CORE_NO_COLOR": "1"})
    run([az, "login", "--service-principal", "-u", creds["client_id"], "-p", creds["client_secret"], "--tenant", creds["tenant_id"], "-o", "none"], "Signing in to Azure", timeout=180)
    run([az, "account", "set", "-s", creds["subscription_id"]], "Choosing the subscription", timeout=120)
    return run, az


def _azure(ctx: Path, cfg: dict, env: dict, build_args: dict, name: str, creds: dict, work: Path, log: Log) -> dict:
    run, az = _azure_runner(creds, work, log)
    try:
        run([az, "extension", "add", "--name", "containerapp", "--upgrade", "-y", "-o", "none"], "Getting the Container Apps tools", timeout=600)
        run([az, "group", "create", "-n", name, "-l", creds["region"], "-o", "none"], "Making the resource group", timeout=300)
        # Azure builds the image itself (in a registry it makes), so Docker is not needed here. Build arguments go in the Dockerfile as defaults.
        if build_args:
            text = (ctx / "Dockerfile").read_text(encoding="utf-8")
            for k, v in build_args.items():
                text = re.sub(rf"^(ARG\s+{re.escape(k)})(=.*)?$", lambda m: f"{m.group(1)}={v}", text, flags=re.M)
            (ctx / "Dockerfile").write_text(text, encoding="utf-8")
        run([az, "containerapp", "up", "-n", name, "-g", name, "-l", creds["region"], "--source", str(ctx), "--ingress", "external",
             "--target-port", str(cfg["port"]), "--env-vars", *[f"{k}={v}" for k, v in env.items()], "-o", "none"], "Building and starting the app in Azure (this takes 5 to 10 minutes)", timeout=2400)
        fqdn = run([az, "containerapp", "show", "-n", name, "-g", name, "--query", "properties.configuration.ingress.fqdn", "-o", "tsv"], "Reading the address", timeout=180)
    finally:
        run([az, "logout"], "Signing out of Azure", ok=True, timeout=60)
    url = f"https://{fqdn}"
    if not wait_up(url + (cfg.get("health") or "/"), 300):
        log("Azure says the app is running, but it does not answer yet. Try the address again in a few minutes.")
    return {"target": "azure", "url": url, "name": name, "resource_group": name, "region": creds["region"], "notes": cfg.get("notes", []),
            }


def _aws_runner(creds: dict, work: Path, log: Log) -> tuple[Runner, str]:
    aws = tool("aws")
    if not aws:
        raise DeployError("The AWS CLI is not installed on the computer that runs this app.")
    folder = work / "aws-cli"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    (folder / "config").write_text("", encoding="utf-8")
    env = {"AWS_ACCESS_KEY_ID": creds["access_key_id"], "AWS_SECRET_ACCESS_KEY": creds["secret_access_key"], "AWS_DEFAULT_REGION": creds["region"],
           "AWS_CONFIG_FILE": str(folder / "config"), "AWS_SHARED_CREDENTIALS_FILE": str(folder / "credentials"), "AWS_PAGER": "", "DOCKER_CONFIG": str(folder / "docker")}
    return Runner(log, list(creds.values()), env), aws


def _aws(ctx: Path, cfg: dict, env: dict, build_args: dict, name: str, creds: dict, work: Path, log: Log) -> dict:
    why = docker_ready()
    if why:
        raise DeployError(f"AWS needs Docker on this computer to build the image. {why}")
    run, aws = _aws_runner(creds, work, log)
    d = tool("docker")
    account = run([aws, "sts", "get-caller-identity", "--query", "Account", "--output", "text"], "Signing in to AWS", timeout=120)
    registry = f"{account}.dkr.ecr.{creds['region']}.amazonaws.com"
    run([aws, "ecr", "create-repository", "--repository-name", name, "--output", "text"], "Making the image registry", ok=True, timeout=120)
    password = run([aws, "ecr", "get-login-password"], "Getting a registry sign-in", timeout=120)
    run.hide.append(password)
    run([d, "login", "--username", "AWS", "--password-stdin", registry], "Signing in to the registry", stdin=password, timeout=120)
    build_image(ctx, f"{registry}/{name}:latest", build_args, log)
    run([d, "push", f"{registry}/{name}:latest"], "Sending the image to AWS", timeout=1800)
    role = "SoftwareFactoryAppRunnerECRAccess"
    trust = json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "build.apprunner.amazonaws.com"}, "Action": "sts:AssumeRole"}]})
    run([aws, "iam", "create-role", "--role-name", role, "--assume-role-policy-document", trust, "--output", "text"], "Making the access role", ok=True, timeout=120)
    run([aws, "iam", "attach-role-policy", "--role-name", role, "--policy-arn", "arn:aws:iam::aws:policy/service-role/AWSAppRunnerServicePolicyForECRAccess"], "Giving the role its rights", timeout=120)
    role_arn = run([aws, "iam", "get-role", "--role-name", role, "--query", "Role.Arn", "--output", "text"], "Reading the role", timeout=120)
    time.sleep(10)  # a new role takes a moment to work
    source = {"ImageRepository": {"ImageIdentifier": f"{registry}/{name}:latest", "ImageRepositoryType": "ECR",
                                  "ImageConfiguration": {"Port": str(cfg["port"]), "RuntimeEnvironmentVariables": env}},
              "AuthenticationConfiguration": {"AccessRoleArn": role_arn}, "AutoDeploymentsEnabled": False}
    existing = run([aws, "apprunner", "list-services", "--query", f"ServiceSummaryList[?ServiceName=='{name}'].ServiceArn", "--output", "text"], "Looking for an earlier sandbox", timeout=120)
    if existing and existing != "None":
        run([aws, "apprunner", "update-service", "--service-arn", existing.split()[0], "--source-configuration", json.dumps(source)], "Updating the app in AWS", timeout=600)
        arn = existing.split()[0]
    else:
        arn = run([aws, "apprunner", "create-service", "--service-name", name, "--source-configuration", json.dumps(source),
                   "--health-check-configuration", json.dumps({"Protocol": "HTTP", "Path": cfg.get("health") or "/"}), "--query", "Service.ServiceArn", "--output", "text"],
                  "Starting the app in AWS", timeout=600)
    url = ""
    for _ in range(90):  # App Runner takes a few minutes
        status, url = (run([aws, "apprunner", "describe-service", "--service-arn", arn, "--query", "[Service.Status, Service.ServiceUrl]", "--output", "text"],
                           "Waiting for AWS", timeout=120).split() + ["", ""])[:2]
        if status in ("RUNNING", "CREATE_FAILED", "OPERATION_FAILED"):
            break
        time.sleep(20)
    if status != "RUNNING":
        raise DeployError(f"AWS could not start the app (status {status}). The App Runner page in the AWS console shows why.")
    return {"target": "aws", "url": f"https://{url}", "name": name, "service_arn": arn, "region": creds["region"], "registry": registry,
            "notes": cfg.get("notes", [])}


def remove(record: dict, creds: dict, work: Path, log: Log) -> None:
    """Take the sandbox down, so it costs nothing more."""
    target = record.get("target")
    if target == "docker":
        d = tool("docker")
        if not d:
            raise DeployError("Docker is not installed.")
        run = Runner(log, [])
        run([d, "rm", "-f", record["name"]], "Removing the container", ok=True)
        run([d, "image", "rm", f"{record['name']}:latest"], "Removing the image", ok=True)
    elif target == "azure":
        run, az = _azure_runner(creds, work, log)
        try:
            run([az, "group", "delete", "-n", record["resource_group"], "--yes", "--no-wait"], "Deleting the resource group", timeout=300)
        finally:
            run([az, "logout"], "Signing out of Azure", ok=True, timeout=60)
    elif target == "aws":
        run, aws = _aws_runner(creds, work, log)
        run([aws, "apprunner", "delete-service", "--service-arn", record["service_arn"], "--output", "text"], "Deleting the App Runner service", ok=True, timeout=300)
        run([aws, "ecr", "delete-repository", "--repository-name", record["name"], "--force", "--output", "text"], "Deleting the image registry", ok=True, timeout=300)
    else:
        raise DeployError("There is no sandbox to remove.")


def temp_folder(session_dir: Path) -> Path:
    """Work space for one deployment. Under the session, not the shared project folder, so agents never see it."""
    return Path(tempfile.mkdtemp(prefix="deploy-", dir=session_dir))
