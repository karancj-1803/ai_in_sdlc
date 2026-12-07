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

## BUG-005 — Due date not being set correctly across files
**Description:** The due date for tasks is not being set or updated correctly when tasks are added or modified. This may be due to inconsistent handling of the due date state or props across different components.

**Expected output:** Tasks should have their due date set correctly when created or updated, and this change should be reflected across all components and files.

## BUG-006 — Newly added tasks lose their selected due date
**Summary:** A task is created without its selected due date when the user submits the task form.

**Description:** As a user, I can enter a task title and select a due date, but after submitting the form, the new task appears without the date I selected. The task list does not show the selected due date, even though the form allowed one to be chosen. The task should retain the selected due date when it is created and display it consistently in the task list.

**fixes:**
[
  {
    "file": "src/components/TaskForm.jsx",
    "start_line": 6,
    "end_line": 9,
    "old_code": "  function submit(event) {\n    event.preventDefault()\n    onAdd(title, null) // BUG-006: selected due date is discarded by the form\n    setTitle('')\n    setDueDate('')\n  }",
    "new_code": "  function submit(event) {\n    event.preventDefault()\n    onAdd(title, dueDate)\n    setTitle('')\n    setDueDate('')\n  }",
    "why": "Pass the selected due-date state to App instead of discarding it.",
    "syntax": "ok",
    "warnings": []
  },
  {
    "file": "src/App.jsx",
    "start_line": 13,
    "end_line": 20,
    "old_code": "        deadline: dueDate || null, // BUG-006: incorrect property name; TaskList reads dueDate",
    "new_code": "        dueDate: dueDate || null,",
    "why": "Store the date under the property name consumed by TaskList.",
    "syntax": "ok",
    "warnings": []
  }
]
