# syntax=docker/dockerfile:1.7
FROM ghcr.io/astral-sh/uv:0.10.0@sha256:78a7ff97cd27b7124a5f3c2aefe146170793c56a1e03321dd31a289f6d82a04f AS uv
FROM cgr.dev/chainguard/wolfi-base@sha256:0832f44406b8c9adac5783a829e2cae1daa7a7f32f56e61135f13151995385fc AS build
RUN apk add --no-cache python-3.13=3.13.18_git20261115-r1
COPY --from=uv /uv /bin/uv
COPY requirements.txt /requirements.txt
RUN uv venv --python /usr/bin/python3.13 /venv \
    && uv pip install --python /venv/bin/python --no-cache -r /requirements.txt

FROM cgr.dev/chainguard/wolfi-base@sha256:0832f44406b8c9adac5783a829e2cae1daa7a7f32f56e61135f13151995385fc
RUN apk add --no-cache python-3.13=3.13.18_git20261115-r1
COPY --from=build --chown=65532:65532 /venv /venv
COPY --chmod=0555 entrypoint.sh /entrypoint.sh
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1
USER 65532:65532
EXPOSE 5000
ENTRYPOINT ["/entrypoint.sh"]
