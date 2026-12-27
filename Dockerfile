FROM node:22-bookworm-slim AS ui
WORKDIR /ui
ENV NEXT_TELEMETRY_DISABLED=1
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OCR_LANG=por+eng
RUN apt-get update && apt-get install --no-install-recommends -y ffmpeg tesseract-ocr-por tesseract-ocr-eng tesseract-ocr libglib2.0-0 && rm -rf /var/lib/apt/lists/*
ARG REFERENCE_VISION=0
ARG REFERENCE_IMPORTS=0
ENV TORCH_HOME=/app/backend/storage/torch
COPY backend/requirements*.txt ./
RUN pip install --no-cache-dir -r requirements.txt
RUN if [ "$REFERENCE_IMPORTS" = "1" ]; then pip install --no-cache-dir -r requirements-reference.txt; fi
RUN if [ "$REFERENCE_VISION" = "1" ]; then \
    pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu torch==2.10.0+cpu torchvision==0.25.0+cpu -r requirements-vision.txt; fi
COPY backend/ backend/
COPY --from=ui /ui/out frontend/out
RUN chmod -R a+rX backend frontend && useradd --uid 10001 --create-home research && install -d -o research backend/storage
USER research
EXPOSE 3000
HEALTHCHECK --interval=20s --timeout=5s --start-period=90s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:3000/api/v1/health', timeout=3)"
CMD ["sh","-c","alembic -c backend/alembic.ini upgrade head && (cd backend && python -m app.reference seed) && exec uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 3000 --no-access-log"]
