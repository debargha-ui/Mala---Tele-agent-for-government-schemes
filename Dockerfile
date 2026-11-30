FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MALA_DB=/data/mala.db MALA_UPLOAD_DIR=/data/uploads
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY mala ./mala
COPY simulate.py README.md ./
RUN mkdir -p /data
EXPOSE 8000
CMD ["uvicorn", "mala.server:app", "--host", "0.0.0.0", "--port", "8000"]
