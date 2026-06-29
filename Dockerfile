# syntax=docker/dockerfile:1
FROM python:3.12-slim

LABEL maintainer="optibot-pipeline"
LABEL description="Daily scraper + OpenAI vector-store uploader for OptiBot"

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY scraper.py uploader.py main.py ./

# Articles and state directories will be mounted or created at runtime
RUN mkdir -p articles

# Run the pipeline once and exit
CMD ["python", "main.py"]
