FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /app
RUN python -m pip install --no-cache-dir \
    fastmcp==4.1.3 mcp==2.3.0 uvicorn==0.54.0

COPY server.py login.html .
CMD ["python", "server.py"]
