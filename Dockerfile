FROM python:3.12-slim-bookworm AS runtime

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl git libasound2 libatomic1 libstdc++6 libx11-6 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY runtime/ runtime/
COPY generated/python/ generated/python/
RUN python -m pip install --no-cache-dir 'pip==26.3.1' \
    && python -m pip install --no-cache-dir --resume-retries 8 './runtime[codex]' \
    && ln -s "$(python -c 'import codex_cli_bin; print(codex_cli_bin.bundled_codex_path())')" /usr/local/bin/codex

FROM runtime AS vigil

COPY build/vigil-docker/vigil-linux-x64.tar.gz /tmp/vigil-linux-x64.tar.gz
COPY deploy/ford/vigil-linux-x64.tar.gz.sha256 /tmp/vigil-linux-x64.tar.gz.sha256
RUN cd /tmp && sha256sum -c vigil-linux-x64.tar.gz.sha256 \
    && mkdir -p /opt/vigil \
    && tar --warning=no-unknown-keyword --exclude='._*' -xzf vigil-linux-x64.tar.gz -C /opt/vigil \
    && test -x /opt/vigil/Vigil.x86_64 \
    && rm vigil-linux-x64.tar.gz vigil-linux-x64.tar.gz.sha256 \
    && useradd --create-home --uid 10001 vigil \
    && mkdir -p /home/vigil/.codex /var/log/vigil \
    && chown vigil:vigil /home/vigil/.codex /var/log/vigil

COPY deploy/ford/room_broker.py /opt/vigil/room_broker.py
ENV HOME=/home/vigil PYTHONUNBUFFERED=1 \
    FORD_SERVER=/opt/vigil/Vigil.x86_64 FORD_AGENT_PYTHON=/usr/local/bin/python \
    FORD_LOG_DIR=/var/log/vigil
USER vigil
WORKDIR /opt/vigil
CMD ["python", "room_broker.py"]
