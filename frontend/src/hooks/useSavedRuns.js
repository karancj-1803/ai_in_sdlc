import { useEffect, useRef, useState } from 'react';
import { API_BASE_URL } from '../config';
import { INCOMPLETE_RUN_STATUSES } from '../workflow/status';

// Runs saved by the backend: the unfinished list on the landing page, the full history and deletion.
export default function useSavedRuns(hasStarted) {
  const [incompleteRuns, setIncompleteRuns] = useState([]);
  const [incompleteRunCount, setIncompleteRunCount] = useState(0);
  const [showAllRuns, setShowAllRuns] = useState(false);
  const [isLoadingRuns, setIsLoadingRuns] = useState(false);
  const [runsError, setRunsError] = useState('');
  const [runListReload, setRunListReload] = useState(0);
  const [openingRunId, setOpeningRunId] = useState(null);
  const hasLoadedRunList = useRef(false);
  const [isRunHistoryOpen, setIsRunHistoryOpen] = useState(false);
  const [runHistory, setRunHistory] = useState([]);
  const [isLoadingRunHistory, setIsLoadingRunHistory] = useState(false);
  const [runHistoryError, setRunHistoryError] = useState('');
  const [runHistoryReload, setRunHistoryReload] = useState(0);
  const [runToDelete, setRunToDelete] = useState(null);
  const [deletingRunId, setDeletingRunId] = useState(null);
  const [deleteRunError, setDeleteRunError] = useState('');

  useEffect(() => {
    if (hasStarted) return undefined;
    let cancelled = false;
    let timer;
    if (!hasLoadedRunList.current) setIsLoadingRuns(true);
    setRunsError('');
    const query = showAllRuns ? '?all_runs=true' : '';
    fetch(`${API_BASE_URL}/api/v1/runs${query}`)
      .then(async (res) => {
        const data = await res.json();
        if (!res.ok) throw new Error(data?.detail || 'Could not load incomplete runs.');
        return data;
      })
      .then((data) => {
        if (cancelled) return;
        hasLoadedRunList.current = true;
        setIncompleteRuns(data.runs || []);
        setIncompleteRunCount(data.total || 0);
        if ((data.runs || []).some((run) => ['running', 'pause_requested'].includes(run.status))) {
          timer = setTimeout(() => setRunListReload((value) => value + 1), 1500);
        }
      })
      .catch((err) => {
        if (cancelled) return;
        console.error('Failed to load incomplete runs:', err);
        setRunsError(err.message || 'Could not load incomplete runs.');
      })
      .finally(() => {
        if (!cancelled) setIsLoadingRuns(false);
      });
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [hasStarted, showAllRuns, runListReload]);

  const retryRunList = () => setRunListReload((value) => value + 1);
  const retryRunHistory = () => {
    setIsLoadingRunHistory(true);
    setRunHistoryReload((value) => value + 1);
  };
  const handleOpenRunHistory = () => {
    setIsRunHistoryOpen(true);
    setRunHistoryError('');
    if (!runHistory.length) setIsLoadingRunHistory(true);
  };

  useEffect(() => {
    if (!isRunHistoryOpen || hasStarted) return undefined;
    let cancelled = false;
    let timer;
    setRunHistoryError('');
    fetch(`${API_BASE_URL}/api/v1/runs/history`)
      .then(async (res) => {
        const data = await res.json();
        if (!res.ok) throw new Error(data?.detail || 'Could not load run history.');
        return data;
      })
      .then((data) => {
        if (cancelled) return;
        setRunHistory(data.runs || []);
        if ((data.runs || []).some((run) => ['running', 'pause_requested'].includes(run.status))) {
          timer = setTimeout(() => setRunHistoryReload((value) => value + 1), 1500);
        }
      })
      .catch((err) => {
        if (cancelled) return;
        console.error('Failed to load run history:', err);
        setRunHistoryError(err.message || 'Could not load run history.');
      })
      .finally(() => {
        if (!cancelled) setIsLoadingRunHistory(false);
      });
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [hasStarted, isRunHistoryOpen, runHistoryReload]);

  const handleRequestDeleteRun = (run) => {
    setRunToDelete(run);
    setDeleteRunError('');
  };

  const handleDeleteRun = async () => {
    if (!runToDelete || deletingRunId) return;
    const run = runToDelete;
    setDeletingRunId(run.run_id);
    setDeleteRunError('');
    try {
      const res = await fetch(`${API_BASE_URL}/api/v1/runs/${encodeURIComponent(run.run_id)}`, {
        method: 'DELETE'
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || 'Could not delete the run.');
      setIncompleteRuns((previous) => previous.filter((item) => item.run_id !== run.run_id));
      setRunHistory((previous) => previous.filter((item) => item.run_id !== run.run_id));
      setRunListReload((value) => value + 1);
      setRunHistoryReload((value) => value + 1);
      if (INCOMPLETE_RUN_STATUSES.has(run.status)) {
        setIncompleteRunCount((count) => Math.max(0, count - 1));
      }
      setRunToDelete(null);
    } catch (err) {
      console.error('Failed to delete run:', err);
      setDeleteRunError(err.message || 'Could not delete the run.');
    } finally {
      setDeletingRunId(null);
    }
  };

  return {
    incompleteRuns,
    incompleteRunCount,
    showAllRuns,
    setShowAllRuns,
    isLoadingRuns,
    runsError,
    setRunsError,
    openingRunId,
    setOpeningRunId,
    isRunHistoryOpen,
    setIsRunHistoryOpen,
    runHistory,
    isLoadingRunHistory,
    runHistoryError,
    setRunHistoryError,
    runToDelete,
    setRunToDelete,
    deletingRunId,
    deleteRunError,
    setDeleteRunError,
    retryRunList,
    retryRunHistory,
    handleOpenRunHistory,
    handleRequestDeleteRun,
    handleDeleteRun,
  };
}
