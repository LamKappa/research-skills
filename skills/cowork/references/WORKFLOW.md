# Collaboration workflow

## Scope and routing

An object maintainer explains its definition. A highlights editor curates short references. Each participant decides how a result affects their own work. A human note offers advice unless the user separately changes the task or focus.

Record the current work through `checkpoint` with a few common `scopes`, specific `needs`, `offers` and questions. Routing uses overlap, relevant tags and explicit reasons for transfer. Use the same spelling for a shared object across work cards. The default initial fanout is two. If there is too little evidence for routing, leave the item available for discovery.

Optional `collaborators` entries restrict new conversations in both directions. They are routing controls, not access control over the project. Existing requests can still close and corrections reach affected readers. Use `preview-publish` to check who would receive a message.

## Focus and interruptions

Set a concrete task, phase, reason and review time for protected work. Unrelated requests remain in the database while their ordinary prompts are deferred. Evidence that affects an active dependency can take priority. A sender's claim of urgency does not override protection.

When the phase changes, release or update the focus. A due review prompts reconsideration without silently removing protection. Renewing protection requires a substantive change in phase or progress. Keep a genuinely necessary clarification distinct from an invitation to do new work.

## Requests

Include a specific question, the blocker and a completion criterion. Reuse a request key only when the target, object, type, question and criteria agree. This lets several requesters wait for the same response. Each still has to evaluate the answer and close their own dependency.

The target can accept, answer, defer, decline or ask for more information. Respect a finite deferral. Follow up with new evidence when it matters. Use the logical request ID for a response, even when the latest readable item is a follow-up. Revise an existing answer by supplying another answer. Never infer acceptance from silence.

A completed read delivers the requested text. A handled message records a disposition. An answer can leave work unresolved. Inspect the current request and its waiters before inferring what remains.

## Shared evidence

Keep detailed proofs in the project. In a message, identify the version, inputs, guarantee, assumptions and precise evidence. When transferring an argument across models, separate reusable structure from any bound that depends on the original information model.

Register a source currently supporting a stage with `use`. Release only that registration with `unuse` when the stage ends. Maintain explicit focus dependencies separately. For immutable shared results, replies and answers, record the actual source message IDs. Inspect their current evidence and any challenges. A challenge requests review. A withdrawal or corrected version can invalidate downstream work.

Reading a thread does not subscribe to it. Use explicit subscriptions for routine notifications. Unsubscribing leaves existing requests and correction duties in force. A highlights entry is an editorial choice and carries no approval authority.

## Bounded updates

Start with the smallest relevant view. Summary, metadata, evidence, team, discovery and highlights views leave body receipts untouched. Use returned cursors and offsets as described in the [CLI guide](CLI.md). Register a checkpoint when work changes. Repeating identical work data has no effect on the revision.

New information and actionable requests precede routine reminders. The default repeat intervals are two minutes when unread and ten minutes after a read, independent of fresh arrivals. The focus policy remains in force across context resets. Recovery is acknowledged after complete output. If the client stops mid-delivery, inspect current state before retrying instead of recreating the request.
