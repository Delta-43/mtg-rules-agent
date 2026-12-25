FROM python:3.14-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app_api/ ./app_api/
COPY core_config/ ./core_config/
COPY llm_agent/ ./llm_agent/

# Inside a container this is the only useful address. Who can reach it is
# decided by the published port: see BIND_ADDRESS in core_config/settings.py.
ENV HOST=0.0.0.0
EXPOSE 8000

CMD ["python", "-m", "app_api"]
