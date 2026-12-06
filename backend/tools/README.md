# backend/tools

Node helpers the backend agents call. They are optional: when they are not installed the agents fall back to their built-in checks and report "not checked" instead of failing.

## Install (once)

```powershell
cd backend/tools
npm install
```

## What is here

- `syntax_check.mjs` parses one source file. It only parses; the code is never run. The Code Development agent uses it through `app/agents/code_checks.py` to tell whether a patch left a file unparsable.
  - JSX, TSX, TypeScript and JavaScript (`jsx`, `tsx`, `ts`, `js`): the oxc parser that ships inside `rolldown`.
  - CSS, SCSS and Less (`css`, `scss`, `less`): `postcss`, with `postcss-scss` and `postcss-less`. Indented `.sass` is not covered.

  ```powershell
  node syntax_check.mjs jsx path/to/File.jsx   # exit 0 = parses; exit 1 = prints the first error
  node syntax_check.mjs css path/to/site.css
  ```
