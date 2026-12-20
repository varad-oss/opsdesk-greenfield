# Documents

Machine 3 owns this module. Other modules use `opsdesk.documents.public`.

## Local setup

The API process needs a private, writable `OPSDESK_FILE_STORE_DIR` shared with workers. Keep this directory outside public web roots. The application uses an agency-specific directory and content digest, verifies the hash on read and limits uploads to 10 MiB. PDFs must be unlocked and contain at most 12 pages. PNG and JPEG inputs must be single images of at most 16 megapixels.

PDFs with selectable text use pypdf. Scanned pages render locally with PDFium. For scanned pages and images, provide the Tesseract executable with English language data on the server PATH. If it is missing, the UI asks for a PDF with selectable text. The shared model gateway accepts text. OCR output is passed to the vision-tier extraction purpose as untrusted text. This does not supply raw images to a multimodal model.

## Synthetic evidence

From the backend directory run the following commands.

```sh
uv run python -m opsdesk.documents.testing --out ../evidence
uv run pytest -q -s tests/documents
```

The generator writes eight clearly marked specimen PDFs and one expected JSON file per PDF. Use `--fixtures` only when regenerating scripted gateway responses. The browser test uses the generated injected voucher. The field accuracy test reads each PDF independently of model fixtures and compares the parser output against 26 expected values. Its result applies to this synthetic pack only.

To review the flagship discrepancy, attach `si421_notice.pdf` to a ticket for `TBOH-418230`, then choose **Analyze document**. The two travellers, SI 421 and BOM-DXB match. The printed PNR ends in 2 while the agency note ends in Z. Dates in these specimens use the December 2026 demo window. The seeded stay moves with the scenario clock, so a different rehearsal date may also flag a date mismatch.

## Boundaries

Unknown scripted inputs use the local label parser. The parser covers labelled English documents with ISO dates and INR totals. Confidence values are estimates. Document numbers in supported labelled fields are masked except for four trailing characters. The original file remains sensitive. Review the source before acting on an unmatched or incomplete field. The tests substitute OCR output for image recognition and exercise the missing-reader path.

OpenAI Codex assisted with implementation, tests and documentation.
