"""Core Inspection actions for an inspection company's site."""

from datetime import date
from pathlib import Path
from urllib.parse import quote

from autohive_integrations_sdk import ActionError, ActionHandler, ExecutionContext

from core_api import CoreInspectionIntegration as Integration
from core_api import Fields, Result, certificate, records

core_inspection = Integration.load(Path(__file__).with_name("config.json"))


@core_inspection.action("list_clients")
class ListClients(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        params = {"modifiedDt": inputs.get("modified_since")}
        return await records(context, "/Clients", many=True, params=params)


@core_inspection.action("get_client")
class GetClient(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/Clients/{quote(inputs['client_id'], safe='')}")


@core_inspection.action("get_client_location")
class GetClientLocation(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/ClientLocations/{quote(inputs['client_location_id'], safe='')}")


@core_inspection.action("list_equipment")
class ListEquipment(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        if not inputs.get("location_id") and not inputs.get("modified_since"):
            return ActionError(message="Supply location_id, modified_since or both to list equipment.")
        page = int(inputs.get("page", 1))
        params = {"locationId": inputs.get("location_id"), "modifiedDt": inputs.get("modified_since"), "pageNo": page}
        return await records(context, "/Equipment", many=True, params=params, page=page)


@core_inspection.action("get_equipment")
class GetEquipment(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/Equipment/{quote(inputs['equipment_id'], safe='')}")


@core_inspection.action("find_equipment_by_barcode")
class FindEquipmentByBarcode(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/Equipment/search/barcode/{quote(inputs['barcode'], safe='')}")


@core_inspection.action("count_equipment_by_location")
class CountEquipmentByLocation(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, "/Equipment/counts/byClientLocation", many=True)


@core_inspection.action("list_equipment_types")
class ListEquipmentTypes(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        params = {"modifiedDt": inputs.get("modified_since")}
        return await records(context, "/EquipmentTypes", many=True, params=params)


@core_inspection.action("get_equipment_type")
class GetEquipmentType(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/EquipmentTypes/{int(inputs['equipment_type_id'])}")


@core_inspection.action("list_inspections")
class ListInspections(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        page = int(inputs.get("page", 1))
        params = {"modifiedDt": inputs["modified_since"], "pageNo": page}
        return await records(context, "/Inspections", many=True, params=params, page=page)


@core_inspection.action("get_inspection")
class GetInspection(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/Inspections/{quote(inputs['inspection_id'], safe='')}")


@core_inspection.action("list_jobs")
class ListJobs(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        page = int(inputs.get("page", 1))
        params = {
            "statusId": inputs["status_id"],
            "substatusId": inputs.get("substatus_id"),
            "techId": inputs.get("technician_id"),
            "dateApprovedFrom": inputs.get("approved_from"),
            "dateApprovedTo": inputs.get("approved_before"),
            "branchid": inputs.get("branch_id"),
            "dateFrom": inputs.get("start_from"),
            "dateTo": inputs.get("start_before"),
            "dateCompletedFrom": inputs.get("completed_from"),
            "dateCompletedTo": inputs.get("completed_before"),
            "modifiedDt": inputs.get("modified_since"),
            "pageNo": page,
        }
        return await records(context, "/Jobs", many=True, params=params, page=page)


@core_inspection.action("get_job")
class GetJob(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/Jobs/{quote(inputs['job_id'], safe='')}")


@core_inspection.action("list_job_inspections")
class ListJobInspections(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/Jobs/{inputs['job_id']}/inspections", many=True)


@core_inspection.action("list_job_parts")
class ListJobParts(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/Jobs/{inputs['job_id']}/parts", many=True)


@core_inspection.action("list_job_service_records")
class ListJobServiceRecords(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/Jobs/{inputs['job_id']}/servicerecords", many=True)


@core_inspection.action("list_branches")
class ListBranches(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        params = {"modifiedDt": inputs.get("modified_since")}
        return await records(context, "/Branches", many=True, params=params)


@core_inspection.action("get_branch")
class GetBranch(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/Branches/{quote(inputs['branch_id'], safe='')}")


@core_inspection.action("list_parts")
class ListParts(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        params = {"modifiedDt": inputs.get("modified_since")}
        return await records(context, "/Parts", many=True, params=params)


@core_inspection.action("get_part")
class GetPart(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/Parts/{quote(inputs['part_id'], safe='')}")


@core_inspection.action("list_users")
class ListUsers(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        params = {"ActiveOnly": inputs.get("active_only")}
        return await records(context, "/Users", many=True, params=params)


@core_inspection.action("get_user")
class GetUser(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/Users/{quote(inputs['user_id'], safe='')}")


@core_inspection.action("list_user_groups")
class ListUserGroups(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, "/UserGroups", many=True)


@core_inspection.action("list_service_records")
class ListServiceRecords(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        page = int(inputs.get("page", 1))
        params = {"modifiedDt": inputs["modified_since"], "pageNo": page}
        return await records(context, "/ServiceRecords", many=True, params=params, page=page)


@core_inspection.action("get_service_record")
class GetServiceRecord(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, f"/ServiceRecords/{quote(inputs['service_record_id'], safe='')}")


@core_inspection.action("list_job_statuses")
class ListJobStatuses(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, "/JobStatuses", many=True)


@core_inspection.action("list_inspection_intervals")
class ListInspectionIntervals(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        return await records(context, "/InspectionIntervals", many=True)


@core_inspection.action("run_report")
class RunReport(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        page = int(inputs.get("page", 1))
        size = inputs.get("page_size", 100)
        params = {
            "reportName": inputs["report_name"],
            "branchId": inputs.get("branch_id"),
            "month": inputs.get("month"),
            "year": inputs.get("year"),
            "pageNumber": page,
            "pageSize": size,
        }
        return await records(context, "/Reports", many=True, params=params, page=page, page_size=size)


@core_inspection.action("download_inspection_certificate")
class DownloadInspectionCertificate(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        inspection = inputs["inspection_id"]
        return await certificate(context, f"/Inspections/{inspection}/certificate", f"inspection-{inspection}.pdf")


@core_inspection.action("download_job_certificates")
class DownloadJobCertificates(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        job = inputs["job_id"]
        return await certificate(context, f"/Jobs/{job}/certificates", f"job-{job}.zip")


@core_inspection.action("download_certificates")
class DownloadCertificates(ActionHandler):
    async def execute(self, inputs: Fields, context: ExecutionContext) -> Result:
        start, end = inputs["from_date"], inputs["to_date"]
        try:
            if date.fromisoformat(start) > date.fromisoformat(end):
                return ActionError(message="The start date must be on or before the end date.")
        except ValueError:
            return ActionError(message="Use valid calendar dates.")
        return await certificate(
            context, "/Certificates", f"certificates-{start}-{end}.zip", {"from": start, "to": end}
        )
