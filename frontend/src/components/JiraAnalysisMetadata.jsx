import React, { useEffect, useState } from 'react';
import { Card, Sub } from './PanelKit';
import ThemedSelect from './ThemedSelect';

const formatText = (value) => {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) return value.length ? value.join(', ') : '—';
  if (typeof value === 'object') return JSON.stringify(value, null, 2);
  return String(value);
};

const pick = (source, ...keys) => {
  if (!source || typeof source !== 'object') return undefined;
  for (const key of keys) {
    if (source[key] !== undefined && source[key] !== null && source[key] !== '') return source[key];
  }
  return undefined;
};

const normalizeList = (value) => {
  if (Array.isArray(value)) return value.filter((item) => item !== null && item !== undefined && item !== '');
  if (typeof value === 'string' && value.trim()) return [value.trim()];
  return [];
};

const listToText = (value) => normalizeList(value).map(formatText).join('\n');
const textToList = (value) => value.split('\n').map((item) => item.trim()).filter(Boolean);

const DetailRow = ({ label, value }) => <Sub label={label} value={value} />;

// A main section is a Card (titled header row). Inside it, each subsection has a small muted
// heading and its content below in body text, so heading and content never look alike.
const Section = ({ title, children }) => (
  <Card title={title}>
    <div className="divide-y divide-line">{children}</div>
  </Card>
);

const Subsection = ({ title, children }) => (
  <div className="py-4 first:pt-0 last:pb-0">
    <h5 className="text-xs font-semibold uppercase tracking-wider text-fg-muted">{title}</h5>
    <div className="mt-2 text-sm leading-relaxed text-fg">{children}</div>
  </div>
);

const TextValue = ({ value }) => {
  const text = formatText(value);
  return text === '—'
    ? <p className="text-fg-subtle">Not provided</p>
    : <p className="whitespace-pre-wrap break-words">{text}</p>;
};

const ListValue = ({ items }) => {
  const list = normalizeList(items);
  if (!list.length) return <p className="text-fg-subtle">None</p>;
  return (
    <ul className="space-y-2">
      {list.map((item, index) => (
        <li key={index} className="flex gap-2.5 break-words whitespace-pre-wrap">
          <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-line-strong" aria-hidden="true" />
          <span>{formatText(item)}</span>
        </li>
      ))}
    </ul>
  );
};

const fieldClass = 'w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm leading-relaxed text-fg outline-none transition-colors placeholder:text-fg-subtle hover:border-fg-subtle focus:border-accent focus:shadow-[0_0_0_3px_var(--accent-soft)]';

// Short values get a single-line input; longer prose and lists get an area that grows with its text.
const EditTextBlock = ({ title, value, onChange, single = false }) => (
  <label className="block">
    <span className="mb-1.5 block text-xs font-semibold text-fg-muted">{title}</span>
    {single ? (
      <input type="text" value={value} onChange={(event) => onChange(event.target.value)} className={`${fieldClass} h-10`} />
    ) : (
      <textarea
        value={value}
        onChange={(event) => onChange(event.target.value)}
       
        className={`${fieldClass} field-sizing-content min-h-[2.5rem] resize-none`}
      />
    )}
  </label>
);

const CONFIDENCE_LEVELS = ['High', 'Medium', 'Low'];
const matchLevel = (current) => CONFIDENCE_LEVELS.find((l) => l.toLowerCase() === String(current || '').toLowerCase()) || current || 'Medium';
const confidenceOptions = (current) => {
  const level = matchLevel(current);
  const levels = CONFIDENCE_LEVELS.includes(level) ? CONFIDENCE_LEVELS : [...CONFIDENCE_LEVELS, level];
  return levels.map((item) => ({ value: item, label: item }));
};

export default function JiraAnalysisMetadata({ data, onUpdateArtifact, onEditingChange }) {
  const payload = data && typeof data === 'object'
    ? (data.jira_analysis ?? data.analysis_report ?? data)
    : {};

  const issueSummary = payload.issue_summary ?? {};
  const evidenceAnalysis = payload.evidence_analysis ?? {};
  const documentationInsights = payload.documentation_insights ?? {};
  const rootCauseAnalysis = payload.root_cause_analysis ?? {};
  const recommendedAction = payload.recommended_action ?? {};
  const verificationPlan = payload.verification_plan ?? {};
  const jiraDecision = payload.jira_decision ?? {};

  const ticketId = payload.ticket_id || 'N/A';
  const issueScope = jiraDecision.issue_scope || 'application';
  const route = jiraDecision.route || 'code_analysis';
  const decisionReason = jiraDecision.decision_reason || 'Issue classified by the analysis agent.';

  const reportedProblem = issueSummary.reported_problem || 'No problem description provided.';
  const affectedArea = issueSummary.affected_area || 'Not specified';
  const businessImpact = issueSummary.business_impact || 'Not specified';
  const actualOutput = issueSummary.actual_output || 'Not specified';
  const expectedOutput = issueSummary.expected_output || 'Not specified';

  const observedSymptoms = normalizeList(evidenceAnalysis.symptoms);
  const observations = normalizeList(evidenceAnalysis.observations);
  const missingInformation = normalizeList(evidenceAnalysis.missing_information);

  const likelyRootCause = rootCauseAnalysis.likely_root_cause || 'Not specified';
  const confidenceObject = rootCauseAnalysis.confidence && typeof rootCauseAnalysis.confidence === 'object' ? rootCauseAnalysis.confidence : {};
  const rootConfidence = confidenceObject.confidence_level || 'Not specified';
  const rootConfidenceExplanation = confidenceObject.explanation || 'Not specified';
  const supportingEvidence = normalizeList(rootCauseAnalysis.supporting_evidence);
  const alternativeHypotheses = normalizeList(rootCauseAnalysis.alternative_hypotheses);

  const primaryRecommendation = recommendedAction.primary_recommendation || 'Not specified';
  const alternativeActions = normalizeList(recommendedAction.alternative_actions);
  const risks = normalizeList(recommendedAction.risks);

  const validationSteps = normalizeList(verificationPlan.validation_steps);
  const expectedResults = normalizeList(verificationPlan.expected_results);
  const regressionChecks = normalizeList(verificationPlan.regression_checks);
  const relevantPages = normalizeList(documentationInsights.relevant_pages);
  const keyFindings = normalizeList(documentationInsights.key_findings);
  const llmUsage = payload.llm_usage || {};
  const llmUsageEntries = [
    ['Input Tokens', llmUsage.input_tokens ?? llmUsage.prompt_tokens],
    ['Output Tokens', llmUsage.output_tokens ?? llmUsage.completion_tokens],
    ['Total Tokens', llmUsage.total_tokens],
    ['Model', llmUsage.model],
  ].filter(([, value]) => value !== undefined && value !== null && value !== '');

  const [isEditing, setIsEditing] = useState(false);
  const [draft, setDraft] = useState({});

  // Tell the inspector while a draft is open so Approve can't ship the saved copy over it.
  useEffect(() => {
    onEditingChange?.(isEditing);
    return () => onEditingChange?.(false);
  }, [isEditing, onEditingChange]);

  const syncDraft = () => {
    setDraft({
      issueScope,
      route,
      decisionReason: formatText(decisionReason) === '—' ? '' : decisionReason,
      reportedProblem: formatText(reportedProblem) === '—' ? '' : reportedProblem,
      affectedArea: formatText(affectedArea) === '—' ? '' : affectedArea,
      businessImpact: formatText(businessImpact) === '—' ? '' : businessImpact,
      actualOutput: formatText(actualOutput) === '—' ? '' : actualOutput,
      expectedOutput: formatText(expectedOutput) === '—' ? '' : expectedOutput,
      observedSymptoms: listToText(observedSymptoms),
      observations: listToText(observations),
      missingInformation: listToText(missingInformation),
      likelyRootCause: formatText(likelyRootCause) === '—' ? '' : likelyRootCause,
      rootConfidence: formatText(rootConfidence) === '—' ? '' : rootConfidence,
      rootConfidenceExplanation: formatText(rootConfidenceExplanation) === '—' ? '' : rootConfidenceExplanation,
      supportingEvidence: listToText(supportingEvidence),
      alternativeHypotheses: listToText(alternativeHypotheses),
      primaryRecommendation: formatText(primaryRecommendation) === '—' ? '' : primaryRecommendation,
      alternativeActions: listToText(alternativeActions),
      risks: listToText(risks),
      validationSteps: listToText(validationSteps),
      expectedResults: listToText(expectedResults),
      regressionChecks: listToText(regressionChecks),
    });
  };

  useEffect(() => {
    if (!isEditing) syncDraft();
  }, [data, isEditing]);

  const updateDraft = (key, value) => setDraft((current) => ({ ...current, [key]: value }));

  const handleSave = () => {
    const nextPayload = {
      ...payload,
      issue_summary: {
        ...(payload.issue_summary || {}),
        reported_problem: draft.reportedProblem.trim() || reportedProblem,
        affected_area: draft.affectedArea.trim() || affectedArea,
        business_impact: draft.businessImpact.trim() || businessImpact,
        actual_output: draft.actualOutput.trim() || actualOutput,
        expected_output: draft.expectedOutput.trim() || expectedOutput,
      },
      evidence_analysis: {
        ...(payload.evidence_analysis || {}),
        symptoms: textToList(draft.observedSymptoms),
        observations: textToList(draft.observations),
        missing_information: textToList(draft.missingInformation),
      },
      root_cause_analysis: {
        ...(payload.root_cause_analysis || {}),
        likely_root_cause: draft.likelyRootCause.trim() || likelyRootCause,
        confidence: {
          ...(payload.root_cause_analysis?.confidence || {}),
          confidence_level: draft.rootConfidence.trim() || rootConfidence,
          explanation: draft.rootConfidenceExplanation.trim() || rootConfidenceExplanation,
        },
        supporting_evidence: textToList(draft.supportingEvidence),
        alternative_hypotheses: textToList(draft.alternativeHypotheses),
      },
      recommended_action: {
        ...(payload.recommended_action || {}),
        primary_recommendation: draft.primaryRecommendation.trim() || primaryRecommendation,
        alternative_actions: textToList(draft.alternativeActions),
        risks: textToList(draft.risks),
      },
      verification_plan: {
        ...(payload.verification_plan || {}),
        validation_steps: textToList(draft.validationSteps),
        expected_results: textToList(draft.expectedResults),
        regression_checks: textToList(draft.regressionChecks),
      },
      jira_decision: {
        ...(payload.jira_decision || {}),
        issue_scope: draft.issueScope,
        route: draft.route,
        decision_reason: draft.decisionReason.trim() || decisionReason,
      },
    };

    onUpdateArtifact?.(nextPayload);
    setIsEditing(false);
  };

  function toTitleCase(value) {
    if (value === null || value === undefined || value === '') return 'Not specified';
    const stringValue = formatText(value).replace(/_/g, ' ');
    return stringValue.toLowerCase().split(' ').filter(Boolean).map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ');
  }

  return (
    <div className="space-y-3 text-fg">
      <div className={`-mx-1 flex min-h-9 items-center justify-between gap-2 px-1 py-1 `}>
        <span className="text-xs font-medium text-warn" role="status">{isEditing ? 'Unsaved edits. Save or cancel before approving.' : ''}</span>
        {!isEditing ? (
          <button type="button" onClick={() => { syncDraft(); setIsEditing(true); }} className="rounded-full border border-line-strong bg-surface px-3 py-1 text-xs font-medium text-fg hover:bg-surface-2">
            Edit analysis 
          </button>
        ) : (
          <div className="flex gap-2">
            <button type="button" onClick={handleSave} className="rounded-full bg-fg px-3 py-1 text-xs font-medium text-bg hover:opacity-90">Save</button>
            <button type="button" onClick={() => { syncDraft(); setIsEditing(false); }} className="rounded-full border border-line-strong bg-surface px-3 py-1 text-xs font-medium text-fg hover:bg-surface-2">Cancel</button>
          </div>
        )}
      </div>

      {isEditing && (
      <Card title="Overview">
      <div className="grid grid-cols-2 gap-x-4 gap-y-3">
        <DetailRow label="Ticket ID" value={ticketId} />
        {isEditing ? (
          <ThemedSelect
            label="Issue scope"
            value={draft.issueScope}
            onChange={(next) => updateDraft('issueScope', next)}
            options={[{ value: 'application', label: 'Application' }, { value: 'external', label: 'External' }]}
          />
        ) : <DetailRow label="Issue scope" value={toTitleCase(issueScope)} />}
      </div>
      </Card>
      )}

      {isEditing ? (
        <div className="space-y-3">
          <ThemedSelect
            label="Route"
            value={draft.route}
            onChange={(next) => updateDraft('route', next)}
            options={[{ value: 'code_analysis', label: 'Code analysis' }, { value: 'jira_closure', label: 'Jira closure' }]}
          />
          <EditTextBlock title="Decision reason" value={draft.decisionReason} onChange={(value) => updateDraft('decisionReason', value)} />
          <EditTextBlock title="Reported problem" value={draft.reportedProblem} onChange={(value) => updateDraft('reportedProblem', value)} />
          <EditTextBlock single title="Affected area" value={draft.affectedArea} onChange={(value) => updateDraft('affectedArea', value)} />
          <EditTextBlock title="Business impact" value={draft.businessImpact} onChange={(value) => updateDraft('businessImpact', value)} />
          <EditTextBlock single title="Actual output" value={draft.actualOutput} onChange={(value) => updateDraft('actualOutput', value)} />
          <EditTextBlock single title="Expected output" value={draft.expectedOutput} onChange={(value) => updateDraft('expectedOutput', value)} />
          <EditTextBlock title="Observed symptoms (one per line)" value={draft.observedSymptoms} onChange={(value) => updateDraft('observedSymptoms', value)} />
          <EditTextBlock title="Evidence & observations (one per line)" value={draft.observations} onChange={(value) => updateDraft('observations', value)} />
          <EditTextBlock title="Missing information (one per line)" value={draft.missingInformation} onChange={(value) => updateDraft('missingInformation', value)} />
          <EditTextBlock title="Likely root cause" value={draft.likelyRootCause} onChange={(value) => updateDraft('likelyRootCause', value)} />
          <ThemedSelect
            label="Confidence level"
            value={matchLevel(draft.rootConfidence)}
            onChange={(next) => updateDraft('rootConfidence', next)}
            options={confidenceOptions(draft.rootConfidence)}
          />
          <EditTextBlock title="Confidence explanation" value={draft.rootConfidenceExplanation} onChange={(value) => updateDraft('rootConfidenceExplanation', value)} />
          <EditTextBlock title="Supporting evidence (one per line)" value={draft.supportingEvidence} onChange={(value) => updateDraft('supportingEvidence', value)} />
          <EditTextBlock title="Alternative hypotheses (one per line)" value={draft.alternativeHypotheses} onChange={(value) => updateDraft('alternativeHypotheses', value)} />
          <EditTextBlock title="Recommended fix" value={draft.primaryRecommendation} onChange={(value) => updateDraft('primaryRecommendation', value)} />
          <EditTextBlock title="Alternative actions (one per line)" value={draft.alternativeActions} onChange={(value) => updateDraft('alternativeActions', value)} />
          <EditTextBlock title="Risks (one per line)" value={draft.risks} onChange={(value) => updateDraft('risks', value)} />
          <EditTextBlock title="Validation steps (one per line)" value={draft.validationSteps} onChange={(value) => updateDraft('validationSteps', value)} />
          <EditTextBlock title="Expected results (one per line)" value={draft.expectedResults} onChange={(value) => updateDraft('expectedResults', value)} />
          <EditTextBlock title="Regression checks (one per line)" value={draft.regressionChecks} onChange={(value) => updateDraft('regressionChecks', value)} />
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={handleSave} className="rounded-full bg-fg px-4 py-1.5 text-sm font-medium text-bg hover:opacity-90">Save</button>
            <button type="button" onClick={() => { syncDraft(); setIsEditing(false); }} className="rounded-full border border-line-strong bg-surface px-4 py-1.5 text-sm font-medium text-fg hover:bg-surface-2">Cancel</button>
          </div>
        </div>
      ) : (
        <>
          <Section title="Decision">
            <Subsection title="Next step if approved">
              <TextValue value={route === 'jira_closure' ? 'Skip code work and go to Jira Closure' : 'Continue to Code Analysis'} />
            </Subsection>
            <Subsection title="Recommended fix"><TextValue value={primaryRecommendation} /></Subsection>
            <Subsection title="Most likely root cause"><TextValue value={likelyRootCause} /></Subsection>
            <Subsection title="Confidence"><TextValue value={rootConfidence} /></Subsection>
            <Subsection title="Issue scope"><TextValue value={toTitleCase(issueScope)} /></Subsection>
            <Subsection title="Why this route"><TextValue value={decisionReason} /></Subsection>
            <Subsection title="Risks"><ListValue items={risks} /></Subsection>
          </Section>

          <Section title="Problem">
            <Subsection title="Reported problem"><TextValue value={reportedProblem} /></Subsection>
            <Subsection title="Affected area"><TextValue value={affectedArea} /></Subsection>
            <Subsection title="Business impact"><TextValue value={businessImpact} /></Subsection>
            <Subsection title="Actual output"><TextValue value={actualOutput} /></Subsection>
            <Subsection title="Expected output"><TextValue value={expectedOutput} /></Subsection>
          </Section>

          <Section title="Evidence">
            <Subsection title="Observed symptoms"><ListValue items={observedSymptoms} /></Subsection>
            <Subsection title="Evidence and observations"><ListValue items={observations} /></Subsection>
            <Subsection title="Missing information"><ListValue items={missingInformation} /></Subsection>
          </Section>

          <Section title="Root cause">
            <Subsection title="Confidence explanation"><TextValue value={rootConfidenceExplanation} /></Subsection>
            <Subsection title="Supporting evidence"><ListValue items={supportingEvidence} /></Subsection>
            <Subsection title="Alternative hypotheses"><ListValue items={alternativeHypotheses} /></Subsection>
          </Section>

          <Section title="Other options">
            <Subsection title="Alternative actions"><ListValue items={alternativeActions} /></Subsection>
          </Section>

          <Section title="Verification plan">
            <Subsection title="Validation steps"><ListValue items={validationSteps} /></Subsection>
            <Subsection title="Expected results"><ListValue items={expectedResults} /></Subsection>
            <Subsection title="Regression checks"><ListValue items={regressionChecks} /></Subsection>
          </Section>

          <Section title="Documentation">
            <Subsection title="Relevant pages"><ListValue items={relevantPages} /></Subsection>
            <Subsection title="Key findings"><ListValue items={keyFindings} /></Subsection>
          </Section>
        </>
      )}
    </div>
  );
}
