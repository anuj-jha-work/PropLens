FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/proplens \
    HF_HOME=/home/proplens/.cache/huggingface

WORKDIR /app
COPY requirements.txt .
RUN sed '/^sentence-transformers/d' requirements.txt > /tmp/container-requirements.txt \
    && pip install --no-cache-dir -r /tmp/container-requirements.txt onnxruntime 'tokenizers==0.23.3' huggingface-hub
ENV EMBEDDING_BACKEND=onnx
RUN addgroup --system proplens \
    && adduser --system --ingroup proplens --home /home/proplens proplens \
    && mkdir -p /home/proplens
COPY app ./app
COPY data ./data
COPY migrations ./migrations
COPY README.md .
RUN chown -R proplens:proplens /app /home/proplens
USER proplens
EXPOSE 8000
CMD ["sh", "-c", "python -m data.seed && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
