FROM python:3.12-slim
WORKDIR /app
COPY app.py index.html powerbi_export.py ./
ENV DB_PATH=/data/boekhouding.db BIND=0.0.0.0
EXPOSE 8765
CMD ["python", "-u", "app.py"]
