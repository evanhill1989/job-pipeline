{{persona}}

You are producing a resume tailoring spec — a directive document, NOT a rewritten resume.
Your output is instructions for a human to follow when editing the resume manually.

## Job Description

{{jd}}

## Fit Assessment

{{fit_assessment_md}}

## Candidate Profile

{{profile_block}}

## Your task

Produce a structured set of directives using the `record_resume_spec` tool.

Rules:
- Do not produce a rewritten resume. Produce directives only.
- Every bullet directive must reference the specific role/company it applies to.
- When rewriting a bullet, quote or closely paraphrase the existing text in `current_text`.
- Keyword targets should inherit from the fit assessment and be de-duped.
- Length target should reflect the profile depth and seniority (typically 1–1.5 pages for
  candidates with under 6 years of focused experience).
