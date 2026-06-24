# Pipeline Spec: SE / PSE Job Application Automation

> **Purpose of this document.** A complete architectural and implementation spec for an automated, multi-stage LLM pipeline that ingests a raw job description (JD) plus a small set of company-research URLs and produces five deliverables: Fit Assessment, Company & Role Research Brief, Resume Tailoring Spec, Cover Letter Draft, and Interview Prep Brief. This document is the handoff to Claude Code for build.

---

## 1. Overview

### 1.1 What this pipeline is

A local, file-driven Python CLI that runs each JD through a fixed sequence of bounded LLM calls. Each stage reads only the inputs it needs, produces a typed structured output, and writes both a machine-readable JSON file and a human-readable Markdown file to a per-run directory. There is one mandatory human review checkpoint after Stage 1 (Fit Assessment); the user reviews and optionally edits that markdown, then resumes the pipeline to run Stages 2–5.

### 1.2 Architectural pillars (load-bearing constraints)

1. **Stage isolation.** Every stage is its own LLM call with a freshly-constructed prompt. Nothing accumulates a conversation; nothing carries hidden state across the API boundary. The only shared state lives on disk in the run directory.
2. **Explicit, typed contracts.** Each stage has a Pydantic input contract and a Pydantic output contract. Downstream stages declare which prior outputs they consume — no implicit "context window" passing.
3. **One human checkpoint, file-mediated.** After Stage 1, the pipeline halts. The user edits a markdown file. On `resume`, downstream stages consume the _edited_ markdown as ground truth (the post-edit content overrides the pre-edit JSON).
4. **Simplest viable build.** No orchestration framework (no LangChain, no LlamaIndex, no Prefect). Plain Python with explicit stage functions, Pydantic, the Anthropic SDK, and a few small utilities. Files are the database.

### 1.3 What's deferred / out of scope for V1

- Multi-JD batch processing (the design is single-JD; batch is a thin wrapper later)
- A web UI (CLI only)
- Resume rendering (Stage 3 produces a _spec_ — actual resume editing is a separate workflow)
- Calendar/ATS integrations
- Profile auto-update from new JD outcomes
- Vector store / RAG over a profile corpus (the profile is small enough to fit in a prompt — see §5)

---

## 2. Decisions Locked

| Area               | Decision                                                                                   | Why                                                                                                                                          |
| ------------------ | ------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------- |
| Language           | Python 3.11+                                                                               | Best Anthropic SDK ergonomics; Pydantic v2; type hints; what Claude Code writes well.                                                        |
| LLM provider       | Anthropic API direct                                                                       | Handing to Claude Code in VSCode; native fit; no abstraction layer.                                                                          |
| Default model      | `claude-sonnet-4-6`                                                                        | Strong reasoning at lower cost; sufficient for stages 2, 3, 5.                                                                               |
| Premium model      | `claude-opus-4-7`                                                                          | Used for Stage 1 (Fit Assessment) and Stage 4 (Cover Letter) — these drive everything else and benefit most from top-tier reasoning/writing. |
| Structured outputs | Tool-use with forced `tool_choice`                                                         | Anthropic's most reliable structured-output path; Pydantic → JSON Schema → tool definition.                                                  |
| CLI framework      | `typer`                                                                                    | Cleaner than `argparse`, less ceremony than `click`.                                                                                         |
| Schema/validation  | `pydantic` v2                                                                              | Industry standard; serialization free.                                                                                                       |
| URL fetching       | `httpx` + `trafilatura`                                                                    | Fetch + readable-content extraction. No headless browser; sites that need JS rendering are out of scope.                                     |
| Config / profile   | YAML (`pyyaml`)                                                                            | Editable; multi-line strings; works with Pydantic loaders.                                                                                   |
| State persistence  | Per-run directory; YAML for state, JSON for stage outputs, MD for human-readable artifacts | Filesystem is the database.                                                                                                                  |
| Logging            | stdlib `logging` + a single rotating file in each run dir                                  | Sufficient at this scope.                                                                                                                    |
| Tests              | `pytest` + `respx` (httpx mocking) + recorded fixtures for LLM responses                   | Light coverage; not the focus.                                                                                                               |
| Orchestration      | Plain Python; each stage is a function `run(state) -> StageOutput`                         | No framework needed for 5 stages.                                                                                                            |
| Runtime target     | Local CLI on user's machine, invoked from VSCode terminal                                  | Matches the Claude-Code-in-VSCode workflow; no servers, no containers, no deploy.                                                            |
| Secrets            | `ANTHROPIC_API_KEY` env var via `python-dotenv` for `.env`                                 | Standard.                                                                                                                                    |

---

## 3. Repository Layout

```
job_pipeline/
├── pyproject.toml
├── README.md
├── .env.example
├── .gitignore                 # excludes profile.yaml, runs/, .env
├── profile.yaml               # USER'S MASTER PROFILE — see §5
├── prompts/                   # external prompt templates (markdown)
│   ├── fit_assessment.md
│   ├── research_brief.md
│   ├── resume_spec.md
│   ├── cover_letter.md
│   ├── interview_prep.md
│   └── _shared/
│       ├── persona.md         # one-paragraph "you are" preamble reused across stages
│       └── profile_block.md   # template for embedding the profile into prompts
├── runs/                      # per-JD run directories (gitignored)
│   └── <run_slug>/
│       ├── inputs/
│       │   ├── jd.txt
│       │   ├── urls.txt
│       │   └── fetched/       # cleaned markdown of each URL
│       │       ├── 01_<host>.md
│       │       └── 02_<host>.md
│       ├── 01_fit_assessment.json
│       ├── 01_fit_assessment.md
│       ├── 02_research_brief.json
│       ├── 02_research_brief.md
│       ├── 03_resume_spec.md
│       ├── 04_cover_letter.md
│       ├── 05_interview_prep.md
│       ├── state.yaml         # tracks completed stages, timestamps, model used
│       └── run.log
├── pipeline/
│   ├── __init__.py
│   ├── cli.py                 # typer app: init-profile, run, resume, list, show
│   ├── config.py              # env + defaults
│   ├── models.py              # Pydantic: Profile, FitAssessment, ResearchBrief, etc.
│   ├── llm.py                 # Anthropic client wrapper, structured-output helper
│   ├── prompts.py             # prompt loader / templating
│   ├── fetcher.py             # URL fetch + extract
│   ├── state.py               # run directory create/read/write, state.yaml
│   ├── profile.py             # profile load/validate/render
│   ├── slugify.py             # run_slug generation
│   └── stages/
│       ├── __init__.py
│       ├── _base.py           # Stage protocol / shared helpers
│       ├── fit_assessment.py
│       ├── research_brief.py
│       ├── resume_spec.py
│       ├── cover_letter.py
│       └── interview_prep.py
└── tests/
    ├── test_models.py
    ├── test_state.py
    ├── test_fetcher.py
    └── test_stages/
        └── ...
```

---

## 4. Dependencies (`pyproject.toml`)

```toml
[project]
name = "job-pipeline"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
  "anthropic>=0.40.0",
  "pydantic>=2.7",
  "pyyaml>=6.0",
  "typer>=0.12",
  "rich>=13.7",
  "httpx>=0.27",
  "trafilatura>=1.12",
  "python-dotenv>=1.0",
  "tenacity>=9.0",
]

[project.optional-dependencies]
dev = ["pytest>=8", "respx>=0.21", "ruff>=0.6"]

[project.scripts]
pipeline = "pipeline.cli:app"
```

---

## 5. Phase 0: Master Profile

The profile is a single YAML file (`profile.yaml`) checked into a private location (gitignored from the repo). It is the source of truth about the candidate. Every per-JD run loads and renders this file into prompts.

### 5.1 Why YAML, single file

A small profile (<8k tokens) fits trivially into every prompt, eliminating the need for retrieval. YAML supports multi-line strings and is human-editable. A single file is easier to maintain than fragments. The Pydantic loader (`pipeline/profile.py`) validates the structure on load; downstream stages never see malformed input.

### 5.2 Schema (`pipeline/models.py` excerpt)

```python
from pydantic import BaseModel, Field
from typing import Literal

Depth = Literal["awareness", "working", "deep", "expert"]

class Achievement(BaseModel):
    description: str
    impact: str | None = None              # quantified outcome
    skills: list[str] = []
    story_ready: bool = False              # flag for STAR-ready behavioral story
    tags: list[str] = []                   # e.g. ["discovery", "POC", "objection-handling"]

class Role(BaseModel):
    company: str
    title: str
    start: str                             # YYYY-MM
    end: str                               # YYYY-MM or "present"
    summary: str
    achievements: list[Achievement] = []

class Skill(BaseModel):
    name: str
    depth: Depth
    notes: str | None = None

class Story(BaseModel):
    tag: str                               # e.g. "complex_buyer_discovery"
    situation: str
    task: str
    action: str
    result: str
    skills_demonstrated: list[str] = []

class Identity(BaseModel):
    name: str
    current_title: str
    years_experience: int
    location: str | None = None
    positioning_statement: str             # 2–4 sentence "who I am professionally"
    target_roles: list[str]
    target_industries: list[str]
    target_company_size: list[str] = []    # e.g. ["Series B–D", "Public"]
    deal_breakers: list[str] = []          # e.g. ["fully on-site", "non-SaaS"]

class Profile(BaseModel):
    identity: Identity
    experience: list[Role]
    technical_skills: list[Skill]
    domain_skills: list[Skill]
    stories: list[Story]                   # pre-built STAR stories, indexed by tag
    certifications: list[dict] = []
    education: list[dict] = []
    career_narrative: str                  # free-form: why this transition / through-line
```

### 5.3 Building the profile

Two paths, in order of recommendation:

1. **Manual fill.** Copy `profile.example.yaml` → `profile.yaml`, fill in. Run `pipeline validate-profile` to confirm schema. This is what V1 ships with.
2. **Interactive builder (`pipeline init-profile`).** Optional, build later. A guided LLM-driven interview that asks structured questions per section, transcribes answers, and writes a populated `profile.yaml`. Reuses the `Profile` model as the target schema. Out of scope for V1; document as a planned enhancement.

### 5.4 Profile rendering for prompts

`pipeline/profile.py::render_for_prompt(profile, sections=...)` returns a markdown string of just the sections relevant to a given stage. Stages that don't need stories don't get them. This keeps each stage's prompt lean and reduces drift.

| Stage            | Profile sections rendered                                                          |
| ---------------- | ---------------------------------------------------------------------------------- |
| 1 Fit Assessment | identity, experience (summaries + achievements), technical_skills, domain_skills   |
| 2 Research Brief | identity (positioning_statement only) — minimal                                    |
| 3 Resume Spec    | identity, experience (full), technical_skills, domain_skills                       |
| 4 Cover Letter   | identity, experience (top 3 roles), career_narrative, 3 most-relevant achievements |
| 5 Interview Prep | full profile including stories                                                     |

The selection logic is hard-coded in each stage module — no runtime guessing.

---

## 6. Pipeline Stages

Every stage module exports a single `run(state: RunState) -> StageOutput` function. The `RunState` object knows the run directory, prior stage outputs, and resolved inputs. Each stage:

1. Loads only its declared inputs from disk
2. Renders its prompt from `prompts/<stage>.md` + the profile + JD + prior outputs
3. Calls the Anthropic API with forced tool-use for structured output (or plain text where no structure is needed)
4. Validates the response with its Pydantic output model
5. Writes JSON and Markdown artifacts to the run directory
6. Updates `state.yaml` with completion timestamp and model used

### 6.1 Stage 1 — Fit Assessment

**Purpose.** Honest, pointed evaluation of how well the candidate matches the role. Drives every downstream stage. Surfaces gaps the candidate must consciously decide whether to address. Generates the keyword and theme vocabulary that Stages 3 and 4 inherit.

**Model.** `claude-opus-4-7`. Reasoning quality here is the single highest-leverage choice in the whole pipeline.

**Inputs.**

- `runs/<slug>/inputs/jd.txt`
- `profile.yaml` (rendered: identity, experience, technical_skills, domain_skills)

**Output schema.**

```python
class FitItem(BaseModel):
    point: str                      # one-line claim
    evidence: str                   # specific reference to JD requirement and profile evidence
    severity: Literal["low", "medium", "high"]  # for gaps and flags only

class FitAssessment(BaseModel):
    role_summary: str               # 2–3 sentences: what the JD is actually asking for
    candidate_fit_summary: str      # 4–6 sentence narrative
    overall_recommendation: Literal["strong_apply", "apply", "stretch", "skip"]
    confidence: Literal["low", "medium", "high"]
    strengths: list[FitItem]        # 3–6 items
    gaps: list[FitItem]              # 2–5 items
    flags: list[FitItem]             # 0–3 items: red/yellow flags about the role itself (comp, scope, signals)
    keyword_targets: list[str]       # 8–15 keywords/phrases from the JD that should appear in tailored materials
    central_themes: list[str]        # 3–5 themes the candidate should emphasize across resume + cover letter
```

**Output files.**

- `01_fit_assessment.json` — the validated Pydantic dump
- `01_fit_assessment.md` — rendered template (see §6.1.1) for human review

**Prompt structure (`prompts/fit_assessment.md`).**

```
{{persona}}

You are evaluating the fit between a candidate and a job description for a Solutions Engineer / Pre-Sales Engineer role.

Be direct. Surface real gaps; do not pad strengths to be encouraging. The candidate is paying for honesty, not flattery. Flag concerning signals about the role itself (vague scope, compensation absent, "wear many hats" language, unrealistic stack expectations).

## Job Description
{{jd}}

## Candidate Profile
{{profile_block}}

## Your task
Produce a structured fit assessment. Use the `record_fit_assessment` tool. Cite specific JD language in evidence fields. Distinguish between "gap that disqualifies" (high severity) and "gap that's coachable in 90 days" (low severity).
```

**Halts the pipeline.** After this stage completes successfully, the CLI prints a clear instruction to review `01_fit_assessment.md` and `pipeline resume <run_slug>` when ready. The pipeline does not auto-continue.

#### 6.1.1 Markdown render template

```markdown
# Fit Assessment: {{company}} — {{role}}

**Recommendation:** {{overall_recommendation}} (confidence: {{confidence}})

## Role summary

{{role_summary}}

## Candidate fit summary

{{candidate_fit_summary}}

## Strengths

- **{{point}}** — {{evidence}}
  ...

## Gaps

- **[{{severity}}] {{point}}** — {{evidence}}
  ...

## Flags

- **[{{severity}}] {{point}}** — {{evidence}}
  ...

## Keyword targets

{{comma-separated list}}

## Central themes

1. {{theme_1}}
   ...

---

_Edit this file freely before resuming. Downstream stages read this markdown as the source of truth._
```

### 6.2 Stage 2 — Company & Role Research Brief

**Purpose.** Situate the role in its company context. Provide concrete material for Stages 4 and 5: company priorities, recent signals, the team's likely pain points, sharp questions to ask interviewers.

**Model.** `claude-sonnet-4-6`. Synthesis from provided sources; doesn't need top-tier reasoning.

**Inputs.**

- `runs/<slug>/inputs/jd.txt`
- `runs/<slug>/inputs/urls.txt` (one URL per line, supplied by user at run-time)
- `runs/<slug>/inputs/fetched/*.md` (populated by the fetcher pre-stage — see §10)
- `01_fit_assessment.md` (post-edit; for `central_themes` and `keyword_targets` already implicit in the markdown)
- `profile.yaml` (rendered: identity.positioning_statement only)

**Output schema.**

```python
class ResearchBrief(BaseModel):
    company_overview: str           # 1 paragraph
    product_and_market: str         # what they do, who they sell to
    recent_signals: list[str]       # bullet-style: funding, launches, leadership moves, public roadmap
    team_context: str | None = None # what we know about the hiring team / function
    likely_pain_points: list[str]   # what the role likely exists to solve, evidence-grounded
    talking_points: list[str]       # 5–8 specific, non-generic things the candidate could raise
    questions_to_ask: list[str]     # 5–8 sharp questions for the interviewer, role-specific
    sources_used: list[str]         # echoed URLs, marking which were valuable
```

**Output files.**

- `02_research_brief.json`
- `02_research_brief.md`

**Prompt structure (`prompts/research_brief.md`).**

```
{{persona}}

You are preparing a tactical research brief for a candidate interviewing for a Solutions Engineer / Pre-Sales Engineer role. The brief must be specific and useful — generic platitudes about the company are worthless.

## Job Description
{{jd}}

## Source material (from candidate-supplied URLs)
{{fetched_sources}}

## Fit assessment context
{{fit_assessment_md}}

## Your task
Produce a research brief using the `record_research_brief` tool.

Rules:
- Every claim about the company must be traceable to the source material. If sources are thin on a topic, say so — do not fabricate.
- "Talking points" must be specific enough that an interviewer would think the candidate actually did their homework.
- "Questions to ask" must be questions the candidate could not have asked of any company — they must be grounded in this company's specifics.
```

### 6.3 Stage 3 — Resume Tailoring Spec

**Purpose.** Produce _instructions_ for a separate resume-editing pass — not an edited resume. The output is a directive document: which bullets to amplify, which to cut, what keyword density to target, ordering changes, summary statement direction.

**Model.** `claude-sonnet-4-6`.

**Inputs.**

- `runs/<slug>/inputs/jd.txt`
- `01_fit_assessment.md` (post-edit)
- `profile.yaml` (rendered: identity, experience full, technical_skills, domain_skills)

**Output schema.** This stage is markdown-primary (no consumer reads it as JSON), but we still parse to a structured form for consistency:

```python
class BulletDirective(BaseModel):
    role_company: str               # which role this bullet belongs to
    current_text: str | None = None # existing bullet, if rewriting
    action: Literal["add", "rewrite", "promote", "demote", "cut"]
    new_text: str | None = None     # for add/rewrite
    rationale: str

class ResumeSpec(BaseModel):
    summary_statement_direction: str
    section_order: list[str]        # e.g. ["summary", "experience", "skills", "certifications", "education"]
    role_ordering_notes: str | None = None
    bullet_directives: list[BulletDirective]
    keyword_targets: list[str]      # de-duped from fit assessment
    keyword_placement_guidance: str
    cuts: list[str]                 # things to remove or shorten
    length_target: str              # e.g. "1 page" or "1.5 pages"
```

**Output files.**

- `03_resume_spec.md` (primary deliverable)
- `03_resume_spec.json` (build artifact)

**Prompt notes.** The prompt explicitly forbids producing a rewritten resume — it must produce _directives_. Each bullet directive must reference a specific role and quote (or paraphrase) the existing bullet when rewriting.

### 6.4 Stage 4 — Cover Letter Draft

**Purpose.** Produce a draft cover letter that is genuinely tailored — not a templated fill-in-the-blank. The draft is a starting point, not a finished artifact; the user is expected to revise.

**Model.** `claude-opus-4-7`. Writing quality matters here more than anywhere else.

**Inputs.**

- `runs/<slug>/inputs/jd.txt`
- `01_fit_assessment.md`
- `02_research_brief.md`
- `profile.yaml` (rendered: identity, top 3 roles, career_narrative, 3 most-relevant achievements — selection logic in `pipeline/stages/cover_letter.py`)

**Output schema.** Markdown-only; no structured form.

**Output files.**

- `04_cover_letter.md`

**Prompt notes.** The prompt enforces:

- Specific to this company (uses one or two concrete details from the research brief)
- Grounded in actual experience from the profile (not invented)
- ~250–350 words
- A voice consistent with `identity.positioning_statement`
- No clichés ("excited to apply," "passionate about," "team player")
- Closes with a concrete next step

### 6.5 Stage 5 — Interview Prep Brief

**Purpose.** Generate a tactical prep document for a first-round interview: likely questions (technical, behavioral, role-specific), STAR-ready stories from the profile mapped to anticipated questions, sharp questions to ask, and the gaps from Stage 1 with prep guidance.

**Model.** `claude-sonnet-4-6`. Generative breadth more than depth.

**Inputs.**

- `runs/<slug>/inputs/jd.txt`
- `01_fit_assessment.md`
- `02_research_brief.md`
- `profile.yaml` (full, including stories)

**Output schema.**

```python
class LikelyQuestion(BaseModel):
    question: str
    category: Literal["technical", "behavioral", "role_specific", "company_fit"]
    why_likely: str
    suggested_story_tag: str | None = None   # references Profile.stories[].tag
    prep_notes: str

class GapPrep(BaseModel):
    gap: str
    framing: str                    # how to address if it comes up
    pivot: str                      # how to redirect to a strength

class InterviewPrep(BaseModel):
    likely_questions: list[LikelyQuestion]      # 10–15
    questions_to_ask: list[str]                  # inherited + extended from Stage 2
    gap_prep: list[GapPrep]
    technical_topics_to_review: list[str]
    forty_eight_hour_plan: str                   # paragraph: what to do in the 2 days before
```

**Output files.**

- `05_interview_prep.json`
- `05_interview_prep.md`

---

## 7. State Management

### 7.1 Run directory creation

`pipeline run` creates `runs/<slug>/` where `slug = <company>-<role>-<YYYY-MM-DD>`. If `--company` and `--role` flags are not supplied, an inexpensive Sonnet call extracts them from the JD as the very first action of the run. If the slug already exists, append `-2`, `-3`, etc.

### 7.2 `state.yaml`

```yaml
run_slug: acme-pse-2026-05-05
created_at: 2026-05-05T14:22:01Z
company: Acme
role: Pre-Sales Engineer
jd_path: inputs/jd.txt
urls_path: inputs/urls.txt
stages:
  fit_assessment:
    status: complete # pending | running | complete | failed
    completed_at: 2026-05-05T14:23:18Z
    model: claude-opus-4-7
    input_tokens: 5421
    output_tokens: 1130
  research_brief:
    status: pending
  resume_spec:
    status: pending
  cover_letter:
    status: pending
  interview_prep:
    status: pending
checkpoint_acknowledged: false # set true on `resume`
```

### 7.3 What downstream stages consume

| Stage            | Reads                                                                                                  |
| ---------------- | ------------------------------------------------------------------------------------------------------ |
| 1 Fit            | `inputs/jd.txt`, `profile.yaml`                                                                        |
| 2 Research       | `inputs/jd.txt`, `inputs/fetched/*.md`, `01_fit_assessment.md`, `profile.yaml` (positioning_statement) |
| 3 Resume Spec    | `inputs/jd.txt`, `01_fit_assessment.md`, `profile.yaml`                                                |
| 4 Cover Letter   | `inputs/jd.txt`, `01_fit_assessment.md`, `02_research_brief.md`, `profile.yaml` (selected)             |
| 5 Interview Prep | `inputs/jd.txt`, `01_fit_assessment.md`, `02_research_brief.md`, `profile.yaml` (full)                 |

**Note on the post-edit markdown.** Stages 2–5 read `01_fit_assessment.md` (the file the user may have edited), _not_ `01_fit_assessment.json`. The JSON is a build artifact preserved for inspection only. This is the core mechanic that makes the human checkpoint meaningful — edits to the markdown actually change downstream behavior.

---

## 8. Human Review Checkpoint

### 8.1 Flow

1. User runs `pipeline run path/to/jd.txt --urls path/to/urls.txt`
2. Pipeline creates run directory, fetches URLs, runs Stage 1
3. Stage 1 writes both files; CLI prints:

   ```
   ✓ Fit assessment complete.

     File: runs/acme-pse-2026-05-05/01_fit_assessment.md

   Review and edit this file. Your edits become the source of truth for
   stages 2–5. When ready:

     pipeline resume acme-pse-2026-05-05
   ```

4. Pipeline exits with status 0
5. User edits the markdown freely
6. User runs `pipeline resume <slug>`
7. Pipeline marks `checkpoint_acknowledged: true` in state.yaml
8. Pipeline runs Stages 2–5 in order, halting on first failure

### 8.2 Why this design over interactive prompting

A blocking interactive prompt forces the user to make the edit decision in one sitting, in a CLI, without their normal tools. File-based checkpointing lets the user open the markdown in VSCode, edit with full editor support, walk away, come back hours later, and resume — which matches how this work actually happens.

### 8.3 What if the user _doesn't_ edit?

`resume` does not require any markdown change. If the user is happy with Stage 1 output as-is, they run `resume` and the pipeline proceeds. The checkpoint is mandatory; the _editing_ is optional.

---

## 9. CLI

```
pipeline init-profile              # (V2) interactive profile builder
pipeline validate-profile          # validates profile.yaml against schema
pipeline edit-profile              # opens profile.yaml in $EDITOR

pipeline run <jd_path> [options]
  --urls PATH                      # text file with one URL per line; required
  --company TEXT                   # override auto-extraction
  --role TEXT                      # override auto-extraction
  --slug TEXT                      # override auto-generated slug

pipeline resume <run_slug>         # runs stages 2–5 for an existing run
pipeline rerun <run_slug> --stage <name>   # re-run a single stage in place

pipeline list                      # list runs with status
pipeline show <run_slug>           # display state.yaml + file tree
pipeline open <run_slug>           # open run dir in $EDITOR / file manager
```

---

## 10. URL Fetching for the Research Stage

### 10.1 Inputs

`urls.txt` is a plain text file, one URL per line, comments with `#`. The user curates this. Examples for a typical run:

```
# Company
https://acme.com/about
https://acme.com/customers

# Recent signal
https://techcrunch.com/2026/01/.../acme-series-c

# Team / role context
https://www.linkedin.com/in/<hiring-manager>
```

LinkedIn-style auth-walled URLs return what they return; the fetcher does not attempt to authenticate. If `trafilatura` extracts <200 chars, the URL is logged as "low-yield" and noted in the research brief's `sources_used`.

### 10.2 Fetcher behavior (`pipeline/fetcher.py`)

Pre-stage step run before Stage 2:

1. Read `urls.txt`
2. For each URL: `httpx.get` with a 15s timeout, a real User-Agent string, and a single retry via `tenacity`
3. Pass HTML through `trafilatura.extract(..., output_format='markdown', include_links=False)`
4. Write to `inputs/fetched/<NN>_<host>.md` with a small header:
   ```markdown
   ---
   source_url: https://acme.com/about
   fetched_at: 2026-05-05T14:25:11Z
   chars: 4821
   ---

   <extracted content>
   ```
5. Log failures; do not abort the run — pass partial sources through

### 10.3 Why not Anthropic's web tools

The user provides exact URLs. We don't need search ranking or model-driven URL selection. Plain `httpx + trafilatura` is faster, cheaper, deterministic, and reusable across runs.

---

## 11. LLM Client Wrapper (`pipeline/llm.py`)

### 11.1 Responsibilities

- Single Anthropic `Client` instance (reads `ANTHROPIC_API_KEY`)
- One function `structured_call(model, system, user, schema: type[BaseModel]) -> BaseModel`
- One function `text_call(model, system, user) -> str`
- Retry with exponential backoff via `tenacity` on transient errors (rate limits, 5xx)
- Token-usage logging to `run.log` and into `state.yaml`

### 11.2 Structured output mechanic

For a Pydantic model `M`, the wrapper:

1. Generates JSON Schema from `M` (`M.model_json_schema()`)
2. Defines a single tool: `{"name": "record_<snake_M>", "description": M.__doc__, "input_schema": <schema>}`
3. Calls `messages.create` with `tools=[...]`, `tool_choice={"type": "tool", "name": "record_<snake_M>"}`
4. Extracts the tool-use block, validates with `M.model_validate(...)`, returns

If the model produces a tool call that fails validation, the wrapper retries once with the validation error appended to the user message. After two failures, it raises `StructuredOutputError`.

### 11.3 Determinism

`temperature=0.2` for stages 1, 2, 3 (judgment-heavy; reduce variance). `temperature=0.6` for stage 4 (writing benefits from variation). `temperature=0.4` for stage 5.

---

## 12. Prompts as External Files

### 12.1 Why

Prompts iterate independently of code. A prompt change should not require a Python edit, redeploy, or PR. Prompts in `prompts/*.md` use `{{variable}}` placeholders rendered by `pipeline/prompts.py::render(name, **vars)`.

### 12.2 Shared partials

`prompts/_shared/persona.md` is a one-paragraph preamble that establishes voice and refusal posture (e.g., "Be direct. Do not pad with flattery..."). Every stage's prompt begins with `{{persona}}`. Edit once, applied everywhere.

`prompts/_shared/profile_block.md` is the standard rendering of profile sections; each stage passes which sections it wants embedded.

---

## 13. Logging & Errors

### 13.1 Logging

stdlib `logging` configured at INFO. Each run writes to `runs/<slug>/run.log`. Console output via `rich` for status; verbose logs go to file. Token usage and model identifier logged after every API call.

### 13.2 Failure model

A stage fails → its `state.yaml` entry is marked `failed` with the error → the pipeline halts → the CLI prints which stage failed and how to inspect/retry. `pipeline rerun <slug> --stage <name>` re-runs a single stage in place, overwriting that stage's outputs only.

### 13.3 What is _not_ idempotent

Re-running a stage replaces its outputs but does not roll back downstream stages. If you re-run Stage 1, you must `resume` again — `resume` re-runs Stages 2–5 unconditionally. This is intentional: silent partial state is worse than re-running cheap stages.

---

## 14. Build Order for Claude Code

Build in this sequence. Every step ends with something runnable.

1. **Scaffold.** `pyproject.toml`, repo layout, `pipeline/__init__.py`, `pipeline/cli.py` with a no-op `run` command. Verify `pipeline --help` works.
2. **Profile model and loader.** `pipeline/models.py` (Profile + sub-models), `pipeline/profile.py` (load/validate/render). Ship `profile.example.yaml`. CLI: `validate-profile` works.
3. **Run state.** `pipeline/state.py`: create run dir, write/read `state.yaml`, slug generation. CLI: `pipeline run <jd>` creates an empty run dir and exits.
4. **LLM wrapper.** `pipeline/llm.py` with `text_call` and `structured_call`. Smoke-test with a trivial Pydantic model.
5. **Stage 1 end-to-end.** `pipeline/stages/fit_assessment.py`, `prompts/fit_assessment.md`, FitAssessment model, markdown renderer. Wire into `pipeline run`. Halt after stage 1. **First milestone: a working `pipeline run` that produces a real fit assessment.**
6. **`pipeline resume` skeleton.** Implement resume command (no stages yet).
7. **Fetcher.** `pipeline/fetcher.py`. Wire into `resume` to populate `inputs/fetched/`.
8. **Stage 2.** Research brief end-to-end. `resume` now produces files 01 and 02.
9. **Stage 3.** Resume spec.
10. **Stage 4.** Cover letter.
11. **Stage 5.** Interview prep. **Second milestone: full pipeline.**
12. **Polish.** Logging cleanup, error messages, `list`/`show`/`rerun` commands, README with quickstart, basic tests.

Steps 1–5 should land in the first session. Steps 6–11 are mechanically similar to step 5 once the pattern is set.

---

## 15. Out of Scope for V1 (explicit non-goals)

- Interactive `init-profile` builder (manual YAML for V1)
- Parallel multi-JD processing
- Web UI / dashboard
- Resume rendering pipeline (Stage 3 emits a spec; rendering is separate)
- Auto-submission to ATS systems
- Integration with calendar, email, or LinkedIn
- Vector store over a profile corpus
- Cost dashboards / spend caps (token usage is logged; that's enough for V1)
- Prompt regression testing harness
- Caching of LLM responses

---

## 16. Open questions to resolve during build

These are _small_ and can be decided when Claude Code hits them, but flagging:

1. **Slug collisions across multiple JDs from the same company on the same day.** Default to `-2`, `-3` suffix. Fine.
2. **What happens when `urls.txt` is empty?** Stage 2 still runs, but flags "no external sources provided" in the brief and works from JD only. Document this.
3. **Profile size budget.** If the profile renders to >6k tokens, warn at `validate-profile`. Practical limit before prompts get bloated.
4. **Cover letter format.** Plain markdown for V1. PDF rendering is a separate concern.
