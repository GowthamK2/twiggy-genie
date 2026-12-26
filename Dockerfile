FROM node:24-bookworm-slim AS frontend-build

WORKDIR /frontend

COPY frontend/package.json frontend/package-lock.json ./

RUN npm ci

COPY frontend/ ./

RUN npm run build


FROM python:3.13-slim-bookworm AS dataset-build

WORKDIR /dataset

ADD https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip /tmp/catalogue.zip

RUN python -c "from pathlib import Path; from zipfile import ZipFile; z=ZipFile('/tmp/catalogue.zip'); out=Path('/dataset/twiggy_genie_v1'); out.mkdir(); wanted={'restaurants.json','restaurants.csv','dishes.json','dishes.csv','intents.json','README.md'}; files={Path(i.filename).name: i for i in z.infolist() if not i.is_dir() and Path(i.filename).name in wanted}; assert set(files)==wanted; [(out/name).write_bytes(z.read(info)) for name,info in files.items()]"


FROM python:3.13-slim-bookworm AS runtime

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV APP_ENV=production
ENV APP_DEBUG=false
ENV PORT=8000

COPY backend/requirements.txt /app/backend/requirements.txt

RUN python -m pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY alembic.ini ./

COPY --from=frontend-build /frontend/dist ./frontend/dist
COPY --from=dataset-build /dataset/twiggy_genie_v1 ./data/twiggy_genie_v1

COPY deploy/start.sh ./deploy/start.sh

EXPOSE 8000

CMD ["sh", "/app/deploy/start.sh"]
