FROM mirror.gcr.io/library/python:3.14-alpine3.25
COPY requirements.txt /app/
# pip only installs: it leaves the image with what it vendors (setuptools 70.3.0's
# pkg_resources, which scanners flag as CVE-2025-47273).
RUN pip install --no-cache-dir -r /app/requirements.txt && pip uninstall -y pip
COPY controller.py /app/
WORKDIR /app
CMD ["python3", "controller.py"]
