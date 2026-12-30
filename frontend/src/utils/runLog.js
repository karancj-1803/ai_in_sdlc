// The run log is the backend's events, in the order they happened.
const clock = (value) => {
  const time = new Date(value);
  return Number.isNaN(time.getTime()) ? '' : `[${time.toTimeString().slice(0, 8)}] `;
};

// Runs saved before lines were published live have only the agents' own list.
export const runLogLines = (events = [], stateLogs = []) => (
  events.length
    ? [...events]
      .sort((a, b) => Number(a.event_id) - Number(b.event_id))
      .map((entry) => `${clock(entry.created_at)}${entry.message}`)
    : stateLogs
);
