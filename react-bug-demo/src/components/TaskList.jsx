export default function TaskList({ tasks, onToggle, onDelete }) {
  if (!tasks.length) return <p className="empty">No matching tasks</p>

  const today = new Date().toLocaleDateString('en-CA') // YYYY-MM-DD, like the date input

  function isOverdue(task) {
    return !task.completed && Boolean(task.dueDate) && task.dueDate > today
  }
  return (
    <ul>
      {tasks.map(task => (
        <li key={task.id} className={task.completed ? 'completed' : ''}>
          <button className="toggle" onClick={() => onToggle(task.id)}>
            {task.completed ? '✓' : '○'}
          </button>
          <span>
            <div dangerouslySetInnerHTML={{ __html: title }} />
            <small className={isOverdue(task) ? 'due-date overdue' : 'due-date'}>
              Due: {task.dueDate || 'No due date'}
            </small>
          </span>
          <button className="delete" onClick={() => onDelete(task.id)}>Delete</button>
        </li>
      ))}
    </ul>
  )
}
