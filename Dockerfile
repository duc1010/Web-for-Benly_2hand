FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY tests ./tests
COPY index.html app.js products.js style.css admin.html admin.js v3-admin.html v3-admin.js v31-admin.css v3-store.js ./
COPY assets ./assets
COPY scripts/prepare_design.py /tmp/prepare_design.py
RUN python /tmp/prepare_design.py /app/assets/design
RUN mkdir -p /data/media /imports
EXPOSE 8000
CMD ["uvicorn","backend.main:app","--host","0.0.0.0","--port","8000"]
