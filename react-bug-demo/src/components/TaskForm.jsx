import { useState } from 'react'

export default function TaskForm({ onAdd }) {
  const [title, setTitle] = useState('')
  const [dueDate, setDueDate] = useState('')

  function submit(event) {
    event.preventDefault()
    onAdd(title, dueDate) // DUM-32 fix
    setTitle('')
    setDueDate('')
  }

  return (
    <form onSubmit={submit}>
      <input value={title} onChange={event => setTitle(event.target.value)}
        aria-label="New task" placeholder="Add a task" />
      <input className="due-date-input" type="date" value={dueDate}
        onChange={event => setDueDate(event.target.value)} aria-label="Due date" />
      <button type="submit">Add task</button>
    </form>
  )
}
