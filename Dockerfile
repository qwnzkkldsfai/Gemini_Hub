FROM python:3.12-slim

LABEL org.opencontainers.image.source="https://github.com/qwnzkkldsfai/Gemini_Hub"
LABEL org.opencontainers.image.description="On-demand 8-tool stdio MCP context bridge across Antigravity, Gemini Web/Desktop/Mobile/Sidebar, and Google Drive, Docs & Tasks"
LABEL org.opencontainers.image.licenses="MIT"
LABEL io.modelcontextprotocol.server.name="io.github.qwnzkkldsfai/gemini-hub"

ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml README.md README.zh-CN.md LICENSE ./
COPY src ./src

RUN pip install --no-cache-dir .

ENTRYPOINT ["gemini-hub", "mcp"]
