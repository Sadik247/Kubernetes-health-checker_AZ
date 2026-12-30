# Kubernetes health checker / auto-healer
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY healer/ healer/

# Run as an unprivileged user; /data holds the audit log (mounted volume)
RUN useradd --uid 10001 --no-create-home healer && mkdir -p /data && chown healer /data
USER 10001

EXPOSE 8080
ENTRYPOINT ["python", "-m", "healer"]
