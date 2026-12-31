// Sample run for the landing page: one made-up ticket (PROJ-482) followed through all eight
// agents. Shapes mirror what the real inspector panels read, so the landing page can render
// the real panels, inert, instead of hand-built copies that drift from the product.
// Everything here is invented; it is labelled "Example" wherever it is shown.

const TICKET = 'PROJ-482';

const DIFF = `--- a/src/checkout/retryPayment.js
+++ b/src/checkout/retryPayment.js
@@ -41,7 +41,10 @@ export async function retryPayment(cart, card) {
-  const total = computeTotal(cart.items);
+  const total = computeTotal(cart.items, cart.discountCode);
   const result = await gateway.charge(card, total);
   if (result.declined) {
-    cart.discountCode = null;
+    // keep the code so the retry is priced the same way
     return { ok: false, reason: result.reason };
   }`;

export const DEMO_ID = TICKET;

export const DEMO_DATA = {
  jira_ingestion: {
    jira_raw_data: {
      ticket_id: TICKET,
      type: 'Bug',
      priority: 'High',
      status: 'To Do',
      summary: 'Discount code is dropped when a declined payment is retried',
      description:
        'When a card is declined and the customer retries, the order is charged the full price. '
        + 'The discount code shown on the review page is no longer applied to the retry.',
      comments: [
        { author_name: 'Dana Ortiz', body: 'Reproduced with a test card that declines on the first attempt.' }
      ],
      attachments: []
    }
  },

  jira_analysis: {
    ticket_id: TICKET,
    issue_summary: {
      reported_problem: 'A retried payment is charged without the discount code.',
      affected_area: 'Checkout, payment retry',
      business_impact: 'Customers are over-charged and open support tickets.',
      actual_output: 'Full price is charged on the retry.',
      expected_output: 'The discounted total is charged on every attempt.'
    },
    evidence_analysis: {
      symptoms: ['Total on the review page differs from the amount charged', 'Only happens after a decline'],
      observations: ['The discount code is cleared in the decline handler'],
      missing_information: []
    },
    root_cause_analysis: {
      likely_root_cause: 'The decline handler resets the cart discount code, and the retry recomputes the total without it.',
      confidence: { confidence_level: 'High', explanation: 'The reset is visible in the code path and matches the reproduction steps.' },
      supporting_evidence: ['retryPayment clears cart.discountCode on decline'],
      alternative_hypotheses: []
    },
    recommended_action: {
      primary_recommendation: 'Keep the discount code on decline and pass it into the retry total.',
      alternative_actions: [],
      risks: ['Other callers may rely on the code being cleared']
    },
    verification_plan: {
      validation_steps: ['Decline the first payment, then retry with the same cart'],
      expected_results: ['The retry is charged the discounted total'],
      regression_checks: ['Successful first-attempt payments are unchanged']
    },
    jira_decision: {
      issue_scope: 'application',
      route: 'code_analysis',
      decision_reason: 'The defect is in application code, so the code agents should take it next.'
    }
  },

  code_analysis: {
    code_analysis_report: {
      ticket_id: TICKET,
      investigation_status: 'completed',
      review: { verdict: 'confirmed', reasons: [] },
      code_change_required: true,
      confidence: 0.92,
      root_cause: {
        file: 'src/checkout/retryPayment.js',
        line_range: '41-47',
        reason: 'The decline branch sets cart.discountCode to null and the retry total ignores it.',
        alternative_causes: []
      },
      likely_files: [
        { file: 'src/checkout/retryPayment.js', score: 0.94, reason: 'Contains the decline handler and total calculation.' }
      ],
      recommended_route: 'code_development',
      decision_reason: 'The defect is in one function and the fix is small and local.',
      impact_assessment: 'Only the payment retry path is affected.',
      recommended_fix_strategy: 'Keep the discount code on decline and pass it into the retry total.',
      minimum_safe_change: 'Pass cart.discountCode to computeTotal and stop clearing it in the decline branch.',
      single_problem_file: { code_fix_suggestion: 'computeTotal(cart.items, cart.discountCode)' },
      candidate_functions: ['retryPayment (src/checkout/retryPayment.js, lines 38-52): computes the retry total'],
      evidence: [
        { file: 'src/checkout/retryPayment.js', line_range: '45', function: 'retryPayment', reason: 'The decline branch clears the discount code.' },
        { file: 'src/checkout/retryPayment.js', line_range: '42', function: 'retryPayment', reason: 'computeTotal accepts a discount code but is called without one.' }
      ],
      impact_analysis: {
        impact_level: 'Low',
        affected_files: ['src/checkout/retryPayment.js'],
        affected_functions: ['retryPayment'],
        affected_screens: ['Payment retry']
      },
      potential_risks: ['Callers that rely on the code being cleared'],
      alternative_fix_strategies: ['Store the applied code on the order instead of the cart']
    }
  },

  code_development: {
    code_development: {
      ticket_id: TICKET,
      risk: 'Low',
      summary: 'Keep the discount code when a payment is declined, and use it in the retry total.',
      status: 'Generated',
      patched_files: [{ file_path: 'src/checkout/retryPayment.js', diff: DIFF }],
      diff: DIFF,
      validation: { structural_warnings: [], match_count: 1, source: 'analysis_fixes' }
    }
  },

  code_review: {
    code_review: {
      overall_result: 'PASS',
      ready_for_merge: true,
      summary: 'The patch fixes the reported defect with a small, readable change.',
      final_decision_reason: 'The change addresses the root cause and introduces no new risk.',
      ticket_alignment: { issue_addressed: true, root_cause_resolved: true, acceptance_criteria_provided: true },
      changed_region: { file: 'src/checkout/retryPayment.js', extension: 'js', function: 'retryPayment', line_start: 41, line_end: 47, change_status: 'modified' },
      standards_analysis: { profile: 'JavaScript', blocking_findings: 0, findings: [] },
      review_findings: [
        {
          severity: 'Low',
          category: 'Readability',
          title: 'Comment explains intent',
          description: 'The comment replaces the removed line and says why the code is kept.',
          file: 'src/checkout/retryPayment.js',
          line: 45,
          recommendation: 'No change needed.'
        }
      ],
      confidence: { score: 90, reasoning: ['The change is small and matches the root cause.'] }
    }
  },

  stp_preparation: {
    stp_plan: {
      ticket_id: TICKET,
      summary: { title: 'System Test Plan - Discount kept on payment retry' },
      metadata: { objective: 'Confirm a retried payment keeps the discount code.', ticket_id: TICKET },
      test_cases: [
        { tc_no: 'TC-1', description: 'Decline the first payment and retry. The retry is charged the discounted total.' },
        { tc_no: 'TC-2', description: 'Pay successfully on the first attempt. The charge is unchanged.' },
        { tc_no: 'TC-3', description: 'Decline twice, then pay. The discount is applied on the final charge.' }
      ]
    }
  },

  stp_execution: {
    overall_status: 'PASSED',
    suite_name: 'Discount on payment retry',
    execution_duration_ms: 4200,
    base_url: 'https://staging.example.com',
    total_tests: 3,
    passed_tests: 3,
    failed_tests: 0,
    errored_tests: 0,
    skipped_tests: 0,
    test_results: [
      { title: 'TC-1 Retry keeps the discount', status: 'PASSED' },
      { title: 'TC-2 First attempt unchanged', status: 'PASSED' },
      { title: 'TC-3 Two declines, then pay', status: 'PASSED' }
    ],
    errors: []
  }
};
