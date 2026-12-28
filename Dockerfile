FROM python:3.12-slim-bookworm

WORKDIR /app
COPY requirements-serving.txt ./
RUN python -m pip install --no-cache-dir -r requirements-serving.txt
COPY serve_weekly.py neural_weekly.py ensemble_weekly.py WEEKLY_PLANT_DEVELOPMENT_ALPHA_1.json WEEKLY_PLANT_DEVELOPMENT_ALPHA_30.json WEEKLY_PLANT_DEVELOPMENT_ALPHA_150.json WEEKLY_NONLINEAR_DEVELOPMENT.json WEEKLY_SATURDAY_DEVELOPMENT.json ./
COPY models/ ./models/
ENV PYTHONDONTWRITEBYTECODE=1
USER 65532:65532
EXPOSE 8000
CMD ["python", "serve_weekly.py", "--host", "0.0.0.0"]
