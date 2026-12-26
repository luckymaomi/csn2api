# 局域网统一运行开发规格

## 入口与发现

根目录 `start_all.py` 是全部前后端工具的局域网统一入口，默认监听 `0.0.0.0:4567`。它先执行生产构建，再读取由 `src/tool/tools-data.ts` 和 `scripts/protocol-cores.json` 生成的 `dist/runtime-tools.json`，动态启动当前登记的全部 HTTP 工作台和 API 文档；新增工具不维护第二份 Python 名单。

统一网关是唯一对局域网暴露的服务。每个工作台和 API 文档仍由自己的 `create_server()` 在 `127.0.0.1` 随机端口运行，保持独立 manager、executor、Session、protocol core 和业务状态。网关只剥离已登记路径前缀并代理 HTTP，不解释业务请求或响应。

路径合同：

```text
/                         临时跳转到规范首页 `/tool/`
/tool/                    首页及其相对静态资源基址
/apps/<entry>/            当前登记的独立工作台
/api-docs/                API 文档与本地调试器
/__runtime__/...          使用状态、接管、心跳和释放
```

## 提示型使用状态

所有客户端共享同一套子服务、任务状态和结果。同一业务系统的 API 文档与工作台共用 `start_all.py` 进程内的系统 adapter、protocol Session 和保活状态。网关不按 IP 隔离或拦截页面与 API。第一位进入运行入口的客户端 IP 取得提示型全局租约，同一 IP 可以跨工具使用；其他 IP 仍可访问和操作，并在注入状态条中看到当前使用者 IP 和“接管使用”。状态接口不得包含使用者业务身份、Cookie、结果、日志或下载内容。

owner 页面每 15 秒发送心跳。默认连续 3 分钟无活动且所有子服务均无任务运行时，下一位进入运行入口的访问者自动成为 owner；任务运行期间不因普通空闲超时换人。其他 IP 可以显式接管，接管只改变提示中的 owner，不停止正在运行的任务。显式“结束使用”只允许当前 owner 在无任务运行时执行，成功后返回工具首页。自动换人、接管和结束使用均不重启子服务，不清空 Cookie、任务状态或结果。

## Cookie 管理

`start_all.py` 创建一个进程内共享会话运行时。首页左侧「统一会话」按系统录入、验证、清除、复制、粘贴和导入/导出 Cookie。旧路径 `/session-manager/` 仅跳回 `/tool/`。凭据及协议 Session 只保存在该进程内存。各工作台顶栏显示所属系统登录状态，页面中的本地凭据面板在统一入口隐藏。

同一系统的 API 文档和全部已登记工作台绑定到该系统的同一个 protocol adapter 和协议 Session。API 文档及工作台不接受本地凭据写入请求，统一网关拦截旧验证、加载、清除路由。工作台不运行独立保活线程。adapter 执行系统唯一的只读保活请求，状态和倒计时由首页左侧统一会话展示。不同 systemId 的 Cookie、Session 和保活状态互相隔离。

共享会话替换或清除与对应系统任务互斥。系统任务运行时，管理页操作返回冲突并保留当前会话。会话失效由共享 adapter 清除，所有入口后续状态请求显示未验证。

统一 API `/__runtime__/credentials` 仅用于会话管理页的显式导入/导出；普通状态响应脱敏。API 文档和万能查询读取共享 executor 的同一脱敏状态。服务退出后内存凭据消失。

## 生命周期

共享运行时按职责拆分：`application.py` 发现并创建单 APP server，`single_app.py` 管理独立入口，`supervisor.py` 管理全部子服务与 busy 状态，`shared_sessions.py` 管理共享凭据生命周期及入口绑定，`lease.py` 管理租约，`gateway.py` 负责静态/前缀代理和运行时 API，`lan_assets.py` 提供注入状态条。系统 Cookie 规则、请求契约和 Excel 仍由各自协议 adapter、protocol core 与业务模块负责。

任一子服务启动失败时回滚已经启动的服务；网关绑定失败、Ctrl+C、显式关闭或异常收口时关闭全部 manager/executor、HTTP server 和线程。构建、测试和 agent 临时验证不得遗留监听端口。

统一入口连通性门禁读取 `runtime-tools.json`，遍历首页、API 文档和全部登记工作台，从各页面 HTML 动态发现本地样式、脚本和图片，并递归请求 ES module 依赖；任何资源非 `200`、内容为空或越出统一网关均视为失败。系统特有业务合同继续由各工具专属测试保护。

独立 ZIP 生命周期门禁同样读取 `runtime-tools.json`，逐个解压到临时目录并通过包内共享启动器启动。Windows 与 Linux 下均不得依赖解压目录具有固定深度；每个入口必须输出 loopback 地址、返回 HTML、响应中断、正常退出并释放端口。启动失败时测试报告完整子进程输出和退出码。
