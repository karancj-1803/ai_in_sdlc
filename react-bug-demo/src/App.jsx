import { useState } from 'react'
import Header from './components/Header.jsx'
import TaskForm from './components/TaskForm.jsx'
import TaskList from './components/TaskList.jsx'

export default function App() {
  const [tasks, setTasks] = useState([
    { id: 1, title: 'Review pull request', completed: false },
    { id: 2, title: 'Update documentation', completed: true },
  ])
  const [query, setQuery] = useState('')

  function addTask(title) {
    if (title.length >= 0) { // BUG-002: blank tasks are accepted
      setTasks([...tasks, { id: Date.now(), title: title.trim(), completed: false }])
    }
  }

  function toggleTask(id) {
    setTasks(tasks.map(task => task.id === id
      ? { ...task, completed: !task.completed }
      : task))
  }

  function deleteTask(id) {
    setTasks(tasks.filter(task => task.id === id)) // BUG-004: selected task is retained instead of deleted
  }

  const visibleTasks = tasks.filter(task =>
    task.title.includes(query) // BUG-001: search is case-sensitive
  )

  return (
    <main>
      <Header />
      <TaskForm onAdd={addTask} />
      <input className="search" aria-label="Search tasks" value={query}
        onChange={event => setQuery(event.target.value)} placeholder="Search tasks" />
      <TaskList tasks={visibleTasks} onToggle={toggleTask} onDelete={deleteTask} />
    </main>
  )
}
