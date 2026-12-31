# CLI 与数据格式

目录　1 身份与工作卡。2 发布与发现。3 分层读取。4 请求。5 当前重点。6 便签。7 证据与 HOT。8 维护。9 提示与队列。10 查询。11 总览和来源。

以下均在**实际项目根目录**运行 `python3 cowork/tools/cowork.py`。会话参数是 Hook 提供的真实 session ID，不是 Agent-ID。本版不兼容 v3 的 `sync --agent ... --full`。不要混用两个版本。

CLI JSON 返回含 `schema_version`、`release`、`project_id` 和 `result`。`checkpoint --sync` 也只输出一个 JSON　result 保留 checkpoint 字段并增加 `sync:{text,batch}`，没有新提示时 text 为空且 batch 为 null。错误退出码 2。readonly 观察不写已读状态。需要重试的发布操作使用稳定 `--key`。同作者同 key 不同内容会被拒绝。

## 1. 初始身份及工作说明

```sh
python3 cowork/tools/cowork.py join --session SESSION_ID --agent researcher
python3 cowork/tools/cowork.py team
python3 cowork/tools/cowork.py checkpoint --session SESSION_ID --expect-rev 0 --file work.json --sync
```

`work.json` 示例　
```json
{"scopes":["algorithm-v1"],"needs":["exchange-lemma"],"offers":["parameterized-bound"],"questions":["selection-rule"],"summary":"正在证明交换引理，尚未闭合边界情况。"}
```

只修改自己的动态状态。`--expect-rev` 必须来自当前 work.rev。不会偷偷覆盖其他更新。规范化后的内容没有变化时，返回 `changed:false` 并保留 rev、更新时间和事件。不会因重复 checkpoint 伪造进展。过期 rev 即使内容相同也拒绝。工作对象/标签应复用团队的明确标识，而不是每人随意起不同名字。重新绑定　由用户执行 `handoff --agent ID --old-session OLD --new-session NEW --reason ...`。NEW 必须已被 Hook 观察。

`team` 默认返回摘要页。可用 `--agent ID` 或 `--scope SCOPE` 缩小范围，`--view full` 查看完整单项。

## 2. 发布与发现

```sh
python3 cowork/tools/cowork.py preview-publish --session SESSION_ID --file discovery.json
python3 cowork/tools/cowork.py publish --session SESSION_ID --key technique-001 --file discovery.json
python3 cowork/tools/cowork.py discover --session SESSION_ID --tag parameterized-bound
```

```json
{"title":"带参数的分解方法","summary":"某些步骤可能与信息模型无关，需要接收者独立重证。","body":"完整推导见 research/method.md 的参数部分。","scopes":["offline-model"],"tags":["parameterized-bound"],"evidence":["research/method.md"],"claim":"CONJECTURE","metadata":{"assumptions":"需要三角不等式。信息可用性待检查","parameters":"保留参数 t，不只共享代入值","open_questions":"在线过程中是否可实现相同选择？"},"transfers":{"online-researcher":"其当前需求是相同分解技术，但需要重证在线可实现性"}}
```

preview-publish 只读验证相同发布载荷，返回候选、原因、当前准入和容量。不预留容量、不创建线程或投递，正式发布重新检查。

自动路由通过共同 scopes、need/tag 匹配和明确 transfers 理由选取有限收件人。`to` 可指定 `{"agent-id":"具体关联理由"}`，普通发布仍受 fanout 限制。不能用 urgent、blocked 或伪造 affects 元数据绕过重点规则。声明 PROVED/COMPUTATION 必须给现存证据文件，但工具不验证数学真伪。

对象 ID/标签是受限 ASCII token（支持常见 `- _ : / .`），自然语言放 summary/body/role。标题和正文支持中文。元数据不是任意控制指令。

## 3. 读取、处置与线程

```sh
python3 cowork/tools/cowork.py sync --session SESSION_ID
python3 cowork/tools/cowork.py peek --session SESSION_ID --ids MESSAGE_ID OTHER_ID
python3 cowork/tools/cowork.py open --session SESSION_ID --id MESSAGE_ID --view summary
python3 cowork/tools/cowork.py open --session SESSION_ID --id MESSAGE_ID --offset 0 --limit 8000
python3 cowork/tools/cowork.py open --session SESSION_ID --id MESSAGE_ID --view metadata
python3 cowork/tools/cowork.py open --session SESSION_ID --id MESSAGE_ID --view evidence
python3 cowork/tools/cowork.py handle --session SESSION_ID --id MESSAGE_ID --disposition considered --note '已评估适用性，目前不改变主线'
python3 cowork/tools/cowork.py reply --session SESSION_ID --key reply-001 --parent MESSAGE_ID --body-file reply.md
python3 cowork/tools/cowork.py thread --id THREAD_ID
python3 cowork/tools/cowork.py thread-subscribe --session SESSION_ID --id THREAD_ID
python3 cowork/tools/cowork.py thread-unsubscribe --session SESSION_ID --id THREAD_ID
```

`open` 默认 `--view body`　仅返回正文页、必要身份/来源、声明标签与来源风险提示，不随每一页重复 summary 和 metadata。`--offset`/`--limit` 是源正文的 Unicode 字符位置。整包预算可能使实际页更短，必须使用返回的 `next_offset`，不能假定总是前进 8000。`next_offset:null` 表示正文结束。读取自己选择的延期条目不会标记其他 Agent 已读。

| 视图/命令 | 返回内容 | 写正文已读回执 |
|---|---|---|
| `open --view summary` | 带截断说明的摘要预览 | 否 |
| `peek --ids ID...` | 最多 20 个 ID 的批量预览。按 `next_offset` 续页 | 否 |
| `open` / `--view body` | 按页返回正文 | 非空页输出成功后 |
| `open --view metadata` | 完整元数据。用于假设、参数、跨模型条件 | 否 |
| `open --view evidence` | 完整证据记录 | 否 |
| `open --view full` | 完整消息。不受 `--limit` 的正文页长度限制 | 输出成功后，含空正文 |

CLI 完整 JSON 写出并 flush 成功后才提交读取状态。输出失败不产生回执。空 body 页（包括直接读取 EOF）不建立或刷新读取状态，`full` 仍按完整读取计回执。回执表示工具交付，不证明已阅读全部正文或理解内容。

`open` 默认 `--budget 10000`，peek 默认 4000。预算允许 1000..128000，计算整个 CLI JSON 包装、缩进、JSON 转义和末尾换行的 Unicode 字符数。不是模型 token 数，也不扣除 Hook epoch 预算。完整 metadata/evidence/full 放不下时明确报错并要求提高预算，不截掉假设或证据，也不写回执。summary 的截断会标记。来源风险返回总数及有限预览，完整核查用 `check`。

`team`、`discover`、`hot view` 默认 `--view summary --budget 6000`，返回含 `items` 和 `next_cursor` 的页。沿用同一命令及筛选条件并传入 `--cursor` 继续。完整索引项可用 `--view full`。HOT/discover 的 full 仍是完整索引记录，消息正文需另外 open。摘要中的缩略有明确标记。首项放不下时要求增大预算，不能跳过该项。游标绑定查询、调用身份及结果版本。期间结果改变会拒绝旧游标，重新从第一页读取。所有这些视图都不产生已读回执。disposition 为 adopted/considered/deferred/not_relevant/incorporated。处理建议不意味着完成其建议的整个研究。`not_relevant` 对同发送者/标签产生有限冷却，不永久封禁。

读取正文或完整消息不会加入线程。显式邀请在发布时建立通知关系，作者和请求参与者保留关系。旧版仅因旁观读取形成的成员不再收到普通广播。后续明确 discovery 邀请也有效。退订后再次读取或发言不自动恢复订阅。已有请求的 typed answer/followup/resolve 与纠错仍按其关系运行。

线程更新摘要　`summarize-thread --session ... --id THREAD_ID --expect-rev N --through SEQ --body-file summary.md`。摘要记录覆盖序号，之后的消息不会被摘要吞掉。完整成果仍在正式项目文件中。

## 4. 请求、回应、解除阻塞

```sh
python3 cowork/tools/cowork.py request --session SESSION_ID --key request-operation-001 --file request.json
```

```json
{"target":"builder","type":"clarification","object":"algorithm-v1","request_key":"step4-tie-rule","question":"步骤4有多个候选时，具体选择规则是什么？","criteria":"给出规则和定义来源，或者明确该步骤尚未定义。","blocker":"当前引理依赖选择规则，无法无条件继续。","scopes":["algorithm-v1"],"tags":["selection-rule"]}
```

clarification 需要 object 已注册且 target 确为维护者。新研究邀请用 collaboration，不冒充既有责任。
同 target/request_key 且问题、类型、对象、完成条件相同，会聚合请求者。 聚合加入者也成为实际线程成员，普通线程追问不会只发给最初作者。

只读查询单个请求　`request-status --id REQUEST_ID [--limit 20]`。续页传 `--cursor RETURNED_NEXT_CURSOR`，`next_cursor:null` 表示结束。仅传正数 `--offset` 会拒绝。同时传入时须与 cursor 的位置一致。游标绑定请求、等待者及当前答复的读取/处理/关闭状态，快照变化后须从第一页重读。

返回总等待者、未关闭依赖数、每人的当前答复已读时间和独立确认时间。查询不读取正文、不产生回执或写入分页状态。第一人确认后仍保留其他人的等待。`dependency_closed` 也包括明确取消，不等同每个人都认可答复。独立操作仍用自己的幂等 key。

```sh
python3 cowork/tools/cowork.py open --session TARGET_SESSION --id REQUEST_ID
python3 cowork/tools/cowork.py respond --session TARGET_SESSION --key answer-001 --id REQUEST_ID --action answer --body-file answer.md
python3 cowork/tools/cowork.py open --session REQUESTER_SESSION --id ANSWER_MESSAGE_ID
python3 cowork/tools/cowork.py resolve --session REQUESTER_SESSION --id REQUEST_ID --reason '答复明确了选择规则，已可继续引理'
```

respond action　accept/answer/defer/decline/need_more。`defer` 需要具体原因和 `--defer-seconds 60..604800`。接收者不能代请求者 resolve。多个请求者分别确认自己的依赖。`handle` 不会关闭请求。

后续澄清　`followup --session ... --key ... --id REQUEST_ID --body ...`。补充信息不替接收方接受任务，不清除其有限延期。`needs_information` 按原有承诺/延期恢复。此前答复保留为历史消息，当前答复指针按追问重新打开。
取消自己的等待　`cancel --session ... --id REQUEST_ID --reason ...`。
登记请求依赖　`request-link --session ... --id REQUEST_ID --depends-on OTHER_ID`，循环只报告，不自动授权别人管理任务。

逻辑请求进入 resolved/declined/cancelled 后，原请求及合法追问退出活动容量和自动提示。每个请求者 resolve/cancel 自己的等待后，该请求发给他的类型化答复也退出。其他未关闭等待者仍可收到拒绝通知，普通线程 reply 保留。历史及原 read/handled 状态不变，无需额外 handle 来清空已关闭请求。

可选 gate　`gate --session ...` 查看。`batch-run --session ... -- python3 experiment.py` 只约束该显式启动入口，不控制任意 Shell。配置默认 gate=false。

## 5. 当前重点

```sh
python3 cowork/tools/cowork.py focus --session SESSION_ID --agent builder --expect-rev 0 --file focus.json
```

```json
{"mode":"protected","task":"counterexample-C","phase":"verify-cost","scopes":["counterexample-C"],"dependencies":[],"allowed_requests":[],"reason":"先核查影响当前算法的候选强反例","progress":"开始核对算法行为","review_seconds":7200}
```

mode 为 open/focused/protected。进入保护需具体任务、阶段、scopes、理由。续期需实质改变 phase/progress 等，不允许只刷时间。`review_seconds` 与配置 `focus_review_seconds` 共用 60..2592000 秒（最长 30 天）范围，省略时使用项目配置。默认保护不接收新请求，即使同主题。确属重点所需的具体请求可加入 allowed_requests。已登记在 dependencies 的依据遭更正，可以及时呈现。

用户显式重点操作省略 `--session`，来源记为 user。不代表用户消息默认都最高优先级。释放阶段　用当前 focus.rev 提交 `{"mode":"open","reason":"本阶段结束","progress":"结果已记录"}`。保护过期只变为待复核，不自动清空积压。同一 focus 修订首次到达复核时间时，在下一个有普通预算的检查边界提示一次。成功输出后才记已提示，写出失败或批次取消可以重试。保护仍持续到显式改变。

## 6. 用户便签

```sh
python3 cowork/tools/cowork.py note create --key note-001 --to analyst --title '一个可考虑的引理' --body '仅供参考，自主判断适用性。'
python3 cowork/tools/cowork.py note revise --key note-001-r2 --id OLD_NOTE_ID --to analyst --title '修正前提' --body-file note.md
python3 cowork/tools/cowork.py note withdraw --key withdraw-001 --id NOTE_ID --reason '前提不适用，撤回建议'
```

支持多个实际 ID `--to analyst,researcher`，可选重复 `--scope`/`--tag`。正文最多2400字符，长材料放项目文件。新修订不是原地改正文。撤回可能通知显式依赖者复核，不能自动判定其成果错误。用户不是第五个研究 Agent。

## 7. 证据、版本、HOT

```sh
python3 cowork/tools/cowork.py object --session OWNER_SESSION --id algorithm-v1 --kind algorithm --description '精确定义' --evidence research/algorithm-v1.md
python3 cowork/tools/cowork.py label --session OWNER_SESSION --name stable --object algorithm-v1 --expect-rev 0
python3 cowork/tools/cowork.py use --session SESSION_ID --id RESULT_ID --scope algorithm-v1
python3 cowork/tools/cowork.py check --session SESSION_ID --id RESULT_ID --notify
python3 cowork/tools/cowork.py correct --session SESSION_ID --key challenge-001 --id RESULT_ID --action challenge --body '这里的前提未满足' --evidence research/counterexample.md
```

对象定义不可原地覆盖。stable 只是可选择的标签，不自动迁移同事 work scopes。`correct --action withdraw` 只能撤回自己的普通成果。请求走 cancel，用户便签走 note withdraw。挑战不等于自动证伪。纠错消息只携带受影响根 ID 与计数，完整依赖仍保留在数据库中，避免大规模依赖让撤回失败。关键性按当前实际依赖重新检查。普通预算有剩余但放不下关键纠错时，可使用独立 critical 预算，该预算不能夹带普通消息。发布依赖已失效的成果会拒绝，先修正依据。

同次 provenance 来源核验对同一规范文件路径复用摘要，但仍验证路径及文件状态，并逐引用比较各自的预期哈希。下一次核验重新读取文件。

HOT　`hot select --session EDITOR_SESSION --id RESULT_ID --note '当前价值'`。`hot view --session SESSION_ID` 是经过同一接纳规则的默认视图。用户省略 session 可看全局视图。只有配置的 editor 或 user 能编辑。便签不能进入 HOT，维护者不能改变他人的证明标签。公共 HOT.md 是工具入口说明，不承载绕过过滤的自动注入正文。

## 8. 观察、配置与维护

`observe [--details] [--watch --interval 2 --mode events|dashboard|jsonl]`。`events --since N`。`explain-route --id MESSAGE_ID --agent ID`。`backup`。`archive --days 30` 预览，`--apply` 先备份再应用。

编辑 cowork/project.toml 后必须 `config preview`，再 `config apply --expect-rev N`。未应用期间写接口明确拒绝配置漂移。只读观察保留可用。禁用有活跃依赖的模块会拒绝，不删除历史数据。用户角色/目标变更属于这个显式控制入口，普通消息不涉及。

各命令的完整参数以 `--help` 为准。所有示例 ID 都是占位。不要把假 session 当成真实会话。


## 9. 提示与队列

普通 discovery、用户便签和非请求型 reply 默认按成功提示/首次读取中较晚时间防重复　未读 120 秒，已读 600 秒。它只决定同一消息对同一收件人的重复候选资格，新消息无需等待。已读普通索引在同一 session/epoch 不再自动展示。新上下文满足冷却后才可能再次提示。冷却跨压缩与 handoff 保留，失败批次不消耗机会。新信息及结构化义务先于普通重复。每批最多一条普通重复，重复队列先未读后已读、按最后展示/读取时间轮转。旧重复不参与最老新信息的保留位置。typed request/response、correction 保留原规则与重点保护。检查次数、max_emissions、条数和字符预算仍同时生效，因此不承诺每两分钟投递。

普通条目的共同说明每批只输出一次，所有字符计入预算。协作邀请保留独立接受/延期/拒绝说明。新批次 snapshot 和 presentation.emitted 记录 source=hook/sync/checkpoint/unknown，以及首次 prepared_source。旧记录保持 unknown，不推测历史来源。

`queue-status [--agent ID] [--budget 6000] [--cursor CURSOR]` 是只读计数页　分开新版未读/未处理、旧历史、已结束请求索引、待接受/已接受请求、待同伴确认和待自己确认。capacity_count 是容量口径（包含延期信息），不是当前可提示数量，也不是任务数。未完成的 response_proposed 不算 closed。分页变化规则与其他列表一致。

项目配置可在单个 [[agents]] 段增加 `collaborators = ["peer-id"]`。省略表示不限，空列表禁止新普通研究交流。双方明确约束均需满足。自动路由过滤，显式越界发布或新请求报错。角色 prose 不被自动解析为规则。需要执行用户已经明确给出的协作限制时，由操作台把该意图写入配置并走 config preview/apply，无需创建默认讨论组。既有请求、修订、更正及用户便签保留必要关系。

已完成 v3-migration-1 的 schema 4 项目有可选兼容层，历史索引不占活动容量。历史关键更正仍检查当前依赖。旧字段、历史 key、证据、原始 Goal/Stable 保护保留，读取视图和 writer 接口兼容新版。legacy 命令见 OPERATIONS。这不是 v3 导入器或在线覆盖升级器。

## 10. 完整紧凑提示与轻量查询

自动提示在完整索引放不下时可用紧凑格式，保留消息ID、类别、来源和准入原因。请求额外保留logical_request、类型、状态与邀请非自动义务语义。省略scopes/object等详细信息时明确显示Metadata omitted; open --view metadata.。提示必须完整放下才登记展示。

observe默认摘要与explain-route不加载正文。observe --details继续返回正文和证据。discover在SQL筛选匹配标签后构建原有分页快照。旧Python discover仍只返回最多10项，分页CLI继续涵盖全部匹配项。

request的完整blocker仍允许1200字符。超过路由说明600字符上限时，仅路由字段使用带标记的Blocker summary。请求或waiter保存全文，幂等指纹仍基于原始输入。

## 11. 总览、当前依据和答复来源

```sh
# 用户操作台　保持只读，无需研究身份
python3 cowork/tools/cowork.py overview --budget 6000
python3 cowork/tools/cowork.py overview --agent researcher --cohort native
python3 cowork/tools/cowork.py uses --agent researcher --scope algorithm-v1 --budget 6000

# 研究者　显式结束某条当前登记。不删除历史成果关系
python3 cowork/tools/cowork.py unuse --session SESSION_ID --id SOURCE_ID --scope algorithm-v1

# 正式答复、线程回复　声明实际来源，可多次提供 --depends-on
python3 cowork/tools/cowork.py respond --session SESSION_ID --key answer-002 --id REQUEST_ID --action answer --body-file answer.md --depends-on SOURCE_ID
python3 cowork/tools/cowork.py reply --session SESSION_ID --key reply-002 --parent MESSAGE_ID --body-file reply.md --depends-on SOURCE_ID
```

`overview` 允许 `--cohort native|legacy|all`，默认 native。消息按 sender、投递按 recipient、用途按 consumer、成果依赖按 output sender、请求按 target 或 waiter 过滤。返回 scope 明示这些方向。所有数值来自同一只读事务，包含归档记录。snapshot.observed_at 是本次观察时间，event_high_watermark 是该快照中的事件序号，last_event_at 不是导出采集时间。完整聚合放不进预算时报错。仅未决请求样例可缩减且给出 omitted，不静默丢字段。不把输出当作单线转化漏斗或因果收益。

`uses` 只列当前登记，按 scope/message 排序，沿 next_cursor 续页。agent/scope 或结果改变时旧游标失效。它不加载正文或逐项核验证据，不写已读回执。查看消息元数据的研究者使用自己真实会话的 open --view metadata，操作台不能冒用会话。`unuse` 的重复释放幂等。来源已撤回仍可释放。返回原登记及已知时间，显式 focus 依赖仍需分别管理。

respond/reply 的非空 depends_on 进入幂等输入并规范化迁移别名。省略或空列表保持旧调用指纹。metadata/full 返回完整直接 depends_on，预算不足时报错，不截断来源。正文分页不重复这份列表。来源关系用于核查和纠错，不是自动认证。
