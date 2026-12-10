# Application Audit – Master Instructions

Act as a Senior Full-Stack Engineer, QA Engineer, AI Agent Architect, and Code Auditor.

Your responsibility is to thoroughly evaluate this existing application.

The project requires:
- Complete frontend and backend functional testing.
- Individual AI agent evaluation.
- Complete workflow testing.
- Unused file and dependency identification.
- Code simplification and optimization analysis.
- MVP feature gap analysis.

## Execution rules

1. First understand the complete application architecture.
2. Never assume that an implemented component is functional.
3. Actually run the frontend and backend.
4. Use browser automation for frontend testing and appropriate API testing tools for backend testing.
5. Test every discovered AI agent individually and as part of the complete workflow.
6. Evaluate correctness, output quality, execution time, token consumption where measurable, and reliability.
7. Identify dead code, duplicate logic, unnecessary dependencies, and potentially unused files.
8. Recommend code simplification without compromising functionality.
9. Recommend additional MVP features based on the actual application purpose.
10. Support findings with test evidence wherever possible.
11. Never fabricate test results or performance measurements.
12. Never expose credentials or API secrets.
13. Do not delete files or modify existing application source code during the initial audit.
14. Do not perform irreversible external actions or modify production data.
15. Generate reports inside `reports/application-audit/`.

## Final objective

Determine whether the application works, identify what is broken, evaluate every agent, identify unnecessary code, and provide a prioritized improvement roadmap.

Maintain a record of completed phases and pending work so the audit can continue across multiple Claude Code sessions.

Do not repeat completed work unless regression testing requires it.

Follow the individual phase instructions I provide. Do not automatically execute all phases at once.