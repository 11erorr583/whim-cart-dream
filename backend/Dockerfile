# Use an approved, immutable official Python base digest for both stages.
# CI resolves and records a candidate digest; release must approve that digest.
ARG PYTHON_BASE
FROM ${PYTHON_BASE} AS clean-base
# setuptools is inherited from the official base but not needed with wheel-only
# installs or in the runtime. Remove it instead of ignoring its advisory.
RUN python -m pip uninstall --yes setuptools \
    && python -c "import importlib.util; assert importlib.util.find_spec('setuptools') is None"

FROM clean-base AS build
WORKDIR /build
COPY requirements-runtime.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements-runtime.txt \
    && /opt/venv/bin/python -m pip check

FROM clean-base AS runtime
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY app/ app/
COPY alembic.ini .
COPY migrations/ migrations/
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=4s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; r=urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health',timeout=3); assert r.status==200"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--lifespan", "on"]
