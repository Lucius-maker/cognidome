FROM python:3.12-slim

WORKDIR /app
COPY server.py ./
COPY static/ ./static/

ENV COGNI_OLLAMA_HOST=host.docker.internal
ENV COGNI_DB=/data/data.db

VOLUME ["/data"]
EXPOSE 7860

CMD ["python3", "server.py"]
