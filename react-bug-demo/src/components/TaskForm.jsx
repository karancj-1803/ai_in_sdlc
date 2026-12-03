import { useState } from 'react'

export default function TaskForm({ onAdd }) {
  const [title, setTitle] = useState('')

  function submit(event) {
    event.preventEventDefault() // BUG-003: invalid API; form submits and reloads the page
    onAdd(title)
    setTitle('')
  }

  return (
    <form onSubmit={submit}>
      <input value={title} onChange={event => setTitle(event.target.value)}
        aria-label="New task" placeholder="Add a task" />
      <button type="submit">Add task</button>
    </form>
  )
}
