# Email & Task Agent - one image for both the API and the Streamlit app.
# Build and run with:  docker compose up --build
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 1. Install libraries first (this layer is cached until requirements.txt changes)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. Copy the project code (.dockerignore keeps out .env, venv and generated files)
COPY . .

# 3. Run as a normal user, not root.
#    Create the model cache folder now and give it to appuser, so the Docker volume
#    mounted there (see docker-compose.yml) is writable by appuser, not owned by root.
RUN useradd --create-home appuser \
    && mkdir -p /home/appuser/.cache \
    && chown -R appuser /app /home/appuser/.cache
USER appuser

EXPOSE 8000 8501

# Default: build the template store, then start the API.
# (docker-compose.yml starts the Streamlit app from the same image with a different command.)
CMD ["sh", "-c", "python -m app.rag.ingest && uvicorn app.api:app --host 0.0.0.0 --port 8000"]
