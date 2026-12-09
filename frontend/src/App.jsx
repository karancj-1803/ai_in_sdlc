import React, { useState, useCallback, useEffect, useRef } from 'react';
import {
  ReactFlow,
  Background,
  Controls,
  ControlButton,
  useNodesState,
  useEdgesState
} from '@xyflow/react';
import { RotateCcw } from 'lucide-react';

import { API_BASE_URL } from './config';
import HeroLanding from './components/HeroLanding';
import HeaderBar from './components/HeaderBar';
import AgentNodeCard from './components/AgentNodeCard';
import FlowEdge from './components/FlowEdge';
import PipelineList from './components/PipelineList';
import NodeInspectorSidebar from './components/NodeInspectorSidebar';
import LiveLogFooter from './components/LiveLogFooter';
import ErrorModal from './components/ErrorModal';

const edgeTypes = { flow: FlowEdge };

const nodeTypes = {
  agent: AgentNodeCard
};

// Vertical top-to-bottom layout node positions
const INITIAL_NODES = [
  {
    id: 'jira_ingestion',
    type: 'agent',
    position: { x: 290, y: 0 },
    data: { label: 'Jira Ingestion Agent', icon: 'inbox', status: 'PENDING', subtitle: 'Fetch ticket details via API' }
  },
  {
    id: 'jira_analysis',
    type: 'agent',
    position: { x: 290, y: 100 },
    data: {
      label: 'Jira Analysis Agent',
      icon: 'file-search',
      status: 'PENDING',
      subtitle: 'Extract specs & edge cases',
      secondarySourceHandleId: 'right-source',
      secondarySourceHandlePosition: 'right'
    }
  },
  {
    id: 'code_analysis',
    type: 'agent',
    position: { x: 290, y: 200 },
    data: { label: 'Code Analysis Agent', icon: 'code', status: 'PENDING', subtitle: 'Identify files & code change flag' }
  },
  {
    id: 'code_development',
    type: 'agent',
    position: { x: 0, y: 330 },
    data: { label: 'Code Development Agent', icon: 'git-pull-request', status: 'PENDING', subtitle: 'Generate code patch & diffs', conditional: true }
  },
  {
    id: 'code_review',
    type: 'agent',
    position: { x: 0, y: 440 },
    data: { label: 'Code Review Agent', icon: 'shield-check', status: 'PENDING', subtitle: 'Audit patch for syntax & security' }
  },
  {
    id: 'stp_preparation',
    type: 'agent',
    position: { x: 580, y: 330 },
    data: { label: 'STP Preparation Agent', icon: 'list-checks', status: 'PENDING', subtitle: 'Generate test plan & scenarios' }
  },
  {
    id: 'stp_execution',
    type: 'agent',
    position: { x: 290, y: 570 },
    data: { label: 'STP Execution Agent', icon: 'play-circle', status: 'PENDING', subtitle: 'Execute test suite & gather logs' }
  },
  {
    id: 'jira_closure',
    type: 'agent',
    position: { x: 290, y: 680 },
    data: {
      label: 'Jira Closure Agent',
      icon: 'check-circle',
      status: 'PENDING',
      subtitle: 'Update status & deploy to UAT',
      secondaryTargetHandleId: 'right-target',
      secondaryTargetHandlePosition: 'right'
    }
  }
];

// Decision-tree graph aligned to the intended workflow plan.
const EDGE_DEFS = [
  { id: 'e1-2', source: 'jira_ingestion', target: 'jira_analysis' },
  { id: 'e2-3', source: 'jira_analysis', target: 'code_analysis' },
  { id: 'e2-8', source: 'jira_analysis', target: 'jira_closure', sourceHandle: 'right-source', targetHandle: 'right-target', offset: 60, quiet: true },
  { id: 'e3-4', source: 'code_analysis', target: 'code_development' },
  { id: 'e3-6', source: 'code_analysis', target: 'stp_preparation' },
  { id: 'e4-5', source: 'code_development', target: 'code_review' },
  { id: 'e5-7', source: 'code_review', target: 'stp_execution', centerY: 540 },
  { id: 'e6-7', source: 'stp_preparation', target: 'stp_execution', centerY: 540 },
  { id: 'e7-8', source: 'stp_execution', target: 'jira_closure' }
];

const buildEdge = (def, edgeState) => ({
  id: def.id,
  source: def.source,
  target: def.target,
  sourceHandle: def.sourceHandle ?? 'source',
  targetHandle: def.targetHandle ?? 'target',
  type: 'flow',
  data: { state: edgeState, offset: def.offset, quiet: def.quiet, centerY: def.centerY }
});

const INITIAL_EDGES = EDGE_DEFS.map((def) => buildEdge(def, def.id === 'e1-2' ? 'live' : 'idle'));

const getRouteAwareEdges = (state = null) => {
  const issueScope = state?.issue_scope ?? null;
  const routeResolved = Boolean(issueScope && state?.route);
  const needsCodeChange = state?.needs_code_change;
  const completed = new Set(state?.completed_steps || []);
  const isApp = issueScope === 'application';

  // Which edges belong to the route that is actually being taken.
  const taken = {
    'e1-2': true,
    'e2-3': isApp && completed.has('jira_analysis'),
    'e2-8': routeResolved && issueScope !== 'application',
    'e3-4': isApp && completed.has('code_analysis') && needsCodeChange === true,
    'e3-6': isApp && completed.has('code_analysis'),
    'e4-5': isApp && needsCodeChange === true && completed.has('code_development'),
    'e5-7': isApp && needsCodeChange === true && completed.has('code_review'),
    'e6-7': isApp && (completed.has('stp_preparation') || completed.has('code_review')),
    'e7-8': routeResolved && isApp && (completed.has('stp_preparation') || completed.has('code_review'))
  };

  return EDGE_DEFS.map((def) => {
    if (!taken[def.id]) return buildEdge(def, 'idle');
    return buildEdge(def, completed.has(def.target) ? 'done' : 'live');
  });
};

// First upcoming step that is neither done nor skipped (the code branch is skipped
// when no code change is needed, but backend next_nodes may still list it first).
const pickNextNode = (state) => {
  const done = new Set(state?.completed_steps || []);
  const skipCode = state?.needs_code_change === false;
  return (state?.next_nodes || []).find((id) => (
    !done.has(id) && !(skipCode && (id === 'code_development' || id === 'code_review'))
  )) || null;
};

const getWorkflowNodeStatus = (nodeId, state = {}) => {
  const completed = new Set(state?.completed_steps || []);
  const currentStep = state?.current_step;
  const pendingApproval = state?.pending_approval;
  const issueScope = state?.issue_scope ?? null;
  const needsCodeChange = state?.needs_code_change;

  if (pendingApproval === nodeId) return 'PAUSED';
  if (completed.has(nodeId)) {
    if ((nodeId === 'code_development' || nodeId === 'code_review') && needsCodeChange === false) {
      return 'SKIPPED';
    }
    return 'COMPLETED';
  }
  // A development run that produced no patch ends the workflow with its error in the state.
  if (currentStep === nodeId && nodeId === 'code_development' && state?.error && !state?.code_patch) return 'FAILED';
  if (currentStep === nodeId) return 'RUNNING';

  if (nodeId === 'jira_ingestion') return 'PENDING';
  if (nodeId === 'jira_analysis') return completed.has('jira_ingestion') ? 'PENDING' : 'DISABLED';
  if (nodeId === 'code_analysis') {
    if (issueScope === 'external' || !issueScope) return 'DISABLED';
    return completed.has('jira_analysis') ? 'PENDING' : 'DISABLED';
  }
  if (nodeId === 'jira_closure') {
    if (issueScope === 'external') return completed.has('jira_analysis') ? 'PENDING' : 'DISABLED';
    return completed.has('stp_execution') || completed.has('code_review') || completed.has('stp_preparation') ? 'PENDING' : 'DISABLED';
  }
  if (nodeId === 'code_development') {
    if (issueScope !== 'application' || !completed.has('code_analysis')) return 'DISABLED';
    if (needsCodeChange === false) return 'SKIPPED';
    return 'PENDING';
  }
  if (nodeId === 'code_review') {
    if (issueScope !== 'application' || !completed.has('code_development')) return 'DISABLED';
    if (needsCodeChange === false) return 'SKIPPED';
    return 'PENDING';
  }
  if (nodeId === 'stp_preparation') {
    if (issueScope !== 'application' || !completed.has('code_analysis')) return 'DISABLED';
    return 'PENDING';
  }
  if (nodeId === 'stp_execution') {
    if (!completed.has('stp_preparation') && !completed.has('code_review')) return 'DISABLED';
    return 'PENDING';
  }

  return 'DISABLED';
};

export default function App() {
  const [hasStarted, setHasStarted] = useState(false);
  const [theme, setTheme] = useState('dark');
  const isDarkTheme = theme === 'dark';

  // Theme lives on <html> so the CSS variables in index.css swap in one step.
  // 'theme-switching' suppresses transitions for that frame, so nothing fades
  // through a half-themed state.
  useEffect(() => {
    const root = document.documentElement;
    root.classList.add('theme-switching');
    root.classList.toggle('dark', isDarkTheme);
    const id = requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove('theme-switching')));
    return () => cancelAnimationFrame(id);
  }, [isDarkTheme]);

  const flowRef = useRef(null);

  // Phones get a vertical stepper list instead of the node graph.
  const [isMobile, setIsMobile] = useState(() => window.matchMedia('(max-width: 767px)').matches);
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 767px)');
    const onChange = (e) => setIsMobile(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  const [nodes, setNodes, onNodesChange] = useNodesState(INITIAL_NODES);
  const [edges, setEdges, onEdgesChange] = useEdgesState(INITIAL_EDGES);
  const [ticketId, setTicketId] = useState('');
  const hitlMode = 'STEP_BY_STEP';
  const [threadId, setThreadId] = useState(null);
  const [graphState, setGraphState] = useState(null);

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
  const [currentRunningNode, setCurrentRunningNode] = useState(null);
  const [uiError, setUiError] = useState(null);

  // const getNodeStatus = (nodeId , graphState) => {
  //   const pendingApproval = graphState?.pending_approval
  //   const completedSteps = graphState?.completed_steps || []

  //   const isPaused = pendingApproval === nodeId

  //   if (isPaused) return "PAUSED"
  //   if (completedSteps.includes(nodeId)) return "COMPLETED"
  //   if (graphState?.current_step === nodeId) return "RUNNING"
  //   return "PENDING"
  // }

  // Sync React Flow node status badges with backend graph state
  const syncNodesWithState = useCallback((state, nextNodes = []) => {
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
    setHasStarted(false);
    setTicketId('');
    setThreadId(null);
    setGraphState(null);
    setSelectedNode(null);
    setIsWorkflowRunning(false);
    setCurrentRunningNode(null);
    setUiError(null);
    setNodes(INITIAL_NODES);
    setEdges(INITIAL_EDGES);
  }, [setEdges, setNodes]);

  const showFriendlyError = (context = 'default') => {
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
        message: 'Something went wrong while the workflow was progressing. Please restart the pipeline and try again.'
      },
      default: {
        title: 'Something went wrong',
        message: 'The workflow encountered an issue. Please return home and try again.'
      }
    };

    setUiError(errorMap[context] || errorMap.default);
  };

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

  // Start new SDLC workflow run
  const handleStartWorkflow = async (selectedTicketId = ticketId, selectedHitlMode = hitlMode) => {
    const cleanTicketId = (selectedTicketId || '').trim();
    if (!cleanTicketId) return;

    const startNode = 'jira_ingestion';
    const startState = {
      ticket_id: cleanTicketId,
      hitl_mode: selectedHitlMode,
      current_step: startNode,
      completed_steps: [],
      next_nodes: [startNode],
      logs: [`[00:00:00] Pipeline initialized for ticket ${cleanTicketId} (Step-by-Step HITL).`]
    };

    const startMatch = INITIAL_NODES.find((n) => n.id === startNode);

    setTicketId(cleanTicketId);
    setHasStarted(true);
    setIsWorkflowRunning(true);
    setCurrentRunningNode(startNode);
    setNodes(INITIAL_NODES);
    setSelectedNode(startMatch || null);
    setGraphState(startState);
    syncNodesWithState(startState, [startNode]);

    try {
      const res = await fetch(`${API_BASE_URL}/api/v1/${cleanTicketId}`, {
        method: 'GET'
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

      if (hasWorkflowFailure(data)) {
        console.error('Workflow returned a Jira failure state:', data?.error || data);
        showFriendlyError('ticket_not_found');
        setGraphState(finalizedData);
        syncNodesWithState(finalizedData, finalizedData.next_nodes || []);
        return;
      }

      setGraphState(finalizedData);
      syncNodesWithState(finalizedData, finalizedData.next_nodes || []);

      if (finalizedData?.current_step) {
        const match = INITIAL_NODES.find((n) => n.id === finalizedData.current_step);
        if (match) {
          setSelectedNode(match);
          setCurrentRunningNode(finalizedData.current_step);
        }
      }
    } catch (err) {
      console.error('Failed to trigger workflow:', err);
      showFriendlyError('start');
    } finally {
      setCurrentRunningNode(null);
      setIsWorkflowRunning(false);
    }
  };

  // Approve step & advance graph
  const handleUpdateJiraIngestionData = useCallback((updatedTicketData) => {
    if (!updatedTicketData || !graphState) return;

    setGraphState((prevState) => {
      if (!prevState) return prevState;

      const nextStepOutputs = {
        ...(prevState.step_outputs || {}),
        jira_ingestion: {
          ...(prevState.step_outputs?.jira_ingestion || prevState.jira_raw_data || {}),
          ...updatedTicketData
        }
      };

      const nextGraphState = {
        ...prevState,
        jira_raw_data: {
          ...(prevState.jira_raw_data || {}),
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
        ...(prevState.step_outputs || {}),
        jira_analysis: {
          ...(prevState.step_outputs?.jira_analysis || prevState.analysis_report || {}),
          ...updatedAnalysisData
        }
      };

      return {
        ...prevState,
        analysis_report: {
          ...(prevState.analysis_report || {}),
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

  const handleApproveStep = async (nodeId, modifiedData = null) => {
    if (!ticketId || !nodeId) return;

    const nextNodeId = graphState?.approval_next || pickNextNode(graphState);
    const confirmationText = modifiedData?.confirmation || null;
    const jiraIngestionEdits = modifiedData?.jira_ingestion_edits || null;
    const jiraAnalysisEdits = modifiedData?.jira_analysis_edits || null;
    const normalizedDecision = 'approved';
    const isFinalClosureApproval = nodeId === 'jira_closure';

    const optimisticState = graphState
      ? {
        ...graphState,
        current_step: isFinalClosureApproval ? 'completed' : nextNodeId || nodeId,
        pending_approval: null,
        completed_steps: Array.from(new Set([...(graphState.completed_steps || []), nodeId])),
        next_nodes: isFinalClosureApproval ? [] : graphState?.next_nodes || [],
        logs: [...(graphState.logs || []), `[${new Date().toLocaleTimeString()}] Approved '${nodeId}' and moved to next step.`]
      }
      : null;

    if (optimisticState) {
      setGraphState(optimisticState);
      syncNodesWithState(optimisticState, optimisticState.next_nodes || []);

      if (isFinalClosureApproval) {
        const finalClosureNode = INITIAL_NODES.find((node) => node.id === 'jira_closure');
        setSelectedNode(finalClosureNode || null);
        setCurrentRunningNode(null);
      } else if (nextNodeId) {
        const nextNodeMatch = INITIAL_NODES.find((node) => node.id === nextNodeId);
        setSelectedNode(nextNodeMatch || null);
        setCurrentRunningNode(nextNodeId);
      } else {
        const currentNodeMatch = INITIAL_NODES.find((node) => node.id === nodeId);
        setSelectedNode(currentNodeMatch || null);
      }
    }

    setIsWorkflowRunning(true);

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
          jira_analysis_edits: jiraAnalysisEdits
        })
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data?.detail || 'Failed to approve step');
      }

      if (data.thread_id) {
        setThreadId(data.thread_id);
      }

      const finalClosureCompleted = nodeId === 'jira_closure' &&
        (data.current_step === 'completed' || data.current_step === 'jira_closure') &&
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
      } else if (nodeId === 'jira_closure') {
        const closureNode = INITIAL_NODES.find((node) => node.id === 'jira_closure');
        setSelectedNode(closureNode || null);
      }
    } catch (err) {
      console.error('Failed to advance step:', err);
      showFriendlyError('approve');
    } finally {
      setCurrentRunningNode(null);
      setIsWorkflowRunning(false);
    }
  };

  const handleNodeClick = (event, node) => {
    setSelectedNode(node);
  };

  // Render Hero Landing View when not started
  if (!hasStarted) {
    return (
      <div className={isDarkTheme ? 'dark' : 'light'}>
        <HeroLanding
          onStartWorkflow={handleStartWorkflow}
          theme={theme}
          setTheme={setTheme}
        />
      </div>
    );
  }

  // Run progress for the header
  const completedSteps = graphState?.completed_steps || [];
  // Skipped steps are resolved too: a finished run reads 8/8, not 6/8.
  const completedCount = nodes.filter((n) => n.data.status === 'COMPLETED' || n.data.status === 'SKIPPED').length;
  const awaitingNode = INITIAL_NODES.find((n) => n.id === graphState?.pending_approval) || null;

  // Render the workflow canvas
  return (
    <div className={isDarkTheme ? 'dark' : 'light'}>
      <div className="w-screen h-screen flex flex-col bg-bg text-fg overflow-hidden font-sans">
        <HeaderBar
          ticketId={ticketId}
          setTicketId={setTicketId}
          onStartWorkflow={handleStartWorkflow}
          onResetToLanding={clearWorkflowState}
          isWorkflowRunning={isWorkflowRunning}
          currentStep={graphState?.current_step}
          completedCount={completedCount}
          totalSteps={INITIAL_NODES.length}
          awaitingLabel={awaitingNode?.data.label || null}
          onSelectAwaiting={() => awaitingNode && setSelectedNode(awaitingNode)}
          theme={theme}
          setTheme={setTheme}
        />

        <main className="flex-1 relative bg-bg min-h-0" aria-label="Workflow canvas">
          <h1 className="sr-only">SDLC workflow for ticket {ticketId}</h1>
          <div className={`absolute inset-x-0 left-0 top-0 ${inspectorOpen ? 'right-0 bottom-[55%] xl:bottom-0 xl:right-[25rem]' : 'right-0 bottom-0'}`}>
            {isMobile ? (
              <PipelineList nodes={nodes} selectedId={selectedNode?.id} onSelect={setSelectedNode} />
            ) : (
            <ReactFlow
              nodes={nodes}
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

          <NodeInspectorSidebar
            selectedNode={selectedNode}
            graphState={graphState}
            onApproveStep={handleApproveStep}
            onGoHome={clearWorkflowState}
            onClose={() => setSelectedNode(null)}
            onUpdateJiraIngestionData={handleUpdateJiraIngestionData}
            onUpdateJiraAnalysisData={handleUpdateJiraAnalysisData}
            theme={theme}
          />
        </main>

        <LiveLogFooter logs={graphState?.logs || []} theme={theme} />

        {uiError && (
          <ErrorModal
            title={uiError.title}
            message={uiError.message}
            onGoHome={clearWorkflowState}
          />
        )}
      </div>
    </div>
  );
}
