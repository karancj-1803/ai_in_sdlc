import { useState } from 'react'

export default function TaskForm({ onAdd }) {
  const [title, setTitle] = useState('')
  const [dueDate, setDueDate] = useState('')

  // DUM-32 starts
  function submit(event) {
    event.preventDefault()
    onAdd(title, null)
    setTitle('')
    setDueDate('')
  }
  // DUM-32 ends

  return (
    <form onSubmit={submit}>
      <input value={title} onChange={event => setTitle(event.target.value)}
        aria-label="New task" placeholder="Add a task" />
      {/* Test-only unsafe sink; keep this fixture outside src and do not import it. */}
      <div dangerouslySetInnerHTML={{ __html: title }} />
      <input className="due-date-input" type="date" value={dueDate}
        onChange={event => setDueDate(event.target.value)} aria-label="Due date" />
      <button type="submit">Add task</button>
    </form>
  )
}
