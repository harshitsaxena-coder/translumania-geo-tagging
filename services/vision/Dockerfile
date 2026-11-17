# syntax=docker/dockerfile:1.7
FROM python:3.12-slim-bookworm AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
# Optional extra CA (BuildKit secret "extra_ca") for builds behind a TLS-inspecting corporate
# proxy. Used only during this step; never copied into the image.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then \
      export PIP_CERT=/run/secrets/extra_ca SSL_CERT_FILE=/run/secrets/extra_ca; \
    fi && \
    pip install --no-cache-dir uv==0.11.32 && \
    uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
RUN groupadd --system --gid 10001 geo && useradd --system --uid 10001 --gid geo --no-create-home geo
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY app ./app
# OCR models ship inside the rapidocr wheel (no runtime download). Load and run them once at build
# time so a broken model or missing system library fails the build, not the first upload.
RUN python -c "from app.ocr import warm_up; assert warm_up(2) >= 1, 'OCR read nothing'"
# CPU threads per OCR job and parallel jobs; tune to the container's CPU limit (2 x 2 = 4 cores).
ENV GEO_VISION_OCR_THREADS=2 GEO_VISION_OCR_CONCURRENCY=2
USER geo
EXPOSE 8100
HEALTHCHECK --interval=15s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8100/healthz', timeout=2).status == 200 else 1)"
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8100", "--no-server-header", "--no-access-log"]
