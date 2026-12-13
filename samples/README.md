# Sanad demo corpus

This folder contains a small, fictional policy suite used to demonstrate Sanad
without exposing real documents. Everything here is synthetic: **Nour Financial
Group / مجموعة نور المالية is not a real company**, and the names, systems,
email addresses, and figures are invented.

The corpus is committed so a clone can be seeded immediately. It is generated
by [`scripts/make_demo_corpus.py`](../scripts/make_demo_corpus.py); edit that
script and run `make samples` if you want to change the content.

## Documents

| File | Format | Language | Size | What it demonstrates |
| --- | --- | --- | --- | --- |
| `nour_data_protection_policy_en.pdf` | PDF, 17 pages | English | 92 KiB | Full policy with definitions, roles, security controls, retention, breach response, transfers, vendors, and revision history. |
| `nour_siyasat_himayat_aldata_ar.pdf` | PDF, 13 pages | Arabic (RTL) | 112 KiB | Arabic counterpart with RTL cover, contents, tables, and policy articles. |
| `nour_incident_response_plan_mixed.pdf` | PDF, 13 pages | English + Arabic | 100 KiB | Mixed-language incident plan with severity tables, evidence handling, and notification timelines. |
| `nour_records_retention_schedule.md` | Markdown | English | 4 KiB | Retention schedule with 16 record categories, legal holds, and disposal standards. |
| `nour_vendor_risk_assessment.docx` | DOCX | English | 38 KiB | Vendor assessment with risk tier, controls, subprocessors, findings, and conditional approval. |
| `nour_employee_privacy_notice_ar.txt` | Plain text | Arabic | 4 KiB | Employee privacy notice with retention, monitoring, and data-subject rights. |

The PDFs intentionally keep one policy article per page. This makes page
citations and bounding-box highlights easy to inspect in the review UI.

## Load the corpus

From the repository root:

```bash
# First run: create .env, install dependencies, and start the app
cp .env.example .env

# Ingest the corpus and run the example reviews
make seed

# Re-ingest from a clean local database
make seed-reset
```

`make seed` prints every document ID, page count, and chunk count, then runs the
demo questions below. A line ending in `checks=ok` means the expected evidence
was found. The frontend is at **http://localhost:3000**.

To seed a running API instead of the in-process runtime:

```bash
PYTHONPATH=backend .venv/bin/python scripts/seed_demo.py \
  --api --base-url http://localhost:8000
```

The API path is useful for Docker Compose. `--reset` is only supported in
direct mode; remove the local database or Compose volume to reset an API
deployment.

## Demo questions

These are the questions the seeder runs. They cover English, Arabic, mixed
language, table retrieval, cross-document retrieval, and an unsupported
question that should not be answered with invented facts.

| Label | Question | Expected evidence |
| --- | --- | --- |
| `breach-window` | Within what time must NFG notify the competent supervisory authority of a notifiable personal data breach? | English policy, p.10: notify the supervisory authority **within 72 hours** of becoming aware. |
| `cctv-retention` | How long may CCTV footage be retained? | English policy, p.11: CCTV footage is kept for **30 days**. |
| `encryption` | What encryption standard applies to personal data at rest? | English policy, p.9: **AES-256** for databases, object storage, backups, and portable media. |
| `vendor-audit` | Must high-risk vendors be audited every year? | English policy, p.13: high-risk vendors are **audited annually** and the report is reviewed by Third-Party Risk. |
| `cross-border` | What approvals and assessments are required before transferring personal data outside the Kingdom? | English policy, p.12: **transfer impact assessment** plus **CPO written approval** before the first transfer. |
| `retention-ar` | كم مدة الاحتفاظ بسجلات الموظفين بعد انتهاء الخدمة؟ | Arabic employee notice, p.6: **سبع سنوات** بعد انتهاء الخدمة. |
| `transfer-ar` | ما هي الموافقة المطلوبة قبل نقل البيانات الشخصية خارج المملكة؟ | Arabic policy, p.12: **موافقة خطية مسبقة من مسؤول حماية البيانات** قبل أول نقل. |
| `rights-mixed` | خلال كم يوماً يجب الرد على طلب صاحب البيانات؟ How long does the team have to answer a data subject request? | Arabic notice p.8 and English policy p.8: answer within **30 calendar days / ٣٠ يوماً تقويمياً**. |
| `refusal` | What is the exact administrative penalty for a data breach? | No amount is stated. The result is **insufficient evidence**, not a fabricated penalty. |

## Suggested walkthrough

1. Open the document list and point out the English PDF, Arabic PDF, mixed
   incident plan, retention schedule, vendor DOCX, and Arabic text notice.
2. Ask the `breach-window` question. Select the English policy and the incident
   plan. Open the citation to show the highlighted clause on p.10.
3. Ask `cctv-retention` and show the table row citation. The same question also
   retrieves the Markdown retention schedule, demonstrating cross-document
   evidence.
4. Ask `retention-ar` and switch the interface direction. The Arabic notice is
   cited with the correct RTL quote and page.
5. Ask `rights-mixed` to show one review producing Arabic and English evidence
   for the same requirement.
6. Ask `refusal` and explain that the app reports insufficient evidence instead
   of inventing a number.
7. Open the vendor DOCX question `vendor-audit` to show a non-PDF source with a
   page citation.

## Regenerate

```bash
make samples
```

This rewrites the six files in this folder. It needs the backend dependencies,
including PyMuPDF and python-docx, plus a Unicode Arabic font. On macOS the
generator uses `Arial Unicode.ttf`; on Linux it looks for Noto Naskh Arabic or
Noto Sans Arabic.

Arabic PDFs use spelled-out numbers in Arabic prose and tables. Extracting
Arabic-Indic digits from some PDF renderers can reorder words visually, so
spelling the numbers keeps quotes clean and searchable while preserving the
same meaning for a demo.

## Fictional-use notice

The corpus is provided for product demonstration only. It is not legal,
privacy, or security advice. Replace every document and contact detail before
using Sanad with real data.
