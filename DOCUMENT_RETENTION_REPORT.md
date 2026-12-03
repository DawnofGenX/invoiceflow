# Document Retention Report

## Files changed

- `backend/app/config.py`: added `upload_dir: str = "./data/uploads"` (mapped from `UPLOAD_DIR`) and `max_upload_bytes: int = 10 * 1024 * 1024`.
- `backend/app/api/invoices.py`:
  - added filename sanitisation (`_sanitise_filename`: keeps basename, replaces characters outside `[A-Za-z0-9._-]` with `_`, eliminates `..`),
  - enforced the 10 MB upload cap before reading via `Request` `content-length` (`_check_content_length`), `UploadFile.size` / part `content-length`, and bounded chunk reads (`_read_upload_bounded`) returning `413 {"detail": "File exceeds the 10 MB limit"}`,
  - added magic-byte sniffing on the first 16 bytes (`_sniff_media_type`: `%PDF`, `\x89PNG`, `\xff\xd8\xff`, `II*\x00` / `MM\x00*`, `RIFF....WEBP`) after the existing extension allowlist, returning `415 {"detail": "Unsupported file type: expected PDF, PNG, JPEG, TIFF or WebP"}` on mismatch or unknown bytes,
  - retained accepted uploads at `<upload_dir>/<invoice_id>/<sanitised_name>` and stored `<invoice_id>/<sanitised_name>` in `Invoice.file_path`, deleting the temp file in `finally` after the copy attempt; on copy `OSError`, kept pre-retention behaviour (bare sanitised filename in `Invoice.file_path`, temp file deleted) and recorded a `document_retention_error` audit entry,
  - added authenticated `GET /api/invoices/{invoice_id}/document` returning `FileResponse` with sniffed media type and `Content-Disposition: inline; filename="…"`, or `404` when missing/outside `upload_dir`.
- `backend/app/api/maintenance.py`: updated `_owned_invoice_ids` to match both legacy bare filenames and `<invoice_id>/<filename>` paths for harness cleanup, and removed retained upload directories for deleted harness invoices.
- `backend/tests/conftest.py`: added an autouse fixture (`_isolate_upload_dir`) pointing `settings.upload_dir` at pytest `tmp_path` so tests never write into the repository.
- `backend/tests/test_documents.py`: added 12 tests covering retention, magic-byte sniffing, auth gating, 413 oversize, 415 mismatch/unknown (with no DB row left behind), 404 missing file, path traversal neutralisation (`..%2F`, `../../x`), legacy bare-filename 404, outside-`upload_dir` 404, batch retention, and copy-failure fallback.
- `frontend/lib/api.ts`: added `ApiError` (carrying HTTP `status` and parsed `detail`), extracted authenticated `fetchResponse`, and added `api.fetchDocument(id)` returning `{ url, type }` via `URL.createObjectURL(blob)`.
- `frontend/components/InvoiceDetail.tsx`: added the `SourceDocument` block inside the `Source text (OCR)` card above the OCR text, showing `"Retrieving document…"` while loading, `<img>` (`max-h-[420px] w-full bg-paper object-contain`) or `<iframe>` (`h-[420px] w-full`) with an `"Open"` new-tab link, and rendering 404 responses as a quiet note.
- `.gitignore`: already contained `data/` and `backend/data/`.

## Verification results

- `cd /home/hermes/invoiceflow-wt-docs/backend && LLM_STUB=1 .venv/bin/python -m pytest -q` -> **82 passed** in 32.82s (0 failures, 0 skipped).
- `cd /home/hermes/invoiceflow-wt-docs/frontend && npx tsc --noEmit && npm run lint` -> passed with exit code 0 (0 TypeScript errors, 0 ESLint warnings/errors).

## Exact 404 sentence

```
The source document was not retained for this invoice
```

Returned with HTTP `404` as `{"detail": "The source document was not retained for this invoice"}`.

## How the blob URL is revoked

In `frontend/components/InvoiceDetail.tsx`, `SourceDocument` (keyed by `invoice.id`) tracks `objectUrl` inside its `useEffect`:
1. If the component unmounts (or `id` changes, or React StrictMode tears down an in-flight mount) before `api.fetchDocument(id)` resolves, the `.then(...)` handler sees `live === false` and immediately calls `URL.revokeObjectURL(doc.url)` without storing it.
2. When `live === true`, `objectUrl` is saved in the effect closure; on unmount or `id` change, the `useEffect` cleanup function calls `URL.revokeObjectURL(objectUrl)`.

## Rows that cannot be served and why

| Row category | `Invoice.file_path` / disk state | HTTP status & reason |
|---|---|---|
| Seeded demo invoices (`INV-2024-900`, `INV-2024-010`, `INV-2024-020` in `backend/app/api/seed.py`) | `file_path` is `None` | `404` (`The source document was not retained for this invoice`): created programmatically without an uploaded file. |
| Legacy rows created before document retention | Bare filename (e.g. `"invoice.pdf"`) with no `<upload_dir>/<invoice_id>/...` file on disk | `404` (`The source document was not retained for this invoice`): only the client filename was stored and the temp file was unlinked. |
| Uploads whose copy to `upload_dir` failed (`OSError`) | Bare sanitised filename stored; no file in `upload_dir`; `document_retention_error` recorded in `audit_logs` | `404` (`The source document was not retained for this invoice`): upload succeeded with pre-retention fallback, so no file exists on disk. |
| Invoices whose retained file was deleted or moved outside `upload_dir` | `<invoice_id>/<name>` missing on disk, or `file_path` resolves outside `upload_dir` | `404` (`The source document was not retained for this invoice`): failed prefix containment (`is_relative_to`) or `is_file()` check. |
| Unknown invoice IDs | No matching `Invoice` row | `404` (`Invoice not found`): invoice record does not exist. |
