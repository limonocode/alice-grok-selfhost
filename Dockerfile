FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd -g 10001 alice && useradd -u 10001 -g alice --no-create-home alice \
    && install -d -m 0700 -o alice -g alice /var/lib/alice
COPY app.py settings.py skill.py storage.py content_policy.py provider.py ./
COPY templates/ templates/
COPY static/ static/
USER alice
CMD ["gunicorn", "--no-control-socket", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "6", "app:create_app()"]
