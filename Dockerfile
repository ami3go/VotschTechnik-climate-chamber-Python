# syntax=docker/dockerfile:1
FROM python:3.12.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    SIMULATOR_HOST=0.0.0.0 \
    SIMULATOR_PORT=2049

WORKDIR /opt/simulator
RUN python -m pip install --no-cache-dir --upgrade \
      pip==25.0.1 setuptools==75.8.0 wheel==0.45.1 \
    && python -m pip install --no-cache-dir colorama==0.4.6 \
    && groupadd --system --gid 10001 simulator \
    && useradd --system --uid 10001 --gid simulator --home-dir /nonexistent \
         --shell /usr/sbin/nologin simulator

COPY LICENSE README.md pyproject.toml setup.py ./
COPY VotschTechnikClimateChamber ./VotschTechnikClimateChamber
RUN python -m pip install --no-cache-dir --no-deps --no-build-isolation . \
    && chown -R root:root /opt/simulator \
    && chmod -R a=rX /opt/simulator

USER 10001:10001
EXPOSE 2049 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD ["python", "-m", "VotschTechnikClimateChamber.healthcheck", "--host", "127.0.0.1", "--port", "2049", "--timeout", "1"]
STOPSIGNAL SIGTERM
CMD ["python", "-m", "VotschTechnikClimateChamber.simulator"]
