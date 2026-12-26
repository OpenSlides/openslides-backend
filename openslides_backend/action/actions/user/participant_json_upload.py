from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from openslides_backend.models.models import MeetingUser
from openslides_backend.services.database.commands import GetManyRequest
from openslides_backend.shared.exceptions import ActionException
from openslides_backend.shared.patterns import fqid_from_collection_and_id
from openslides_backend.shared.schema import required_id_schema, str_list_schema

from ...mixins.import_mixins import ImportState
from ...mixins.meeting_user_helper import get_meeting_user
from ...util.register import register_action
from ...util.typing import ActionData
from .base_json_upload import BaseUserJsonUpload
from .participant_common import ParticipantCommon


@register_action("participant.json_upload")
class ParticipantJsonUpload(BaseUserJsonUpload, ParticipantCommon):
    schema = BaseUserJsonUpload.get_schema(
        additional_required_fields={
            "meeting_id": required_id_schema,
        },
        additional_user_fields={
            **MeetingUser().get_properties(
                "number",
                "vote_weight",
                "comment",
                "locked_out",
            ),
            "is_present": {"type": "boolean"},
            "structure_level": str_list_schema,
            "groups": str_list_schema,
        },
    )
    headers = [
        header | {"is_object": True} for header in BaseUserJsonUpload.headers
    ] + [
        {
            "property": "structure_level",
            "type": "string",
            "is_object": True,
            "is_list": True,
        },
        {"property": "number", "type": "string", "is_object": True},
        {"property": "vote_weight", "type": "decimal", "is_object": True},
        {"property": "comment", "type": "string", "is_object": True},
        {"property": "is_present", "type": "boolean", "is_object": True},
        {"property": "groups", "type": "string", "is_object": True, "is_list": True},
        {"property": "locked_out", "type": "boolean", "is_object": True},
    ]
    import_name = "participant"
    lookups: dict[str, dict[str, int]] = {}
    default_group: dict[str, Any] = {}
    missing_field_values: dict[str, set[str]]
    use_referenced_state: bool = True
    check_changes: bool = True
    property_to_equivalent: dict[str, tuple[str, str]] = {
        "title": ("user", "title"),
        "first_name": ("user", "first_name"),
        "last_name": ("user", "last_name"),
        "is_active": ("user", "is_active"),
        "is_physical_person": ("user", "is_physical_person"),
        "default_password": ("user", "default_password"),
        "email": ("user", "email"),
        "username": ("user", "username"),
        "pronoun": ("user", "pronoun"),
        "saml_id": ("user", "saml_id"),
        "member_number": ("user", "member_number"),
        "external": ("user", "external"),
        "gender": ("user", "gender_id"),
        "home_committee": ("user", "home_committee_id"),
        "is_present": ("user", "is_present_in_meeting_ids"),
        "structure_level": ("meeting_user", "structure_level_ids"),
        "number": ("meeting_user", "number"),
        "vote_weight": ("meeting_user", "vote_weight"),
        "comment": ("meeting_user", "comment"),
        "groups": ("meeting_user", "group_ids"),
        "locked_out": ("meeting_user", "locked_out"),
    }

    def prefetch(self, action_data: ActionData) -> None:
        self.meeting_id = next(iter(action_data)).get("meeting_id", 0)

    def update_instance(self, instance: dict[str, Any]) -> dict[str, Any]:
        self.missing_field_values = {}
        data = super().update_instance(instance)
        self.statistics.extend(
            [
                {
                    "name": "structure levels created",
                    "value": len(self.missing_field_values.get("structure_level", [])),
                },
                {
                    "name": "groups created",
                    "value": len(self.missing_field_values.get("groups", [])),
                },
            ]
        )
        self.check_meeting_admin_integrity(self.meeting_id, self.rows)
        return data

    def validate_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        entry["meeting_id"] = self.meeting_id
        results = super().validate_entry(entry)
        messages: list[str] = results["messages"]
        entry = results["data"]

        # validate groups
        found, group_objects = self.validate_with_lookup(
            entry, "groups", messages, True
        )
        if not found:
            if not self.default_group.get("name") or not self.default_group.get("id"):
                raise ActionException(
                    "No valid group given in import and no default_group for meeting defined!"
                )
            group_objects.append(
                {
                    "value": self.default_group["name"],
                    "info": ImportState.GENERATED,
                    "id": self.default_group["id"],
                }
            )

        # validate structure level
        if "structure_level" in entry:
            _, structure_level_objects = self.validate_with_lookup(
                entry, "structure_level", messages, True
            )
        else:
            structure_level_objects = []

        self.check_field_failures(
            entry,
            messages,
            "Account is added to the meeting, but changes to the following field(s) are not possible:",
        )

        # validate locking
        self.validate_locked_out_status(entry, messages, group_objects, results)

        if group_objects:
            entry["groups"] = group_objects
        if structure_level_objects:
            entry["structure_level"] = structure_level_objects
        if vote_weight := entry.get("vote_weight"):
            if (
                vote_weight["value"] == "0.000000"
                and vote_weight["info"] != ImportState.REMOVE
            ):
                entry["vote_weight"] = {
                    "value": vote_weight["value"],
                    "info": ImportState.ERROR,
                }
                messages.append("vote_weight must be bigger than or equal to 0.000001.")
                results["state"] = ImportState.ERROR

        return results

    def remove_helper_fields_from_entry_in_field_failure_check(
        self, entry: dict[str, Any]
    ) -> None:
        entry.pop("group_ids")
        entry.pop("structure_level_ids", None)
        entry.pop("meeting_id")

    def validate_with_lookup(
        self,
        entry: dict[str, Any],
        field: str,
        messages: list[str],
        create_when_not_found: bool = False,
    ) -> tuple[bool, list[dict[str, Any]]]:
        singular_field = field.rstrip("s")
        names = entry.pop(field, [])
        objects: list[dict[str, Any]] = []
        missing: list[str] = []
        found = False
        for name in names:
            if id_ := self.lookups[singular_field].get(name):
                objects.append({"value": name, "info": ImportState.DONE, "id": id_})
                found = True
            elif create_when_not_found:
                objects.append({"value": name, "info": ImportState.NEW})
                missing.append(name)
                if self.missing_field_values.get(field) is None:
                    self.missing_field_values[field] = {name}
                else:
                    self.missing_field_values[field].add(name)
                found = True
            else:
                objects.append({"value": name, "info": ImportState.WARNING})
                missing.append(name)
        if missing and not create_when_not_found:
            plural_field = singular_field.replace("_", " ") + "s"
            messages.append(
                f"Following {plural_field} were not found: '{', '.join(missing)}'"
            )
        entry[f"{singular_field}_ids"] = [
            group_id for group in objects if (group_id := group.get("id"))
        ]
        return (found, objects)

    def create_lookup(self, instances: Iterable[dict[str, Any]]) -> dict[str, int]:
        return {instance["name"]: instance["id"] for instance in instances}

    def setup_lookups(self, data: list[dict[str, Any]]) -> None:
        super().setup_lookups(data)
        meeting = self.datastore.get(
            fqid_from_collection_and_id("meeting", self.meeting_id),
            ["group_ids", "structure_level_ids"],
        )
        result = self.datastore.get_many(
            [
                GetManyRequest(
                    "group",
                    meeting.get("group_ids", []),
                    [
                        "name",
                        "id",
                        "default_group_for_meeting_id",
                        "anonymous_group_for_meeting_id",
                    ],
                ),
                GetManyRequest(
                    "structure_level",
                    meeting.get("structure_level_ids", []),
                    ["name", "id"],
                ),
            ]
        )
        result["group"] = {
            id_: group
            for id_, group in result["group"].items()
            if not group.get("anonymous_group_for_meeting_id")
        }
        for collection in ("group", "structure_level"):
            self.lookups[collection] = self.create_lookup(result[collection].values())
        for group in result["group"].values():
            if group.get("default_group_for_meeting_id"):
                self.default_group = {"name": group["name"], "id": group["id"]}
                break

    def get_row_state_for_update_row(self, id_: int) -> ImportState:
        meeting_user = get_meeting_user(self.datastore, self.meeting_id, id_, ["id"])
        return ImportState.DONE if meeting_user else ImportState.REFERENCED

    def get_model_data(self, id_: int) -> dict[str, Any]:
        model_fields = [
            equivalent[1]
            for header in self.headers
            if (equivalent := self.property_to_equivalent[header["property"]])[0]
            == self.model.collection
        ]
        meeting_user_fields = [
            eq
            for header in self.headers
            if (eq := self.property_to_equivalent[header["property"]][1])
            not in model_fields
        ]
        model = self.datastore.get(
            fqid_from_collection_and_id(self.model.collection, id_), model_fields
        )
        meeting_user = get_meeting_user(
            self.datastore, self.meeting_id, id_, meeting_user_fields
        )
        if meeting_user:
            model.update(meeting_user)
        return model

    def get_value_from_model_data(self, db_model: dict[str, Any], field: str) -> Any:
        if field == "is_present":
            return self.meeting_id in db_model.get("is_present_in_meeting_ids", [])
        return db_model.get(self.property_to_equivalent[field][1])

    def get_true_value_from_object(self, entry: dict[str, Any], field: str) -> Any:
        if field == "vote_weight":
            return Decimal(entry["value"])
        if field == self.property_to_equivalent[field][1]:
            return entry["value"]
        return super().get_true_value_from_object(entry, field)
