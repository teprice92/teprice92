# Contrail API + web UI (and, with `command: contrail worker`, the background worker).
ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Behind a corporate proxy or with an internal PyPI mirror, pass build args, e.g.
#   docker compose build --build-arg PIP_INDEX_URL=https://pypi.internal/simple
ARG PIP_INDEX_URL
ARG PIP_TRUSTED_HOST

# Corporate CA: trust any certs in deploy/certs (see deploy/certs/README.md)
COPY --from=certs . /usr/local/share/ca-certificates/corp/
RUN find /usr/local/share/ca-certificates/corp -type f ! -name '*.crt' -delete; update-ca-certificates >/dev/null 2>&1 || true
ENV PIP_CERT=/etc/ssl/certs/ca-certificates.crt \
    REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
ENV CONTRAIL_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt

WORKDIR /app
COPY pyproject.toml ./
COPY contrail ./contrail
RUN pip install ".[postgres,azure-identity]" \
 && useradd --system --uid 10001 --home /app contrail \
 && mkdir -p /app/data /app/config && chown -R contrail /app/data

COPY config ./config
USER contrail
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"

CMD ["contrail", "serve", "--host", "0.0.0.0", "--port", "8000"]
