FROM python:3.11-slim
WORKDIR /rail
COPY . .
ENV PYTHONPATH=/rail/src PYTHONDONTWRITEBYTECODE=1
CMD ["python3", "-m", "railvec", "serve", "--host", "0.0.0.0"]
