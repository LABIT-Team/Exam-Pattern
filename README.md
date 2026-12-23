# ExamPattern AI (Team LABIT)

ExamPattern AI shows students which syllabus topics appeared in past exams, how often, and where.
**It does not predict future exam questions.**

Flow: course → syllabus → uploaded paper → extracted questions → AI topic labels → instructor review → publish → student analytics

## 1. Repositories

| Repo | Contents |
|---|---|
| `Exam-Pattern` (this repo) | Backend, AI, infrastructure, contracts, docs |
| `exampattern-web` | React frontend |

The two repos communicate only through the API described in `contracts/`.

## 2. Roles

| Role | Job | Folder |
|---|---|---|
| 1 | Cloud and security | `infra/` |
| 2 | Backend and data | `backend/`, `contracts/` |
| 3 | PDF processing | `processing/` |
| 4 | AI engineering | `ai/` |
| 5 | Instructor frontend | web: `src/instructor/`, `src/shared/` |
| 6 | Analytics and student dashboard | `analytics/`, web: `src/student/` |

## 3. Install first

- Git
- Python 3.11 or newer
- Node.js (current LTS) and npm
- AWS CLI (only when you start working with AWS)

Check them:

```bash
git --version
python --version
node --version
npm --version
```

On macOS or Linux the command may be `python3`.

## 4. Folder structure

```
Exam-Pattern/
├── README.md
├── .gitignore
├── .env.example
├── docs/
├── contracts/
│   ├── schemas/
│   └── mocks/questions.json
├── infra/
├── backend/
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── src/
│   │   ├── handlers/
│   │   ├── services/
│   │   ├── repositories/
│   │   └── common/
│   ├── scripts/
│   └── tests/
├── processing/
├── ai/
└── analytics/
```

## 5. Set up the backend

```bash
git clone https://github.com/LABIT-Team/Exam-Pattern.git
cd Exam-Pattern/backend
python -m venv .venv
```

Activate the environment:

```bash
source .venv/bin/activate      # macOS / Linux
.venv\Scripts\activate         # Windows
```

Install and test:

```bash
pip install -r requirements.txt
python -m pytest
```

The starter includes publishing tests that use fake data, so they need no AWS account.

## 6. Set up the frontend

```bash
git clone <URL of exampattern-web>
cd exampattern-web
npm install
npm run dev
```

Open the address shown in the terminal. The starter shows the default React page.
Before a pull request, check that `npm run build` works.

## 7. Settings

Copy `.env.example` to `.env` and fill in the values. Never commit `.env`.

| Repo | Variable |
|---|---|
| Exam-Pattern | `COURSES_TABLE`, `MEMBERSHIPS_TABLE`, `PAPERS_TABLE`, `QUESTIONS_TABLE`, `PAPERS_BUCKET` |
| exampattern-web | `VITE_API_URL` |

Anything starting with `VITE_` is visible in the browser, so never put secrets there.

## 8. AWS rules

- Turn on MFA and use your own credentials
- Stay on the AWS Free Plan and check credits daily
- Do not create or join AWS Organizations
- Confirm Bedrock and Textract access before writing code that needs them
- Never commit keys, tokens or passwords

## 9. Daily Git workflow

```bash
git switch main
git pull
git switch -c feature/member-N-yourname
# work and test
git status
git add <files>
git commit -m "Describe the change"
git push -u origin feature/member-N-yourname
```

Then open a pull request. Another member reviews it before merging.
If your branch already exists, use `git switch` without `-c`, then `git merge main`.

Each pull request includes run steps, test results, sample input and output, and known limits.

## 10. Project rules

- Students only see published questions
- AI results stay draft until an instructor approves them
- Topics come only from the approved syllabus, otherwise "unclassified"
- Use only authorized exam papers and never commit private PDFs
- Change `contracts/` only through a reviewed pull request

## 11. Current status

Ready: folder structure, error and response helpers, access check, publish logic and its tests.

Still to build: database code, login, AWS deployment, PDF processing, AI classification, analytics and screens.

## 12. Common problems

| Problem | Fix |
|---|---|
| `ModuleNotFoundError` in tests | Run `python -m pytest` from inside `backend/` |
| `pytest` not found | Activate `.venv` and install the requirements |
| PowerShell blocks activation | Use Command Prompt, or ask a teammate before changing the policy |
| `NotImplementedError` | That database function is not written yet (Role 2) |
| Cannot clone or push | Check your GitHub login and team access |
