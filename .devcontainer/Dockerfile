FROM mcr.microsoft.com/devcontainers/base:trixie

# GDAL, GEOS and PROJ for GeoDjango
RUN apt-get update \
    && apt-get install -y --no-install-recommends binutils gdal-bin libproj-dev libgeos-dev \
    && rm -rf /var/lib/apt/lists/*

# uv manages Python and dependencies; pinned to a released version
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /uvx /usr/local/bin/

# Mount points for the persistent volumes (see compose.yaml). Creating them here
# means fresh named volumes are owned by vscode instead of root.
RUN mkdir -p /home/vscode/.config/gh /home/vscode/.claude /home/vscode/.cache/uv \
    && chown -R vscode:vscode /home/vscode/.config /home/vscode/.claude /home/vscode/.cache
