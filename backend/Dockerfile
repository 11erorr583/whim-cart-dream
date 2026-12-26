# CI resolves both supported bases to immutable digests and records them.
ARG PYTHON_BUILDER=python@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
ARG PYTHON_RUNTIME=ubuntu@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
FROM ${PYTHON_BUILDER} AS build
WORKDIR /build
COPY requirements-installer.txt requirements-runtime.txt ./
# The installer (including its vendored libraries) stays in the build stage.
RUN python -m venv /opt/build-env \
    && /opt/build-env/bin/python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements-installer.txt \
    && /opt/build-env/bin/python -m pip install --no-cache-dir --require-hashes --only-binary=:all: --target /opt/runtime -r requirements-runtime.txt \
    && PYTHONPATH=/opt/runtime /opt/build-env/bin/python -m pip check

FROM ${PYTHON_RUNTIME} AS runtime
# Use the supported Ubuntu package database so the scanner sees every
# distributed OS package. Do not copy a partial base or remove dpkg metadata.
RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends python3.12 ca-certificates libstdc++6 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHONPATH=/opt/runtime \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=build /opt/runtime /opt/runtime
COPY app/ app/
COPY alembic.ini .
COPY migrations/ migrations/
COPY sql/grant_runtime.sql sql/grant_runtime.sql
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=4s --start-period=10s --retries=3 \
    CMD ["/usr/bin/python3.12", "-c", "import os, urllib.request; r=urllib.request.urlopen('http://'+os.getenv('RAILWAY_PRIVATE_DOMAIN','127.0.0.1')+':'+os.getenv('PORT','8000')+'/api/v1/health',timeout=3); assert r.status==200"]
ENTRYPOINT ["/usr/bin/python3.12"]
CMD ["-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--lifespan", "on"]

# Separate operator-only image; never ship backup tools or recovery credentials
# in the web runtime. CI builds/scans both images.
FROM runtime AS maintenance
USER root
RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends postgresql-client-16 age \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*
COPY dbops/ dbops/
COPY sql/ sql/
USER 10001:10001
CMD ["-m", "dbops", "--help"]

# Dedicated PostgreSQL staging candidate, with package-manager inventory.
FROM ${PYTHON_RUNTIME} AS database
RUN apt-get update \
    && apt-get upgrade -y \
    && mkdir -p /etc/postgresql-common \
    && printf 'create_main_cluster = false\n' > /etc/postgresql-common/createcluster.conf \
    && apt-get install -y --no-install-recommends postgresql-16 ca-certificates util-linux \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*
ENV PATH="/usr/lib/postgresql/16/bin:$PATH"
COPY staging/db_entry.sh /usr/local/bin/whim-db-entry
ENTRYPOINT ["/bin/bash", "/usr/local/bin/whim-db-entry"]
EXPOSE 5432

FROM runtime AS final
