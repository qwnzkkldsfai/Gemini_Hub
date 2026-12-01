FROM python:3.12-slim

LABEL org.opencontainers.image.source="https://github.com/qwnzkkldsfai/Gemini_Hub"
LABEL org.opencontainers.image.description="Zero-latency context bridge across Antigravity IDE, Gemini Web/Desktop, and Google Drive & Docs"
LABEL org.opencontainers.image.licenses="MIT"
LABEL io.modelcontextprotocol.server.name="io.github.qwnzkkldsfai/gemini-hub"

ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml README.md README.zh-CN.md LICENSE ./
COPY src ./src

RUN pip install --no-cache-dir .

ENTRYPOINT ["gemini-hub", "mcp"]
