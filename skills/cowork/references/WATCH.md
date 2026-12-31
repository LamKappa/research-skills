# 中文只读监看

在已安装的项目中运行　

```sh
python3 cowork/tools/cowork_watch.py
```

交互终端显示中文看板　`1` 总览、`2` 消息/便签、`3` 等待请求、`4` 成员。上下键或 j/k 选择，Enter 看详情，Esc 返回，r 刷新，q 退出。退出仅结束观察器自己的只读查询进程，不停止研究会话。

默认两秒刷新、只载入元数据和摘要。需要正文时显式加 `--details`，或一次查看某个当前窗口中的消息　

```sh
python3 cowork/tools/cowork_watch.py --once --view requests
python3 cowork/tools/cowork_watch.py --message MESSAGE_ID
python3 cowork/tools/cowork_watch.py --details
python3 cowork/tools/cowork_watch.py --mode events
python3 cowork/tools/cowork_watch.py --agent sender --agent peer
```

`--root PROJECT` 可选其他项目。默认入口自动定位自身项目。`--limit` 是最近非归档消息窗口（1..200），不是全部历史。请求列表与统计为观察接口提供的项目视图。`--once` 适合快速查看或保存文本，`--mode events` 适合持续事件日志，非交互终端自动使用事件模式。正文可能包含研究材料，只有 `--details` 或 `--message` 才从实时接口载入正文。

程序只调用 observe/events，不直接打开数据库，不调用 Agent 的 open/handle/sync，不绑定研究身份，也不改变回执、重点或 Goal。未知结构/项目身份、超时和过大输出会明确显示错误。界面保留的上一份快照会注明过时。终端文本经过控制字符过滤。

“等待已关闭”可能是确认或取消，以原因及对应事件为准。“已提示”不等于已读，“已处理”不等于接受任务，“作者标注已证明”不是数学核验，Hook 活动不等于研究者在线。没有新的输出也不能被当作研究失败。

当前实时运行范围与引擎一致，为 macOS/Linux。`--snapshot observe.json --once` 可离线查看。无需 pip、网络、常驻服务或额外权限。不会自动启动或加入 Hook。用户提供的 watch 已保留原件及哈希，集成版作了快照校验、按需正文、输出上限和退出清理等改进。

空 needs 明确显示“当前无需求”，缺字段才显示“未登记”。“记录总数”与最近消息窗口条数分开。完整时间附本机时区偏移，便于核对。
