FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ARG INSTALL_LOCAL_SEMANTICS=0
COPY requirements-ai.txt .
RUN if [ "$INSTALL_LOCAL_SEMANTICS" = "1" ]; then pip install --no-cache-dir -r requirements-ai.txt; fi
COPY app ./app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
