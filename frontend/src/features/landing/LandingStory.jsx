import React from 'react';
import { ArrowUp, Check } from 'lucide-react';
import JiraIngestionMetadata from '../inspector/panels/JiraIngestionMetadata';
import JiraAnalysisMetadata from '../inspector/panels/JiraAnalysisMetadata';
import CodeAnalysisMetadata from '../inspector/panels/CodeAnalysisMetadata';
import CodeDevelopmentMetadata from '../inspector/panels/CodeDevelopmentMetadata';
import CodeReviewMetadata from '../inspector/panels/CodeReviewMetadata.jsx';
import STPPreparationMetadata from '../inspector/panels/STPPreparationMetadata';
import STPExecutionMetadata from '../inspector/panels/STPExecutionMetadata';
import { Card, Field, FieldGrid, Pill } from '../../components/PanelKit';
import { DEMO_DATA, DEMO_ID } from './landingDemo';

const Closure = () => (
  <Card title="What closing does">
    <FieldGrid cols={2}>
      <Field label="Ticket" mono>{DEMO_ID}</Field>
      <Field label="Status">Fixed</Field>
      <Field label="Summary comment">Posted to the ticket</Field>
      <Field label="Run">Ends here</Field>
    </FieldGrid>
  </Card>
);

// The eight agents in run order. Each demo is the real inspector panel for that agent, fed the
// sample run, so it cannot drift from the product. `points` say what you get to review.
const STORY = [
  {
    id: 'jira_ingestion', name: 'Jira ingestion', Panel: JiraIngestionMetadata,
    body: 'The first agent pulls your ticket out of Jira, so every later step works from the same facts.',
    points: ['Summary, description, priority and type', 'Comments and attachments from the ticket', 'Fix a typo or add missing detail before anything else runs']
  },
  {
    id: 'jira_analysis', name: 'Jira analysis', Panel: JiraAnalysisMetadata,
    body: 'Reads the ticket the way a senior engineer would: what was reported, what is likely wrong, and what to do about it.',
    points: ['Root cause, with a confidence level', 'A recommended fix and the risks it carries', 'A decision on whether the fix needs code at all']
  },
  {
    id: 'code_analysis', name: 'Code analysis', Panel: CodeAnalysisMetadata,
    body: 'Searches your repository for the code behind the problem and explains why it points there.',
    points: ['The likely files and functions, ranked', 'Evidence with line ranges', 'Which other files and screens the change could touch']
  },
  {
    id: 'code_development', name: 'Code development', Panel: CodeDevelopmentMetadata, conditional: true,
    body: 'Writes the change as a patch you can read before it goes anywhere.',
    points: ['A diff for each file, line by line', 'A risk rating and a plain-language summary', 'A check that the patch matches the code it edits']
  },
  {
    id: 'code_review', name: 'Code review', Panel: CodeReviewMetadata, conditional: true,
    body: 'A second agent reviews the patch the way a teammate would, against the ticket and your standards.',
    points: ['Whether the change fixes the reported problem and its root cause', 'Findings by severity, each with a recommendation', 'A verdict and a ready-to-merge call']
  },
  {
    id: 'stp_preparation', name: 'STP preparation', Panel: STPPreparationMetadata,
    body: 'Turns the ticket and the fix into a system test plan, so the fix is proven and not assumed.',
    points: ['Test cases written for this ticket', 'An objective that says what the plan proves', 'A workbook you can download']
  },
  {
    id: 'stp_execution', name: 'STP execution', Panel: STPExecutionMetadata,
    body: 'Runs the test cases and shows you the result before anything is closed.',
    points: ['Passed, failed, errored and skipped counts', 'Each test with its outcome and any error', 'How long it ran and where']
  },
  {
    id: 'jira_closure', name: 'Jira closure', Panel: Closure,
    body: 'Wraps up the ticket, once you confirm that you are done.',
    points: ['Closes the ticket with the right status', 'Posts a summary comment', 'Ends the run']
  }
];

const Peek = ({ name, Panel, data }) => (
  <div
    inert
    aria-hidden="true"
    className="select-none overflow-hidden rounded-2xl border border-line-strong bg-bg shadow-raised"
  >
    <div className="flex items-center justify-between gap-3 border-b border-line bg-surface px-4 py-3">
      <div className="min-w-0">
        <p className="text-xs font-semibold text-fg-muted">{name}</p>
        <p className="truncate font-mono text-sm font-medium text-fg">{DEMO_ID}</p>
      </div>
      <Pill tone="warn">Waiting for you</Pill>
    </div>
    <div className="max-h-[18rem] overflow-hidden p-4 sm:max-h-[26rem] [mask-image:linear-gradient(to_bottom,black_80%,transparent)]">
      <Panel data={data} />
    </div>
    <div className="flex items-center justify-between gap-3 border-t border-line bg-surface px-4 py-3">
      <p className="text-xs leading-5 text-fg-muted">Nothing moves on until you approve.</p>
      <span className="inline-flex h-9 shrink-0 items-center rounded-full border border-line-strong bg-surface-2 px-4 text-sm font-semibold text-fg">
        {name === 'Jira closure' ? 'Approve and complete' : 'Approve and continue'}
      </span>
    </div>
  </div>
);

const LandingStory = ({ onStart }) => (
  <>
    <section aria-labelledby="story-title" className="scroll-mt-6 pt-8 text-center">
      <h2 id="story-title" className="mx-auto max-w-3xl text-3xl font-semibold leading-tight tracking-[-0.025em] text-fg sm:text-5xl">
        One ticket, eight agents, your approval at every step.
      </h2>
      <p className="mx-auto mt-5 max-w-2xl text-lg leading-relaxed text-fg-muted">
        Each agent does one job, shows its work in a screen like the ones below, and stops.
        You review it, edit it if it is wrong, and approve to start the next.
        The ticket shown is an example with made-up details.
      </p>
      <p className="mx-auto mt-3 max-w-2xl text-sm leading-relaxed text-fg-subtle">
        Code development and review only run when the analysis finds a code change is needed. STP is the system test plan.
      </p>
    </section>

    <ol className="mt-16 space-y-20 sm:mt-24 sm:space-y-28 lg:space-y-36">
      {STORY.map(({ id, name, Panel, body, points, conditional }, index) => (
        <li key={id} id={`agent-${id}`} tabIndex={-1} className="grid scroll-mt-8 grid-cols-1 items-center gap-8 outline-none lg:grid-cols-2 lg:gap-16 [&>*]:min-w-0">
          <div className={`mx-auto w-full max-w-lg text-left ${index % 2 ? 'lg:order-2' : ''}`}>
            <h3 className="flex flex-wrap items-center gap-x-3 gap-y-2 text-3xl font-semibold leading-tight tracking-[-0.02em] text-fg sm:text-4xl">
              {name}
              {conditional && <Pill>Only if code changes</Pill>}
            </h3>
            <p className="mt-4 text-lg leading-relaxed text-fg-muted">{body}</p>
            <ul className="mt-6 space-y-3">
              {points.map((point) => (
                <li key={point} className="flex gap-3 text-base leading-snug text-fg">
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-line-strong bg-surface text-fg-muted" aria-hidden="true">
                    <Check size={12} strokeWidth={3} />
                  </span>
                  {point}
                </li>
              ))}
            </ul>
          </div>
          <div className="mx-auto w-full max-w-xl">
            <Peek name={name} Panel={Panel} data={DEMO_DATA[id]} />
          </div>
        </li>
      ))}
    </ol>

    <section aria-labelledby="start-title" className="mt-28 flex flex-col items-center gap-5 text-center">
      <h2 id="start-title" className="text-3xl font-semibold tracking-[-0.025em] text-fg sm:text-4xl">
        Try it on a real ticket.
      </h2>
      <button
        type="button"
        onClick={onStart}
        className="inline-flex h-11 items-center gap-2 rounded-full bg-accent-solid px-5 text-sm font-semibold text-on-accent transition-colors hover:bg-accent-solid-hover active:translate-y-px"
      >
        Enter a ticket
        <ArrowUp size={14} aria-hidden="true" />
      </button>
    </section>
  </>
);

export default LandingStory;
