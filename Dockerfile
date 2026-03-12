FROM mcr.microsoft.com/playwright/python:v1.49.0-noble

WORKDIR /app
COPY pyproject.toml .
COPY src/ src/
RUN pip install --no-cache-dir .

VOLUME /data
EXPOSE 4040

ENTRYPOINT ["python", "-m", "akashic"]
