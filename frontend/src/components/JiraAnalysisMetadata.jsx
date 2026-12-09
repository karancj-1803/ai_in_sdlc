import React, { useEffect, useState } from 'react';
import { Card, Sub } from './PanelKit';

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

const Section = Card;

const TextBlock = ({ title, value }) => (
  <Section title={title}>
    <p className="whitespace-pre-wrap text-sm leading-relaxed text-fg">{formatText(value)}</p>
  </Section>
);

const ListBlock = ({ title, items }) => {
  const list = normalizeList(items);
  return (
    <Section title={title}>
      {list.length > 0 ? (
        <ul className="space-y-2 text-sm text-fg">
          {list.map((item, index) => (
            <li key={`${title}-${index}`} className="flex gap-2.5 break-words whitespace-pre-wrap leading-relaxed">
              <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-line-strong" aria-hidden="true" />
              <span>{formatText(item)}</span>
            </li>
          ))}
        </ul>
      ) : <p className="text-sm text-fg-subtle">—</p>}
    </Section>
  );
};

const EditTextBlock = ({ title, value, onChange, rows = 4 }) => (
  <label className="block">
    <span className="mb-2 block text-xs font-medium text-fg-muted">{title}</span>
    <textarea
      value={value}
      onChange={(event) => onChange(event.target.value)}
      rows={rows}
      className="w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-fg outline-none focus:border-accent"
    />
  </label>
);

export default function JiraAnalysisMetadata({ data, onUpdateArtifact }) {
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
      <div className="flex justify-end">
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

      <Card title="Overview">
      <div className="grid grid-cols-2 gap-x-4 gap-y-3">
        <DetailRow label="Ticket ID" value={ticketId} />
        {isEditing ? (
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-fg-muted">Issue Scope</span>
            <select value={draft.issueScope} onChange={(event) => updateDraft('issueScope', event.target.value)} className="w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-fg outline-none focus:border-accent">
              <option value="application">Application</option>
              <option value="external">External</option>
            </select>
          </label>
        ) : <DetailRow label="Issue Scope" value={toTitleCase(issueScope)} />}
      </div>
      </Card>

      {isEditing ? (
        <div className="space-y-3">
          <label className="block rounded-xl border border-line bg-surface p-4 shadow-card">
            <span className="mb-2 block text-xs font-medium text-fg-muted">Route</span>
            <select value={draft.route} onChange={(event) => updateDraft('route', event.target.value)} className="w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-fg outline-none focus:border-accent">
              <option value="code_analysis">Code Analysis</option>
              <option value="jira_closure">Jira Closure</option>
            </select>
          </label>
          <EditTextBlock title="Decision Reason" value={draft.decisionReason} onChange={(value) => updateDraft('decisionReason', value)} />
          <EditTextBlock title="Reported Problem" value={draft.reportedProblem} onChange={(value) => updateDraft('reportedProblem', value)} />
          <EditTextBlock title="Affected Area" value={draft.affectedArea} onChange={(value) => updateDraft('affectedArea', value)} />
          <EditTextBlock title="Business Impact" value={draft.businessImpact} onChange={(value) => updateDraft('businessImpact', value)} />
          <EditTextBlock title="Actual Output" value={draft.actualOutput} onChange={(value) => updateDraft('actualOutput', value)} />
          <EditTextBlock title="Expected Output" value={draft.expectedOutput} onChange={(value) => updateDraft('expectedOutput', value)} />
          <EditTextBlock title="Observed Symptoms (one per line)" value={draft.observedSymptoms} onChange={(value) => updateDraft('observedSymptoms', value)} />
          <EditTextBlock title="Evidence & Observations (one per line)" value={draft.observations} onChange={(value) => updateDraft('observations', value)} />
          <EditTextBlock title="Missing Information (one per line)" value={draft.missingInformation} onChange={(value) => updateDraft('missingInformation', value)} />
          <EditTextBlock title="Likely Root Cause" value={draft.likelyRootCause} onChange={(value) => updateDraft('likelyRootCause', value)} />
          <EditTextBlock title="Confidence Level" value={draft.rootConfidence} onChange={(value) => updateDraft('rootConfidence', value)} rows={2} />
          <EditTextBlock title="Confidence Explanation" value={draft.rootConfidenceExplanation} onChange={(value) => updateDraft('rootConfidenceExplanation', value)} />
          <EditTextBlock title="Supporting Evidence (one per line)" value={draft.supportingEvidence} onChange={(value) => updateDraft('supportingEvidence', value)} />
          <EditTextBlock title="Alternative Hypotheses (one per line)" value={draft.alternativeHypotheses} onChange={(value) => updateDraft('alternativeHypotheses', value)} />
          <EditTextBlock title="Recommended Fix" value={draft.primaryRecommendation} onChange={(value) => updateDraft('primaryRecommendation', value)} />
          <EditTextBlock title="Alternative Actions (one per line)" value={draft.alternativeActions} onChange={(value) => updateDraft('alternativeActions', value)} />
          <EditTextBlock title="Risks (one per line)" value={draft.risks} onChange={(value) => updateDraft('risks', value)} />
          <EditTextBlock title="Validation Steps (one per line)" value={draft.validationSteps} onChange={(value) => updateDraft('validationSteps', value)} />
          <EditTextBlock title="Expected Results (one per line)" value={draft.expectedResults} onChange={(value) => updateDraft('expectedResults', value)} />
          <EditTextBlock title="Regression Checks (one per line)" value={draft.regressionChecks} onChange={(value) => updateDraft('regressionChecks', value)} />
        </div>
      ) : (
        <>
          <TextBlock title="Reported Problem" value={reportedProblem} />
          <div className="rounded-xl border border-line bg-surface p-4 shadow-card">
            <div className="-mx-4 mb-3 border-b border-line px-4 pb-3 text-sm font-semibold text-fg">Problem Context</div>
            <div className="space-y-4">
              <Sub label="Affected area" value={affectedArea} />
              <Sub label="Business impact" value={businessImpact} />
              <Sub label="Actual output" value={actualOutput} />
              <Sub label="Expected output" value={expectedOutput} />
            </div>
          </div>
          <ListBlock title="Observed Symptoms" items={observedSymptoms} />
          <ListBlock title="Evidence & Observations" items={observations} />
          <ListBlock title="Missing Information" items={missingInformation} />
          <div className="rounded-xl border border-line bg-surface p-4 shadow-card">
            <div className="-mx-4 mb-3 border-b border-line px-4 pb-3 text-sm font-semibold text-fg">Root Cause</div>
            <div className="space-y-4"><Sub label="Most likely root cause" value={likelyRootCause} /><Sub label="Confidence" value={rootConfidence} /><Sub label="Confidence explanation" value={rootConfidenceExplanation} /></div>
          </div>
          <ListBlock title="Supporting Evidence" items={supportingEvidence} />
          <ListBlock title="Alternative Hypotheses" items={alternativeHypotheses} />
          <div className="rounded-xl border border-line bg-surface p-4 shadow-card"><div className="-mx-4 mb-3 border-b border-line px-4 pb-3 text-sm font-semibold text-fg">Solution Recommendation</div><Sub label="Recommended fix" value={primaryRecommendation} /></div>
          <ListBlock title="Alternative Actions" items={alternativeActions} />
          <ListBlock title="Risks" items={risks} />

          {/* Documentation insights and LLM usage remain read-only. */}
          <ListBlock title="Relevant Pages" items={relevantPages} />
          <ListBlock title="Key Findings" items={keyFindings} />
          <div className="rounded-xl border border-line bg-surface p-4 shadow-card">
            <div className="-mx-4 mb-3 border-b border-line px-4 pb-3 text-sm font-semibold text-fg">Validation Strategy</div>
            <div className="space-y-4">
              <Sub label="Validation steps" value={validationSteps} />
              <Sub label="Expected results" value={expectedResults} />
              <Sub label="Regression checks" value={regressionChecks} />
            </div>
          </div>
          <TextBlock title="Decision Reason" value={decisionReason} />
        </>
      )}
    </div>
  );
}
