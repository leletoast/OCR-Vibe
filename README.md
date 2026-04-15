# OCR-Vibe

OCR-Pipeline fuer Ordnungsbussenfaelle in der Rechtsschutz-Versicherung.

Die Pipeline liest eingehende Fallanmeldungen als `.eml`-Dateien, extrahiert
Anhaenge (PDF / JPG / PNG / TIFF), laesst sie von **Google Document AI** per
OCR verarbeiten und postet das strukturierte Fall-JSON an ein nachgelagertes
Fallmanagementsystem.

```
.eml (Input)  ──►  E-Mail-Parser  ──►  Google Document AI  ──►  Case JSON  ──►  REST POST
                                                                      │
                                                                      └──► lokales Backup
```

## Ordnerstruktur

```
OCR-Vibe/
├── src/ocr_vibe/
│   ├── config.py         # .env-Konfiguration
│   ├── models.py         # pydantic-Datenmodelle (Case, Attachment, OCRResult)
│   ├── email_parser.py   # .eml → Metadaten + Rohanhaenge
│   ├── ocr_client.py     # Google Document AI Wrapper
│   ├── publisher.py      # HTTP-POST mit Retry
│   ├── pipeline.py       # Orchestrierung
│   └── __main__.py       # CLI: `python -m ocr_vibe run|process`
├── tests/                # pytest, alle Cloud-Calls gemockt
├── input/                # eingehende .eml (wird erzeugt)
├── processed/            # erfolgreich verarbeitete .eml
├── failed/               # fehlgeschlagene .eml
├── output/               # JSON-Backups pro Fall
└── .env.example
```

## Setup

### 1. Python-Umgebung

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Google Cloud Document AI einrichten

1. **Projekt anlegen** in der [GCP Console](https://console.cloud.google.com/).
2. **Document AI API aktivieren**:
   ```bash
   gcloud services enable documentai.googleapis.com
   ```
3. **Processor anlegen** (Console → Document AI → Create Processor):
   - Typ: **Document OCR** (generisches OCR, passt fuer Bussenzettel / Rapporte)
   - Region: **EU** (fuer CH-Versicherung relevant, Datenhaltung in Europa)
   - ID notieren (`Processor details` → `Copy ID`).
4. **Service Account** mit Rolle `Document AI API User` anlegen und JSON-Key
   herunterladen. In `./secrets/gcp-sa.json` ablegen.
5. `.env` anlegen:
   ```bash
   cp .env.example .env
   # Werte eintragen: GCP_PROJECT_ID, GCP_PROCESSOR_ID, DOWNSTREAM_URL, ...
   ```

### 3. Pipeline starten

```bash
# Einzelne Mail verarbeiten (praktisch fuer Debug)
python -m ocr_vibe process ./input/fallanmeldung.eml

# Alle Mails im Input-Ordner verarbeiten
python -m ocr_vibe run
```

Pro Mail schreibt die Pipeline:
- `output/<case_id>.json` – Backup des Fall-JSON
- verschiebt die Mail nach `processed/` (Erfolg) oder `failed/` (Fehler)
- sendet das JSON via `POST` an `DOWNSTREAM_URL`

## Case-JSON-Format

Das ans Fallmanagementsystem geschickte JSON:

```json
{
  "case_id": "a3f1...c9",
  "case_type": "ordnungsbusse",
  "source": "email",
  "email": {
    "message_id": "<abc@domain>",
    "from_address": "versicherter@example.ch",
    "to_addresses": ["rechtsschutz@example.ch"],
    "subject": "Busse vom 01.04.2026",
    "received_at": "2026-04-15T08:00:00+02:00",
    "body_text": "Ich habe folgende Busse erhalten..."
  },
  "attachments": [
    {
      "filename": "bussenzettel.pdf",
      "content_type": "application/pdf",
      "size_bytes": 184203,
      "kind": "pdf",
      "sha256": "...",
      "ocr": {
        "full_text": "...",
        "pages": [
          {"page_number": 1, "text": "...", "language": "de", "confidence": 0.97}
        ],
        "mime_type": "application/pdf",
        "processor": "google-document-ai",
        "processed_at": "2026-04-15T08:00:12Z"
      },
      "ocr_error": null
    }
  ],
  "pipeline_version": "0.1.0",
  "created_at": "2026-04-15T08:00:12Z"
}
```

## Tests

```bash
pytest
```

Die Tests mocken Document AI und den Downstream-Endpoint – du brauchst also
keine Cloud-Credentials, um die Pipeline-Logik lokal zu validieren.

## Design-Entscheidungen

- **Fehlertoleranz**: OCR-Fehler pro Anhang halten die Pipeline nicht an.
  Der Anhang bekommt `ocr_error` gesetzt, die anderen werden normal verarbeitet.
  Downstream-Fehler verschieben die Mail nach `failed/`.
- **Deterministische `case_id`**: SHA-256 der Roh-Mail-Bytes. Dieselbe Mail
  erzeugt dieselbe ID – hilft bei Idempotenz gegen Duplikate im FMS.
- **Lokales Backup**: Jeder Fall wird als JSON in `output/` abgelegt, auch
  wenn der Downstream-POST erfolgreich war. Erleichtert Replay & Audit.
- **Retries**: Document AI hat 3 Versuche (exp. Backoff 2-16s),
  HTTP-Publisher retriggert nur bei Netzwerkfehlern und 5xx (4 Versuche).
- **DI-freundlich**: `OCRClient` und `CasePublisher` sind `Protocol`-Typen
  → Tests spritzen Fakes, Produktion nutzt `DocumentAIClient` /
  `HttpCasePublisher`.

## Naechste Ausbaustufen (ausserhalb Scope)

- Juristische Klassifikation der OCR-Ergebnisse (LLM-Schritt nach dieser Pipeline)
- Extraktion strukturierter Felder (Busshoehe, Tatdatum, Behoerde)
  via Document AI *Custom Extractor* oder LLM
- IMAP / MS Graph Ingestion statt Ordner-Polling
- Async-Verarbeitung + Batch-API fuer PDFs > 30 Seiten
