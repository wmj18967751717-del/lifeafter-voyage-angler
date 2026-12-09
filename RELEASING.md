# 发布 Windows 版本

玩家下载 Release 附件即可。下面的步骤供维护者发布新版本时使用。

1. 在原项目目录修改源码，按 [README](README.md) 构建并生成 Windows ZIP。把 ZIP 解压到一个新目录，打开 EXE，确认公告可以关闭、控制台处于暂停状态，再关闭程序。
2. 查看 `git status` 和 `git diff`，把本次修改提交并推送到 GitHub。首次发布需要先创建仓库并推送 `main` 分支。代码仓库收录源码、界面资源、说明和构建脚本。
3. 在 GitHub 的 **Releases → Draft a new release** 选择要发布的提交并创建版本标签。首版用 `v0.1.0`，下一次修复可以用 `v0.1.1`。已经发出的版本保留原附件。
4. 在标题写版本和名称，在说明中写清这版修复了什么、适用的客户端和已知限制。把 `dist/LifeAfter-Voyage-Angler-Windows-x64.zip` 拖到附件区，点 **Publish release**。
5. 打开刚发布的页面，从 **Assets** 下载一次 Windows ZIP。确认解压后有 EXE 和《使用说明.txt》，将该 Release 页面链接发给玩家即可。

操作页面和按键名称可参阅 [GitHub 官方 Release 指南](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository)。
