from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from psycopg import sql

from openslides_backend.action.actions.meeting.mixins import MeetingCheckTimesMixin
from openslides_backend.shared.exceptions import ActionException
from openslides_backend.shared.filters import And, Filter, FilterOperator, Or
from openslides_backend.shared.schema import str_list_schema

from ....models.models import Committee, Meeting
from ....permissions.management_levels import OrganizationManagementLevel
from ...mixins.import_mixins import (
    BaseJsonUploadAction,
    ImportState,
    Lookup,
    ResultType,
)
from ...util.default_schema import DefaultSchema
from ...util.register import register_action
from .import_mixin import CommitteeImportMixin


@register_action("committee.json_upload")
class CommitteeJsonUpload(
    BaseJsonUploadAction, CommitteeImportMixin, MeetingCheckTimesMixin
):
    model = Committee()
    schema = DefaultSchema(Committee()).get_default_schema(
        additional_required_fields={
            "data": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        **model.get_properties("name", "description"),
                        **model.get_properties("name", "identity_key"),
                        "forward_to_committees": str_list_schema,
                        "organization_tags": str_list_schema,
                        "managers": str_list_schema,
                        **{
                            f"meeting_{field}": prop
                            for field, prop in Meeting()
                            .get_properties(
                                "name", "start_time", "end_time", "time_zone"
                            )
                            .items()
                        },
                        "meeting_admins": str_list_schema,
                        "meeting_template": {"type": "string"},
                        "parent": {"type": "string"},
                    },
                    "required": ["name"],
                    "additionalProperties": False,
                },
                "minItems": 1,
                "uniqueItems": False,
            },
        }
    )
    headers = [
        {"property": "name", "type": "string", "is_object": True},
        {"property": "description", "type": "string"},
        {"property": "identity_key", "type": "string"},
        {
            "property": "forward_to_committees",
            "type": "string",
            "is_object": True,
            "is_list": True,
        },
        {
            "property": "organization_tags",
            "type": "string",
            "is_object": True,
            "is_list": True,
        },
        {
            "property": "managers",
            "type": "string",
            "is_object": True,
            "is_list": True,
        },
        {"property": "meeting_name", "type": "string"},
        {"property": "meeting_start_time", "type": "date"},
        {"property": "meeting_end_time", "type": "date"},
        {"property": "meeting_time_zone", "type": "string", "is_object": True},
        {
            "property": "meeting_admins",
            "type": "string",
            "is_object": True,
            "is_list": True,
        },
        {"property": "meeting_template", "type": "string", "is_object": True},
        {"property": "parent", "type": "string", "is_object": True},
    ]
    import_name = "committee"
    timezone_field_name = "meeting_time_zone"

    permission = OrganizationManagementLevel.CAN_MANAGE_ORGANIZATION
    skip_archived_meeting_check = True

    def update_instance(self, instance: dict[str, Any]) -> dict[str, Any]:
        data = instance.pop("data")
        self.setup_lookups(data)
        self.names = {entry["name"] for entry in data}
        self.related_instances_created: dict[str, set[str]] = {}
        self.rows = [self.validate_entry(entry) for entry in data]

        # check meeting_template afterwards to ensure each committee has an id
        self.check_meetings()
        self.check_parents_for_circles(self.rows)

        self.generate_statistics()
        return {}

    def validate_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        messages: list[str] = []
        row_state = ImportState.DONE

        # committee state handling
        result = self.committee_lookup.check_duplicate(entry["name"])
        if result == ResultType.FOUND_ID:
            id = self.committee_lookup.get_field_by_name(entry["name"], "id")
            entry["name"] = {
                "value": entry["name"],
                "info": ImportState.DONE,
                "id": id,
            }
            entry["id"] = id
        elif result == ResultType.NOT_FOUND:
            row_state = ImportState.NEW
            entry["name"] = {"value": entry["name"], "info": ImportState.NEW}
        elif result == ResultType.FOUND_MORE_IDS:
            row_state = ImportState.ERROR
            entry["name"] = {
                "value": entry["name"],
                "info": ImportState.ERROR,
            }
            messages.append("Error: Found multiple committees with the same name.")

        if parent := entry.get("parent"):
            result = self.committee_lookup.check_duplicate(parent)
            if result == ResultType.FOUND_ID:
                parent_id = self.committee_lookup.get_field_by_name(parent, "id")
                entry["parent"] = {
                    "value": parent,
                    "info": ImportState.DONE,
                    "id": parent_id,
                }
            elif result == ResultType.NOT_FOUND:
                if parent in self.names:
                    entry["parent"] = {"value": parent, "info": ImportState.NEW}
                else:
                    entry["parent"] = {
                        "value": "",
                        "info": ImportState.WARNING,
                    }
                    messages.append(
                        f"Could not identify parent: Name '{parent}' not found, the field will therefore be ignored."
                    )
            elif result == ResultType.FOUND_MORE_IDS:
                entry["parent"] = {
                    "value": "",
                    "info": ImportState.WARNING,
                }
                messages.append(
                    f"Could not identify parent: Name '{parent}' found multiple times, the field will therefore be ignored."
                )

        if not entry.get("meeting_name"):
            if any(
                entry.get(field)
                for field in (
                    "meeting_start_time",
                    "meeting_end_time",
                    "meeting_time_zone",
                    "meeting_admins",
                    "meeting_template",
                )
            ):
                messages.append("No meeting will be created without meeting_name")
        else:
            if tz := entry.get("meeting_time_zone"):
                valid = self.datastore.execute_custom_select(
                    sql.SQL("is_timezone(%s) AS valid"), False, [tz]
                )[0].get("valid")
                if not valid:
                    row_state = ImportState.ERROR
                    entry["meeting_time_zone"] = {
                        "value": tz,
                        "info": ImportState.ERROR,
                    }
                    messages.append(
                        f"Error: Invalid timezone format: '{tz}' (expected valid timezone name)"
                    )
                else:
                    entry["meeting_time_zone"] = {
                        "value": tz,
                        "info": ImportState.DONE,
                    }
            elif entry.get("meeting_start_time") or entry.get("meeting_end_time"):
                entry["meeting_time_zone"] = {
                    "info": ImportState.WARNING,
                    "value": None,
                }
                zone = self.get_time_zone()
                messages.append(
                    f"Since no timezone was given, the dates will be interpreted as being in the '{zone}' zone."
                )
            self.validate_with_lookup(
                entry, "meeting_admins", self.username_lookup, messages
            )
            try:
                self.check_start_and_end_time(
                    {
                        field: entry[meeting_field]
                        for field in ("start_time", "end_time")
                        if (meeting_field := f"meeting_{field}") in entry
                    },
                    {},
                )
            except ActionException as e:
                messages.append("Error: " + e.message)
                row_state = ImportState.ERROR

        self.validate_with_lookup(entry, "managers", self.username_lookup, messages)
        self.validate_with_lookup(
            entry, "forward_to_committees", self.committee_lookup, messages
        )
        self.validate_with_lookup(
            entry,
            "organization_tags",
            self.organization_tag_lookup,
            messages,
            create=True,
        )
        return {"state": row_state, "messages": messages, "data": entry}

    def check_meetings(self) -> None:
        # search for relevant meetings in datastore
        filters: list[Filter] = []
        for row in self.rows:
            entry = row["data"]
            if (committee_id := entry["name"].get("id")) and (
                meeting_name := entry.get("meeting_name")
            ):
                # find meeting duplicates by name and time
                parts = [
                    FilterOperator("committee_id", "=", committee_id),
                    FilterOperator("name", "=", meeting_name),
                ]
                zone = self.get_time_zone_info(entry)
                for field in ("start_time", "end_time"):
                    if time := entry.get(f"meeting_{field}"):
                        start_of_day = datetime.fromtimestamp(time, zone)
                        start_of_day.replace(hour=0, minute=0, second=0, microsecond=0)
                        end_of_day = start_of_day + timedelta(days=1)
                        parts.extend(
                            (
                                FilterOperator(field, ">=", start_of_day),
                                FilterOperator(field, "<", end_of_day),
                            )
                        )
                    else:
                        parts.append(FilterOperator(field, "=", None))
                filters.append(And(*parts))
                # find template meetings
                if template_name := entry.get("meeting_template"):
                    filters.append(
                        And(
                            FilterOperator("name", "=", template_name),
                            FilterOperator("committee_id", "=", committee_id),
                        )
                    )
        results = (
            self.datastore.filter(
                "meeting",
                Or(*filters),
                ["id", "name", "committee_id", "start_time", "end_time"],
                lock_result=False,
                use_changed_models=False,
            )
            if len(filters)
            else {}
        )
        meeting_map = defaultdict(list)
        for meeting in results.values():
            meeting_map[(meeting["name"], meeting["committee_id"])].append(meeting)

        for row in self.rows:
            entry = row["data"]
            # check for duplicate meeting
            if (committee_id := entry["name"].get("id")) and (
                meeting_name := entry.get("meeting_name")
            ):
                meetings = meeting_map[(meeting_name, committee_id)]
                for meeting in meetings:
                    if all(
                        self.is_same_day(
                            datetime.fromtimestamp(
                                entry.get(f"meeting_{field}"), timezone.utc
                            ),
                            meeting.get(field),
                        )
                        for field in ("start_time", "end_time")
                    ):
                        row["messages"].append(
                            "Error: A meeting with this name and dates already exists."
                        )
                        row["state"] = ImportState.ERROR
                        break

            # check template meeting
            if template := entry.pop("meeting_template", None):
                entry["meeting_template"] = {
                    "value": template,
                    "info": ImportState.WARNING,
                }
                if not committee_id:
                    row["messages"].append(
                        "Template meetings can only be used for existing committees."
                    )
                elif not entry.get("meeting_name"):
                    pass  # message was already created in meeting_checks
                else:
                    meetings = meeting_map[(template, committee_id)]
                    if len(meetings) > 1:
                        row["messages"].append(
                            "Found multiple meetings with given template name, the meeting will be created without a template."
                        )
                    elif len(meetings) == 1:
                        entry["meeting_template"].update(
                            {
                                "id": meetings[0]["id"],
                                "info": ImportState.DONE,
                            }
                        )
                    else:
                        row["messages"].append(
                            f"The meeting template {template} was not found, the meeting will be created without a template."
                        )
            self.check_admin_groups_for_meeting(row)

    def is_same_day(self, dt_a: datetime | None, dt_b: datetime | None) -> bool:
        if dt_a is None or dt_b is None:
            return dt_a == dt_b
        return dt_a.date() == dt_b.date()

    def validate_with_lookup(
        self,
        entry: dict[str, Any],
        field: str,
        lookup: Lookup,
        messages: list[str],
        create: bool = False,
    ) -> None:
        names = entry.get(field, [])
        objects: list[dict[str, Any]] = []
        missing: list[str] = []
        duplicates: list[str] = []
        for name in names:
            obj = {"value": name, "info": ImportState.DONE}
            if (result := lookup.check_duplicate(name)) == ResultType.FOUND_ID:
                obj["id"] = lookup.get_field_by_name(name, "id")
            else:
                if result == ResultType.NOT_FOUND:
                    if lookup.name_to_ids[name][0]:
                        # the matched committee is currently being imported and therefore has no id
                        pass
                    elif create:
                        if name not in self.related_instances_created.get(field, {}):
                            obj["info"] = ImportState.NEW
                            self.related_instances_created.setdefault(field, set()).add(
                                name
                            )
                    else:
                        obj["info"] = ImportState.WARNING
                        missing.append(name)
                elif result == ResultType.FOUND_MORE_IDS:
                    duplicates.append(name)
            objects.append(obj)
        if missing:
            messages.append(
                f"Following values of {field} were not found: '{', '.join(missing)}'"
            )
        if duplicates:
            messages.append(
                f"Following values of {field} could not be uniquely matched: '{', '.join(duplicates)}'"
            )
        if names:
            entry[field] = objects

    def generate_statistics(self) -> None:
        super().generate_statistics()
        statistics_data = {
            "meetings_created": 0,
            "meetings_cloned": 0,
            "organization_tags_created": 0,
        }
        for row in self.rows:
            entry = row["data"]
            if not row["state"] == ImportState.ERROR:
                if entry.get("meeting_name"):
                    if (
                        entry.get("meeting_template")
                        and entry["meeting_template"]["info"] == ImportState.DONE
                    ):
                        statistics_data["meetings_cloned"] += 1
                    else:
                        statistics_data["meetings_created"] += 1
                for tag in entry.get("organization_tags", []):
                    if tag["info"] == ImportState.NEW:
                        statistics_data["organization_tags_created"] += 1
        self.statistics.extend(
            {"name": key, "value": value} for key, value in statistics_data.items()
        )

    def setup_lookups(self, data: list[dict[str, Any]]) -> None:
        committee_names: set[str] = set()
        committee_tuples: list[tuple[str | tuple[str, ...], dict[str, Any]]] = []
        usernames: set[str] = set()
        organization_tags: set[str] = set()
        other_committees: set[str] = set()

        for entry in data:
            committee_names.add(entry["name"])
            committee_tuples.append((entry["name"], entry))
            if forwards := entry.get("forward_to_committees"):
                other_committees.update(forwards)
            if parent := entry.get("parent"):
                other_committees.add(parent)
            if managers := entry.get("managers"):
                usernames.update(managers)
            if admins := entry.get("meeting_admins"):
                usernames.update(admins)
            if tags := entry.get("organization_tags"):
                organization_tags.update(tags)

        self.committee_lookup = Lookup(
            self.datastore,
            "committee",
            committee_tuples
            + [(name, {}) for name in other_committees if name not in committee_names],
        )
        self.username_lookup = Lookup(
            self.datastore, "user", [(name, {}) for name in usernames], field="username"
        )
        self.organization_tag_lookup = Lookup(
            self.datastore,
            "organization_tag",
            [(name, {}) for name in organization_tags],
        )
