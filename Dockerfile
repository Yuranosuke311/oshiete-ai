FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml ./
RUN uv pip install --system "fastapi>=0.115" "uvicorn[standard]>=0.30" "pydantic>=2.7" "google-genai>=1.0"
COPY app ./app
COPY samples ./samples
COPY static ./static
ENV DEMO_MODE=mock
ENV PORT=8080
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
