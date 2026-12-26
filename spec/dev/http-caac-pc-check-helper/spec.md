# 菊芳熟练检查开发规格

## 产品边界

`http-caac-pc-check-helper` 是独立本地 Python APP，只读访问菊芳熟练检查列表接口。凭据只存在当前 Python 进程内存，结果写入 APP 本地 `results/<runId>/`。与飞行员信息导出、机长年度共用 `caac_protocol` 与菊芳账号池会话，业务范围彼此独立。

命名：对外展示与操作文案统一写「菊芳」。口语「局方」、历史叫法「CAAC」、catalog 技术 id `caac-fsop`、协议包 `caac_protocol`、以及域名 `fsop.caac.gov.cn` 均指向同一入口。

## 接口契约

- `POST /yzzzm/check/pc/list`：表单含 `checkType`（`PC-PIC` 或 `PC-CP`）、可选姓名／状态，以及 `page`、`rows`、`sort=CHECK_DATE`、`order=desc`。
- 机长页 Referer：`/yzzzm/check/page/121jzsljc`；副驾驶页 Referer：`/yzzzm/check/page/fjs`。
- 响应为 `{total, rows}`；分页按 `total` 与实际行数动态收敛。空页、批次内 total 变化属于响应契约错误。

## 拉取范围

页面用两个复选框选定检查侧；前后端仍用 `mode=all|pic|cp`：

- 机长与副驾驶都勾 → `all`：先拉 `PC-PIC`，再拉 `PC-CP`，结果表「检查侧」区分。
- 只勾机长 → `pic`：只拉 `PC-PIC`。
- 只勾副驾驶 → `cp`：只拉 `PC-CP`。
- 两个都取消时前端恢复为都勾（全部）。

## 执行与保存

列表按页串行。用户停止后不再发起新的分页请求；已展开写入的行保留检查点 Excel。

Excel 只有「熟练检查」一个 Sheet。固定中文列，含检查日期、基准月、状态、检查结果、人表熟练检查应对齐日等。每 50 行或首行写入时原子保存检查点。

「人表熟练检查应对齐日」由下次检查基准月取该月 1 日后再加一个月月末。

## 本地 API

- `GET /api/status`：返回会话、保活、模式、进度、下载状态和结果表版本。
- `GET /api/results?offset=<n>&limit=<n>`：分页返回与 Excel 同源列和行，`limit` 最大 200。
- `GET /api/download`：下载当前检查点或最终 Excel。
- `POST /api/session/verify`：验证凭据并启动列表接口保活。
- `POST /api/run`：按 `mode=all|pic|cp` 启动批次。
- `POST /api/stop`：停止派发后续请求。
- `POST /api/reset`：重置任务，保留已验证会话摘要。

## 页面行为

页面加载 Bootstrap、公共主题和页面布局 CSS。登录区提供凭据验证、当前页凭据复制和圆形保活倒计时。拉取区提供全部／机长／副驾驶分段控件。状态区显示进度及总数、完成、成功、失败；结果表消费 `/api/results`，表头和首列固定，单元格超过 100 个字符时页面截断显示。
