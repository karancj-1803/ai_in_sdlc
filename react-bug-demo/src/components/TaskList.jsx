export default function TaskList({ tasks, onToggle, onDelete }) {
  if (!tasks.length) return <p className="empty">No matching tasks</p>

  return (
    <ul>
      {tasks.map(task => (
        <li key={task.id} className={task.completed ? 'completed' : ''}>
          <button className="toggle" onClick={() => onToggle(task.id)}>
            {task.completed ? '✓' : '○'}
          </button>
          <span>
            {task.title}
            <small className="due-date">Due: {task.dueDate || 'No due date'}</small>
          </span>
          <button className="delete" onClick={() => onDelete(task.id)}>Delete</button>
        </li>
      ))}
    </ul>
  )
}
