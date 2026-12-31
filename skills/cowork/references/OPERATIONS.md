# 运维、备份与只读观察

## 观察

```sh
python3 cowork/tools/cowork.py queue-status
python3 cowork/tools/cowork.py observe
python3 cowork/tools/cowork.py observe --details
python3 -u cowork/tools/cowork.py observe --watch --mode events --interval 2
python3 cowork/tools/cowork.py observe --watch --mode dashboard
python3 cowork/tools/cowork.py explain-route --id MESSAGE_ID --agent AGENT_ID
```

readonly 接口不创建 presentation、不标记已读/已处理、不移动 Agent 同步状态。事件日志输出可给机器使用的 JSONL。dashboard 是终端刷新型 JSON 概览，不是 Web UI。窗口关闭/ Ctrl+C 只停止观察。

重点看当前重点、谁等待谁、admission 原因、可处理检查点数、是否已有答复、各请求者是否确认。事件活跃不代表在线、PROVED 不代表正确、handled 不代表采纳。默认不输出正文。--details 会包含内容，请保护日志。

## 配置

配置文件是人可编辑的意图文件。数据库保留已应用的规范化快照与修订号。修改后先预览，再应用　

```sh
python3 cowork/tools/cowork.py config preview
python3 cowork/tools/cowork.py config apply --expect-rev CURRENT_CONFIG_REV
```

写接口遇到未应用的配置变化会拒绝，避免悄悄分裂为两套规则。只读 observe/doctor 仍可工作。目标、职责或预算变化走此显式用户操作，不从便签推断。关闭模块不删除数据。有活跃 focus/requests/依赖时可能拒绝。

可选 `agents[].collaborators` 只用于明确的交流限制，默认省略并继续按工作关系路由。两个普通重复提醒参数默认 `ordinary_unread_reminder_seconds=120`、`ordinary_read_reminder_seconds=600`。均为 60..2592000 秒，显式已读间隔不得短于未读。只从已批准配置快照的原始 TOML 判断这两个参数是否显式设置　显式值保留，遗漏值采用新版默认。只设较长未读间隔时，默认已读间隔取 max(600, 未读间隔)。旧规范化快照里继承的 21600/86400 不会锁住旧默认。此调整仅在内存中完成，不写回配置，也不读取尚未 apply 的磁盘配置。


## 数据库

本版默认 SQLite DELETE 日志、foreign_keys、短写事务、锁等待和幂等。为避免依赖某个 Python 绑定所带 WAL 修复版本，不自动启用 WAL。请勿对活动数据库进行云盘多机同步，不要绕过工具切换日志模式。

```sh
python3 cowork/tools/cowork.py backup
```

backup 使用 SQLite backup API 和完整性核对。仅包含协作消息与元数据，**不包含正式研究文件，也不替代项目的 Git/文件备份**。数据库与研究文件无法成为一个跨文件原子事务。证据记录哈希，但不会重写原文件。

## 归档

```sh
python3 cowork/tools/cowork.py archive --days 30
python3 cowork/tools/cowork.py archive --days 30 --apply
```

先预览。应用前一致备份，在写事务中重新判断。只有所有收件人处理已满保留期、无保护依赖的普通通信才退出活跃消息。证明、实验依据、请求、用户便签、更正链与幂等墓碑不物理删除。首版因此不会显著缩小数据库文件。它优先保证来源可追踪，不实现破坏性垃圾回收。

## 离线同项目恢复

停止这个项目全部研究和维护写入，保留正式研究文件。源备份必须有相同项目 ID、规范根路径、schema 及对应配置，不支持跨目录克隆或旧 v3 迁移。

```sh
python3 .agents/skills/cowork/scripts/restore_backup.py --root . --backup BACKUP.sqlite3
python3 .agents/skills/cowork/scripts/restore_backup.py --root . --backup BACKUP.sqlite3 --apply --sessions-paused
```

该标志仅表示你确认已暂停，不会替你停止会话。恢复前再备份当前数据库，准备完整副本、验证后同文件系统替换。若存在活动 journal、配置不匹配或不完整状态则拒绝。不要在运行中复制覆盖 SQLite 单文件。

## 已知边界

- 新项目安装器不是升级器。既有 v3、不同的新版本文件或现场改动会被保护而拒绝覆盖。
- 成功的 per-file 原子替换不等于整个多文件安装在断电下原子。安装记录与备份须保留。
- Hook 呈现与模型消费没有可证明的 exactly-once。账本使用稳定 batch ID/租约/有限重放，只有 Agent 显式读取才是 read。
- 已输出的上下文无法撤回。focus 生效前已经发出的信息不会从模型历史消失。
- 当前解释性路由依据显式对象、标签与理由，不具备自然语言全知。重要变化需要 Agent checkpoint。
- 元数据会增长，事件与 Hook 回执暂不物理清理。大型长期项目应监控容量，不把 RC 当无限规模服务。

## Human read-only watch

Run `python3 cowork/tools/cowork_watch.py` for the Chinese terminal dashboard; see `WATCH.md` for details and event-mode usage. It is an optional observer, never a research participant or automatic Hook.


## 已完成迁移的历史兼容

可选兼容层只识别已完成的 `v3-migration-1` 与完整 legacy 表，不导入、不重建、不自动修复数据库。普通新项目不创建 legacy 表。未知/不完整迁移状态明确拒绝。迁移写入栅栏继续约束新打开及已打开的写连接。

```sh
python3 cowork/tools/cowork.py legacy-status
python3 cowork/tools/cowork.py legacy-pending --agent AGENT_ID --limit 5
python3 cowork/tools/cowork.py legacy-versions --offset 0 --limit 20
python3 cowork/tools/cowork.py legacy-impact --id MESSAGE_ID --offset 0 --limit 20
python3 cowork/tools/cowork.py legacy-row --table messages --key ORIGINAL_ID
python3 cowork/tools/cowork.py legacy-evidence --sha256 SHA256
```

这些入口只读。pending 按 next_after_seq/has_more 继续，versions/impact 按 next_offset 继续。历史 pending 包含未处理投递的记录，不等于当前任务。恢复提示只有一行按需入口，不重放旧正文。

自己确实读过后，可用 `legacy-ack --session SESSION_ID --id MESSAGE_ID --disposition handled --note '处理说明'` 记录历史处置。irrelevant 需要非空说明。已有处置不覆盖。作者修订有效历史结果使用 `legacy-supersede --session SESSION_ID --key FRESH_KEY --id MESSAGE_ID --file correction.json`，内容字段为 title/summary/body/evidence/claim/metadata，沿用原作用范围。原始记录及历史幂等键保留。旧键不能当新版操作键复用。

已有迁移项目更新仍需暂停写入、保留完整备份并核对实际现场补丁，不能调用新项目安装器强制覆盖。运行时兼容测试不等于已替用户部署升级，也不能替代真实客户端验收。

## 运行检查

升级未改变schema，也不自动创建数据库索引。presentation-recovery与restore-pending是恢复输出的确认状态。不要手工清空它们来掩盖未完成投递。输出失败后，相同Hook在租约有效期内安静，到期后可重试。成功之后重复Hook保持安静。

observe摘要模式与explain-route只读所需元数据。details模式继续提供正文。observe的limit仍只约束消息列表，开放请求和Hook列表没有在本轮静默裁剪。观察输出体积与数据库读取量是不同指标。复用观察连接时会在读事务内刷新已批准配置，未apply的磁盘编辑不生效。

## 操作台总览与额度分配

操作台查询当前协作记录时先运行 `overview --budget 6000`，无需 join 或研究会话参数。默认 cohort=native。`--cohort legacy|all` 明确选择导入记录范围，`--agent ID` 的各指标方向在 scope.agent_filters 中列明。结果是完整聚合加最多五个未决请求样例，样例省略数明确返回。不是完整请求分页。用 request-status 查询具体请求，确需完整明细时再使用 observe。不要把完整观察快照作为每轮研究会话的固定输入。常规状态/计数问题直接依据总览的完整聚合，只有会改变答复的未决事项才追加 request-status。信息足够即停止。不要为了复述同一统计而从 events --since 0 重放、逐一枚举已结束请求或加载 team/watch。用户要求审计、记录矛盾或聚合不能回答的问题再扩大读取。

新增 policy.action_reserve_chars，默认 1200，可显式设为 0。有效额度为 min(配置值, max(0, epoch_chars-600))　默认 6000 总额中普通输出最多先用 4800，结构化变化可使用真实剩余额。最小 1000 epoch 留至少 600 给普通/恢复输出。此参数不提高总额、不建立后台定时器、不按检查次数补充预算。critical_chars 保持独立。修改配置仍须预览和 apply。旧已批准配置缺省该项时在内存中采用新默认，不写回数据库。

batches.snapshot.pool 与 presentation.emitted 的 budget_pool 标明 ordinary/action/critical。旧记录没有字段时保持未知，不补猜历史类别。当前用途释放可通过 dependency.released 事件审计。used_at/used_event 为 null 表示没有可证实的旧登记事件。

总览中的正文交付不证明理解，处理是接收者声明，当前 use 不代表永久依赖，成果图链接也不证明数学正确。resolved、cancelled、declined 分开统计。提示检查和最近事件不能当作在线状态或研究进展。
