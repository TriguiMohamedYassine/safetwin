FROM python:3.12-slim
WORKDIR /app/backend
COPY pyproject.toml ./
COPY src ./src
COPY policies.yaml ./
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir '.[pipeline]' && useradd --create-home safetwin && mkdir -p .data artifacts && chown -R safetwin:safetwin /app
USER safetwin
EXPOSE 8000
CMD ["uvicorn", "safetwin.main:app", "--host", "0.0.0.0", "--port", "8000"]
