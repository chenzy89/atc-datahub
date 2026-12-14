# v4.1.0 服务器升级与回退

交付目录为 W:/atc_datahub_sync/2026-12-14-v4.1.0。请在 Linux 上进入对应目录，先查看 manifest.json 中的 Git 提交和文件清单。下例假设共享根目录为 /home/share。用 systemctl cat 和进程工作目录核对真实项目路径、服务名、Python 环境及配置文件。仓库中的 service 范例路径可能与现场不同。

## 预检

    APP=/home/share/atc_datahub
    python3 install.py check "$APP"

预检只读。若有差异请重新合并打包，勿强制覆盖。先备份现场配置和数据库，参见 DATABASE.md。安排维护窗口，暂停期间 UDP 报文可能无法补收。确认当前服务停止后运行下列命令。使用服务账号及其 Python 环境。

    python3 install.py apply "$APP"
    (cd "$APP" && python3 -m unittest discover -s tests -p test_release.py -v)

脚本不会停止或启动服务。备份放在项目同级的 atc_datahub.backup-v4.1.0 目录（前缀随 APP 变化）。测试通过后用原服务管理方式启动。确认首页 v4.1.0、运行日报、接收计数持续更新、无新增处理错误，检查原有雷达、语音、ASR 和最近入库时间。不要同时启动两个实例。

## 回退

停止服务，在交付目录执行以下命令，随后按原方式启动并复核数据流。

    python3 install.py rollback "$APP"

只还原本包涉及的程序和文档，保留备份及业务数据。回退不会撤销升级后已写入的数据。若校验失败或安装中断，先保留备份并核对文件状态。不要直接覆盖整个项目目录。
