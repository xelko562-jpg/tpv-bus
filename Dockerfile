FROM python:3.13-slim

WORKDIR /app

# Copiar solo lo necesario para el backend
COPY backend/ ./backend/
COPY database/ ./database/
COPY admin-web/ ./admin-web/

# Puerto por defecto
ENV TPV_HOST=0.0.0.0
ENV TPV_PORT=8080

EXPOSE 8080

CMD ["python", "backend/app.py"]
