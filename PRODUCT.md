# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary: engineers and tech leads who take a Jira ticket through an automated delivery pipeline and must review and approve each agent's output (ticket analysis, code patch, review, test plan, test results) before the next step runs. They work at a desktop or laptop, often with the app beside an editor or Jira, and need to scan artifacts quickly and decide.

## Product Purpose

An orchestrator that moves one Jira ticket through eight specialised AI agents (ingestion, analysis, code analysis, code development, code review, test-plan preparation, test execution, Jira closure) with a human approval checkpoint between steps. Success: the reviewer always knows which step is active, what it produced, and what approving will trigger next.

## Positioning

Human approval at every step. Nothing proceeds without a person approving the previous agent's output (step-by-step human-in-the-loop). A generic AI pipeline dashboard cannot truthfully claim that.

## Operating Context

Runs locally: React + Vite frontend on port 5173 against a FastAPI/LangGraph backend on port 8000. Data comes from a real Jira instance and a real repository. A run is a thread that pauses at each approval.

## Capabilities and Constraints

- Workflow graph with a conditional branch: code development and review run only when code analysis says a code change is needed; external issues skip to closure.
- Node states: pending, running, paused for approval, completed, skipped, failed, locked.
- Per-agent inspector with the agent's output artifact, editable ticket details, LLM token usage, and a live execution log.
- Constraints to preserve: keep the React Flow canvas as the main view; keep Tailwind and lucide-react; keep both light and dark themes fully supported.
- Undecided: formal accessibility standard (WCAG AA is the working target, not a confirmed requirement); run history and multi-run support are not in the product yet.

## Brand Commitments

No existing logo or brand identity. Tone confirmed by the user: professional, visually appealing, not flashy or playful; should read as designed by a senior UI/UX and React front-end engineer.

## Evidence on Hand

Real Jira tickets (e.g. DUM-4 to DUM-7) and two demo target projects in the repo (an ASP application and a React application). No testimonials, customers or benchmarks exist; none must be invented.

## Product Principles

1. The approval moment is the product: make the pending decision and its consequence unmistakable.
2. Status over decoration: motion and color are reserved for state (running, needs approval, failed).
3. Show the artifact, not the plumbing: reviewers read outputs; internals sit one click away.
4. Same trust in light and dark: both themes are first-class.
5. Built for scanning at a desk: dense but legible, keyboard-reachable.

## Accessibility & Inclusion

Working target WCAG 2.2 AA: text contrast, visible focus, keyboard operation, labelled controls, selectable text for IDs and logs.
