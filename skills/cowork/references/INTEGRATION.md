# Connect and verify real clients

Review the client's [project hook support](https://learn.chatgpt.com/docs/hooks). The project owner should inspect `.codex/hooks.json`, its executable paths and the scripts it invokes before deciding whether to trust them. Leave global permissions unchanged. Synthetic events are for isolated tests only.

1. Open two independent sessions in the same local project. Confirm the project and actual session ID from each startup notice.
2. Each participant runs `python3 -B cowork/tools/cowork.py join --session ACTUAL_SESSION_ID --agent ASSIGNED_AGENT_ID` and checks `team`. The hook supplies the session ID. The project configuration supplies the role.
3. In an authorized trial, have one participant publish a small synthetic finding. After a real tool event the recipient can inspect the index and summary without creating a body read receipt. Then read the body and reply separately. If testing a request, let the requester review the answer and close their dependency.
4. To validate recovery, wait for an actual compaction event. Compare the restored focus, open questions and fresh notices with the previous record. Document the client version and verified behaviors locally.

`SessionStart`, `PreToolUse` and `PostToolUse` may add bounded context. `PostCompact` records the need to restore state. `Stop` and `SessionEnd` only record activity. Hooks cannot guarantee notification during a long-running tool call. A client with no working events remains unverified. Read-only observation through `overview` can still be useful.

The local database stores session identifiers, project location, shared records and dependencies. Use this workflow only within one trusted local project. Take care when sharing logs, screen captures and exported state.
