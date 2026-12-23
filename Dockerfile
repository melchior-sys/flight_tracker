FROM python:3.12-slim

WORKDIR /app
COPY flight_tkg ./flight_tkg
COPY web ./web
COPY .env.example ./.env.example

ENV FLIGHT_TKG_HOST=0.0.0.0
ENV FLIGHT_TKG_PORT=8080
ENV FLIGHT_TKG_DB_PATH=/app/data/flight_tkg.db

EXPOSE 8080
VOLUME ["/app/data"]

CMD ["python", "-m", "flight_tkg", "serve"]
