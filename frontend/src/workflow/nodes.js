// The pipeline's agents and where each sits on the canvas.
// Vertical top-to-bottom layout node positions
export const INITIAL_NODES = [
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
    data: {
      label: 'Code Development Agent',
      icon: 'git-pull-request',
      status: 'PENDING',
      subtitle: 'Generate code patch & diffs',
      conditional: true,
      secondaryTargetHandleId: 'rework-target',
      secondaryTargetHandlePosition: 'right'
    }
  },
  {
    id: 'code_review',
    type: 'agent',
    position: { x: 0, y: 440 },
    data: {
      label: 'Code Review Agent',
      icon: 'shield-check',
      status: 'PENDING',
      subtitle: 'Audit patch for syntax & security',
      secondarySourceHandleId: 'rework-source',
      secondarySourceHandlePosition: 'right'
    }
  },
  {
    id: 'stp_preparation',
    type: 'agent',
    position: { x: 580, y: 385 },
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
      subtitle: 'Update status',
      secondaryTargetHandleId: 'right-target',
      secondaryTargetHandlePosition: 'right'
    }
  }
];
