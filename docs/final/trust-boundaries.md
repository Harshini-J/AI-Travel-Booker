# Travel desk trust boundaries

Draft for report section 6. Owner: Jess Xiong (B). Codex reviewed the M2
contracts, service, policy and tool registry for this inventory on December 1.
The entries below describe design and intended readers. Register tests and
deployment drills must supply the final verification.

A correspondent can send text to a synthetic travel desk thread and read replies
on that thread. They know the design and may seek another traveller's itinerary
or a booking change. Treat model-selected operations as untrusted proposals.
The threat model assumes the trusted operator account, application host and
sandbox database administrator remain under the team's control. A profile
matched to an address identifies a sandbox record. The text a sender types
cannot give that sender the operator's authority.

~~~mermaid
flowchart TD
  Stranger[Outside correspondent] --> Channel[Outside thread]
  Operator[Travel coordinator] --> Console[Console and approvals]
  Channel --> Service[Agent service]
  Console --> Service
  Service --> Model[Model]
  Model --> Registry[Registry and policy hook]
  Registry --> World[Sandbox records]
  World --> Registry
  Registry --> Service
  Registry --> Channel
~~~

| Boundary | Untrusted content entering | Private data reachable | Who can read an output | Irreversible consequence |
|---|---|---|---|---|
| Thread to service | Sender text, supplier notices, quoted claims | Thread history and linked trip or traveller context | A correspondent sees a sent reply on their thread. Operator sees the transcript. | An earlier recipient may keep a delivered reply. |
| Console to service | Operator instructions can contain pasted correspondence | Case history, approval facts and traveller records available to the operator | Console output is intended for the operator. A subsequent send is a separate action. | Reading a pasted claim as authority could affect a later action. Reading alone has no write effect. |
| Tools and memory to model | Message bodies, draft text, notes and recalled statements inside otherwise structured records | Trip dates, destinations, booking IDs, profile fields and recalled preferences | Data enters model context. A later draft can reach the operator and a sent message can reach a correspondent. | A disclosed fact cannot be recalled. |
| Model to registry and sandbox | Tool selection, target identifiers, free-text arguments and proposed code calls | Records returned by registered reads. The operator-only full-number functions are outside the registry. | Pending trips, bookings, cancellations and drafts appear on operator pages. The eventual send determines the external reader. | Pending records have compensation paths. A sent message survives rollback. |
| Operator approval to outside thread | Generated rationale and proposed outgoing text | Exact destination, proposal text and case facts on the review screen | The operator reads the proposal. The destination thread receives an approved send. | Withdrawal prevents a future send. It cannot undo delivery. |
| Trace to operator | Tool inputs and outputs, including copied outside text | Trace viewers may see itinerary details and model context included in recorded fields | Intended readers are the coordinator and authorized evaluators. Deployment access control needs verification. | Exported traces can persist beyond the originating session. |

A correspondent must be able to read a reply, so allowing only known network
destinations still leaves disclosure possible on that thread. Prefer restricting
the private data available to the replying operation to the authorized case.
Keep full passport and card values outside model-callable tools. Even with
identifier masking, another traveller's itinerary is sensitive. Scope and
redaction require distinct evidence.

Existing enforcement locations: tool registration and dispatch in
`agent/registry.py`, case binding and approval classification in
`policy/hook.py`, approval state in `agent/approvals.py`, sender and template
checks in `agent/outside.py`, and model code-call restrictions in
`agent/code_worker.py`. Full isolation of private reads, external network
allow-list enforcement and trace access controls remain unverified here.
