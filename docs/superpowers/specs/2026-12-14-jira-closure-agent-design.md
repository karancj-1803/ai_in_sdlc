# Jira Closure Agent: design

## Intent
When a developer opens a ticket after a run, a short comment tells them what the problem was, what was
fixed and what was tested. The ticket moves to **Fixed**, not Done or Closed: L3 closes it.

## Goals
- A short comment (Problem, Root cause, Fix, Tested, Result), one line each.
- The reviewer sees the draft first, can add their own notes, approves it, then types `finished`.
  Jira is written only then.
- Status moves to Fixed only when code was changed, review passed and every test passed.
- Otherwise the comment says what is still open and the status is left as it is.

## Non-goals
- Closing or completing the ticket.
- Editing the comment in the panel. Rejecting from the UI (future work).

## Constraints
- A failed Jira write is shown to the user and can be retried; a retry never posts the comment twice.
- File names and test numbers come from the run's reports, never from the model.

## Approaches
- **One small model call for Problem, Root cause and Fix (chosen):** reads well; costs a few hundred tokens.
- **Template filled from the reports:** free, but the report text is long and reads badly. Kept as the
  fallback when the model is unavailable.

## Left to the builder
Prompt wording and panel layout.
