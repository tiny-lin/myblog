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
- `ops/receive.py` 是服务器接收程序的源码。它由管理员独立安装，推送仓库不会修改服务器上的接收程序。变更传输格式时，应先在服务器上部署兼容版本。
