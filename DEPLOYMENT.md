# v4.2.0 服务器升级与回退

交付目录为 W:/atc_datahub_sync/2026-12-15-v4.2.0。请在 Linux 上进入对应目录，先查看 manifest.json 中的 Git 提交和文件清单。下例假设共享根目录为 /home/share。用 systemctl cat 和进程工作目录核对真实项目路径、服务名、Python 环境及配置文件。仓库中的 service 范例路径可能与现场不同。

## 推荐使用交互脚本

以实际交付目录名替换下方示例中的日期。请使用启动平台的 Linux 账号，在维护窗口操作。

    cd "/home/share/atc_datahub_sync/2026-12-15-v4.2.0"
    /usr/bin/python3 deploy.py

输入 1 预检、2 智能升级、3 完整备份升级、4 回退、5 手动备份、6 查看备份空间、7 清理过期快照、8 查看状态、0 退出。命令行可传 check、apply、full、rollback、backup、space、clean、status。升级和回退会提示输入 YES。适用于现场 start_aftn.sh 启动、5000 端口和 /tmp/aftn_web.pid。systemd 托管请走下方手动流程。

本次选择 2 智能升级时，仅备份程序及配置，跳过数据库快照。脚本核对 v4.2.0 版本、应用提交和 Python 文件摘要，并要求 manifest.json 的 database_backup 为 false。标记缺失默认完整备份。选择 3 完整备份升级或 4 回退时仍会备份数据库。

停服前，脚本将配置和所需的 SQLite 在线快照保存到 ~/.atc-backups/。快照经 quick_check、gzip 压缩及解压回读校验后保留最近三份，清理前重新校验三份压缩文件。自动清理只移除本工具生成且带校验记录的旧压缩快照，不删除配置、旧版未压缩备份或程序备份。请保护备份权限并定期核对空间。快照不含后续写入、外部录音和航迹文件。脚本不自动还原数据库。程序备份路径见下文。

升级失败会尝试恢复旧程序并启动，若失败请查看 logs/_start_stdout.log 和 logs/aftn-web.log。回退后保留程序备份，重新升级前需人工归档旧备份。首页和处理线程通过检查后仍应核对各数据源。以下手动流程与菜单二选一。

## 手动预检

    APP=/home/share/atc_datahub
    python3 install.py check "$APP"

预检只读。若有差异请重新合并打包，勿强制覆盖。先备份现场配置和数据库，参见 DATABASE.md。安排维护窗口，暂停期间 UDP 报文可能无法补收。确认当前服务停止后运行下列命令。使用服务账号及其 Python 环境。

    python3 install.py apply "$APP"
    (cd "$APP" && python3 -m unittest discover -s tests -p test_release.py -v)

手动使用 install.py 不会停止或启动服务。备份放在项目同级的 atc_datahub.backup-v4.2.0 目录（前缀随 APP 变化）。测试通过后用原服务管理方式启动。确认首页 v4.2.0、运行日报、接收计数持续更新、无新增处理错误，检查原有雷达、语音、ASR 和最近入库时间。不要同时启动两个实例。

## 回退

停止服务，在交付目录执行以下命令，随后按原方式启动并复核数据流。

    python3 install.py rollback "$APP"

只还原本包涉及的程序和文档，保留备份及业务数据。回退不会撤销升级后已写入的数据。若校验失败或安装中断，先保留备份并核对文件状态。不要直接覆盖整个项目目录。

## v4.2.0 验收

本包适用于已核对的 v4.1.3 现场基线。预检应显示“仅程序及配置备份，跳过数据库快照”。升级后强制刷新浏览器，核对实时目标、各倍速历史回放、直升机识别和高程设置。现场配置、地图与历史数据不在本包内。
