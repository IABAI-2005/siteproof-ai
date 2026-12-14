![](media/image1.png)![](media/image2.png)Agent-Based Systems

**Project Idea Proposal**

**SiteProof AI: Documenting Extra Work in Construction Projects**

A software Multi-Agent System with 3 cooperating agents | Submitted to:
Dr. Reham Elsheikh

# 1\. Team Members

|        |                  |         |
| ------ | ---------------- | ------- |
| **\#** | **Name**         | **ID**  |
| 1      | Mohamed Khafagy  | 4241567 |
| 2      | Ismail Ahmed     | 4241627 |
| 3      | Omar Taha        | 4241324 |
| 4      | Mahmoud Alshafey | 4241396 |
| 5      | Mamdouh Mohamed  | 4241597 |
| 6      | Mohamed Mahmoud  | 4241177 |
| 7      | Mohamed Wagde    | 4241027 |

# 2\. The Problem

On a construction site, extra work is often requested informally: a
voice note, a WhatsApp message, a photo, or a site report. If nobody
links the request to the contract and the Bill of Quantities (BOQ), the
contractor faces everyday problems:

  - **Lost approvals:** verbal or informal instructions are never
    confirmed in writing, so nobody can show who asked for what.

  - **Missing evidence:** photos, installed quantities, and the identity
    of the requester are not collected at the time of the request.

  - **Untracked cost:** nobody checks whether the work is inside the BOQ
    scope or is additional, so possible extra cost goes unnoticed.

Contractors need one assistant that turns each site instruction into a
structured record, checks it against the contract, and shows what is
still missing. The assistant supports decisions only: it never claims
legal entitlement and never approves money.

# 3\. The Idea

We propose a software system of three agents and one deterministic
coordinator, with a human reviewer in the loop. The site engineer
submits an instruction, and the agents handle extraction, scope
checking, and drafting. The system works only on contract documents and
instructions loaded into it (synthetic or anonymized data) and does not
connect to real site or ERP systems.

|                                |                                                                                                                                                                                         |                                       |
| ------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------- |
| **Agent**                      | **Role**                                                                                                                                                                                | **Agent type**                        |
| **Instruction Agent**          | Converts a text, transcript, or photo caption into a structured record with a confidence for each field and a list of missing fields.                                                   | Model-based                           |
| **Contract & Scope Agent**     | Retrieves the relevant contract clauses and BOQ items, classifies the scope (within scope, possibly additional, ambiguous, insufficient information), and builds an evidence checklist. | Goal-based (with a model of the case) |
| **Variation & Workflow Agent** | Drafts the variation request, manages the case status, and sends reminders.                                                                                                             | Simple reflex rules + LLM drafting    |

**Coordinator:** a Python state machine (not an agent) that routes typed
messages between the agents, limits the assess, ask, re-assess loop to 3
rounds, and enforces rules the LLM cannot override, for example: no case
reaches SUBMITTED without a human approval record.

**How it works**

1.  **Input:** the site engineer uploads an instruction (text, voice
    note, or photo with a caption). A voice note is transcribed, and the
    engineer can correct the transcript.

2.  **Extraction:** the Instruction Agent extracts the work, quantity,
    location, deadline, requester, and form (verbal or written), each
    with a confidence.

3.  **Scope check:** the Contract & Scope Agent retrieves the related
    clauses and BOQ lines and gives a scope label with a confidence and
    cited sources.

4.  **Evidence check:** it lists missing evidence (written instruction,
    requester identity, photo, installed quantity). The Variation Agent
    opens the case as NEEDS\_INFO and asks the engineer for the missing
    items. After 3 rounds, a human takes over.

5.  **Drafting and review:** for possibly additional work, the Variation
    Agent drafts a variation request. The quantity surveyor (QS) edits
    and approves it, and the project manager approves sending.

6.  **Tracking:** the status becomes SUBMITTED, the client response is
    recorded manually, and every change is written to the audit log.

**Example (illustrative data)**

Voice note: "Consultant wants 15 extra electrical points on the third
floor, needed by tomorrow." The Instruction Agent extracts work =
electrical points, quantity = 15, location = Floor 3, requester =
"consultant" (name missing), form = verbal. The Scope Agent finds a BOQ
item for socket outlet points on Floor 3 (quantity 40) and a clause
requiring written variation instructions. Because the installed quantity
is unknown, the label is Ambiguous (confidence 0.6), and the case opens
as NEEDS\_INFO. After the engineer adds the missing data, the label
becomes Possibly additional and the case goes to the QS for review. All
contract data here is illustrative.

# 4\. Brief Overview

The project is a Python application with a FastAPI backend and a
Streamlit interface. Agents do not call each other: they exchange typed
messages through the Coordinator, and every message is stored for the
audit trail. Reading and indexing the contract and BOQ is a one-time
pipeline, so it is a normal function and not an agent. The outputs are a
structured instruction record, a scope assessment with cited clauses and
BOQ lines, an evidence checklist, a draft variation request, a status
timeline, and an audit log.

**PEAS summary**

|                 |                                                                                                                             |
| --------------- | --------------------------------------------------------------------------------------------------------------------------- |
| **Element**     | **Description**                                                                                                             |
| **Performance** | Extraction accuracy, correct scope label, evidence completeness, zero invalid actions, low human workload, processing time. |
| **Environment** | Contract and BOQ documents, incoming site instructions, case database, and human reviewers.                                 |
| **Actuators**   | Create and update records, write assessments, create drafts, change case status, send notifications, request review.        |
| **Sensors**     | File uploads, text and speech transcripts, image captions, database reads, review decisions from humans.                    |

**Technology and evaluation**

  - **Stack:** Python, FastAPI, Pydantic, an LLM API with structured
    output, Whisper (speech-to-text), PyMuPDF/pdfplumber, ChromaDB,
    SQLite, and Streamlit.

  - **Evaluation:** a hand-labelled synthetic test set. Metrics:
    extraction accuracy, scope classification, evidence completeness,
    invalid actions, processing time, and human intervention rate. The
    full system is compared with a single-prompt baseline and a fixed
    pipeline without the loop. Results will be reported only as
    measured.

**Course concepts covered**

  - **Agent types:** model-based, goal-based, and simple reflex agents;
    utility-based reasoning only lightly (escalation threshold).

  - **Architecture:** centralized coordination through a deterministic
    coordinator, with typed messages stored in a message table.

  - **Communication and coordination:** typed messages through the
    Coordinator, a maximum of 3 re-assessment rounds, and a human
    approval gate.

  - **Environment:** partially observable, stochastic, sequential,
    dynamic, and multi-agent.

The project is small enough to build as an MVP, while still showing
cooperation, uncertainty handling, and human supervision.

# 5\. Project Overview

SiteProof AI is a decision-support system made of three cooperating
agents (the Instruction Agent, the Contract & Scope Agent, and the
Variation & Workflow Agent) and a deterministic coordinator. It turns
informal site instructions into structured records, compares them with
the contract and BOQ, flags work that may be additional or unclear,
lists missing evidence, drafts a variation request, and tracks its
approval.

**Target users:** the site engineer submits instructions, the
contracts/quantity surveyor reviews uncertain classifications and edits
drafts, and the project manager approves sending.

**Scope assumption:** This report describes the proposed system
conceptually, and all described features are proposed until implemented.
The system uses synthetic or anonymized data only, does not interpret
the law, and never approves money. A human reviews every uncertain
classification and every outgoing document.

# 6\. Assignment 1: PEAS Description

PEAS stands for Performance Measure, Environment, Actuators, and
Sensors. It is used to specify the task environment of an intelligent
agent. The table below describes the task environment of the SiteProof
AI system as a whole.

<table>
<tbody>
<tr class="odd">
<td><strong>PEAS Component</strong></td>
<td><strong>Description for SiteProof AI</strong></td>
</tr>
<tr class="even">
<td><strong>Performance Measure</strong></td>
<td><ul>
<li><blockquote>
<p>Accuracy of the extracted fields compared with manual labels.</p>
</blockquote></li>
<li><blockquote>
<p>Correct scope label, with good recall for "possibly additional".</p>
</blockquote></li>
<li><blockquote>
<p>Evidence completeness: missing items correctly identified.</p>
</blockquote></li>
<li><blockquote>
<p>Zero invalid actions (for example submitting without approval or inventing a clause).</p>
</blockquote></li>
<li><blockquote>
<p>Low human workload and a high share of truly needed escalations.</p>
</blockquote></li>
<li><blockquote>
<p>Processing time per instruction.</p>
</blockquote></li>
</ul></td>
</tr>
<tr class="odd">
<td><strong>Environment</strong></td>
<td><ul>
<li><blockquote>
<p>Contract (PDF) and BOQ (Excel/CSV) documents.</p>
</blockquote></li>
<li><blockquote>
<p>Incoming site instructions: text, voice notes, photos with captions, site reports.</p>
</blockquote></li>
<li><blockquote>
<p>The case database, evidence records, and audit log.</p>
</blockquote></li>
<li><blockquote>
<p>Human users: site engineer, QS, and project manager.</p>
</blockquote></li>
<li><blockquote>
<p>Partly unreliable: informal speech and conflicting documents.</p>
</blockquote></li>
</ul></td>
</tr>
<tr class="even">
<td><strong>Actuators</strong></td>
<td><ul>
<li><blockquote>
<p>Create and update instruction records and cases.</p>
</blockquote></li>
<li><blockquote>
<p>Write scope assessments with cited clauses and BOQ lines.</p>
</blockquote></li>
<li><blockquote>
<p>Create variation drafts and the evidence checklist.</p>
</blockquote></li>
<li><blockquote>
<p>Change case status and send notifications or reminders.</p>
</blockquote></li>
<li><blockquote>
<p>Ask the engineer for missing information and request human review.</p>
</blockquote></li>
</ul></td>
</tr>
<tr class="odd">
<td><strong>Sensors</strong></td>
<td><ul>
<li><blockquote>
<p>File uploads (contract, BOQ, instructions, photos).</p>
</blockquote></li>
<li><blockquote>
<p>Text and speech transcripts, and image captions.</p>
</blockquote></li>
<li><blockquote>
<p>Database reads (contract index, BOQ table, case state).</p>
</blockquote></li>
<li><blockquote>
<p>Review decisions and edits from humans.</p>
</blockquote></li>
<li><blockquote>
<p>Messages from other agents through the Coordinator.</p>
</blockquote></li>
</ul></td>
</tr>
</tbody>
</table>

**How the PEAS Components Work Together**

For example, when the engineer uploads a voice note about extra
electrical points, the system receives the file and the transcript
through its sensors. It retrieves the related clause and BOQ line,
classifies the scope, and checks the evidence. It then uses its
actuators to open a NEEDS\_INFO case and ask the engineer for the
missing items. The performance measure is whether the fields, label, and
missing-evidence list are correct, and whether no rule was broken along
the way. In our design, the Instruction Agent senses and structures the
input, the Scope Agent decides the label, and the Variation Agent acts
on the case.

# 7\. Assignment 2: ODESDA Description of the Environment

For this assignment, ODESDA is interpreted using the common
task-environment dimensions: Observability, Determinism, Episodicity,
Static/Dynamic nature, Discreteness, and Agent type/number. The
classification below describes the proposed system in normal use.

|                         |                                                 |                                                                                                                                                                                                                  |
| ----------------------- | ----------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Dimension**           | **Classification**                              | **Explanation**                                                                                                                                                                                                  |
| **Observability**       | Partially observable                            | The agents cannot see the whole situation. For example, the installed quantity may be unknown, the requester may not be named, and the contract and BOQ may conflict. The system must ask for the missing facts. |
| **Determinism**         | Stochastic overall; BOQ lookup is deterministic | Looking up a BOQ line is predictable. However, speech recognition errors, vague wording, and LLM outputs add uncertainty, so the system uses confidence values and escalates instead of guessing.                |
| **Episodicity**         | Sequential                                      | A case evolves over time (received, needs info, under review, submitted, client response). Earlier answers change later assessments, for example a re-assessment after the engineer adds data.                   |
| **Static / Dynamic**    | Dynamic                                         | New instructions and documents arrive, and the engineer or the QS can change a case while the agents work.                                                                                                       |
| **Discreteness**        | Mostly discrete                                 | Clauses, BOQ lines, scope labels, evidence items, and statuses are discrete. Quantities, dates, and confidence scores are numeric values.                                                                        |
| **Agent type / number** | Multi-agent (cooperative, with humans)          | Three software agents cooperate through the Coordinator toward one goal: a documented, reviewed case. Humans (engineer, QS, project manager) also act in the environment and hold the consequential decisions.   |

# 8\. Assignment 3: Agent Types

This section evaluates how well each common agent type fits SiteProof
AI. The proposed system combines ideas from more than one type, but the
types are discussed separately below.

**8.1 Simple Reflex Agent**

A simple reflex agent selects an action using the current percept and
predefined condition-action rules, without keeping an internal model of
the past.

**Suitability:** Partially suitable, but insufficient as the complete
solution.

**Example:** If a case has been in the status AWAITING\_CLIENT for more
than N days, send a reminder. If an instruction has no written form,
flag it.

**Why it is not enough:** The agent cannot understand informal
instructions, decide whether work is additional, or remember what is
known about a case. Rules alone would repeat reminders or ignore
context.

**In our project:** the reminder rules inside the Variation & Workflow
Agent and the "no written instruction" check are simple reflex rules.

**8.2 Model-Based Agent**

A model-based agent keeps an internal state of the environment and
updates it with new percepts, which helps it act when the current input
alone is not enough.

**Suitability:** Suitable and useful.

**Example:** The agent keeps a record of what is known and missing for a
case (quantity, location, requester, evidence). When the engineer adds
data, the agent updates this state before it re-assesses.

**Why it fits:** The environment is only partly observable, and a case
develops over several messages. A model of the case lets the agent ask
for the right missing items. Its quality depends on the accuracy of the
stored information.

**In our project:** the Instruction Agent and the Contract & Scope Agent
keep an internal model of the case.

**8.3 Goal-Based Agent**

A goal-based agent considers a desired goal and chooses actions that
help reach it, instead of only reacting to the current input.

**Suitability:** Highly suitable.

**Example:** The goal is a classified case with complete evidence. The
agent plans short steps: retrieve clauses and BOQ lines, compare, check
evidence, then either ask for more information or escalate.

**Why it fits:** The agent compares possible next steps by whether they
move the case closer to the goal. It asks a question or escalates when a
fact or a confidence level is not good enough, and never guesses.

**In our project:** the Contract & Scope Agent is goal-based. The
Coordinator limits its loop to 3 rounds.

**8.4 Utility-Based Agent**

A utility-based agent evaluates possible outcomes with a utility
function and chooses the action expected to give the greatest overall
benefit.

**Suitability:** Only lightly suitable in the MVP.

**Example:** The escalation threshold balances reviewer workload against
the risk of a wrong classification: a lower threshold sends more cases
to humans, and a higher one risks more wrong labels.

**Why it fits:** This trade-off exists in the project, but we do not
build a formal utility function in the MVP. The threshold is set and
adjusted by the team.

**In our project:** the escalation threshold in the Contract & Scope
Agent is the only utility-like element.

**8.5 BDI (Beliefs, Desires, Intentions) - interpretation only**

The Contract & Scope Agent can be described with the BDI model for
analysis: beliefs are the case facts, desires are a complete documented
case, and intentions are the current plan (for example, asking the
engineer for information). We do not implement a BDI engine, and this
report uses BDI only as an explanation.

**Overall Conclusion**

A Simple Reflex Agent handles fixed rules such as reminders and the
written-instruction check. A Model-Based Agent keeps the state of each
case, which is needed because the environment is only partly observable.
A Goal-Based Agent suits the Scope Agent, whose goal is a classified
case with complete evidence. Utility-based reasoning appears only in the
escalation threshold. Therefore, the practical design is primarily
model-based with goal-based planning, reflex rules for reminders, and a
human gate for every consequential decision.

# 9\. References / Notes

This report is a conceptual application of standard introductory AI
agent concepts to the proposed project. The project description and
environment classifications are design assumptions for the assignment.
No external references are cited yet; only sources the team actually
uses should be added (for example the course textbook on intelligent
agents, the Whisper paper, and the documentation of the chosen LLM and
libraries).

The ODESDA expansion used in Section 7 follows the common
task-environment dimensions. Confirm the exact definition used in the
course lecture notes and adjust the labels if the instructor uses a
different one.

No performance numbers are stated in this proposal. All results
(accuracy, recall, time) will be reported only after running the
experiments on the team's labelled test set.
