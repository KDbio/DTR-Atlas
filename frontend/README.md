# DTR Atlas · React 前端

正式入口在 WSL 项目根目录执行 `bash start.sh`。D 盘的 ZIP 包附有经过校验的生产构建，教学演示可直接用 `.venv/bin/python deploy/pilot.py`。不依赖 CDN。

## 单独运行前端

在 WSL 的 x86-64 Linux 环境使用 Python 3、Node.js 和 npm。安装使用 package-lock.json 中的确切版本。新环境建议使用 Node.js 22 或更新版本。构建任务直接调用项目内的 Linux esbuild 可执行文件。

```bash
cd frontend
npm ci --ignore-scripts
npm test
npm run build
npm run preview
```

预览仅读取 docs/api-examples.json 的示例，使用本机随机端口，5 分钟自动关闭。正式联调时返回上一级执行 `bash start.sh`。当前机已经安装好依赖。修改源文件后，只需在 frontend 下重新执行 `npm run build`，再重启网站。

## 阅读代码

|入口|重点|
|---|---|
|[main.jsx](src/main.jsx)|createRoot、导航、会话、快照切换和异步统计|
|[Directory.jsx](src/Directory.jsx)|首页、受控表单、分类查询和分页|
|[Sequences.jsx](src/Sequences.jsx)|蛋白质目录、序列、Token、向量和下载|
|[Target.jsx](src/Target.jsx)|靶点详情、活性筛选、映射和 GO|
|[Downloads.jsx](src/Downloads.jsx)|对象选择、分类、预览与 CSV，旧请求失效处理|
|[Workspace.jsx](src/Workspace.jsx)|原生弹窗、登录、候选集合、操作日志|
|[shared.jsx](src/shared.jsx)|图标、列名、通用表格与分页|
|[api.js](src/api.js)|同源 JSON 请求与本页 CSV|
|[exportRules.mjs](src/exportRules.mjs)|下载参数与行数限制|
|[style.css](src/style.css)|桌面和手机样式|

正式数据通过 /api/v1 读取。React 负责展示及表单，Flask 在每个请求上检查权限。release 保存离线脚本、源码及脚本摘要、依赖许可证。dist 是本地生成的发布目录。没有编译器时，build.py 只允许使用摘要与当前源码一致的离线包。

## 课堂练习

在项目根目录打开 [React 练习](../learn/react_download_todo.jsx)。运行 `.venv/bin/python learn/check_react.py` 检查受控选择框、按钮与路径三项。正式页面在 [Downloads.jsx](src/Downloads.jsx)。浏览器回归脚本 [verify_react.py](../deploy/verify_react.py) 使用已导入快照 10 的正式环境。
