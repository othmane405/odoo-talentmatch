# TalentMatch AI

TalentMatch AI is an Odoo Recruitment extension for reviewing evidence related
to job skills. It combines multilingual MiniLM passage retrieval and Qwen3
contextual assessment, then checks each returned quotation against the CV text.
It is a decision-support tool; it does not rank candidates for hiring or make
recruitment decisions.

## Architecture

```mermaid
flowchart LR
    A[Odoo application and PDF attachment] --> B[PDF text extraction]
    B --> C[Sentence chunks]
    C --> D[MiniLM semantic retrieval plus literal-mention retrieval]
    D --> E[Qwen3 skill-level classification]
    E --> F[Exact quotation verification]
    F --> G[Atomic Odoo result update]
    G --> H[Evidence cards and candidate comparison]
    G --> I[Append-only analysis attempts]
    I --> J[Human skill verdict and audit trail]
```

### Evidence statuses

- **Démontrée**: Qwen3 found a concrete, relevant action and returned a quote
  that exactly occurs in a supplied CV passage.
- **Mention seule**: the skill is cited but the available passage does not
  demonstrate its practical use.
- **Non repérée**: no useful passage was provided to the model.
- **À vérifier**: the model's quote is missing or cannot be verified.

MiniLM similarity is retrieval metadata only. It is not a confidence score,
proof of proficiency, or probability of job success. The dashboard score is
the percentage of expected skills classified as demonstrated with a verified
quote. It is not a hiring recommendation.

The TalentMatch menu opens a data-backed dashboard with current-analysis
coverage, PDF attachment counts, score distribution, applicants by job,
descriptive candidate lists, skill evidence aggregates, and recent analysis
history. Stale and failed results are excluded from score aggregates. The
candidate list, graph, pivot, comparison, and full analysis history remain
available from the dashboard.

## Local services and dependencies

- Odoo 20 with `hr_recruitment` and `hr_recruitment_skills`.
- Ollama reachable from the Odoo server at `http://127.0.0.1:11434/api/chat`,
  with `qwen3:8b` available.
- Python packages already used by the module: `sentence-transformers`,
  `torch`, and `PyPDF2`.
- The multilingual embedding model
  `paraphrase-multilingual-MiniLM-L12-v2` must be available to the Odoo Python
  environment.

Ollama calls are synchronous and can hold an Odoo request open. The timeout is
240 seconds per request, and the model evaluates small skill batches. A
PostgreSQL transaction-scoped advisory lock prevents two workers from
analyzing the same application at once. The "analyzing" state is not committed
while the synchronous request is running, so the interface does not provide
live progress updates.

## Result retention and privacy

- A failed re-analysis does not clear the last successful score, evidence, CV
  text, or successful-analysis date. The last attempt and its error are stored
  separately.
- Each successful analysis records the job, expected skill names, and source
  PDF attachment identity, checksum, and modification time. A changed job,
  skill set, attachment, or PDF content checksum marks the result as stale.
  Metadata-only attachment timestamp changes do not invalidate an unchanged
  PDF. Stale results are hidden from score aggregates and rejected for
  comparison until the CV is analyzed again.
- Successful and failed attempts are recorded in `talentmatch.analysis`.
  Historical JSON contains skill evidence and summary counts, but not another
  full copy of the extracted CV.
- The current applicant record retains extracted CV text and evidence. These
  are personal data: restrict Recruitment access, configure appropriate
  database backups/retention, and delete or anonymize applicant data under the
  organization's retention policy.
- Analysis, review, and audit records are restricted to Recruitment officers
  and scoped to allowed companies. Audit entries cannot be edited or deleted
  through the model interface; deleting the parent applicant removes linked
  analysis records through database relations.
- No CV data is sent to a third-party hosted API by this module; the configured
  Ollama endpoint is local. Verify network and backup policies in the target
  environment before using real candidate data.

## Human review

Each successful analysis creates a separate skill-level review row with the
original AI status, explanation, and verified quote. A recruiter may record a
human status and comment without overwriting the AI verdict. Changes create
audit entries with the prior/new status, prior/new comment, user, and time.
Human verdicts are not fed back into the model automatically.

## Candidate comparison

Select at least two analyzed candidates from the TalentMatch list and choose
**Comparer les preuves**. The comparison is limited to one job and displays
skill statuses and verified excerpts side by side. It does not sort, rank, or
recommend candidates. Missing skills in a snapshot are shown as not evaluated,
not inferred to be absent.

## Tests

Pure benchmark scoring tests do not require Odoo, PostgreSQL, MiniLM, or
Ollama:

```powershell
python -m unittest discover -s benchmark -p "test_*.py"
```

Odoo transaction tests cover failure retention, successful snapshots,
advisory-lock behavior across two PostgreSQL sessions, invalid citations,
incomplete model output, and stale-analysis detection after CV or skill
changes. Run them only against a disposable test database:

```powershell
& "C:\Program Files\Odoo 20.0.20261007\python\python.exe" `
  "C:\Program Files\Odoo 20.0.20261007\server\odoo-bin" `
  -c "C:\path\to\odoo-test.conf" -d TalentMatchTest `
  -u talentmatch --test-enable --stop-after-init
```

Do not point this test command at the demonstration database. The automated
tests mock Qwen3 and do not claim to validate the live Odoo UI or actual model
quality.

## Synthetic benchmark

[`benchmark/synthetic_cases.json`](benchmark/synthetic_cases.json) contains
fictional, annotated snippets for multilingual skill reasoning, including
semantic paraphrases, mention-only cases, and near-neighbor false positives.
It is not a representative population of real CVs.

The evaluator requires one prediction for every case and rejects unknown,
duplicate, or missing case IDs. Supply a JSON array with this shape:

```json
[
  {
    "case_id": "TM001",
    "predicted_status": "demonstrated",
    "evidence": "Exact quotation from the case text."
  }
]
```

Run `python benchmark/score.py --predictions predictions.json --output report.json`.
Metrics describe only the predictions supplied for this synthetic dataset.
No benchmark score is published by the repository because the engine has not
yet been run against the full dataset with collected predictions. Annotation
choices are illustrative and should be independently reviewed before academic
evaluation.

## Known limitations

- Scanned PDFs require OCR; OCR is not implemented.
- Evidence provenance identifies a numbered text passage, not a PDF page or
  CV section.
- Staleness tracks the selected PDF's attachment identity and content
  checksum, the linked job, and its expected skill names. Changes to other job
  content do not invalidate the analysis.
- Experience duration, skill weighting, model calibration, bias evaluation,
  large-scale throughput, and production retention automation are not
  implemented.
- Semantic retrieval still has a top-passage limit. A literal skill mention
  is also retrieved, but completeness on long or poorly extracted CVs is not
  guaranteed.
- Human review is available for skill verdicts, but no multi-reviewer workflow
  or disagreement-resolution policy is enforced.
- Odoo view rendering and the full analysis from the browser must be verified
  in a disposable Odoo test database and then manually in the target UI.
