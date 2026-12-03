# Jira Bug Details

## BUG-001 — Task search does not ignore letter casing
**Description:** When a user enters a search term in different letter casing, the task list filters incorrectly. For example, searching for `review` does not find `Review pull request` because the title and query are compared with `includes` without normalization.

**Expected output:** Search should be case-insensitive. Searching for `review`, `REVIEW`, or `Review` must display `Review pull request`.

"single_problem_file": {
        "file": "src/App.jsx",
        "line_range": "29-31",
        "function": "src/App.jsx::App",
        "snippet": "  const visibleTasks = tasks.filter(task =>\n    task.title.includes(query) // BUG-001: search is case-sensitive\n  )",
        "code_fix_suggestion": "const visibleTasks = tasks.filter(task =>\n    task.title.toLowerCase().includes(query.toLowerCase())\n  )"
      },

## BUG-002 — Empty tasks can be added
**Description:** The add-task validation uses `title.length >= 0`, which is true for every string, including an empty or whitespace-only value. This allows blank tasks to enter the task list.

**Expected output:** An empty or whitespace-only task must not be added. The task list should remain unchanged and the input should retain or reset appropriately with user-facing validation.

"single_problem_file": {
      "file": "src/App.jsx",
      "line_range": "13-17",
      "function": "src/App.jsx::addTask",
      "snippet": "  function addTask(title) {\n    if (title.length >= 0) { // BUG-002: blank tasks are accepted\n      setTasks([...tasks, { id: Date.now(), title: title.trim(), completed: false }])\n    }\n  }",
      "code_fix_suggestion": "function addTask(title) {\n    if (title.trim().length > 0) {\n      setTasks([...tasks, { id: Date.now(), title: title.trim(), completed: false }])\n    }\n  }"
    }

## BUG-003 — Add-task form reloads the page
**Description:** `TaskForm.submit` calls the nonexistent `event.preventEventDefault()` method. The exception prevents normal submit handling and the browser performs a form submission/reload instead.

**Expected output:** Submitting the form should add the task and clear the input without a page reload or runtime error.

"single_problem_file": {
      "file": "src/components/TaskForm.jsx",
      "line_range": "6-10",
      "function": "src/components/TaskForm.jsx::submit",
      "snippet": "  function submit(event) {\n    event.preventEventDefault() // BUG-003: invalid API; form submits and reloads the page\n    onAdd(title)\n    setTitle('')\n  }",
      "code_fix_suggestion": "function submit(event) {\n    event.preventDefault()\n    onAdd(title)\n    setTitle('')\n  }"
    }

## BUG-004 — Deleting by task ID does not handle stale or duplicate UI state
**Description:** The delete operation relies on mutable task state and an unstable ID generated for new tasks. If rendered data becomes stale or two entries share an ID, deleting one task can remove or leave inconsistent records.

**Expected output:** Each delete action must remove exactly the selected task and preserve every other task, regardless of duplicate titles.

"single_problem_file": {
      "file": "src/App.jsx",
      "line_range": "25-27",
      "function": "src/App.jsx::deleteTask",
      "snippet": "  function deleteTask(id) {\n    setTasks(tasks.filter(task => task.id === id)) // BUG-004: selected task is retained instead of deleted\n  }",
      "code_fix_suggestion": "function deleteTask(id) {\n    setTasks(tasks.filter(task => task.id !== id))\n  }"
    }