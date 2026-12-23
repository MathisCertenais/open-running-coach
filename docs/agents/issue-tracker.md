# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues on
`MathisCertenais/open-running-coach`. Use the `gh` CLI for all operations.

## Conventions

- **Create an issue**: `gh issue create --title "..." --body "..."`. Use a
  heredoc for multi-line bodies.
- **Read an issue**: `gh issue view <number> --json number,title,body,labels,comments`.
- **List issues**: `gh issue list --state open --json number,title,body,labels,comments --jq '[.[] | {number, title, body, labels: [.labels[].name], comments: [.comments[].body]}]'`
  with appropriate `--label` and `--state` filters.
- **Make an issue a sub-issue of a parent**: `gh issue create --parent <parent> ...`,
  or `gh issue edit <parent> --add-sub-issue <child>` afterwards (`gh` 2.94+).
  Without sub-issues, put `Part of #<parent>` at the top of the child body.
- **Comment on an issue**: `gh issue comment <number> --body "..."`
- **Apply / remove labels**: `gh issue edit <number> --add-label "..."` /
  `--remove-label "..."`
- **Close**: `gh issue close <number> --comment "..."`

Infer the repo from `git remote -v`; `gh` does this automatically when run
inside a clone.

## Pull requests as a triage surface

**PRs as a request surface: no.**

This repo is single-maintainer. External PRs are reviewed as code, not triaged
as feature requests, so `/triage` ignores them. Review the diff, run the checks
yourself, and leave a short comment with the outcome.

Example: external PR #40 (`dantebo3010`) was on the right track but duplicated a
fix already in progress, and its added test was nested inside another function
so pytest never collected it. It was closed with that explanation and a pointer
to the shipped fix.

## Closing issues

When a fix lands, reference the commit in the issue (`gh issue close <n>
--comment "Fixed in <short-sha>."`) so the issue history points to the change.
Colleague-filed issues do not need labels before they are read: labels are
optional for reporters, and triage happens on read.

## When a skill says "publish to the issue tracker"

Create a GitHub issue.

## When a skill says "fetch the relevant ticket"

Read it as in **Read an issue** above.

## Privacy note

This repository is **public**. Never put customer names, pricing experiments,
partnership terms or personal data in an issue. Those belong in the
`docs/SALES_PROPOSAL_*.md` files, which are versioned but reviewed before
changes.
