FROM python:3.14.6-slim@sha256:7bec7ddcddeff7975d6ba9b4be7dd6f6b2f55e7491539145e2978f7f97ce9144

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PORT=10000 MUSICALOT_ENV=production
WORKDIR /app
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin musicalot
COPY requirements-production-lock.txt ./
RUN pip install --no-cache-dir -r requirements-production-lock.txt
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --no-deps .
USER musicalot
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD python -c "import os,urllib.request,urllib.parse; origin=os.environ.get('MUSICALOT_PUBLIC_URL') or os.environ['RENDER_EXTERNAL_URL']; r=urllib.request.Request('http://127.0.0.1:'+os.environ.get('PORT','10000')+'/readyz',headers={'Host':urllib.parse.urlsplit(origin).netloc}); urllib.request.urlopen(r,timeout=4)"
CMD ["musicalot", "serve"]
