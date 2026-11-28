FROM syncthing/syncthing:2.1.7@sha256:2b71da7c0d0a91a6ae5285ad079226fecc0a365d08b27720e1f7037b018f7546 AS engine
FROM python:3.13-alpine@sha256:2d9aefe2fef018a7eb2c13064c89c71929800fd2e5dccdbf52ea5da5bb8d929a
WORKDIR /app
COPY --from=engine /bin/syncthing /usr/local/bin/syncthing
COPY src/umbrel/server.py src/umbrel/engine.py src/umbrel/recovery.py src/umbrel/catalog.py src/umbrel/connections.py src/umbrel/macs.py ./
COPY src/umbrel/web ./web
COPY src/sync/engine/NOTICE.md .build/engine/LICENSE.txt .build/engine/AUTHORS.txt /usr/share/licenses/syncthing/
COPY LICENSE /usr/share/licenses/cache/LICENSE
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CACHE_BIND=0.0.0.0 CACHE_PORT=8090
USER 1000:1000
EXPOSE 8090 22001/tcp 22001/udp 21027/udp
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/healthz', timeout=3)"
CMD ["python", "server.py"]
