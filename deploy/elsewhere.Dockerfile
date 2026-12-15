# Elsewhere in a container: its API (api/wsgi.py, standard library only) under gunicorn.
# nginx serves the static files straight from ./ooo-calendar.
ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}
ARG PIP_INDEX_URL
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# Corporate CA: trust any certs in deploy/certs (see deploy/certs/README.md)
COPY --from=certs . /usr/local/share/ca-certificates/corp/
RUN find /usr/local/share/ca-certificates/corp -type f ! -name '*.crt' -delete; update-ca-certificates >/dev/null 2>&1 || true
ENV PIP_CERT=/etc/ssl/certs/ca-certificates.crt \
    REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
RUN pip install "gunicorn>=22" && useradd --system --uid 10002 elsewhere && mkdir -p /data && chown elsewhere /data
WORKDIR /app
COPY . /app
COPY --from=deploy remote_user_wsgi.py /app/api/remote_user_wsgi.py
USER elsewhere
EXPOSE 8000
CMD ["gunicorn", "--chdir", "/app/api", "--bind", "0.0.0.0:8000", "--workers", "2", "remote_user_wsgi:application"]
