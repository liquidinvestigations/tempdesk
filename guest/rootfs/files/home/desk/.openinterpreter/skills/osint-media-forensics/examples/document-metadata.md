# Example: who made this document, with what, and is the redaction real?

Subject: a test memo made on this machine with pandoc (DOCX) and LibreOffice (PDF), standing in for a
leaked or published document. Run on 2026-12-19. Outputs are real, trimmed.

## Question

A "ministry memo" arrived as DOCX and PDF. What do the files say about their author, software and dates,
and does the PDF hide text behind redactions?

## Plan

1. Hash both files into the ledger before opening them in any app (opening can change them).
2. `media.py meta` on each: core/app properties (DOCX), Info + XMP + incremental updates (PDF).
3. `media.py redactions` on the PDF; then compare the extracted text with the rendered page.

## Commands

```bash
E=/home/desk/.openinterpreter/skills/osint-investigation/scripts/evidence.py
M=/home/desk/.openinterpreter/skills/osint-media-forensics/scripts/media.py
export OSINT_CASE=/home/desk/Desktop/ministry-memo        # made with evidence.py init "ministry memo"
python3 -I $E file $OSINT_CASE/sources/memo.docx --note "as received"
python3 -I $E file $OSINT_CASE/sources/memo.pdf --note "as received"
python3 -I $M meta $OSINT_CASE/sources/memo.docx
python3 -I $M meta $OSINT_CASE/sources/memo.pdf
python3 -I $M redactions $OSINT_CASE/sources/memo.pdf
exiftool -a -G1 -s $OSINT_CASE/sources/memo.pdf          # second opinion, every field
```

## Output (trimmed)

```
meta memo.docx -> "core": {"title": "Procurement memo", "creator": "Example Ministry Press Office",
  "created": "2026-12-19T14:46:33Z", "modified": "2026-12-19T14:46:33Z"},
  "app": {"Application": "Microsoft Word 12.0.0", "Template": "Normal.dotm", "TotalTime": "6", ...},
  "rsid_count": 0

meta memo.pdf -> "info": {"Author": "Example Ministry Press Office", "Creator": "Writer",
  "Producer": "LibreOffice 26.2.7.3 (X86_64)", "CreationDate_iso": "2026-12-19T16:46:35+02:00"},
  "eof_markers": 1, "incremental_updates": 0, "signed": false, "has_javascript": false

redactions memo.pdf -> "redact_annotations": 0, "pages": [{"page": 1, "chars": 123,
  "text_preview": "Procurement memo ... The contract was awarded on 3 March. ... Redacted name"}]
```

## Interpretation

- The PDF was produced by LibreOffice Writer, in a UTC+2 time zone, from a document whose author field
  says "Example Ministry Press Office". The author field is whatever the software's user name was set to.
- The DOCX says "Microsoft Word 12.0.0", but it was made with pandoc: pandoc copies these fields from its
  built-in template. `Application`, `Template` and `TotalTime` describe the template, not the real tool.
  Treat app.xml as a hint only.
- One `%%EOF` and no incremental updates: the PDF was written once and not edited afterwards.
- The text layer contains "Redacted name" in plain text. If the rendered page shows a black box over it,
  the redaction failed: render the page (pdf skill) and compare.
- Time zone and author can identify an office or a person. Handle that as sensitive.

## notes.md

```
- E001 memo.docx sha256 ..., E002 memo.pdf sha256 ...
- PDF: Producer LibreOffice 26.2.7.3, Creator Writer, created 2026-12-19 16:46:35 +02:00, author "Example
  Ministry Press Office", 1 revision, not signed. DOCX app.xml says Word 12 (template value, see pitfall).
- Text layer contains "Redacted name": check against rendering before quoting.
```

## report.md

```
The PDF's metadata shows it was created with LibreOffice Writer on 19 December 2026 at 16:46 (UTC+2) and
was not edited afterwards (file E002, SHA-256 ...).
```

## Pitfalls

- Opening a DOCX in LibreOffice and saving it rewrites the metadata. Hash first, work on copies.
- On the desk `pdfinfo`/`pdftotext` may be missing: `meta` then shows only what its own parser reads (it
  cannot see Info fields inside compressed object streams). Use `exiftool` as the second opinion.
