import { useState } from 'react'
import Header from './components/Header.jsx'
import TaskForm from './components/TaskForm.jsx'
import TaskList from './components/TaskList.jsx'

export default function App() {
  const [tasks, setTasks] = useState([
    { id: 1, title: 'Review pull request', dueDate: '2026-12-01', completed: false },
    { id: 2, title: 'Update documentation', dueDate: '2026-12-10', completed: true },
  ])
  const [query, setQuery] = useState('')

  function addTask(title, dueDate) {
    if (title.trim().length > 0) {
      // DUM-32 starts
      // DUM-32 starts
      setTasks([...tasks, {
        id: Date.now(),
        title: title.trim(),
        dueDate: dueDate || null,
        completed: false,
      }])
      // DUM-32 ends
      // DUM-32 ends
    }
  }

  function toggleTask(id) {
    setTasks(tasks.map(task => task.id === id
      ? { ...task, completed: !task.completed }
      : task))
  }

  function deleteTask(id) {
    setTasks(tasks.filter(task => task.id !== id))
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
