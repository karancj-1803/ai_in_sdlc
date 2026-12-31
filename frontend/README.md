# Frontend

React and Vite interface for the SDLC Workflow Orchestrator.

```bash
npm install
npm run dev      # http://localhost:5173
npm run lint
npm run build
node --test src/utils/agentTiming.test.js
```

Set the backend address in `.env` (see `.env.example`).

## Layout

| Folder | Holds |
|---|---|
| `src/App.jsx` | Run state and page layout |
| `src/features/landing` | Landing page and demo animation |
| `src/features/pipeline` | Agent cards, edges, stepper list, legend and run log |
| `src/features/inspector` | Side panel; `panels/` has one view per agent |
| `src/features/runs` | Run history and metrics |
| `src/features/settings` | Settings dialog |
| `src/components` | Shared dialogs, buttons and panel parts |
| `src/hooks` | Theme, layout and saved-run state |
| `src/workflow` | Graph nodes, edges and status rules |
| `src/utils` | Formatting and timing helpers |
