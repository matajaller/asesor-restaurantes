FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-spa \
        libgl1 \
        libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# copied on its own so Docker caches the slow pip layer across code changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# model comes from the HF Hub at runtime, MODEL_REPO is set in Render's env vars
ENV HF_HOME=/app/.cache/huggingface \
    TORCH_THREADS=1 \
    TRANSFORMERS_VERBOSITY=error

# Render injects $PORT
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]