# 架构与排障

python -m aftn_web 从 __main__.py 加载配置并调度各接收器、后台任务、Flask 与本机 MCP。进程拥有 UDP 套接字，避免重复启动。

| 数据流 | 入口与去向 | 排查起点 |
|---|---|---|
| AFTN | receiver → ingest.Inbox → Frames → parser → database | /api/aftn_health 和 CHG 日志 |
| 雷达 | radar_receiver → cat062 → 主程序回调 → fdr_store、radar_history | 区分实时缓存与历史文件 |
| 语音 | voice_receiver → 时段累计 → voice_duration | 检查通道配置与 snapshot failed |
| 识别 | asr_receiver → asr_text | 检查接收时间及音频路径 |
| 查询 | webapp、mcp_server → reports.report → SQLite | 核对 DOF 和呼号 |

AFTN 使用单个消费线程保持接收顺序。队列上限 1024 个数据报，队满丢弃新包并计数，消费到缺口后清空残片。指标按进程累计，重启清零。age_seconds 为空表示尚未收包。dropped 仅统计应用队列溢出，无法测量网络和内核丢包。正常退出先停接收，再等待队列消费完毕，强制结束仍可丢失内存数据。

后续应以现场流量回放评估雷达回调耗时、SQLite 锁等待和队列峰值，再选择是否拆分雷达线程。未改变雷达处理顺序。
