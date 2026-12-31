import React, { useState, useCallback, useEffect, useMemo, useRef } from 'react';
import {
  ReactFlow,
  Background,
  Controls,
  ControlButton,
  useNodesState,
  useEdgesState
} from '@xyflow/react';
import { RotateCcw } from 'lucide-react';
import { AgentTimingContext } from './utils/agentTiming';

import { API_BASE_URL } from './config';
import HeroLanding from './features/landing/HeroLanding';
import HeaderBar from './components/HeaderBar';
import AgentNodeCard from './features/pipeline/AgentNodeCard';
import FlowEdge from './features/pipeline/FlowEdge';
import PipelineList from './features/pipeline/PipelineList';
import NodeInspectorSidebar from './features/inspector/NodeInspectorSidebar';
import LiveLogFooter from './features/pipeline/LiveLogFooter';
import { runLogLines } from './utils/runLog';
import ErrorModal from './components/ErrorModal';
import ConfirmDialog from './components/ConfirmDialog';
import Legend from './features/pipeline/Legend';
import useTheme from './hooks/useTheme';
import useIsStepperLayout from './hooks/useIsStepperLayout';
import useSavedRuns from './hooks/useSavedRuns';
import { INITIAL_NODES } from './workflow/nodes';
import { INITIAL_EDGES, getRouteAwareEdges } from './workflow/edges';
import { NODE_STATUS_WORDS, pickNextNode, getCurrentStepNodeId, getWorkflowNodeStatus, isBackendRunActive, visibleWorkflowNodeId } from './workflow/status';

const edgeTypes = { flow: FlowEdge };

const nodeTypes = {
  agent: AgentNodeCard
};

export default function App() {
  const [hasStarted, setHasStarted] = useState(false);
  const [theme, setTheme, isDarkTheme] = useTheme();

  const flowRef = useRef(null);

  const isMobile = useIsStepperLayout();

  const [nodes, setNodes, onNodesChange] = useNodesState(INITIAL_NODES);
  const [edges, setEdges, onEdgesChange] = useEdgesState(INITIAL_EDGES);
  const [ticketId, setTicketId] = useState('');
  const hitlMode = 'STEP_BY_STEP';
  const [threadId, setThreadId] = useState(null);
  const [graphState, setGraphState] = useState(null);
  const [liveLogs, setLiveLogs] = useState([]);
  const seenRunEventIds = useRef(new Set());
  const eventCursor = useRef(0);

  useEffect(() => {
    setEdges(getRouteAwareEdges(graphState));
  }, [graphState, setEdges]);
  const [selectedNode, setSelectedNode] = useState(null);

  // Keep the whole pipeline in view: refit when the inspector opens/closes
  // (the canvas resizes) and when the window changes size.
  const inspectorOpen = Boolean(selectedNode);
  useEffect(() => {
    if (!hasStarted) return undefined;
    const refit = () => flowRef.current?.fitView({ padding: 0.08, maxZoom: 1, duration: 200 });
    const id = setTimeout(refit, 60);
    window.addEventListener('resize', refit);
    return () => {
      clearTimeout(id);
      window.removeEventListener('resize', refit);
    };
  }, [hasStarted, inspectorOpen]);
  const [isWorkflowRunning, setIsWorkflowRunning] = useState(false);
  const [isGitActionBusy, setIsGitActionBusy] = useState(false);
  const [gitActionError, setGitActionError] = useState('');
  const [isStreamingRun, setIsStreamingRun] = useState(false);
  const [runTransition, setRunTransition] = useState(null);
  const [currentRunningNode, setCurrentRunningNode] = useState(null);
  const [currentAgentStartedAt, setCurrentAgentStartedAt] = useState(null);
  const [agentFinished, setAgentFinished] = useState(null);
  const rerunningStep = useRef(null);
  const [uiError, setUiError] = useState(null);
  const {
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
  } = useSavedRuns(hasStarted);

  // Sync React Flow node status badges with backend graph state
  const syncNodesWithState = useCallback((state) => {
    setNodes((prevNodes) =>
      prevNodes.map((node) => {
        const status = getWorkflowNodeStatus(node.id, state);

        return {
          ...node,
          data: {
            ...node.data,
            status
          }
        };
      })
    );
  }, []);

  const resetNodePositions = useCallback(() => {
    setNodes((prevNodes) =>
      INITIAL_NODES.map((node) => {
        const currentNode = prevNodes.find((prevNode) => prevNode.id === node.id);

        return {
          ...node,
          data: {
            ...node.data,
            status: currentNode?.data?.status ?? node.data.status
          }
        };
      })
    );
  }, [setNodes]);

  const clearWorkflowState = useCallback(() => {
    // Drop the run from the URL; persisted incomplete runs remain available from the landing page.
    window.history.replaceState(null, '', window.location.pathname);
    setHasStarted(false);
    setTicketId('');
    setThreadId(null);
    setGraphState(null);
    setSelectedNode(null);
    setIsWorkflowRunning(false);
    setIsStreamingRun(false);
    setLiveLogs([]);
    seenRunEventIds.current = new Set();
    eventCursor.current = 0;
    setRunTransition(null);
    setCurrentRunningNode(null);
    setCurrentAgentStartedAt(null);
    setUiError(null);
    setShowAllRuns(false);
    setIsRunHistoryOpen(false);
    setNodes(INITIAL_NODES);
    setEdges(INITIAL_EDGES);
  }, [setEdges, setNodes]);

  // 'reset' (Back to home) or 'restart'. Keep active progress explicit before leaving or restarting.
  const [pendingLeave, setPendingLeave] = useState(null);

  const requestLeave = (kind) => {
    const runFinished = graphState?.current_step === 'completed';
    const hasProgress = (graphState?.completed_steps || []).length > 0 || !!graphState?.pending_approval;
    if (kind === 'reset' && graphState?.run_status === 'paused') {
      clearWorkflowState();
      return;
    }
    if (kind === 'reset' && (runFinished || !hasProgress)) {
      clearWorkflowState();
      return;
    }
    setPendingLeave(kind);
  };

  // Each node is a button for assistive tech, named with its state, so the canvas can be
  // tabbed through and read. Enter/Space open it (see handleCanvasKeyDown).
  const accessibleNodes = useMemo(() => nodes.map((node) => ({
    ...node,
    ariaRole: 'button',
    ariaLabel: `${node.data.label}: ${NODE_STATUS_WORDS[node.data.status] || 'pending'}. Open details`
  })), [nodes]);

  const confirmLeave = () => {
    const kind = pendingLeave;
    setPendingLeave(null);
    if (kind === 'restart') handleStartWorkflow(ticketId, 'STEP_BY_STEP');
    else clearWorkflowState();
  };

  // The backend's own message ("detail") is what tells the reviewer what to fix, so surface it.
  const describeError = (err) => (
    err instanceof TypeError
      ? `Could not reach the backend at ${API_BASE_URL}. Check that it is running.`
      : (err?.message || '')
  );

  const showFriendlyError = (context = 'default', detail = '') => {
    const errorMap = {
      start: {
        title: 'Unable to start workflow',
        message: 'We couldn\'t start the SDLC workflow for this ticket. Please check the ticket information and try again.'
      },
      ticket_not_found: {
        title: 'Ticket not found',
        message: 'This Jira ticket could not be found or is not accessible. Please check the ticket ID and try again.'
      },
      approve: {
        title: 'Workflow update failed',
        message: 'The step could not be advanced. The screen has been re-synced with the backend, so you can review and approve again.',
        dismissible: true
      },
      rerun: {
        title: 'Could not rerun agent',
        message: 'The agent could not be rerun. The screen has been re-synced with the backend, so you can review the current output again.',
        dismissible: true
      },
      pause: {
        title: 'Could not pause workflow',
        message: 'The run state changed before the pause was recorded. Refresh the run and try again.',
        dismissible: true
      },
      resume: {
        title: 'Could not reopen this run',
        message: 'The run could not be loaded.'
      },
      default: {
        title: 'Something went wrong',
        message: 'The workflow encountered an issue. Please return home and try again.'
      }
    };

    const entry = errorMap[context] || errorMap.default;
    setUiError({ ...entry, detail });
  };

  const seedRunEvents = (data) => {
    eventCursor.current = Number(data.event_cursor) || 0;
    if (!Array.isArray(data.live_logs)) return;
    setLiveLogs(data.live_logs);
    seenRunEventIds.current = new Set(
      data.live_logs.map((entry) => Number(entry.event_id))
    );
  };

  // Show a run the backend already holds: used on reload and to re-sync after a failed approve.
  const applyRunState = (data) => {
    const completed = Array.from(new Set(data.completed_steps || []));
    // A run paused at closure has current_step 'jira_closure'; only 'completed' means it was approved.
    // (pending_approval cannot tell: the backend keeps the last value after the run ends.)
    const closureDone = completed.includes('jira_closure') && data.current_step === 'completed';
    const finalized = {
      ...data,
      completed_steps: completed,
      current_step: closureDone ? 'completed' : (data.current_step || null),
      next_nodes: closureDone ? [] : (data.next_nodes || []),
      pending_approval: closureDone ? null : (data.pending_approval || null),
      pending_retry: closureDone ? null : (data.pending_retry || null),
      approval_next: closureDone ? null : (data.approval_next || null)
    };
    seedRunEvents(finalized);
    setTicketId(finalized.ticket_id || '');
    setThreadId(finalized.thread_id || null);
    setGraphState(finalized);
    syncNodesWithState(finalized, finalized.next_nodes || []);
    const activeId = finalized.pending_approval
      || (closureDone ? 'jira_closure' : null)
      || (['running', 'pause_requested', 'paused', 'paused_for_retry'].includes(finalized.run_status)
        ? getCurrentStepNodeId(finalized)
        : null)
      || pickNextNode(finalized)
      || getCurrentStepNodeId(finalized);
    setSelectedNode(INITIAL_NODES.find((n) => n.id === activeId) || null);
  };

  const fetchRun = async (id) => {
    const res = await fetch(`${API_BASE_URL}/api/v1/runs/${encodeURIComponent(id)}`);
    const data = await res.json();
    if (!res.ok) throw new Error(data?.detail || 'Failed to load the run');
    return data;
  };

  const handleOpenRun = async (run) => {
    setOpeningRunId(run.run_id);
    setRunsError('');
    try {
      let data;
      if (run.status === 'paused') {
        const res = await fetch(`${API_BASE_URL}/api/v1/runs/${encodeURIComponent(run.run_id)}/resume`, {
          method: 'POST'
        });
        data = await res.json();
        if (!res.ok) throw new Error(data?.detail || 'Failed to resume workflow');
      } else {
        data = await fetchRun(run.run_id);
      }
      const active = isBackendRunActive(data.run_status);
      setShowAllRuns(false);
      setIsRunHistoryOpen(false);
      setHasStarted(true);
      applyRunState(data);
      setIsWorkflowRunning(active);
      setIsStreamingRun(active);
      setCurrentRunningNode(active ? (getCurrentStepNodeId(data) || pickNextNode(data)) : null);
      setCurrentAgentStartedAt(active ? (data.current_agent_started_at || null) : null);
    } catch (err) {
      console.error('Failed to open incomplete run:', err);
      setRunsError(err.message || 'The run could not be opened.');
      setRunHistoryError(err.message || 'The run could not be opened.');
    } finally {
      setOpeningRunId(null);
    }
  };

  // Reload: the URL carries the run id, so resume it instead of losing the reviewer's place.
  const [resumeId] = useState(() => new URLSearchParams(window.location.search).get('run'));

  useEffect(() => {
    if (!resumeId) return undefined;
    let cancelled = false;
    setHasStarted(true);
    setIsWorkflowRunning(true);
    fetchRun(resumeId)
      .then((data) => {
        if (cancelled) return;
        applyRunState(data);
        const active = isBackendRunActive(data.run_status);
        setIsWorkflowRunning(active);
        setIsStreamingRun(active);
        setCurrentRunningNode(active ? (getCurrentStepNodeId(data) || pickNextNode(data)) : null);
        setCurrentAgentStartedAt(active ? (data.current_agent_started_at || null) : null);
      })
      .catch((err) => {
        if (cancelled) return;
        console.error('Failed to resume run:', err);
        showFriendlyError('resume', describeError(err));
        setIsWorkflowRunning(false);
        setIsStreamingRun(false);
      });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resumeId]);

  useEffect(() => {
    if (threadId) window.history.replaceState(null, '', `?run=${encodeURIComponent(threadId)}`);
  }, [threadId]);

  const hasWorkflowFailure = useCallback((data) => {
    if (data?.error) {
      return true;
    }

    if (data?.jira_raw_data === null || data?.jira_raw_data === undefined) {
      const formattedLogs = Array.isArray(data?.logs) ? data.logs.join(' ') : '';
      return /Remote Jira API request failed|failed with status code|ticket.*not found|not accessible/i.test(formattedLogs);
    }

    return false;
  }, []);

  useEffect(() => {
    if (!isStreamingRun || !threadId) return undefined;
    let closed = false;
    const source = new EventSource(
      `${API_BASE_URL}/api/v1/runs/${encodeURIComponent(threadId)}/events?after_id=${eventCursor.current}`
    );

    const parseEvent = (event) => {
      try {
        return JSON.parse(event.data);
      } catch (err) {
        console.error('Received an invalid workflow event:', err);
        return null;
      }
    };

    const appendEventLog = (event, payload) => {
      const eventId = Number(event.lastEventId);
      if (!Number.isFinite(eventId) || seenRunEventIds.current.has(eventId)) return;
      seenRunEventIds.current.add(eventId);
      if (payload?.message) {
        setLiveLogs((previous) => [
          ...previous,
          { event_id: eventId, message: payload.message, created_at: payload.created_at }
        ]);
      }
    };

    const handleRunState = (event) => {
      const data = parseEvent(event);
      if (!data) return;
      // The worker sends 'running' updates before and after the agent: they end nothing.
      if (data.run_status !== 'running') {
        rerunningStep.current = null;
        setAgentFinished(null);
      }
      applyRunState({ ...data, rerunning_step: rerunningStep.current });
      // A step that ended with an error but waits for your decision is shown in its panel, not as a crash.
      const waitingStep = data.pending_approval || data.pending_retry;
      const reviewable = Boolean(data.error && data.jira_raw_data && waitingStep && waitingStep === data.current_step);
      const broken = data.run_status !== 'running' && !reviewable && hasWorkflowFailure(data);
      const failed = broken || (data.run_status === 'failed' && !reviewable);
      if (broken) {
        showFriendlyError(data.error ? 'default' : 'ticket_not_found', data.error || '');
      } else if (failed) {
        showFriendlyError('start', data.error || 'The workflow stopped unexpectedly.');
      }
      const active = !failed && isBackendRunActive(data.run_status);
      setIsWorkflowRunning(active);
      setCurrentRunningNode(active ? (getCurrentStepNodeId(data) || pickNextNode(data)) : null);
      setCurrentAgentStartedAt(active ? (data.current_agent_started_at || null) : null);
      if (!active) setIsStreamingRun(false);
    };

    source.addEventListener('state', handleRunState);
    source.addEventListener('log', (event) => {
      const payload = parseEvent(event);
      if (payload) appendEventLog(event, payload);
    });
    source.addEventListener('agent_started', (event) => {
      const payload = parseEvent(event);
      if (!payload) return;
      if (payload.state) {
        setAgentFinished(null);
        // The stored output of a step being rerun is the old one: keep hiding it.
        applyRunState({ ...payload.state, rerunning_step: rerunningStep.current === payload.agent ? payload.agent : null });
        setIsWorkflowRunning(true);
        setCurrentRunningNode(payload.agent);
        setCurrentAgentStartedAt(payload.started_at || new Date().toISOString());
      }
      appendEventLog(event, payload);
    });
    source.addEventListener('agent_finished', (event) => {
      const payload = parseEvent(event);
      if (!payload) return;
      const ms = Number(payload.duration_ms) || 0;
      setAgentFinished({ agent: payload.agent, ms, totalMs: Number(payload.total_ms) || ms });
    });
    source.onerror = () => {
      if (closed || source.readyState !== EventSource.CLOSED) return;
      fetchRun(threadId)
        .then((data) => {
          if (closed) return;
          applyRunState(data);
          const active = isBackendRunActive(data.run_status);
          setIsWorkflowRunning(active);
          setCurrentRunningNode(active ? (getCurrentStepNodeId(data) || pickNextNode(data)) : null);
          setCurrentAgentStartedAt(active ? (data.current_agent_started_at || null) : null);
          setIsStreamingRun(false);
        })
        .catch((err) => {
          if (closed) return;
          console.error('Could not resync after the event stream closed:', err);
          showFriendlyError('resume', describeError(err));
          setIsStreamingRun(false);
          setIsWorkflowRunning(false);
          setCurrentRunningNode(null);
          setCurrentAgentStartedAt(null);
        });
    };

    return () => {
      closed = true;
      source.close();
    };
    // State handlers are tied to the current run ID; EventSource owns reconnection.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isStreamingRun, threadId]);

  const [showPauseConfirmation, setShowPauseConfirmation] = useState(false);

  const handlePauseRun = () => {
    if (!threadId || !['running', 'awaiting_approval', 'paused_for_retry'].includes(graphState?.run_status)) return;
    setShowPauseConfirmation(true);
  };

  const handleResumeRun = async () => {
    if (!threadId || graphState?.run_status !== 'paused') return;
    setRunTransition('resuming');
    try {
      const res = await fetch(`${API_BASE_URL}/api/v1/runs/${encodeURIComponent(threadId)}/resume`, {
        method: 'POST'
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || 'Failed to resume workflow');
      applyRunState(data);
      const active = isBackendRunActive(data.run_status);
      setIsWorkflowRunning(active);
      setIsStreamingRun(active);
      setCurrentRunningNode(active ? (getCurrentStepNodeId(data) || pickNextNode(data)) : null);
      setCurrentAgentStartedAt(active ? (data.current_agent_started_at || null) : null);
    } catch (err) {
      console.error('Failed to resume workflow:', err);
      showFriendlyError('resume', describeError(err));
    } finally {
      setRunTransition(null);
    }
  };

  const confirmPauseRun = async () => {
    setShowPauseConfirmation(false);
    if (!threadId) return;
    const previousStatus = graphState?.run_status;
    setRunTransition('pausing');
    setGraphState((previous) => previous
      ? { ...previous, run_status: 'pause_requested', pause_requested: true }
      : previous);
    try {
      const res = await fetch(`${API_BASE_URL}/api/v1/runs/${encodeURIComponent(threadId)}/pause`, {
        method: 'POST'
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || 'Failed to pause workflow');
      applyRunState({ ...data, run_status: data.run_status || data.status });
      if (data.status === 'paused') {
        setIsStreamingRun(false);
        setIsWorkflowRunning(false);
        setCurrentRunningNode(null);
        setCurrentAgentStartedAt(null);
      }
    } catch (err) {
      setGraphState((previous) => previous
        ? {
          ...previous,
          run_status: previousStatus,
          pause_requested: previousStatus === 'pause_requested'
        }
        : previous);
      console.error('Failed to pause workflow:', err);
      showFriendlyError('pause', describeError(err));
    } finally {
      setRunTransition(null);
    }
  };

  // Start new SDLC workflow run
  const handleStartWorkflow = async (selectedTicketId = ticketId, selectedHitlMode = hitlMode) => {
    const cleanTicketId = (selectedTicketId || '').trim();
    if (!cleanTicketId) return;

    const startNode = 'jira_ingestion';
    const startState = {
      ticket_id: cleanTicketId,
      hitl_mode: selectedHitlMode,
      run_started_at: new Date().toISOString(),
      current_step: startNode,
      completed_steps: [],
      next_nodes: [startNode],
      logs: [`[00:00:00] Pipeline initialized for ticket ${cleanTicketId} (Step-by-Step HITL).`]
    };

    const startMatch = INITIAL_NODES.find((n) => n.id === startNode);

    const fromLanding = !hasStarted;
    const enterRun = () => {
      setTicketId(cleanTicketId);
      setHasStarted(true);
      setCurrentRunningNode(startNode);
      setCurrentAgentStartedAt(null);
      setAgentFinished(null);
      setNodes(INITIAL_NODES);
      setSelectedNode(startMatch || null);
      setGraphState(startState);
      syncNodesWithState(startState, [startNode]);
    };
    if (!fromLanding) {
      enterRun();
      setThreadId(null);
      window.history.replaceState(null, '', window.location.pathname);
      setIsWorkflowRunning(true);
      setIsStreamingRun(false);
    }

    try {
      const res = await fetch(`${API_BASE_URL}/api/v1/start/${encodeURIComponent(cleanTicketId)}`, {
        method: 'POST'
      });
      const data = await res.json();

      if (!res.ok) {
        throw new Error(data?.detail || 'Failed to start workflow');
      }

      if (data.thread_id) {
        setThreadId(data.thread_id);
      }

      const finalizedData = {
        ...data,
        completed_steps: Array.from(new Set(data.completed_steps || [])),
        current_step: data.current_step || startNode,
        next_nodes: data.next_nodes || []
      };
      seedRunEvents(finalizedData);

      if (hasWorkflowFailure(data)) {
        console.error('Workflow returned a Jira failure state:', data?.error || data);
        if (fromLanding) {
          return { ok: false, message: `Ticket ${cleanTicketId} could not be found or is not accessible. Check the ID and try again.` };
        }
        showFriendlyError('ticket_not_found');
        setGraphState(finalizedData);
        syncNodesWithState(finalizedData, finalizedData.next_nodes || []);
        return undefined;
      }

      if (fromLanding) enterRun();
      setGraphState(finalizedData);
      syncNodesWithState(finalizedData, finalizedData.next_nodes || []);
      const runIsActive = isBackendRunActive(data.run_status);
      setIsWorkflowRunning(runIsActive);
      setIsStreamingRun(runIsActive);

      if (finalizedData?.current_step) {
        const match = INITIAL_NODES.find((n) => n.id === finalizedData.current_step);
        if (match) {
          setSelectedNode(match);
          setCurrentRunningNode(finalizedData.current_step);
        }
      }
      if (!runIsActive) {
        setCurrentRunningNode(null);
        setCurrentAgentStartedAt(null);
      }
      return { ok: true };
    } catch (err) {
      console.error('Failed to trigger workflow:', err);
      setIsWorkflowRunning(false);
      setIsStreamingRun(false);
      setCurrentRunningNode(null);
      setCurrentAgentStartedAt(null);
      if (fromLanding) {
        return { ok: false, message: describeError(err) || 'The workflow could not be started. Check the ticket ID and try again.' };
      }
      showFriendlyError('start', describeError(err));
      return undefined;
    }
  };

  // Approve step & advance graph
  const handleUpdateJiraIngestionData = useCallback((updatedTicketData) => {
    if (!updatedTicketData || !graphState) return;

    setGraphState((prevState) => {
      if (!prevState) return prevState;

      const nextStepOutputs = {
        ...prevState.step_outputs,
        jira_ingestion: {
          ...(prevState.step_outputs?.jira_ingestion || prevState.jira_raw_data),
          ...updatedTicketData
        }
      };

      const nextGraphState = {
        ...prevState,
        jira_raw_data: {
          ...prevState.jira_raw_data,
          ...updatedTicketData
        },
        step_outputs: nextStepOutputs
      };

      return nextGraphState;
    });
  }, [graphState]);

  const handleUpdateJiraAnalysisData = useCallback((updatedAnalysisData) => {
    if (!updatedAnalysisData || !graphState) return;

    setGraphState((prevState) => {
      if (!prevState) return prevState;

      const jiraDecision = updatedAnalysisData.jira_decision || {};
      const nextStepOutputs = {
        ...prevState.step_outputs,
        jira_analysis: {
          ...(prevState.step_outputs?.jira_analysis || prevState.analysis_report),
          ...updatedAnalysisData
        }
      };

      return {
        ...prevState,
        analysis_report: {
          ...prevState.analysis_report,
          ...updatedAnalysisData
        },
        issue_scope: jiraDecision.issue_scope || prevState.issue_scope,
        route: jiraDecision.route || prevState.route,
        decision_reason: jiraDecision.decision_reason || prevState.decision_reason,
        approval_next: jiraDecision.route || prevState.approval_next,
        step_outputs: nextStepOutputs
      };
    });
  }, [graphState]);

  const handleGitHubAction = async (action) => {
    const currentThreadId = threadId || ticketId;
    if (!currentThreadId || isGitActionBusy) return false;

    setIsGitActionBusy(true);
    setGitActionError('');
    try {
      const response = await fetch(
        `${API_BASE_URL}/api/v1/runs/${encodeURIComponent(currentThreadId)}/github-action`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action })
        }
      );
      const data = await response.json();
      if (!response.ok) {
        const detail = data?.detail;
        if (detail && typeof detail === 'object' && Array.isArray(detail.conflicts)) {
          setGraphState((current) => current ? {
            ...current,
            git_publish: {
              ...current.git_publish,
              merge_conflicts: detail.conflicts,
              merge_error: detail.message || 'GitHub could not merge the pull request.'
            }
          } : current);
        }
        const message = typeof detail === 'string' ? detail : detail?.message;
        throw new Error(message || 'GitHub action failed.');
      }
      setGraphState(data);
      syncNodesWithState(data, data.next_nodes || []);
      return true;
    } catch (error) {
      setGitActionError(error.message || 'GitHub action failed.');
      return false;
    } finally {
      setIsGitActionBusy(false);
    }
  };

  const handleApproveStep = async (nodeId, modifiedData = null) => {
    if (!ticketId || !nodeId) return;

    const isRework = modifiedData?.decision === 'rework';
    const nextNodeId = visibleWorkflowNodeId(
      isRework ? 'code_development' : (graphState?.approval_next || pickNextNode(graphState))
    );
    const confirmationText = modifiedData?.confirmation || null;
    const jiraIngestionEdits = modifiedData?.jira_ingestion_edits || null;
    const jiraAnalysisEdits = modifiedData?.jira_analysis_edits || null;
    const codeAnalysisGuidance = modifiedData?.code_analysis_guidance || null;
    const codeDevelopmentEdits = modifiedData?.code_development_edits || null;
    const stpNewTestCases = modifiedData?.stp_new_test_cases || null;
    const normalizedDecision = isRework ? 'rework' : 'approved';
    const isFinalClosureApproval = nodeId === 'jira_closure';

    // Closing writes to Jira, so the screen only shows it done once the backend says so.
    const optimisticState = graphState && !isFinalClosureApproval
      ? {
        ...graphState,
        run_status: 'running',
        current_step: nextNodeId || nodeId,
        pending_approval: null,
        completed_steps: Array.from(new Set([...(graphState.completed_steps || []), nodeId])),
        ...(isRework && { rework_count: (Number(graphState.rework_count) || 0) + 1 }),
        next_nodes: graphState?.next_nodes || [],
        logs: [...(graphState.logs || []), `[${new Date().toLocaleTimeString()}] ${isRework ? 'Requested rework from' : 'Approved'} '${nodeId}' and moved to next step.`]
      }
      : null;

    if (optimisticState) {
      setGraphState(optimisticState);
      syncNodesWithState(optimisticState, optimisticState.next_nodes || []);

      if (nextNodeId) {
        const nextNodeMatch = INITIAL_NODES.find((node) => node.id === nextNodeId);
        setSelectedNode(nextNodeMatch || null);
        setCurrentRunningNode(nextNodeId);
        setCurrentAgentStartedAt(null);
        setAgentFinished(null);
      } else {
        const currentNodeMatch = INITIAL_NODES.find((node) => node.id === nodeId);
        setSelectedNode(currentNodeMatch || null);
      }
    }

    setIsWorkflowRunning(true);
    setIsStreamingRun(false);
    let accepted = false;

    try {
      const currentThreadId = threadId || ticketId;

      const res = await fetch(`${API_BASE_URL}/api/v1/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ticket_id: ticketId,
          thread_id: currentThreadId,
          decision: normalizedDecision,
          approval_text: confirmationText,
          jira_ingestion_edits: jiraIngestionEdits,
          jira_analysis_edits: jiraAnalysisEdits,
          code_analysis_guidance: codeAnalysisGuidance,
          code_development_edits: codeDevelopmentEdits,
          stp_new_test_cases: stpNewTestCases,
          jira_closure_comment: modifiedData?.jira_closure_comment || null
        })
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data?.detail || 'Failed to approve step');
      }

      if (data.thread_id) {
        setThreadId(data.thread_id);
      }
      if (data.accepted) {
        accepted = true;
        eventCursor.current = Number(data.event_cursor) || 0;
        setIsStreamingRun(true);
        return;
      }

      const finalClosureCompleted = nodeId === 'jira_closure' &&
        data.current_step === 'completed' &&
        Array.from(new Set(data.completed_steps || [])).includes('jira_closure');

      const finalizedData = {
        ...data,
        completed_steps: Array.from(new Set(data.completed_steps || [])),
        current_step: finalClosureCompleted ? 'completed' : (data.current_step || null),
        next_nodes: finalClosureCompleted ? [] : (data.next_nodes || []),
        pending_approval: finalClosureCompleted ? null : (data.pending_approval || null),
        approval_next: finalClosureCompleted ? null : (data.approval_next || null)
      };

      setGraphState(finalizedData);
      syncNodesWithState(finalizedData, finalizedData.next_nodes || []);

      const closureCompleted = (finalizedData.current_step === 'completed' || finalizedData.current_step === 'jira_closure') &&
        (finalizedData.completed_steps || []).includes('jira_closure');
      const activeNodeId = finalizedData.pending_approval
        ? finalizedData.pending_approval
        : closureCompleted
          ? 'jira_closure'
          : pickNextNode(finalizedData) || finalizedData.current_step || (nodeId === 'jira_closure' ? 'jira_closure' : null);

      if (activeNodeId) {
        const match = INITIAL_NODES.find((node) => node.id === activeNodeId);
        setSelectedNode(match || null);
        setCurrentRunningNode(finalizedData.pending_approval ? null : (closureCompleted ? null : activeNodeId));
        setCurrentAgentStartedAt(
          !finalizedData.pending_approval && !closureCompleted
            ? (finalizedData.current_agent_started_at || new Date().toISOString())
            : null
        );
      } else if (nodeId === 'jira_closure') {
        const closureNode = INITIAL_NODES.find((node) => node.id === 'jira_closure');
        setSelectedNode(closureNode || null);
      }
    } catch (err) {
      console.error('Failed to advance step:', err);
      showFriendlyError('approve', describeError(err));
      // The screen advanced optimistically before the request; put it back to what the backend holds.
      const runId = threadId || ticketId;
      if (runId) {
        try {
          applyRunState(await fetchRun(runId));
        } catch (resyncErr) {
          console.error('Could not re-sync the run:', resyncErr);
        }
      }
    } finally {
      if (!accepted) {
        setCurrentRunningNode(null);
        setCurrentAgentStartedAt(null);
        setIsWorkflowRunning(false);
      }
    }
  };

  const handleRerunStep = async (nodeId, rerunReason = null) => {
    const canRerun = graphState?.pending_approval === nodeId || graphState?.pending_retry === nodeId;
    if (!ticketId || !nodeId || !canRerun || isWorkflowRunning) return false;

    const runningState = {
      ...graphState,
      run_status: 'running',
      current_step: nodeId,
      rerunning_step: nodeId,
      pending_approval: null,
      pending_retry: null,
      next_nodes: [nodeId],
      error: null
    };
    setGraphState(runningState);
    syncNodesWithState(runningState, [nodeId]);
    setSelectedNode(INITIAL_NODES.find((node) => node.id === nodeId) || null);
    setCurrentRunningNode(nodeId);
    setCurrentAgentStartedAt(null);
    setAgentFinished(null);
    rerunningStep.current = nodeId;
    setIsWorkflowRunning(true);
    setIsStreamingRun(false);
    let accepted = false;

    try {
      const currentThreadId = threadId || ticketId;
      const res = await fetch(`${API_BASE_URL}/api/v1/rerun`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ticket_id: ticketId,
          thread_id: currentThreadId,
          rerun_reason: rerunReason
        })
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || 'Failed to rerun agent');

      if (!data.accepted) {
        applyRunState(data);
        return true;
      }
      accepted = true;
      eventCursor.current = Number(data.event_cursor) || 0;
      setIsStreamingRun(true);
      return true;
    } catch (err) {
      console.error('Failed to rerun agent:', err);
      showFriendlyError('rerun', describeError(err));
      const runId = threadId || ticketId;
      if (runId) {
        try {
          applyRunState(await fetchRun(runId));
        } catch (resyncErr) {
          console.error('Could not re-sync the run after rerun:', resyncErr);
        }
      }
      return false;
    } finally {
      if (!accepted) {
        rerunningStep.current = null;
        setGraphState((prevState) => (
          prevState?.rerunning_step === nodeId
            ? { ...prevState, rerunning_step: null }
            : prevState
        ));
        setCurrentRunningNode(null);
        setCurrentAgentStartedAt(null);
        setIsWorkflowRunning(false);
      }
    }
  };

  const handleNodeClick = (event, node) => {
    setSelectedNode(node);
  };

  // React Flow's own keyboard selection never reaches onNodeClick, so open the inspector here.
  const handleCanvasKeyDown = (event) => {
    const nodeEl = event.target.closest?.('.react-flow__node');
    if (!nodeEl || event.target !== nodeEl) return;
    if (event.key === 'Enter' || event.key === ' ') {
      const match = nodes.find((n) => n.id === nodeEl.dataset.id);
      if (match) {
        event.preventDefault();
        setSelectedNode(match);
      }
    }
  };

  // Render Hero Landing View when not started
  if (!hasStarted) {
    return (
      <div className={isDarkTheme ? 'dark' : 'light'}>
        <HeroLanding
          onStartWorkflow={handleStartWorkflow}
          theme={theme}
          setTheme={setTheme}
          incompleteRuns={incompleteRuns}
          incompleteRunCount={incompleteRunCount}
          showAllRuns={showAllRuns}
          isLoadingRuns={isLoadingRuns}
          runsError={runsError}
          openingRunId={openingRunId}
          onToggleAllRuns={() => setShowAllRuns((current) => !current)}
          onRetryRunList={retryRunList}
          onOpenRun={handleOpenRun}
          deletingRunId={deletingRunId}
          onRequestDeleteRun={handleRequestDeleteRun}
          isRunHistoryOpen={isRunHistoryOpen}
          runHistory={runHistory}
          isLoadingRunHistory={isLoadingRunHistory}
          runHistoryError={runHistoryError}
          onOpenRunHistory={handleOpenRunHistory}
          onCloseRunHistory={() => setIsRunHistoryOpen(false)}
          onRetryRunHistory={retryRunHistory}
        />
        {runToDelete && (
          <ConfirmDialog
            title={`Delete run for ${runToDelete.ticket_id}?`}
            message={`This permanently deletes the run, its saved agent outputs, and its history.${['running', 'pause_requested'].includes(runToDelete.status) ? ' Its active agent will be stopped.' : ''}${deleteRunError ? ` Deletion failed: ${deleteRunError}` : ''}`}
            confirmLabel={deletingRunId === runToDelete.run_id ? 'Deleting…' : 'Delete run'}
            cancelLabel="Cancel"
            onConfirm={handleDeleteRun}
            onCancel={() => {
              setRunToDelete(null);
              setDeleteRunError('');
            }}
            isSubmitting={deletingRunId === runToDelete.run_id}
          />
        )}
      </div>
    );
  }

  // Run progress for the header
  const displayedRunLogs = runLogLines(liveLogs, graphState?.logs || []);
  // Skipped steps are resolved too: a finished run reads 8/8, not 6/8.
  const completedCount = nodes.filter((n) => n.data.status === 'COMPLETED' || n.data.status === 'SKIPPED').length;
  const awaitingNode = INITIAL_NODES.find((n) => n.id === graphState?.pending_approval) || null;
  const failedNode = graphState ? INITIAL_NODES.find((n) => getWorkflowNodeStatus(n.id, graphState) === 'FAILED') || null : null;
  // What approving will run next, so the reviewer can see the consequence before deciding.
  const nextStepId = visibleWorkflowNodeId(graphState?.approval_next || pickNextNode(graphState));
  const nextStepLabel = INITIAL_NODES.find((n) => n.id === nextStepId)?.data.label?.replace(/ Agent$/, '') || null;

  // Render the workflow canvas
  return (
    <AgentTimingContext.Provider value={{ startedAt: currentAgentStartedAt, finished: agentFinished }}>
    <div className={isDarkTheme ? 'dark' : 'light'}>
      <div className="w-screen h-screen flex flex-col bg-bg text-fg overflow-hidden font-sans">
        <HeaderBar
          ticketId={ticketId}
          onRestart={() => requestLeave('restart')}
          onPauseRun={handlePauseRun}
          onResumeRun={handleResumeRun}
          canPauseRun={Boolean(
            threadId
            && ['running', 'awaiting_approval', 'paused_for_retry'].includes(graphState?.run_status)
          )}
          canResumeRun={Boolean(threadId && graphState?.run_status === 'paused')}
          runTransition={runTransition}
          runStatus={graphState?.run_status}
          onResetToLanding={() => requestLeave('reset')}
          isWorkflowRunning={isWorkflowRunning}
          currentRunningNode={currentRunningNode}
          currentAgentStartedAt={currentAgentStartedAt}
          runMetrics={graphState}
          currentStep={graphState?.current_step}
          completedCount={completedCount}
          totalSteps={INITIAL_NODES.length}
          awaitingLabel={awaitingNode?.data.label || null}
          onSelectAwaiting={() => awaitingNode && setSelectedNode(awaitingNode)}
          failedLabel={failedNode?.data.label || null}
          onSelectFailed={() => failedNode && setSelectedNode(failedNode)}
          theme={theme}
          setTheme={setTheme}
        />

        <main className="flex-1 relative bg-bg min-h-0" aria-label="Workflow canvas">
          <h1 className="sr-only">SDLC workflow for ticket {ticketId}</h1>
          <div className={`absolute inset-x-0 left-0 top-0 ${inspectorOpen ? 'right-0 bottom-[68%] xl:bottom-0 xl:right-[25rem]' : 'right-0 bottom-0'}`}>
            {isMobile ? (
              <PipelineList nodes={nodes} selectedId={selectedNode?.id} onSelect={setSelectedNode} />
            ) : (
            <ReactFlow
              nodes={accessibleNodes}
              onKeyDown={handleCanvasKeyDown}
              edges={edges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onNodeClick={handleNodeClick}
              onInit={(instance) => {
                flowRef.current = instance;
                instance.fitView({ padding: 0.08, maxZoom: 1 });
              }}
              nodeTypes={nodeTypes}
              edgeTypes={edgeTypes}
              minZoom={0.4}
              maxZoom={1.5}
              proOptions={{ hideAttribution: true }}
            >
              <Background color="var(--canvas-dot)" gap={22} size={1.6} />
              <Controls position="bottom-left" showInteractive={false}>
                <ControlButton
                  onClick={() => {
                    resetNodePositions();
                    flowRef.current?.fitView({ padding: 0.08, maxZoom: 1, duration: 200 });
                  }}
                  title="Reset layout"
                  aria-label="Reset node positions"
                >
                  <RotateCcw size={14} className="!fill-none" aria-hidden="true" />
                </ControlButton>
              </Controls>
            </ReactFlow>
            )}
          </div>

          {!isMobile && <Legend />}

          {selectedNode && (
            <NodeInspectorSidebar
              selectedNode={selectedNode}
              nodeStatus={nodes.find((node) => node.id === selectedNode.id)?.data.status}
              graphState={graphState}
              onApproveStep={handleApproveStep}
              onGitHubAction={handleGitHubAction}
              isGitActionBusy={isGitActionBusy}
              gitActionError={gitActionError}
              onRerunStep={handleRerunStep}
              isSubmitting={isWorkflowRunning || graphState?.run_status === 'paused' || graphState?.run_status === 'pause_requested'}
              onGoHome={clearWorkflowState}
              onClose={() => {
                // Hand focus back to the node that opened the panel so keyboard users keep their place.
                const closedId = selectedNode.id;
                setSelectedNode(null);
                setTimeout(() => document.querySelector(`.react-flow__node[data-id="${closedId}"]`)?.focus(), 0);
              }}
              onUpdateJiraIngestionData={handleUpdateJiraIngestionData}
              onUpdateJiraAnalysisData={handleUpdateJiraAnalysisData}
              nextStepLabel={nextStepLabel}
              theme={theme}
            />
          )}
        </main>

        <LiveLogFooter logs={displayedRunLogs} inspectorOpen={inspectorOpen} theme={theme} />

        {pendingLeave && (
          <ConfirmDialog
            title={pendingLeave === 'restart' ? 'Restart from the first step?' : 'Leave this run?'}
            message={pendingLeave === 'restart'
              ? `Ticket ${ticketId} will start again at Jira Ingestion. Steps you have approved so far will not be carried over on this screen.`
              : `Returning home leaves ${ticketId} saved in incomplete runs. Any active agent will continue in the background.`}
            confirmLabel={pendingLeave === 'restart' ? 'Restart pipeline' : 'Leave run'}
            onConfirm={confirmLeave}
            onCancel={() => setPendingLeave(null)}
          />
        )}

        {showPauseConfirmation && (
          <ConfirmDialog
            title="Pause this workflow?"
            message={graphState?.run_status === 'awaiting_approval' || graphState?.run_status === 'paused_for_retry'
               ? 'This workflow is waiting for your input. Pausing will keep the current step and its approval or retry pending. Resume it later from recent incomplete runs.'
               : 'The current agent will stop immediately. When you resume this run, that agent will start again from the beginning. Resume it later from recent incomplete runs.'}
            confirmLabel="Pause run"
            cancelLabel={graphState?.run_status === 'awaiting_approval' || graphState?.run_status === 'paused_for_retry'
              ? 'Cancel'
              : 'Keep running'}
            onConfirm={confirmPauseRun}
            onCancel={() => setShowPauseConfirmation(false)}
          />
        )}

        {uiError && (
          <ErrorModal
            title={uiError.title}
            message={uiError.message}
            detail={uiError.detail}
            onDismiss={uiError.dismissible ? () => setUiError(null) : undefined}
            onGoHome={clearWorkflowState}
          />
        )}
      </div>
    </div>
    </AgentTimingContext.Provider>
  );
}
