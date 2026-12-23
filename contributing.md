# Contributing

## Branches
- main: stable releases
- develop: integration
- feature/*: your own module

## Every daygit fetch origin
git merge origin/develop
# work
git status
git add <files>
git diff --cached
git commit -m "Describe the change"
git push

## Pull requests
Open from your feature branch into develop. Include a description, run steps, test results, sample input and output, and known limitations. Another member reviews before merging. Member 1 coordinates the develop → main release.

## Rules
- Never commit secrets, tokens, AWS keys, .env files or private exam papers.
- Never force-push shared branches. Resolve conflicts with your teammate.
- Changes to contracts/ (in Exam-Pattern) need review from every affected role; then update the frontend mocks.
- Use your own AWS credentials with MFA on. Stay on the Free Plan, do not create or join AWS Organizations, and check credits daily.
- If you use AI to write code, give it the PRD and contract first, then read and test what it produces. Never paste secrets or unauthorized papers into it.
