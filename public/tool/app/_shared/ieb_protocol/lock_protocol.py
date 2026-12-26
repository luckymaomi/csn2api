from __future__ import annotations

import random
import time

from .base import IebContractError, IebSession
from .lock_metadata import normalize_text, parse_portal_metadata
from .lock_models import EmployeeIdentity, LockSubmission, LockTypeMetadata, PortalMetadata, SubmitResult
from .lock_results import (
    attribute_rows,
    parse_query_result,
    parse_quota_result,
    parse_submit_result,
    portal_date_only,
    query_form,
    same_query_identity,
    wait_query_form,
)
from .lock_submission import build_submit_form


ENTRY_PATH = "/newieb/nonproductionTask/showNonproductionTaskImportPage"
EMPLOYEE_PATH = "/newieb/nonproductionTask/vaildStaffNum"
QUOTA_PATH = "/newieb/nonproductionTask/showNonproductionHolidayRulesTips"
SUBMIT_PATH = "/newieb/nonproductionTask/showNonproductionTaskImportResultPage"
QUERY_PATH = "/newieb/nonproductionTask/showLockListPage"
# 人工「勾选 → 通过」所在页；待审批记录的可勾选 ID 只在这里稳定出现
WAIT_QUERY_PATH = "/newieb/nonproductionTask/showWaitLockListPage"
STATE_PATHS = {
    "approve": "/newieb/nonproductionTask/importNonproductionTaskLockListToSoc",
    "withdraw": "/newieb/nonproductionTask/deleteNonproductionTaskLock",
    "unlock": "/newieb/nonproductionTask/unlockNonproductionTaskLock",
    "reject": "/newieb/nonproductionTask/rejectNonproductionTaskLock",
}


def random_value() -> str:
    return f"{random.random():.16f}".rstrip("0")


class LockProtocol:
    """锁班动态元数据、人员校验、提交、查询和状态动作的生产协议。"""

    def __init__(self, session: IebSession) -> None:
        self.session = session
        self.metadata: PortalMetadata | None = None

    def request_metadata(self) -> tuple[object, PortalMetadata]:
        response = self.session.request(
            "GET", ENTRY_PATH, params={"random": random_value()},
            headers={"Accept": "text/html, */*; q=0.01"},
        )
        metadata = parse_portal_metadata(str(response.text or ""))
        self.metadata = metadata
        return response, metadata

    def load_metadata(self) -> tuple[PortalMetadata, dict[str, str]]:
        _response, metadata = self.request_metadata()
        _identity_response, identity = self.session.fetch_identity()
        return metadata, identity

    def check_session(self) -> None:
        self.request_metadata()

    def require_metadata(self) -> PortalMetadata:
        # 账号池只验门户登录，不自动带锁班类型；首次业务用时再拉录入页动态类型。
        if self.metadata is None:
            self.request_metadata()
        if self.metadata is None:
            raise IebContractError("尚未加载当前动态锁班类型")
        return self.metadata

    def validate_employee(self, employee_id: str) -> EmployeeIdentity:
        staff_number = normalize_text(employee_id)
        if not staff_number:
            raise ValueError("员工号不能为空")
        response = self.session.request(
            "POST", EMPLOYEE_PATH,
            data={"staffNum": staff_number, "operationType": "1", "random": random_value(), "flagType": "nonproductionTask"},
            headers={"Accept": "application/json, text/javascript, */*; q=0.01", "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"},
        )
        try:
            payload = response.json()
        except ValueError as error:
            raise IebContractError("员工校验响应不是有效 JSON") from error
        if not isinstance(payload, dict) or str(payload.get("permissionFlag", "")).lower() != "true":
            message = normalize_text(payload.get("errorMsg") or payload.get("msg")) if isinstance(payload, dict) else ""
            raise IebContractError(message or f"员工号 {staff_number} 未通过门户校验")
        name, department = normalize_text(payload.get("nameInfo")), normalize_text(payload.get("deptInfo"))
        if not name or not department:
            raise IebContractError("员工校验响应缺少姓名或部门")
        return EmployeeIdentity(staff_number, name, department)

    def request_quota(self, identity: EmployeeIdentity, item: LockTypeMetadata) -> tuple[object, list[str], list[dict[str, str]]]:
        response = self.session.request(
            "POST", QUOTA_PATH,
            data={"staffnum": identity.employee_id, "holidayType": item.code, "holidayTypeDesc": item.description, "random": random_value()},
            headers={"Accept": "text/html, */*; q=0.01", "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"},
        )
        headers, rows = parse_quota_result(str(response.text or ""))
        return response, headers, rows

    def submit_form(self, body: list[tuple[str, str]]) -> tuple[object, SubmitResult]:
        response = self.session.request(
            "POST", SUBMIT_PATH, data=body,
            headers={"Accept": "text/html, */*; q=0.01", "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"},
        )
        return response, parse_submit_result(str(response.text or ""))

    def submit(self, submission: LockSubmission, identity: EmployeeIdentity, item: LockTypeMetadata) -> tuple[object, SubmitResult]:
        return self.submit_form(build_submit_form(submission, identity, item, random_value))

    def attribute_result(
        self,
        result: SubmitResult,
        submission: LockSubmission,
        identity: EmployeeIdentity,
        *,
        conflicts: bool = False,
    ) -> tuple[list[dict[str, str]], str]:
        metadata = self.require_metadata()
        if conflicts:
            if not result.conflict_rows:
                return [], "门户没有返回冲突结果"
            return attribute_rows(result.conflict_rows, submission, identity, metadata, "冲突结果")
        if result.conflict_rows:
            return [], "门户返回冲突结果"
        if not result.result_rows:
            return [], "门户没有返回普通结果"
        return self.attribute_records(result.result_rows, submission, identity, "提交结果")

    def attribute_records(
        self,
        rows: list[dict[str, str]],
        submission: LockSubmission,
        identity: EmployeeIdentity,
        label: str,
    ) -> tuple[list[dict[str, str]], str]:
        return attribute_rows(rows, submission, identity, self.require_metadata(), label)

    def query_records(
        self,
        employee_id: str,
        status: str,
        *,
        start_dt: str = "",
        end_dt: str = "",
    ) -> list[dict[str, str]]:
        # 待审批可勾选 ID 只在「等待锁班」页稳定；普通查询页按状态 3 常查不到待审行
        if normalize_text(status) == "待审批":
            return self._query_wait_lock_records(employee_id)
        return self._query_lock_list_records(
            employee_id,
            status,
            start_dt=start_dt,
            end_dt=end_dt,
        )

    def _dedupe_rows(self, rows: list[dict[str, str]]) -> list[dict[str, str]]:
        unique: list[dict[str, str]] = []
        seen: set[str] = set()
        for row in rows:
            record_id = normalize_text(row.get("记录ID"))
            if record_id and record_id in seen:
                continue
            if record_id:
                seen.add(record_id)
            unique.append(row)
        return unique

    def _query_lock_list_records(
        self,
        employee_id: str,
        status: str,
        *,
        start_dt: str = "",
        end_dt: str = "",
    ) -> list[dict[str, str]]:
        first_form = query_form(
            employee_id,
            status,
            1,
            random_value(),
            start_dt=start_dt,
            end_dt=end_dt,
        )
        first = self.session.request("POST", QUERY_PATH, data=first_form, headers={"Accept": "text/html, */*; q=0.01"})
        rows, page_count = parse_query_result(str(first.text or ""))
        for page in range(2, page_count + 1):
            params = query_form(
                employee_id,
                status,
                page,
                random_value(),
                start_dt=start_dt,
                end_dt=end_dt,
            )
            params.pop("random", None)
            params["currentStr"] = str(int(time.time() * 1000))
            response = self.session.request("GET", QUERY_PATH, params=params, headers={"Accept": "text/html, */*; q=0.01"})
            page_rows, returned_pages = parse_query_result(str(response.text or ""))
            if returned_pages > page_count:
                raise IebContractError("锁班查询分页总数在遍历中发生变化")
            rows.extend(page_rows)
        return self._dedupe_rows(rows)

    def _query_wait_lock_records(self, employee_id: str) -> list[dict[str, str]]:
        """读取人工通过页全部待审批行，再按员工号本地过滤。"""
        target = normalize_text(employee_id)
        if not target:
            raise IebContractError("待审批查询缺少员工号")
        first_form = wait_query_form(1, random_value())
        first = self.session.request(
            "POST",
            WAIT_QUERY_PATH,
            data=first_form,
            headers={"Accept": "text/html, */*; q=0.01"},
        )
        rows, page_count = parse_query_result(str(first.text or ""))
        for page in range(2, page_count + 1):
            params = wait_query_form(page, random_value())
            params.pop("random", None)
            params["currentStr"] = str(int(time.time() * 1000))
            response = self.session.request(
                "GET",
                WAIT_QUERY_PATH,
                params=params,
                headers={"Accept": "text/html, */*; q=0.01"},
            )
            page_rows, returned_pages = parse_query_result(str(response.text or ""))
            if returned_pages > page_count:
                raise IebContractError("待审批通过页分页总数在遍历中发生变化")
            rows.extend(page_rows)
        filtered = [row for row in self._dedupe_rows(rows) if normalize_text(row.get("员工号")) == target]
        return filtered

    def perform_state_action(self, action: str, rows: list[dict[str, str]], reason: str) -> str:
        if action not in STATE_PATHS or not rows:
            raise IebContractError("状态动作或目标记录无效")
        ids = [normalize_text(row.get("记录ID")) for row in rows]
        if any(not record_id for record_id in ids):
            raise IebContractError("目标记录缺少记录 ID")
        employee_id = normalize_text(rows[0].get("员工号"))
        if not employee_id or any(normalize_text(row.get("员工号")) != employee_id for row in rows):
            raise IebContractError("状态动作目标必须属于同一员工")
        data = [("ids", record_id) for record_id in ids]
        data.append(("approveRemark", reason))
        if action == "approve":
            # 与浏览器勾选通过一致：只带 ids / approveRemark / random
            data.append(("random", random_value()))
        else:
            data.extend(query_form(employee_id, "", 1, random_value()).items())
        response = self.session.request("POST", STATE_PATHS[action], data=data, headers={"Accept": "application/json, text/javascript, */*; q=0.01"})
        try:
            payload = response.json()
        except ValueError as error:
            raise IebContractError("状态动作响应不是有效 JSON") from error
        if not isinstance(payload, dict) or str(payload.get("success", "")).lower() != "true":
            message = normalize_text(payload.get("errorMsg")) if isinstance(payload, dict) else ""
            raise IebContractError(message or "门户状态动作失败")
        return normalize_text(payload.get("successMsg")) or "门户状态动作成功"

    @staticmethod
    def _row_date_bounds(rows: list[dict[str, str]]) -> tuple[str, str]:
        dates = []
        for row in rows:
            for key in ("开始日期", "开始时间", "结束日期", "结束时间"):
                value = portal_date_only(row.get(key))
                if value:
                    dates.append(value)
        if not dates:
            return "", ""
        return min(dates), max(dates)

    def approve_records(self, rows: list[dict[str, str]], reason: str) -> str:
        message = self.perform_state_action("approve", rows, reason)
        employee_id = normalize_text(rows[0].get("员工号"))
        start_dt, end_dt = self._row_date_bounds(rows)
        # 未来日期的已锁记录，不带起止日查询时常不在默认结果里
        locked = self.query_records(employee_id, "已锁", start_dt=start_dt, end_dt=end_dt)
        pending = self.query_records(employee_id, "待审批")
        if any(not any(same_query_identity(candidate, row) for candidate in locked) for row in rows):
            raise IebContractError("门户提示通过成功，但目标未在已锁列表中精确找到")
        if any(any(same_query_identity(candidate, row) for candidate in pending) for row in rows):
            raise IebContractError("通过后目标仍出现在待审批列表")
        return message
