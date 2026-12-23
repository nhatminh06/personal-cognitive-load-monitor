# syntax=docker/dockerfile:1.7
FROM ghcr.io/astral-sh/uv:0.10.0@sha256:78a7ff97cd27b7124a5f3c2aefe146170793c56a1e03321dd31a289f6d82a04f AS uv
FROM cgr.dev/chainguard/wolfi-base@sha256:0832f44406b8c9adac5783a829e2cae1daa7a7f32f56e61135f13151995385fc AS build

RUN apk add --no-cache python-3.13=3.13.18_git20261115-r1
COPY --from=uv /uv /bin/uv
COPY deploy/c23/kfp-component/requirements.txt /requirements.txt
RUN uv venv --python /usr/bin/python3.13 /venv \
    && uv pip install --python /venv/bin/python --no-cache --require-hashes -r /requirements.txt

FROM cgr.dev/chainguard/wolfi-base@sha256:0832f44406b8c9adac5783a829e2cae1daa7a7f32f56e61135f13151995385fc
ARG COGNIFLOW_CODE_REVISION
RUN test -n "$COGNIFLOW_CODE_REVISION" \
    && apk add --no-cache python-3.13=3.13.18_git20261115-r1
COPY --from=build --chown=65532:65532 /venv /venv
COPY --chown=65532:65532 src/cogniflow_data /app/cogniflow_data
COPY --chown=65532:65532 src/preprocessing_api/features.py /app/preprocessing_api/features.py
ENV COGNIFLOW_CODE_REVISION=$COGNIFLOW_CODE_REVISION \
    PATH=/venv/bin:$PATH \
    PYTHONPATH=/app \
    PYTHONUNBUFFERED=1
USER 65532:65532
ENTRYPOINT ["/venv/bin/python", "-m", "cogniflow_data.kfp_tasks"]
