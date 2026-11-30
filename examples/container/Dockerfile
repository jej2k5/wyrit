ARG PYTHON_VERSION=3.12
FROM node:26-bookworm-slim AS node
FROM python:${PYTHON_VERSION}-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends bubblewrap libatomic1 libseccomp2 libstdc++6 util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 wyrit
COPY --from=node /usr/local/bin/node /usr/local/bin/node
RUN node --permission --no-allow-net -e ''

WORKDIR /opt/wyrit
COPY pyproject.toml ./
COPY src/ src/
RUN python3 -m pip install --no-cache-dir .
COPY bench/ bench/
COPY tests/ tests/
COPY README.md package.json wyrit.example.toml ./
COPY .github/ .github/
COPY bin/ bin/
COPY docs/ docs/
COPY examples/ examples/
COPY prompts/ prompts/
COPY scripts/demo.py scripts/docker-seccomp-profile.py scripts/verify-linux-container.sh scripts/verify-linux.sh scripts/
# Tests create scratch directories under the working directory.
RUN chown wyrit /opt/wyrit

USER wyrit
CMD ["scripts/verify-linux.sh"]
