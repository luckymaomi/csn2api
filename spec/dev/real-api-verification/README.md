# 真实接口验收

`scripts/real-api-verification.py` 是仓库内可重复的真实 HTTP 验收入口。它读取本地 Cookie 与验收参数，调用 API 文档使用的执行器，并通过各独立 APP 的 `127.0.0.1` HTTP 路由执行页面对应操作。每个 APP Case 会实际请求首页声明的 Bootstrap、共享主题、页面样式、前端脚本和标准保活模块，再检查前端绑定路由、真实后端路由和生产 protocol core；任一运行资源未挂载时在生产业务请求前失败。完成后关闭临时服务并清理临时结果。

复制 `cookies.template.md` 为被 Git 忽略的 `cookies.local.md`，填写验收参数以及需要执行的系统 Cookie。Cookie、真实身份、原始响应和业务结果不会写入仓库。

默认只执行 IEB 和菊芳的只读 Case。IEB 覆盖经历起落、单月航班明细和飞行人员信息；菊芳（技术参数 `--system caac`，与口语局方同义）覆盖飞行员列表与按姓名读取详情。锁班预检、OA 和更多单项 Case 需要显式选择。

```powershell
python -X utf8 scripts/real-api-verification.py --cookies-file spec/dev/real-api-verification/cookies.local.md
```

可按系统或入口单独执行，适合失效后只补跑相应 Case：

```powershell
python -X utf8 scripts/real-api-verification.py --cookies-file spec/dev/real-api-verification/cookies.local.md --system ieb --scope api
python -X utf8 scripts/real-api-verification.py --cookies-file spec/dev/real-api-verification/cookies.local.md --system ieb --scope app
python -X utf8 scripts/real-api-verification.py --cookies-file spec/dev/real-api-verification/cookies.local.md --system oa --scope both
python -X utf8 scripts/real-api-verification.py --cookies-file spec/dev/real-api-verification/cookies.local.md --system caac --scope both
python -X utf8 scripts/real-api-verification.py --cookies-file spec/dev/real-api-verification/cookies.local.md --system all
```

每个业务模块可单独执行；`--case` 可重复填写：

```powershell
python -X utf8 scripts/real-api-verification.py --cookies-file spec/dev/real-api-verification/cookies.local.md --system ieb --scope both --case flight-detail
python -X utf8 scripts/real-api-verification.py --cookies-file spec/dev/real-api-verification/cookies.local.md --system ieb --scope both --case flight-stats
python -X utf8 scripts/real-api-verification.py --cookies-file spec/dev/real-api-verification/cookies.local.md --system ieb --scope both --case personnel-info
python -X utf8 scripts/real-api-verification.py --cookies-file spec/dev/real-api-verification/cookies.local.md --system ieb --scope app --case lock-entry
```

锁班 Case 默认只检查页面、登录状态、动态类型和待提交数据，不创建锁班。真实提交和通过需要单独选择 IEB API Case，并提供精确确认串；执行时会先提交待审批记录，再通过并回查状态。脚本不会自动撤销锁班：

```powershell
python -X utf8 scripts/real-api-verification.py `
  --cookies-file spec/dev/real-api-verification/cookies.local.md `
  --system ieb --scope api --case lock-entry `
  --allow-write `
  --lock-confirmation '<员工号>|<类型>|<开始日期>|<结束日期>|<备注>'
```

锁班确认串必须与本地验收参数逐项完全一致。OA 已阅另有独立写额度，只有指定 `--system oa --scope api --case oa-read --allow-write --oa-read-count 1` 才会执行一条。

脚本在会话失效、登录重定向、响应契约变化导致无法归属或业务结果不明确时停止该系统后续请求；普通单项失败会记录并继续其他 Case。SOC 不包含在此入口中。

代码按职责组织：

- `real_verification/common.py`：凭据段落、验收参数、脱敏与结果摘要。
- `real_verification/runner.py`：系统和入口编排、停止边界、写额度与汇总。
- `real_verification/app_http.py`：独立 APP loopback 服务、前端路由检查与状态轮询。
- `real_verification/ieb/`：飞行经历、人员信息和锁班分别维护。
- `real_verification/oa_cases.py`、`caac_cases.py`：各系统 API/APP 真实 Case。
