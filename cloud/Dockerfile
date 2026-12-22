# The Software Factory app, for Azure Container Apps. Built by cloud/deploy.ps1, which puts the app in app/ and
# SIT Canvas in sit-canvas/ next to this file. Everything runs as the node user, never as root.
FROM node:22-bookworm-slim

# Python for the server, git for DevOps, poppler to read PDFs, PowerShell for Spec Kit's scripts.
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-cryptography git poppler-utils ca-certificates wget \
 && wget -q https://packages.microsoft.com/config/debian/12/packages-microsoft-prod.deb \
 && dpkg -i packages-microsoft-prod.deb && rm packages-microsoft-prod.deb \
 && apt-get update && apt-get install -y --no-install-recommends powershell \
 && ln -s /usr/bin/pwsh /usr/local/bin/powershell && ln -s /usr/bin/python3 /usr/local/bin/python \
 && apt-get purge -y wget && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

# Claude Code runs the agents. It signs in with ANTHROPIC_API_KEY, an Azure secret.
RUN npm install -g @anthropic-ai/claude-code && npm cache clean --force

# SIT Canvas: the agents copy its components, and its esbuild builds the prototypes.
COPY --chown=node:node sit-canvas /opt/sit-canvas
RUN cd /opt/sit-canvas && npm ci --no-audit --no-fund && npm cache clean --force

COPY --chown=node:node app /app
WORKDIR /app

ENV INTAKE_HOST=0.0.0.0 \
    INTAKE_PORT=8080 \
    INTAKE_HOME=/home/node/work \
    CLAUDE_CONFIG_DIR=/home/node/work/.claude \
    SIT_CANVAS=/opt/sit-canvas \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER node
RUN mkdir -p /home/node/work
EXPOSE 8080
CMD ["python3", "server/app.py"]
