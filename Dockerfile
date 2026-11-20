FROM python:3.12-slim
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Optional: curl for healthchecks / debugging
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies (pinned with hashes, so pip verifies every download)
COPY lightlings/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r /app/requirements.txt

# Copy backend code and the content catalog
COPY lightlings/ /app/lightlings/
COPY content/ /app/content/

# Run as a non-root user. uid 1000 is usually the host user, so the ./data bind mount
# stays writable; if it isn't, chown the host's data folder to 1000.
RUN useradd --uid 1000 --create-home app
USER app

EXPOSE 8000

# Single worker: the sync scheduler will run in-process
CMD ["uvicorn", "lightlings.web.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
