# InvoiceFlow Demo Video Verification (Take 3)

File: `/home/hermes/.hermes/cache/scratch/demo_take_v3/out/invoiceflow_demo.mp4` | MD5: `6752d9b7ce114a64576e33b96805a440` | Size: `47677483 B` (`45.47 MiB`)

## Mechanical Checks
| Check | Measured Value | Expected | Verdict |
|---|---|---|---|
| `verify_demo_video.py` | 14/14 passed | 14/14 passed | PASS |
| Streams | 1 video (`h264` 1920x1080 `yuv420p` 25 fps) + 1 audio (`aac` 48000 Hz 2 ch) | 1+1 exact | PASS |
| Duration & Size / Faststart | `187.24 s`, `45.47 MiB`, `moov` at byte 32 (before `mdat` 143086) | 165-195 s, >5 MB, faststart | PASS |
| Black / Freeze / Silence | 0 `blackdetect` (>0.3s) / 0 `freezedetect` (>3.5s) / 0 `silencedetect` (>3s) | 0 long black, 0 freeze, 0 >3s | PASS |
| Loudness (`ebur128`) | `I=-19.2 LUFS`, `LRA=2.8 LU`, peak `-6.5 dBFS` | Not silent, unclipped | PASS |

## Per-Segment Visual + OCR Audit (`build_manifest.json`, 12/12)
| Segment | Window (s) | UI / Clipped / Data | Quoted OCR Evidence | Verdict |
|---|---|---|---|---|
| `title` (card) | 0.00-13.79 | Cream `#FAFAF5` / No / Real | `An open-source, explainable multi-agent accounts payable platform.` | PASS |
| `problem` (card) | 13.79-28.46 | Cream `#FAFAF5` / No / Real | `InvoiceFlow is a register, not a queue.` | PASS |
| `register` | 28.46-41.75 | Sec-Print / No / Real | `INV-2024-030 Cobalt Logistics $8,750.00 PO-3301` | PASS |
| `settle` | 41.75-62.83 | Sec-Print / No / Real | `Live pipeline stream 09 events COMPLETE` | PASS |
| `record` | 62.83-82.17 | Sec-Print / No / Real | `03 VALIDATION po_match po_match` | PASS |
| `lines` | 82.17-96.60 | Sec-Print / No / Real | `Steel Bracket 10 $15.00 $150.00 v MATCHED` | PASS |
| `duplicate` | 96.60-111.35 | Sec-Print / No / Real | `duplicate_detected 100.0% - @ ms - 16:03:37` | PASS |
| `hold` | 111.35-125.70 | Sec-Print / No / Real | `STAMPED RECEIPT - FINAL DISPOSITION KNOWN SEAL 29CRGO - CONF 98.0%` | PASS |
| `held` | 125.70-135.72 | Sec-Print / No / Real | `New vendor 'Nova Robotics LLC' requires manual verification before payment` | PASS |
| `evidence` | 135.72-161.08 | Sec-Print / No / Real | `TOTAL DECISIONS AUTOMATION RATE AVG CONFIDENCE Low CONFIDENCE` | PASS |
| `architecture` (card) | 161.08-173.21 | Cream `#FAFAF5` / No / Real | `Every node writes its own audit rows.` | PASS |
| `outro` (card) | 173.21-187.16 | Cream `#FAFAF5` / No / Real | `Upload an invoice. Watch four agents reason in writing.` | PASS |

## Named Checks & Story / Card Footers
1. `lines` (**PASS**): `DESCRIPTION arty UNIT PRICE TOTAL PO MATCH` + `Steel Bracket 10 $15.00 $150.00 v MATCHED`.
2. `duplicate` (**PASS**): `05 VALIDATION duplicate_check` + `duplicate_detected 100.0% - @ ms - 16:03:37`.
3. `record` (**PASS**): `03 VALIDATION po_match po_match` + `Extracted vendor, invoice metadata, and line items from the invoice`.
4. `evidence` (**PASS**): `TOTAL DECISIONS AUTOMATION RATE AVG CONFIDENCE Low CONFIDENCE` (`39`, `50%`, `99.7%`, `0`).
5. `held` (**PASS**): `REF 68097016 RULE new_vendor_verification CONF 98.0% SEAL 29CRGO` + `New vendor 'Nova Robotics LLC' requires manual verification before payment`.
- Card footers (bottom 140 px OCR, clean separation below license line, no collision/strike-through): `title`=`SECURITY-PRINT DOCUMENT CONTROL MIT LICENSED`, `problem`=`INVOICEFLOW - EXPLAINABLE AP Q1 / 04`, `architecture`=`INVOICEFLOW - EXPLAINABLE AP 03 / 04`, `outro`=`INVOICEFLOW - EXPLAINABLE AP 04 / 04`. Story flows cleanly (`register` -> `settle` -> `record` -> `lines` -> `duplicate` -> `hold`/`held` -> `evidence` -> `architecture`); all 4 cards match Security-Print styling.

## Audio
Verified: `aac` 48000 Hz stereo, `I=-19.2 LUFS`, `LRA=2.8 LU`, peak `-6.5 dBFS`, 0 silences >3 s. Could not verify: spoken narration intelligibility, pacing, pronunciation, or audio-to-cut sync by ear (no audio playback/ASR run).

```
VIDEO VERDICT: PASS
FILE: /home/hermes/.hermes/cache/scratch/demo_take_v3/out/invoiceflow_demo.mp4
DURATION: 187.24s (expect 165-195)
STREAMS: h264 1920x1080 25fps + aac 48000Hz 2ch
SIZE: 45.47 MiB
BLACK: 0 long stretches
FREEZE: 0 freezes over 3.5 s
SILENCE: 0 stretches over 3 s
UI: old-dark-anywhere=no, empty-state-anywhere=no, clipped-anywhere=no
SCENES: 12 of 12 legible and on-topic
REPORT: docs/qa/VIDEO_VERIFY.md
```
