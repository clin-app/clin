# Piattaforma Clin: account, cruscotto, scrittura con Gemini in UE (vedi deploy/README.md).
# Si costruisce dalla cartella principale:  docker build -f piattaforma/Dockerfile -t clin-piattaforma .
FROM python:3.12-slim

RUN pip install --no-cache-dir PyMuPDF==1.28.0 tzdata cryptography==48.0.0 "pymongo[srv]==4.20.3" \
 && useradd --system --uid 10001 --home-dir /nonexistent clin \
 && install -d -o clin /dati_clin

WORKDIR /opt/clin
COPY anonymize_engine.py clin_formati.py clin_lingue.py clin_llm.py clin_ner.py clin_ocr.py clin_modelli.py clin_ospedale.py ./
COPY assets/logo.svg assets/AlbertSans.woff2 assets/
COPY piattaforma piattaforma

ENV CLIN_ARCHIVIO=/dati_clin/piattaforma.db \
    CLIN_LLM=0 \
    PYTHONDONTWRITEBYTECODE=1
# account e conteggi: un disco persistente in UE
VOLUME ["/dati_clin"]
USER clin
EXPOSE 8080
HEALTHCHECK CMD python -c "import socket; socket.create_connection(('127.0.0.1', 8080), 2)"
CMD ["python", "piattaforma/server.py"]
