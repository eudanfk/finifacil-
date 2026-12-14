FROM python:3.12-slim
WORKDIR /app
COPY server.py ./
COPY public ./public
ENV DATA_DIR=/data PORT=8080 PYTHONUNBUFFERED=1
RUN mkdir -p /data && adduser --disabled-password --gecos "" app && chown -R app /app /data
USER app
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/')" || exit 1
CMD ["python3","server.py"]
