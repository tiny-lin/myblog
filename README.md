# myblog
我的博客

## 构建和发布

在 `source/_posts/` 中维护文章。请在文章头部填写 `date` 和 `updated`，使用北京时间。文章的固定链接包含发布日期，修改旧文章时保留原来的 `date`。

使用 Node.js 24 在干净的工作目录中构建。

```sh
npm ci --ignore-scripts --no-audit --no-fund
TZ=Asia/Shanghai npm run build
python3 ops/package.py
```

- 针对 `master` 的 Pull Request 只做构建和打包检查。
- 推送或合并到 `master` 后，[GitHub Actions](https://github.com/tiny-lin/myblog/actions/workflows/blog.yml) 自动发布到 [博客](https://www.tinylin.com/)。也可在工作流页面选择 `master` 手动触发。新提交已替代的旧构建会跳过发布。
- `production` 环境只允许 `master` 分支部署。部署任务只接收静态压缩包，不运行项目依赖。构建任务不使用生产 SSH 密钥。
- 服务器上的受限接收程序校验包内容后切换站点目录，检查主站首页和样式文件。检查失败会切回上一版。保留最近 5 个成功版本。
- 发现文章内容有误时，通过 `git revert` 撤销对应提交并推送到 `master`。若仅网络中断，可重跑最新提交的工作流。

## 部署配置

仓库根目录的 [deploy.yml](deploy.yml) 和构建产物一起打入 ZIP。服务器读取配置后只发布站点文件，配置不会出现在网站中。

- `target` 填写服务器允许的绝对路径。部署程序在同级目录保存版本，通过切换符号链接发布。不会覆盖已有的普通目录。
- `post_deploy` 按顺序列出服务器已批准的脚本名。博客必须包含 `blog-check`，它会比对域名返回的首页、样式和本次构建文件。脚本以项目账号在新版目录中执行，单个脚本限时 120 秒。失败时恢复旧链接，脚本对数据库等外部系统的操作需要自行处理。
- 服务器按 SSH 部署账号读取 `/etc/deploy/<账号>/policy.json`，仅执行同目录下的白名单脚本。仓库无法通过配置上传或执行任意命令。管理员单独安装 [接收程序](ops/receive.py) 到 `/usr/local/bin/deploy`，并维护 [博客策略](ops/policy.json) 和 [检查脚本](ops/blog-check.sh)。修改这些源码不会自动改变服务器权限。
- 新项目使用独立部署账号和受限 SSH 密钥，在服务器登记自己的目标目录和脚本。构建时将 `deploy.yml` 和产物放在 ZIP 根目录，沿用工作流中的 SSH 上传步骤，替换账号和项目密钥。服务器需要 Python 3 和 PyYAML。
