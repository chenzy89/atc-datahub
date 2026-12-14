# 数据库维护

实际路径取自运行配置及启动日志，不按文件名猜测。database.Database 使用线程本地连接、WAL、15 秒锁等待。表和索引的完整定义见 database.py 的 _init_db。v4.1.0 不增加表或索引。

| 表 | 关键字段及用途 |
|---|---|
| aftn_messages | raw_text、message_text、message_type、received_at、utc_time，保留已入库原报 |
| flight_plans | id 标识计划，callsign、adep、adest、dof、etd 构成联合索引，atd、ata 记录实际时间 |
| voice_duration | date、channel、slot、duration，按通道每十分钟累计，快照覆盖 |
| asr_text | 识别记录，文件路径与录音需一起核查 |
| sector_traffic_10min、hourly_traffic | 扇区及小时聚合 |
| flight_tracks、cloud_cover | 航迹和云量数据，历史文件另行备份 |

日报按 dof 等值查询，复用 idx_fpl_dof。唯一索引含可空列，同日同航段不能假设只有一行。报文与计划未建立逐条外键，不能仅按呼号推断报文归属。

备份请用 SQLite 在线备份接口或停写后的一致性快照。不要在写入时仅复制 db 主文件。在隔离副本执行 PRAGMA quick_check，核对返回 ok、关键表行数及最近时间。归档前核对 config/retention.json。禁止在运行库上做试验性清理。
