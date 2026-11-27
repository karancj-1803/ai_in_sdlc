import React, { useEffect, useState } from 'react';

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

const DetailRow = ({ label, value }) => (
  <div className="flex flex-col gap-1 rounded-lg border border-slate-200 bg-slate-50 p-2.5 dark:border-slate-800 dark:bg-slate-950/60">
    <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">{label}</div>
    <div className="text-xs break-words whitespace-pre-wrap text-slate-700 dark:text-slate-200">{formatText(value)}</div>
  </div>
);

const TextBlock = ({ title, value }) => (
  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
    <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">{title}</div>
    <div className="text-xs leading-relaxed whitespace-pre-wrap text-slate-700 dark:text-slate-200">{formatText(value)}</div>
  </div>
);

const ListBlock = ({ title, items }) => {
  const list = normalizeList(items);
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
      <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">{title}</div>
      {list.length > 0 ? (
        <ul className="list-disc space-y-2 pl-5 text-xs text-slate-700 dark:text-slate-200">
          {list.map((item, index) => <li key={`${title}-${index}`} className="break-words whitespace-pre-wrap leading-relaxed">{formatText(item)}</li>)}
        </ul>
      ) : <div className="text-xs text-slate-500 dark:text-slate-400">—</div>}
    </div>
  );
};

const EditTextBlock = ({ title, value, onChange, rows = 4 }) => (
  <label className="block rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
    <span className="mb-2 block text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">{title}</span>
    <textarea
      value={value}
      onChange={(event) => onChange(event.target.value)}
      rows={rows}
      className="w-full resize-y rounded-md border border-slate-300 bg-white px-2 py-2 text-xs text-slate-700 outline-none focus:border-cyan-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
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
    <div className="space-y-4 text-slate-700 dark:text-slate-200">
      <div className="flex justify-end">
        {!isEditing ? (
          <button type="button" onClick={() => { syncDraft(); setIsEditing(true); }} className="rounded-md border border-cyan-300 bg-cyan-50 px-2 py-1 text-[10px] font-medium text-cyan-700 hover:bg-cyan-100 dark:border-cyan-800 dark:bg-cyan-950/50 dark:text-cyan-300 dark:hover:bg-cyan-800/50 transition-all">
            Edit analysis 
          </button>
        ) : (
          <div className="flex gap-2">
            <button type="button" onClick={handleSave} className="rounded-md border border-emerald-300 bg-emerald-50 px-2 py-1 text-[10px] font-medium text-emerald-700 hover:bg-emerald-100 dark:border-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300  dark:hover:bg-emerald-800/50 transition-all">Save</button>
            <button type="button" onClick={() => { syncDraft(); setIsEditing(false); }} className="rounded-md border border-slate-300 bg-slate-100 px-2 py-1 text-[10px] font-medium text-slate-700 hover:bg-slate-200 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-600/50 transition-all">Cancel</button>
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 gap-2">
        <DetailRow label="Ticket ID" value={ticketId} />
        {isEditing ? (
          <label className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 dark:border-slate-800 dark:bg-slate-950/60">
            <span className="mb-1 block text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">Issue Scope</span>
            <select value={draft.issueScope} onChange={(event) => updateDraft('issueScope', event.target.value)} className="w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-900">
              <option value="application">Application</option>
              <option value="external">External</option>
            </select>
          </label>
        ) : <DetailRow label="Issue Scope" value={toTitleCase(issueScope)} />}
      </div>

      {isEditing ? (
        <div className="space-y-4">
          <label className="block rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
            <span className="mb-2 block text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">Route</span>
            <select value={draft.route} onChange={(event) => updateDraft('route', event.target.value)} className="w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-900">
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
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
            <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">Problem Context</div>
            <div className="space-y-3 text-xs text-slate-700 dark:text-slate-200">
              <div><span className="font-semibold">Affected area:</span> {formatText(affectedArea)}</div>
              <div><span className="font-semibold">Business impact:</span> {formatText(businessImpact)}</div>
              <div><span className="font-semibold">Actual output:</span> {formatText(actualOutput)}</div>
              <div><span className="font-semibold">Expected output:</span> {formatText(expectedOutput)}</div>
            </div>
          </div>
          <ListBlock title="Observed Symptoms" items={observedSymptoms} />
          <TextBlock title="Evidence & Observations" value={observations.length ? observations.join('\n\n') : 'Not specified'} />
          <ListBlock title="Missing Information" items={missingInformation} />
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
            <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">Root Cause</div>
            <div className="space-y-3 text-xs"><div><span className="font-semibold">Most likely root cause:</span> {formatText(likelyRootCause)}</div><div><span className="font-semibold">Confidence:</span> {formatText(rootConfidence)}</div><div><span className="font-semibold">Confidence explanation:</span> {formatText(rootConfidenceExplanation)}</div></div>
          </div>
          <ListBlock title="Supporting Evidence" items={supportingEvidence} />
          <ListBlock title="Alternative Hypotheses" items={alternativeHypotheses} />
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60"><div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">Solution Recommendation</div><div className="text-xs"><span className="font-semibold">Recommended fix:</span> {formatText(primaryRecommendation)}</div></div>
          <ListBlock title="Alternative Actions" items={alternativeActions} />
          <ListBlock title="Risks" items={risks} />

          {/* Documentation insights and LLM usage remain read-only. */}
          <ListBlock title="Relevant Pages" items={relevantPages} />
          <ListBlock title="Key Findings" items={keyFindings} />
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
            <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">Validation Strategy</div>
            <div className="space-y-3 text-xs">
              <div><span className="font-semibold">Validation steps:</span><div className="mt-1">{validationSteps.length ? <ul className="list-disc space-y-1 pl-5">{validationSteps.map((item, index) => <li key={`validation-${index}`}>{formatText(item)}</li>)}</ul> : <div>—</div>}</div></div>
              <div><span className="font-semibold">Expected results:</span><div className="mt-1">{expectedResults.length ? <ul className="list-disc space-y-1 pl-5">{expectedResults.map((item, index) => <li key={`result-${index}`}>{formatText(item)}</li>)}</ul> : <div>—</div>}</div></div>
              <div><span className="font-semibold">Regression checks:</span><div className="mt-1">{regressionChecks.length ? <ul className="list-disc space-y-1 pl-5">{regressionChecks.map((item, index) => <li key={`regression-${index}`}>{formatText(item)}</li>)}</ul> : <div>—</div>}</div></div>
            </div>
          </div>
          <TextBlock title="Decision Reason" value={decisionReason} />
          {llmUsageEntries.length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
              <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">LLM Usage</div>
              <div className="grid grid-cols-2 gap-2">{llmUsageEntries.map(([label, value]) => <DetailRow key={label} label={label} value={value} />)}</div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
