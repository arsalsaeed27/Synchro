# syntax=docker/dockerfile:1
# API + SUMO. Build context: the repository root.
FROM python:3.12-slim-bookworm AS build
RUN python -m venv /opt/venv
COPY backend/pyproject.toml /tmp/pkg/
COPY backend/synchro /tmp/pkg/synchro
# eclipse-sumo ships the sumo and netconvert binaries; traci/sumolib come from pyproject (1.28.*)
RUN /opt/venv/bin/pip install --no-cache-dir /tmp/pkg "eclipse-sumo==1.28.*" \
    && /opt/venv/bin/pip uninstall -y synchro

FROM python:3.12-slim-bookworm
# Shared libraries the SUMO binaries link against. The package lists and downloads live in cache
# mounts, so they never become part of the image.
RUN --mount=type=cache,target=/var/lib/apt/lists --mount=type=cache,target=/var/cache/apt \
    apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 libgomp1 libexpat1 libgl1 libxrender1 libxext6 libx11-6 \
    && useradd --uid 10001 --create-home synchro
COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    SUMO_HOME=/opt/venv/lib/python3.12/site-packages/sumo
WORKDIR /app/backend
# the code runs from /app so that its paths (../sumo/networks) are the same as in the repository
COPY backend/synchro ./synchro
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
COPY --chown=synchro:synchro sumo/networks /app/sumo/networks
COPY docker/entrypoint.py /app/entrypoint.py
RUN mkdir -p /app/sumo/runs /app/sumo/imported \
    && chown synchro:synchro /app/sumo/runs /app/sumo/imported \
    && "$SUMO_HOME/bin/sumo" --version
USER synchro
EXPOSE 8000
CMD ["python", "/app/entrypoint.py"]
