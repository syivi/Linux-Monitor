FROM python:3.12-slim
LABEL org.opencontainers.image.title="Linux Monitor" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.description="Self-hosted Linux dashboard for system metrics, disk I/O, traffic and latency" \
      org.opencontainers.image.source="https://github.com/syivi/linux-monitor"
RUN apt-get -o Acquire::Retries=3 update \
    && apt-get -o Acquire::Retries=3 install -y --no-install-recommends iputils-ping ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /host/proc /host/sys /host/disk /data
WORKDIR /app
COPY app.py LICENSE ./
COPY monitor_api/__init__.py monitor_api/__main__.py monitor_api/lite.py \
     monitor_api/page.py monitor_api/socket_api.py monitor_api/storage.py monitor_api/view.js ./monitor_api/
COPY static/index.html static/style.css static/app.js static/logo.svg ./static/
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    SYS_DIR=/host/sys DISK_PATH=/data BIND_IP=127.0.0.1 PORT=8091
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import os,urllib.request as u; u.build_opener(u.ProxyHandler({})).open('http://'+os.environ['BIND_IP']+':'+os.environ['PORT']+'/health', timeout=3).read()"]
CMD ["python", "-m", "monitor_api"]
