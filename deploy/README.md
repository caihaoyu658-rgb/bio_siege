# 生化围城云服

[公网大厅](http://49.234.53.210/bio-siege/) 与 [荒野求生](http://49.234.53.210/) 共用腾讯云主机。请保留游戏地址末尾的斜杠。两个游戏各有独立的数据库和联机服务。

## 进入云服

- 在这台开服电脑上双击 `scripts\play-cloud.bat`，保留命令窗口。脚本检查主机指纹，建立 SSH 本地转发并打开 [加密连接的本机入口](http://127.0.0.1:17680/bio-siege/)。按 Ctrl+C 或关闭窗口断开。仅检查连接可运行 `python scripts/play_cloud.py --check`。
- 首次进入云服使用原账号和密码登录。本次已迁移本机玩家、流水和发布配置，旧会话已清空。此后本机与云服独立保存，双击 `scripts\start.bat` 仍会启动本地游戏。
- 公网入口目前使用 HTTP，登录密码与会话在传输过程中没有加密。建议通过上述 SSH 入口登录，启用 HTTPS 前请勿使用其他网站的密码。不要把私钥发给其他玩家。
- 启动脚本使用当前用户 `.ssh` 中已有的部署密钥，`deploy/tencent_known_hosts` 只包含服务器公开指纹对应的公钥。转发仅绑定本机回环地址。若代理软件重写 Windows 代理例外后又出现 502，请检查该软件是否已将 `49.234.53.210` 设置为直连。

## 打开腾讯云编辑器

双击 [打开云服编辑器](../scripts/open-cloud-editor.bat)，浏览器会打开 [本机加密入口](http://127.0.0.1:7601/)。确认顶部有「腾讯云」再操作。云服和本地分别保存浏览器草稿。点击「发布版本」或「写入玩家账号」会更改线上数据，具体见[编辑器指南](../docs/editor.md)。

关闭网页后连接仍会保留。编辑完成请双击 [断开云服编辑器](../scripts/close-cloud-editor.bat)。连接期间本机 7601 和 7600 端口分别用于管理和三维预览，其他能访问这台电脑的本机用户也可以打开免密编辑器。启动本地游戏前先断开云服编辑器，切换环境时关闭旧管理页。

## 服务与存档

| 项目 | 位置或命令 |
|---|---|
| 当前版本 | `/opt/bio-siege/current` 指向独立发布目录 |
| Python 环境 | `/opt/bio-siege/venv`，Python 3.12 和 aiohttp 3.14.5 |
| 游戏及管理台 | `127.0.0.1:7600` 和 `127.0.0.1:7601`，管理台免密，仅服务器本机可用 |
| 正式数据库 | `/var/lib/bio-siege/siege.sqlite3`，含账号、进度和配置 |
| 卡顿报告 | 独立的 `/var/lib/bio-siege/siege.performance.sqlite3`，最多 1,000 条、7 天，不进入玩家备份 |
| 每日备份 | 北京时间 04:20，`/var/backups/bio-siege/` 保留最近 14 份已校验快照 |
| 查看服务 | `systemctl status bio-siege bio-siege-backup.timer` |
| 查看日志 | `sudo journalctl -u bio-siege -n 50 --no-pager` |
| 立即备份 | `sudo systemctl start bio-siege-backup.service` |

备份存放在同一台服务器。更新前应另存一份到可信的异地位置。正在运行的数据库使用 WAL，直接复制主文件可能遗漏最近的进度。

登录玩家通过 `POST /bio-siege/api/performance` 上报，单包上限 24 KiB，同一账号 30 秒内限一份。该路径关闭 Nginx 访问日志，并单独限流。查看和下载只经过本机编辑器的 `GET /api/performance` 与 `GET /api/performance/{id}`。诊断库使用独立工作线程，读写时清理到期报告，并在运行期间每小时清理一次。

## 更新时保留同机站点

1. 在 `client` 下运行 `npm.cmd run build:cloud`。相对路径产物位于 `client/dist-cloud/`，本地游戏仍使用 `client/dist/`。
2. 在新的发布目录中放置 `server/main.py`、`server/game/*.py`、`server/editor/`、`shared/` 和 `deploy/backup.py`。仅在云服发布包的 `server/editor/index.html` 中给 `<html>` 加上 `data-cloud="tencent"`，标题前加「腾讯云 | 」。启动脚本会验证这个环境标记。把云服构建产物放在发布目录的 `client/dist/` 下。可用 `gzip -k -6` 为 GLB、JS 和 CSS 生成同名压缩副本。不要覆盖云服数据库或上传本机 `server/data/`。
3. 使用 `deploy/verify_isolated.py` 验证暂存版本。传入发布目录和一份 SQLite 快照作为参数。脚本在临时副本里测试双人登录、开房、战斗与离场。确认无人对局后切换 `current` 并重启 `bio-siege`，检查 [大厅接口](http://49.234.53.210/bio-siege/api/info) 和两个游戏入口。
4. Nginx 的 `/etc/nginx/sites-available/wilderness` 在 server 块中引用 `/etc/nginx/snippets/bio-siege.conf`，限流配置在 `/etc/nginx/conf.d/bio-siege-limits.conf`。更新另一款游戏时保留这行引用。原站配置副本保存在 `/var/backups/bio-siege-nginx/`。改动 Nginx 后先执行 `sudo nginx -t`，通过后再平滑加载。
