FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y default-mysql-client
WORKDIR /app
COPY app-tier/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app-tier/ .
COPY database/schema.sql .
EXPOSE 5000
CMD MYSQL_PWD="$DB_PASSWORD" mysql -h "$DB_HOST" -u "$DB_USER" < schema.sql && exec gunicorn --workers 1 --threads 8 --bind 0.0.0.0:5000 app:app
