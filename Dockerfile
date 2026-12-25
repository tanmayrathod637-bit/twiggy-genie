FROM node:24-slim AS build
WORKDIR /src
COPY package*.json ./
RUN npm ci
COPY *.tsx *.ts ./
RUN npm run build
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
COPY data ./data
COPY web ./web
COPY --from=build /src/web/app.js ./web/app.js
RUN useradd --create-home twiggy && chown twiggy /app
USER twiggy
EXPOSE 8000
CMD ["sh","-c","exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
