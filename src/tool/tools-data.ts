import type { ToolItem } from "./models";

export const tools: ToolItem[] = [
    { name: "飞行门户锁班", desc: "按员工、类型和日期录入锁班，查看处理结果。", entry: "http-lock-entry-helper", status: "done", homepageState: "beta" },
    { name: "飞行门户经历起落查询", desc: "按员工号和日期范围查询飞行经历、飞行时间和起落数。", entry: "http-flight-stats-helper", status: "done", homepageState: "beta" },
    { name: "飞行门户航班明细查询", desc: "按员工和自然月查询逐航班明细。", entry: "http-flight-detail-helper", status: "done", homepageState: "beta" },
    { name: "飞行门户飞行人员信息查询", desc: "查询人员基础信息、技术等级、运行资格和训练检查记录。", entry: "http-qualification-query-helper", status: "done", homepageState: "beta" },
    { name: "飞行门户训练安排查询", desc: "按训练类别查询已结束安排，支持区域范围汇总导出。", entry: "http-training-arrangement-helper", status: "done", homepageState: "paused" },
    { name: "OA已阅助手", desc: "扫描 OA 待办并按指定数量处理公文已阅。", entry: "http-oa-read-helper", status: "done", homepageState: "beta" },
    { name: "菊芳飞行员信息导出", desc: "按名单或全量导出飞行员信息。", entry: "http-caac-pilot-export-helper", status: "done", homepageState: "beta" },
    { name: "菊芳熟练检查", desc: "分页拉取熟练检查列表，支持全部／机长／副驾驶并导出 Excel。", entry: "http-caac-pc-check-helper", status: "done", homepageState: "beta" },
    { name: "菊芳机长年度", desc: "分页拉取机长年度航线检查列表并导出 Excel。", entry: "http-caac-line-check-helper", status: "done", homepageState: "beta" },
    { name: "SOC随机置位批量助手", desc: "导入申请表并逐条提交随机置位申请。", entry: "http-soc-positioning-helper", status: "done", homepageState: "beta" }
];
