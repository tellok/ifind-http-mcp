FROM python:3.13-alpine
ARG VERSION
LABEL org.opencontainers.image.source="https://github.com/tellok/ifind-http-mcp" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.description="Unofficial MCP adapter for the iFinD HTTP API"
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY server.py skill_resources.py skill_http_catalog.py catalog.json bundled-skills.json VERSION ./
USER 65532:65532
ENTRYPOINT ["python3", "/app/server.py"]
