# ATC 开发约定

1. 先读 ARCHITECTURE.md、BUSINESS_RULES.md 和 git status，保留用户已有改动。E 盘开发，W 盘运行目录只读，交付目录 W:/atc_datahub_sync。由用户在服务器更新和重启。
2. 变更业务规则时先写脱敏回归用例。使用内存库或临时目录，禁止测试连接现场组播和生产库。新增接口同时检查空结果、异常参数和时间口径。
3. 每次小修改作为一次发布，补丁位加一，例如 v4.1.0 → v4.1.1。同步 __init__.py、pyproject.toml、首页标题和徽章、README、CHANGELOG 和版本测试。
4. 运行 python -m unittest discover -s tests -v、git diff --check。只暂存本次文件，检查 git diff --cached。禁止提交密钥、现场配置、地图副本、日志、录音及数据库。
5. 提交后推送当前远程分支，核对远端 SHA。生成独立版本交付包，校验服务器差异，演练安装与回退。记录未验证事项，不覆盖旧包。若分支分叉，先核对差异，禁止强推。
