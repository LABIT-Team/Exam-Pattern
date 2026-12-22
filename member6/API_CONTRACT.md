\# ExamPattern AI — Analytics Data Contract



\*\*Component:\*\* Member 6 — Analytics Engine and Student Dashboard  

\*\*Status:\*\* Week 1 prototype validated



\## 1. Purpose



Calculate historical examination statistics from approved questions belonging to published examination papers.



\## 2. Implementation



\- Python: analytics calculations and validation.

\- AWS Lambda: serverless execution.

\- React and Vite: student dashboard.

\- Python unittest and Node.js test runner: automated testing.



\## 3. Input contract



The Lambda function accepts a JSON object containing:



| Field | Description |

|---|---|

| course\_id | Course identifier |

| topics | Syllabus topic IDs and labels |

| papers | Paper IDs, years and publication states |

| questions | Question IDs, paper references, topic IDs, PDF pages and review states |



Example:



```json

{

&#x20; "course\_id": "DSA",

&#x20; "topics": \[

&#x20;   {"id": "T01", "label": "Arrays"}

&#x20; ],

&#x20; "papers": \[

&#x20;   {"id": "P24", "year": 2024, "status": "published"}

&#x20; ],

&#x20; "questions": \[

&#x20;   {

&#x20;     "paper\_id": "P24",

&#x20;     "question\_id": "Q1",

&#x20;     "topic\_id": "T01",

&#x20;     "page": 1,

&#x20;     "review\_status": "approved"

&#x20;   }

&#x20; ]

}

```



\## 4. Output contract



The analytics engine returns:



\- course\_id

\- published\_paper\_count

\- approved\_question\_count

\- coverage: observed and total syllabus topics

\- papers\_by\_year

\- topics: ID, label, question count, distinct paper count, latest year, annual counts and source references



\## 5. Calculation rules



Only approved questions from published papers are included in student analytics.



Identical duplicate records count once. Conflicting revisions are rejected.



Syllabus coverage = observed topics / total syllabus topics × 100.



Question frequency = approved questions for a topic / total approved questions × 100.



Paper frequency = distinct published papers containing a topic / total published papers × 100.



Historical frequencies are descriptive statistics, not predictions of future examinations.



\## 6. AWS Lambda prototype



\- Function: exampattern-member6-analytics-dev

\- Region: eu-north-1

\- Handler: lambda\_function.lambda\_handler

\- Configured memory: 128 MB

\- Observed execution duration: 8.84 ms

\- Observed maximum memory usage: 34 MB



The current handler accepts a raw JSON event and returns the analytics result directly. A production HTTP endpoint, request validation, authorization and error response mapping remain integration activities.



\## 7. Verification results



\- Analytics engine: 12 tests passed.

\- Lambda handler: 3 tests passed.

\- Dashboard utilities: 3 tests passed.

\- React production build: successful.



Synthetic dataset results:

\- 2 published papers.

\- 4 approved questions.

\- 50% syllabus coverage.



\## 8. Week 2 integration requirements



\- Confirm the shared database schema.

\- Obtain authorized course-level data from the backend.

\- Establish API routing and HTTP response handling.

\- Resolve secure source document links.

\- Connect the React dashboard to the live API.

\- Perform integrated security and functional testing.

