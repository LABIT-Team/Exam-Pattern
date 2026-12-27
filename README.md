# ExamPattern AI

**Team LABIT | AI-Powered Historical Examination Analysis**

## 1. Overview

ExamPattern AI helps students and instructors understand how previously assessed questions relate to approved course syllabi. It organizes historical examination papers, identifies syllabus topics, and presents their frequency, coverage, and distribution across examination years.

The system summarizes historical patterns. It does not predict future examination questions.

## 2. System workflow

```mermaid
flowchart TD
    A[Course and approved syllabus] --> B[Examination paper upload]
    B --> C[PDF text extraction]
    C --> D[Question segmentation and AI classification]
    D --> E[Draft questions and review flags]
    E --> F[Instructor review and approval]
    F --> G[Publication]
    G --> H[Student analytics dashboard]
```

## 3. Repositories

| Repository | Responsibility |
|---|---|
| [Exam-Pattern](https://github.com/LABIT-Team/Exam-Pattern) | Backend, AI engineering, document processing, analytics, infrastructure, and shared contracts |
| [exampattern-web](https://github.com/LABIT-Team/exampattern-web) | React-based instructor and student interfaces |

The frontend and backend communicate through the shared API contracts maintained in [contracts/](contracts/).

## 4. Project modules

| Role | Module | Responsibility |
|---|---|---|
| 1 | `infra/` | Cloud infrastructure, deployment, security, and access management |
| 2 | `backend/`, `contracts/` | Application services, data management, and API contracts |
| 3 | `processing/` | Examination document processing and text extraction |
| 4 | `ai/` | Question segmentation, syllabus-based classification, structured output, and evaluation |
| 5 | Web: `src/instructor/`, `src/shared/` | Instructor interface, draft review, and publication workflows |
| 6 | `analytics/`, Web: `src/student/` | Historical topic statistics and student analytics |

## 5. Technology stack

- **Backend and AI:** Python, Amazon Bedrock, Boto3, and AWS Lambda.
- **Frontend:** React and Vite.
- **Development and testing:** Git, GitHub, Pytest, and npm.
- **Integration:** Versioned API contracts and structured JSON.

## 6. Repository structure

```text
Exam-Pattern/
|-- README.md
|-- .gitignore
|-- .env.example
|-- ai/
|-- analytics/
|-- backend/
|   |-- requirements.txt
|   |-- pytest.ini
|   |-- src/
|   |   |-- handlers/
|   |   |-- services/
|   |   |-- repositories/
|   |   `-- common/
|   |-- scripts/
|   `-- tests/
|-- contracts/
|   |-- schemas/
|   `-- mocks/questions.json
|-- docs/
|-- infra/
`-- processing/
```

## 7. Local development

### Prerequisites

- Git
- Python 3.11 or newer
- Node.js (LTS) and npm for frontend development
- AWS CLI for live cloud integration

### Clone the backend repository

```bash
git clone https://github.com/LABIT-Team/Exam-Pattern.git
cd Exam-Pattern
```

### Backend

From the repository root:

```bash
cd backend
python -m venv .venv
```

Activate the environment:

```powershell
.\.venv\Scripts\Activate.ps1
```

For macOS or Linux:

```bash
source .venv/bin/activate
```

Install dependencies and run the backend tests:

```bash
python -m pip install -r requirements.txt
python -m pytest
```

The existing publishing tests use mock data and can run locally. If PowerShell blocks virtual-environment activation, use `.\.venv\Scripts\python.exe` from the backend directory to run Python.

### AI engineering

From the repository root, create or select a Python virtual environment and install the AI development dependencies:

```bash
python -m pip install -r ai/requirements-dev.txt
```

The AI module uses Amazon Bedrock for syllabus-based classification. Refer to [ai/README.md](ai/README.md) for module-specific instructions as implementation progresses.

### Frontend

In a separate directory:

```bash
git clone https://github.com/LABIT-Team/exampattern-web.git
cd exampattern-web
npm install
npm run dev
```

Open the local development address displayed in the terminal. Verify the production build before submitting frontend changes:

```bash
npm run build
```

## 8. Configuration and security

Copy `.env.example` to a local `.env` file and configure the environment-specific values required by the relevant module.

| Repository | Environment variables |
|---|---|
| Exam-Pattern | `COURSES_TABLE`, `MEMBERSHIPS_TABLE`, `PAPERS_TABLE`, `QUESTIONS_TABLE`, `PAPERS_BUCKET` |
| exampattern-web | `VITE_API_URL` |

- Authenticate using individual AWS credentials protected by MFA.
- Verify service availability and permissions before connecting to Bedrock, document processing services, or other cloud resources.
- Monitor cloud resource usage and retain the approved account configuration. Do not change account plans or create or join AWS Organizations.
- Keep credentials, tokens, passwords, and local environment files out of version control. Client-side `VITE_` variables must not contain secrets.

## 9. Data integrity and publication

- AI-generated classifications remain in draft status until an instructor approves them.
- Labels must come from the approved syllabus. Unresolved classifications are marked as unclassified.
- Student-facing analytics include only published questions.
- Examination materials must be authorized for use. Private PDFs must not be committed to the repository.
- Changes to shared contracts require a reviewed pull request.

## 10. Contribution workflow

Create feature branches from the latest `main` branch:

```bash
git switch main
git pull --ff-only
git switch -c feature/member-N-yourname
```

Commit and push the relevant changes after testing:

```bash
git status
git add <changed-files>
git commit -m "Describe the change"
git push -u origin feature/member-N-yourname
```

Open a pull request for peer review before merging. For an existing feature branch, fetch the latest changes and integrate updates from `origin/main` into that branch.

Each pull request should include the implementation summary, execution instructions, test results, relevant sample inputs and outputs, and known limitations.

## 11. Implementation status

The repository structure, shared mock data, backend error and response helpers, access checks, publication logic, and associated tests are established. AI development dependencies are defined in the AI module.

The full backend, authentication, PDF processing, AI classification, cloud deployment, analytics, and frontend integration are still under development. Module-specific documentation will record verified functionality, test results, and limitations as implementation progresses.
