FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1
WORKDIR /app
COPY --chmod=0444 monitor.py fetch_page.py watch.py ./
COPY --chmod=0444 examples/before.html examples/after.html ./examples/
RUN chmod 0755 /app /app/examples && mkdir -m 0700 .monitor && chown 10001:10001 .monitor
USER 10001:10001
CMD ["python", "monitor.py", "demo"]
