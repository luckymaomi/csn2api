# 清理清单：start_all 唯一入口（修订）

## 主人口径（白话）

1. 以后只用 `python start_all.py` 一次拉起全家桶。
2. 不再给别人发「单个工具 zip」，也不再「解压后再单独 start」。
3. 账号池是唯一会话底座：API 文档和工作台都用同一份凭据、同一条心跳。
4. 不要假槽位、不要空操作兼容层、不要「先留个 IdleKeepAlive 以后再删」。本地旧心跳零件能删就删干净。

已提交的探活注册表／账号池「本次获取到」能力不在本清单回退范围（提交 `8e43967`）。

---

## 目标架构（收完后长什么样）

```
账号池 / api-docs 适配器
  └── SessionKeepAlive（唯一真心跳）
        └── keepalive_probes（探谁、带什么参数、摘要写成啥）

start_all 共享挂载
  └── 把工作台 client.keepalive = KeepAliveView（只读窗口，不发探活、不 start 环）

工作台页面
  └── 只读 session.keepAlive 画倒计时（_shared/session_keepalive.mjs）
```

没有：

1. 各工作台自己的 `session_keepalive.py`
2. portal_client 里 `SessionKeepAlive(...)` 构造
3. manager 里「验证成功后再 start 本地保活环」
4. 构建产物里的单工具 `dist/exports/*.zip`
5. 页面上的「下载独立应用」

---

## 设计原则（避免再搞冗余）

1. **唯一真心跳**：只活在 api-docs 各系统 adapter 上。
2. **工作台不养心跳**：不创建、不 start、不 stop 本地环；最多持有共享挂上来的 `KeepAliveView`。
3. **未挂载时 keepalive 就是没有**：`None` 或属性不存在都行；快照里 `keepAlive` 给空状态即可。禁止再造「假心跳对象」去骗接口。
4. **共享挂载要改硬**：`shared_sessions` 挂载时**一律**写入 `KeepAliveView`，不要依赖「client 上事先得有个 keepalive 字段才替换」。
5. **过期仍可上报**：工作台若发现业务报会话失效，可调 `KeepAliveView.mark_expired()` → 打到共享真心跳；这不是本地环，是通知。

---

## 分步清单（严格按序；改完一类勾一类）

### 0. 计划与范围

- [x] 0.1 写明：不搞 IdleKeepAlive／假槽位
- [x] 0.2 范围：工作台本地心跳壳 + 单工具 zip 分发面 + 文档／测试口径
- [ ] 0.3 本清理单独 commit；push 等主人点头

### 1. 共享挂载改硬（先改底座，再拆工作台）

- [x] 1.1 `shared_sessions._attach_system`：无论 client 原先有没有 `keepalive`，都 `setattr(client, "keepalive", KeepAliveView(共享心跳))`
- [x] 1.2 `_capture_client_state`／恢复逻辑：仍能在 detach 时清掉或还原该属性，避免残留
- [x] 1.3 `KeepAliveView.status` 继续原样代理共享 `status`（含 `lastProbeSummary`）
- [x] 1.4 View 已收成只保留 `status`／`mark_expired`；工作台侧不再调用 start／stop／record_success

### 2. 工作台 manager：删掉「本地起环」

对每个带会话的工作台 manager（飞行经历、航班明细、锁班、资质、培训、OA、SOC、菊芳导出等）：

- [x] 2.1 删除 `_start_keepalive` 方法，以及所有调用点（验证成功后、复用会话后等）
- [x] 2.2 删除 `_stop_keepalive` 里对「本地环 stop」的依赖；清除凭据时若存在 `keepalive` 且是 View，**不要** `stop` 共享环（避免一个工作台 clear 误停全家心跳）。清除应走共享 `clear`／账号池清除；工作台本地 `clear_credentials` 在共享模式下已被换成共享回调
- [x] 2.3 `snapshot`：经 `keepalive_status_for`；未挂载时返回固定空结构（含 `lastProbeSummary`）
- [x] 2.4 删除对 `random_keepalive_interval` 的 import／构造参数（manager 不再给 client 传间隔工厂）
- [x] 2.5 `_handle_keepalive_expired`：无调用方则已删；失效通知共享用 `mark_expired`

### 3. 工作台 portal_client：删掉本地心跳构造

- [x] 3.1 构造函数里删除 `self.keepalive = SessionKeepAlive(...)`
- [x] 3.2 删除 `from .session_keepalive import ...`
- [x] 3.3 删除构造参数 `keepalive_interval_factory`（及仅为此存在的参数传递）
- [x] 3.4 不保留 `self.keepalive = None` 的「仪式」——共享挂载会 setattr；未挂载时用 `getattr(client, "keepalive", None)` 即可
- [x] 3.5 `check_session` 若仍给业务用（手动探测），可保留；但不再被本地保活环定时调用

涉及客户端（按目录扫全）：

1. `http-flight-stats-helper/http_flight_stats/portal_client.py`
2. `http-flight-detail-helper/http_flight_detail/portal_client.py`
3. `http-lock-entry-helper/http_lock_entry/portal_client.py`
4. `http-qualification-query-helper/http_qualification_query/portal_client.py`
5. `http-training-arrangement-helper/http_training_arrangement/portal_client.py`
6. `http-oa-read-helper/http_oa_read/portal_client.py`
7. `http-soc-positioning-helper/soc_positioning/portal_client.py`
8. `http-caac-pilot-export-helper/caac_pilot_export/portal_client.py`

### 4. 删除旧 Python 文件（接线断干净后再删）

- [x] 4.1 删除 8 份 `**/session_keepalive.py`（上列各工具包内）
- [x] 4.2 全仓 `rg "session_keepalive"`：工作台 Python 侧零引用；只允许 api-docs 真心跳与前端 mjs 路径名

### 5. 前端倒计时：只留共享一份

- [x] 5.1 各工作台 server 静态映射：`/session_keepalive.mjs` → `tool/app/_shared/session_keepalive.mjs`
- [x] 5.2 删除各工作台 `web/session_keepalive.mjs` 重复文件
- [x] 5.3 `_shared/session_keepalive.mjs` 文案：「保活独立检查」改为「心跳…」（与账号池一致）
- [x] 5.4 app.mjs 仍 `import("./session_keepalive.mjs")` 即可（走 server 映射）

### 6. 取消单工具 zip 分发

- [x] 6.1 `scripts/build.mts`：不再调用 `generateStandaloneToolExports`；standalone 临时目录构建后删除
- [x] 6.2 `generateRuntimeDelivery` 只服务统一站点；构建结束清理 `dist/exports`
- [x] 6.3 `runtime-delivery.mts`：去掉「下载独立应用」按钮与 `exports/*.zip` 链接
- [x] 6.4 更新说明文档：
  - `spec/system/architecture.md`（独立 APP／解压 ZIP 行）
  - `spec/system/reconstruction.md`（单工具 zip 验证句）
  - 其他 README／spec 中「下载独立应用／解压 start.py」表述
- [x] 6.5 测试：`tests/python/test_start_all.py` 等断言 zip 存在的改为断言「不生成」或删除该用例段
- [x] 6.6 构建日志不再宣传 `N standalone exports`

### 7. KeepAliveView 收薄（可选，接线清完后）

- [x] 7.1 若全仓已无 `keepalive.start`／`stop`／`record_success` 调用：View 上删除这些空方法，只留 `status`／`mark_expired`
- [x] 7.2 若仍有误调用，优先删调用方，而不是留空方法「兼容」

### 8. 验证与提交

- [x] 8.1 全仓检索：`SessionKeepAlive` 仅出现在 `api-docs/.../session_keepalive.py`（及各系统 adapter 引用）
- [x] 8.2 全仓检索：工作台无 `random_keepalive_interval`（api-docs flight_portal common 可保留给共享 adapter）
- [x] 8.3 Python 相关测试通过；`npm run build` 通过；门户／菊芳／锁班实跑通过（OA／SOC 本轮未试）
- [ ] 8.4 本地理解验收：只 start_all → 账号池注入 → 工作台快照里 keepAlive.running 与账号池一致；无第二套探活线程
- [x] 8.5 更新本清单勾选状态
- [ ] 8.6 `git commit`（信息写清：remove workbench-local keepalive and standalone zip exports）
- [ ] 8.7 push：等主人下令

---

## 明确保留（不要误删）

1. `public/tool/app/api-docs/api_docs/systems/session_keepalive.py`
2. `caac_protocol`／`ieb_protocol`／`oa_protocol`／`soc_protocol` 的 `keepalive_probes.py`
3. `csn2api_runtime/shared_sessions.py` 里的共享挂载与 `KeepAliveView`
4. `public/tool/app/_shared/session_keepalive.mjs`（倒计时 UI）
5. `start_all.py`／网关／账号池／各工作台业务代码

---

## 白话验收（给主人看）

1. 只开 start_all，不需要任何单工具 zip。
2. 账号池注入后，工作台显示的心跳跟账号池是同一条。
3. 仓库里没有各工具自己的「保活发动机」文件。
4. 没有假的空心跳对象；没有挂载就是没有，挂载了就是只读窗口。
5. 构建不再产出给人下载的独立工具包。

---

## 执行记录

| 日期 | 动作 | 结果 |
|------|------|------|
| （开始前） | 修订计划：禁止 IdleKeepAlive | 本文 |
| 2026-12-26 | 拆工作台本地心跳、统一 `_shared` 倒计时、停单工具 ZIP、重建 dist | 代码改完；关键单元测通过；`npm run build` 通过且无 `dist/exports` |
| 2026-12-26 | 门户＋菊芳接口实跑；桂宇博(298838) 2027-02-01～10 地面休息批量锁班（含通过） | 14／14 通过；结果表在锁班工作台 `results/`；凭据已 scrub |
| | | |
