# ===== 玄学议会 Mystic Council · 生产镜像 =====
# 构建：docker build -t mystic-council:latest .
# 运行：docker run -p 8420:8420 --env-file .env \
#         -v "$(pwd)/archives:/app/archives" \
#         -v "$(pwd)/ephemeris-cache:/app/ephemeris" mystic-council:latest
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MYSTIC_EPHEMERIS_DIR=/app/ephemeris

WORKDIR /app

# 非 root 运行：先建系统用户，再复制代码
RUN groupadd --system mystic \
    && useradd --system --gid mystic --create-home --home-dir /app mystic

COPY pyproject.toml README.md ./
COPY src ./src
COPY web ./web

RUN pip install --upgrade pip \
    && pip install ".[ziwei-py]" \
    && mkdir -p /app/archives /app/ephemeris \
    && chown -R mystic:mystic /app/archives /app/ephemeris

USER mystic

EXPOSE 8420

# 健康检查：命中公开端点 /healthz，不依赖 curl
HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import json,urllib.request; data=json.load(urllib.request.urlopen('http://127.0.0.1:8420/healthz', timeout=4)); raise SystemExit(0 if data.get('status') == 'ok' else 1)"

CMD ["uvicorn", "mystic.api.app:app", "--host", "0.0.0.0", "--port", "8420", "--proxy-headers"]
