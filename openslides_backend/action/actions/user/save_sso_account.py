import re
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from types import UnionType
from typing import Any, cast

import fastjsonschema
from psycopg.sql import SQL

from openslides_backend.permissions.management_levels import OrganizationManagementLevel
from openslides_backend.services.database.commands import GetManyRequest
from openslides_backend.shared.patterns import fqid_from_collection_and_id
from openslides_backend.shared.typing import PartialModel
from openslides_backend.shared.util import ONE_ORGANIZATION_FQID

from ....models.fields import BooleanField
from ....models.models import User
from ....shared.exceptions import ActionException, BadCodingException
from ....shared.filters import And, FilterOperator
from ....shared.interfaces.event import Event
from ....shared.schema import schema_version
from ....shared.typing import Schema
from ....shared.util import json_schema_error_to_str
from ...mixins.meeting_user_helper import get_meeting_user
from ...mixins.send_email_mixin import EmailCheckMixin
from ...mixins.singular_action_mixin import SingularActionMixin
from ...util.action_type import ActionType
from ...util.register import register_action
from ...util.typing import ActionData, ActionResultElement
from ..gender.create import GenderCreate
from ..structure_level.create import StructureLevelCreateAction
from .create import UserCreate
from .update import UserUpdate
from .user_mixins import UsernameMixin

# external : internal
allowed_user_fields = {
    "saml_id": "saml_id",
    "title": "title",
    "first_name": "first_name",
    "last_name": "last_name",
    "email": "email",
    "gender": "gender_id",
    "pronoun": "pronoun",
    "is_active": "is_active",
    "is_physical_person": "is_physical_person",
    "member_number": "member_number",
}

allowed_meeting_user_fields = [
    "groups",
    "structure_levels",
    "number",
    "comment",
    "vote_weight",
    "present",
]

VOTE_WEIGHT_PATTERN = re.compile(r"^(\d\.|[1-9]\d*\.?)\d{0,6}$")


# TODO rename also in auth service
@register_action("user.save_sso_account", action_type=ActionType.STACK_INTERNAL)
class UserSaveSsoAccount(
    EmailCheckMixin,
    UsernameMixin,
    SingularActionMixin,
):
    """
    Internal action to save (create or update) a saml account.
    It should be called from the auth service.
    """

    user: dict[str, Any] = {}
    created_user_id = 0
    saml_attr_mapping: dict[str, str]
    check_email_field = "email"
    model = User()
    schema: Schema = {}
    skip_archived_meeting_check = True

    def validate_instance(self, instance: dict[str, Any]) -> None:
        if not self.organization.get("saml_enabled"):
            raise ActionException(
                "SingleSignOn is not enabled in OpenSlides configuration"
            )
        if not self.saml_attr_mapping or not isinstance(self.saml_attr_mapping, dict):
            raise ActionException(
                "SingleSignOn field attributes are not configured in OpenSlides"
            )
        self.schema = {
            "$schema": schema_version,
            "title": "create sso account schema",
            "type": "object",
            "properties": {
                payload_field: {
                    "oneOf": [
                        (type_def := self.model.get_field(model_field).get_schema()),
                        {
                            "type": "array",
                            "items": type_def,
                            "minItems": 1 if model_field == "saml_id" else 0,
                        },
                    ]
                }
                for model_field, payload_field in self.saml_attr_mapping.items()
                if model_field in allowed_user_fields.values()
            },
            "required": [self.saml_attr_mapping["saml_id"]],
            "additionalProperties": True,
        }
        self.schema["properties"].update(
            {
                "gender": {
                    "oneOf": [
                        {"type": ["string", "null"], "maxLength": 256},
                        {
                            "type": "array",
                            "items": {"type": ["string", "null"], "maxLength": 256},
                            "minItems": 0,
                        },
                    ]
                },
            }
        )
        try:
            fastjsonschema.validate(self.schema, instance)
        except fastjsonschema.JsonSchemaException as exception:
            raise ActionException(json_schema_error_to_str(exception))

    def validate_fields(self, instance: dict[str, Any]) -> dict[str, Any]:
        """
        Overriden as IDP sends arbitrary data that doesn't have to be cleaned.
        """
        return instance

    def unwrap_list(self, to_unwrap: list[Any] | Any) -> Any:
        return (
            to_unwrap[0]
            if isinstance((to_unwrap), list) and len(to_unwrap)
            else to_unwrap
        )

    def prefetch(self, action_data: ActionData) -> None:
        self.organization = self.datastore.get(
            ONE_ORGANIZATION_FQID,
            [
                "idm_identity_key",
                "idm_committee_management_key",
                "idm_organization_management_key",
                "saml_attr_mapping",
                "saml_enabled",
            ],
            lock_result=False,
            use_changed_models=False,
        )
        self.saml_attr_mapping: dict[str, Any] = self.organization.get(
            "saml_attr_mapping", dict()
        )
        if self.saml_attr_mapping:
            payload_field = self.saml_attr_mapping["saml_id"]
            if saml_id := self.unwrap_list(next(iter(action_data)).get(payload_field)):
                users = self.datastore.filter(
                    "user",
                    FilterOperator("saml_id", "=", saml_id),
                    [
                        "id",
                        "meeting_user_ids",
                        "is_present_in_meeting_ids",
                        "default_vote_weight",
                        "gender_id",
                        "committee_management_ids",
                        "organization_management_level",
                        *allowed_user_fields.values(),
                    ],
                )
                if len(users) == 1:
                    self.user = next(iter(users.values()))
                elif len(users) == 0:
                    self.user = {}
                else:
                    ActionException(
                        f"More than one existing user found in database with saml_id {saml_id}"
                    )

    def prepare_action_data(self, action_data: ActionData) -> ActionData:
        """Necessary to prevent id reservation in CreateAction's prepare_action_data"""
        return action_data

    def check_permissions(self, instance: dict[str, Any]) -> None:
        pass

    def create_events(self, instance: dict[str, Any]) -> Iterable[Event]:
        """
        delegated to execute_other_action
        """
        return []

    def create_action_result_element(
        self, instance: dict[str, Any]
    ) -> ActionResultElement | None:
        return {"user_id": instance["id"]}

    def set_defaults(self, instance: dict[str, Any]) -> dict[str, Any]:
        if "is_active" not in instance:
            instance["is_active"] = True
        if "is_physical_person" not in instance:
            instance["is_physical_person"] = True
        instance["can_change_own_password"] = False
        instance["username"] = self.generate_usernames([instance.get("saml_id", "")])[0]
        return instance

    def transform_to_base_instance(
        self, instance_old: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Transforms the payload fields into user model fields, removes the possible array-wrapped format.
        """
        instance: dict[str, Any] = dict()
        for model_field, payload_field in self.saml_attr_mapping.items():
            if (
                isinstance(payload_field, str)
                and payload_field in instance_old
                and model_field in allowed_user_fields
            ):
                payload_value = self.unwrap_list(instance_old[payload_field])
                if payload_value not in (None, []):
                    instance[model_field] = payload_value
        return instance

    def provision_base_user(self, instance: dict[str, Any]) -> dict[str, Any]:
        if gender := instance.pop("gender", None):
            gender_dict = self.datastore.filter(
                "gender",
                FilterOperator("name", "=", gender),
                ["id"],
                lock_result=False,
                use_changed_models=False,
            )
            gender_id = None
            if gender_dict:
                gender_id = next(iter(gender_dict.keys()))
            else:
                action_result = self.execute_other_action(
                    GenderCreate, [{"name": gender}]
                )
                if action_result and action_result[0]:
                    gender_id = action_result[0].get("id", 0)
            if gender_id:
                instance["gender_id"] = gender_id
            else:
                self.logger.warning(
                    f"save_sso_account could neither find nor create {gender}. Not handling gender."
                )
        # Empty string: remove gender_id
        elif gender == "":
            instance["gender_id"] = None

        if self.user:
            # User existed already.
            instance = {k: v for k, v in instance.items() if v != self.user.get(k)}
            instance["id"] = self.user["id"]

            if len(instance) > 1:
                # New orga level user data exists.
                self.execute_other_action(UserUpdate, [instance])
        else:
            # New User
            instance = self.set_defaults(instance)
            response = self.execute_other_action(UserCreate, [instance])
            if response and response[0]:
                self.created_user_id = cast(int, response[0].get("id"))
        return instance

    def set_committee_orga_level_permissions(
        self, base_instance: PartialModel, instance: dict[str, Any]
    ) -> PartialModel:
        allowed_orga_management = [
            OrganizationManagementLevel.CAN_MANAGE_ORGANIZATION,
            OrganizationManagementLevel.CAN_MANAGE_USERS,
        ]
        if orga_level := OrganizationManagementLevel(
            instance.get(self.organization.get("idm_organization_management_key", ""))
        ):
            if orga_level in allowed_orga_management:
                if not self.user or orga_level > OrganizationManagementLevel(
                    self.user.get("organization_management_level")
                ):
                    base_instance["organization_management_level"] = orga_level
            else:
                self.logger.debug(
                    f"Malformed organization management level {orga_level}."
                )

        committee_management_key = self.organization.get(
            "idm_committee_management_key", ""
        )
        if committee_management_list := instance.get(committee_management_key):
            if isinstance(committee_management_list, str):
                committee_management_list = committee_management_list.split(", ")
            to_manage_committees = self.datastore.filter(
                "committee",
                FilterOperator("identity_key", "in", committee_management_list),
                [],
                lock_result=False,
            )
            if not base_instance.get("committee_management_ids"):
                base_instance["committee_management_ids"] = []
            base_instance["committee_management_ids"] += sorted(
                set(to_manage_committees)
                - set(base_instance["committee_management_ids"])
            )
        return base_instance

    def match_committees(self, instance: dict[str, Any]) -> list[PartialModel]:
        """Matches all committees that the instances identity_attribute starts with."""
        identity_attribute = self.organization.get("idm_identity_key")
        if not identity_attribute:
            return []
        if not (identity_value := instance.get(identity_attribute)):
            raise ActionException(
                f"Data for identity management key {identity_attribute} not sent by IDP."
            )
        query = SQL(
            "id, meeting_ids FROM committee " "WHERE %s ILIKE identity_key || '%%'"
        )
        matched_committees = self.datastore.execute_custom_select(
            query, arguments=[identity_value]
        )
        return matched_committees

    def resolve_conditions(
        self, instance: dict[str, Any], idm_mappers: dict[int, PartialModel]
    ) -> tuple[list[PartialModel], set[str]]:
        """Returns the group external ids by which should be matched to the groups."""
        mappers = []
        group_ext_ids = set()
        conditions = self.datastore.get_all("idm_condition", [], lock_result=False)

        for idm_mapper in idm_mappers.values():
            # If a condition isn't True don't add the mappers; else do.
            # True if no condition.
            for condition_id in idm_mapper.get("condition_ids") or []:
                condition = conditions[condition_id]
                regex = re.compile(condition["regex"])
                idp_value = instance.get(condition["idm_field"], "")
                if not isinstance(idp_value, list):
                    idp_value = [idp_value]
                if not any(regex.search(str(entry)) for entry in idp_value):
                    break
            else:
                mappers.append(idm_mapper)
                group_ext_ids.update(idm_mapper["group_external_ids"])
        mappers = sorted(mappers, key=lambda x: x.get("weight") or 10000)
        return mappers, group_ext_ids

    def match_meetings(
        self,
        matched_committees: list[PartialModel],
        matched_mappers: list[PartialModel],
        to_match_groups: list[str],
    ) -> tuple[dict[int, list[PartialModel]], dict[int, list[int]]]:
        """
        Returns the groups matched per matched meeting plus the mapping ids per matched meeting.
        """
        # TODO make a join on committee and meeting? meeting and group ?? All ???
        to_match_meetings: set[int] = set()
        for committee in matched_committees:
            to_match_meetings.update(committee["meeting_ids"])
        meetings = self.datastore.filter(
            "meeting",
            And(
                FilterOperator("enable_idm_matching", "=", True),
                FilterOperator("id", "in", list(to_match_meetings)),
            ),
            ["group_ids"],
            lock_result=False,
            use_changed_models=False,
        )
        matched_groups = self.datastore.filter(
            "group",
            And(
                FilterOperator("external_id", "in", to_match_groups),
                FilterOperator("meeting_id", "in", list(meetings)),
            ),
            ["id", "meeting_id", "external_id", "default_group_for_meeting_id"],
            lock_result=False,
            use_changed_models=False,
        )
        groups_per_meeting = defaultdict(list)
        for group in matched_groups.values():
            groups_meeting_id = group["meeting_id"]
            groups_per_meeting[groups_meeting_id].append(group)
        mappings_per_meeting = defaultdict(list)
        for mapper in matched_mappers:
            for meeting_id, meetings_groups in groups_per_meeting.items():
                if any(
                    group["external_id"] in mapper["group_external_ids"]
                    for group in meetings_groups
                ):
                    mappings_per_meeting[meeting_id].extend(
                        mapper.get("mapping_ids", [])
                    )
        return groups_per_meeting, mappings_per_meeting

    def validate_mu_value(
        self, value: Any, meeting_user_field: str, instance: dict[str, Any]
    ) -> bool:
        """Returns True if valid, False otherwise."""
        ok = True
        log_value = ""
        allowed_types: UnionType | type[str] = str
        match meeting_user_field:
            case "number":
                allowed_types = str
            case "vote_weight":
                allowed_types = str | int
                try:
                    Decimal(value)
                except InvalidOperation:
                    ok = False
                    log_value = f"value {value}"
                # Result must be string and have maximum 6 digits after dot.
                if not (
                    isinstance(value, int)
                    or isinstance(value, str)
                    and VOTE_WEIGHT_PATTERN.match(value)
                ):
                    ok = False
                    saml_id = instance.get(self.saml_attr_mapping["saml_id"])
                    self.logger.debug(
                        f"The data '{value}' send for vote_weight of user '{saml_id}' must be invalid, eg. float or badly formatted string."
                    )
            case "structure_level_ids":
                allowed_types = str | list
            case "present":
                allowed_types = str | int | bool
                try:
                    BooleanField().validate(value)
                except ValueError:
                    ok = False
                    log_value = f"value {value}"
            case "comment":
                allowed_types = str
            case _:
                raise ActionException(
                    f"{meeting_user_field} is not a valid saml attribute for meeting mappers."
                )
        if not isinstance(value, allowed_types):
            ok = False
            log_value = f"type {type(value)}"
        if not ok:
            self.logger.error(
                f"Saml user with invalid {log_value} for {meeting_user_field} tried to log in."
            )
        return ok

    def handle_idm_mapping(
        self,
        idm_mapping: PartialModel,
        instance: dict[str, Any],
        mu_instance: PartialModel,
        mu_exists: bool,
    ) -> None:
        """Updates the passed meeting user instance with the data from the mapping and instance."""
        os_field = idm_mapping["os_field"]
        idm_value = instance.get(idm_mapping["idm_field"])
        default_value = idm_mapping.get("default_value")

        if (value := idm_value or default_value) and (
            idm_mapping.get("allow_update") or not mu_exists
        ):
            if not self.validate_mu_value(value, os_field, instance):
                return

            match os_field:
                case "structure_level_ids":
                    # Need to append to structure_level for same meeting.
                    # Will be converted to ids later.
                    if not mu_instance.get("structure_levels"):
                        mu_instance["structure_levels"] = set()
                    if isinstance(value, list):
                        mu_instance["structure_levels"].update(value)
                    elif isinstance(value, str):
                        mu_instance["structure_levels"].update(value.split(", "))
                case "number":
                    # No default settable
                    mu_instance[os_field] = idm_value
                case "vote_weight":
                    if idm_mapping.get("override_default") or not self.user.get(
                        "default_vote_weight"
                    ):
                        # Result must be string and have maximum 6 digits after dot.
                        if isinstance(value, int):
                            value = f"{value:f}"
                        elif isinstance(value, str):
                            whole, _, fractional = value.partition(".")
                            value = f"{whole}.{fractional:0<6}"
                        mu_instance[os_field] = value
                case "present":
                    value = (
                        default_value
                        if idm_value is None or idm_value == ""
                        else idm_value
                    )
                    mu_instance[os_field] = BooleanField().validate(value)
                case "comment":
                    # Want comments from all matching mappers.
                    if mu_instance.get(os_field):
                        mu_instance[os_field] = (
                            cast(str, mu_instance[os_field]) + " " + value
                        )
                    else:
                        mu_instance[os_field] = value
                case _:
                    raise BadCodingException(
                        f"No OpenSlides field {os_field} configured for idm mapping."
                    )

    def get_mapped_mu_data(
        self,
        instance: dict[str, Any],
        groups_per_meeting: dict[int, list[PartialModel]],
        mapping_ids_per_meeting: dict[int, list[int]],
    ) -> dict[int, dict[str, Any]]:
        """Creates and returns a dict of meeting user instances per meeting id. Also creates missing structure levels."""
        # TODO this can be optimized heavily
        mu_instances = {
            meeting_id: {
                "id": (
                    self.user["id"] if self.user else self.created_user_id
                ),  # used by UserUpdate
                "meeting_id": meeting_id,
                "group_ids": (
                    [groups[0]["id"]]
                    if len(groups) == 1
                    else [
                        group["id"]
                        for group in groups
                        if not group.get("default_group_for_meeting_id")
                    ]
                ),
            }
            for meeting_id, groups in groups_per_meeting.items()
        }
        mappings = self.datastore.get_many(
            [
                GetManyRequest(
                    "idm_mapping",
                    list(
                        {
                            id_
                            for elem in mapping_ids_per_meeting.values()
                            for id_ in elem
                        }
                    ),
                    [
                        "idm_field",
                        "os_field",
                        "default_value",
                        "override_default",
                        "allow_update",
                    ],
                )
            ],
            lock_result=False,
        )["idm_mapping"]
        for meeting_id, mapping_ids in mapping_ids_per_meeting.items():
            mu_instance: dict[str, Any] = mu_instances[meeting_id]
            if self.user and (
                mu_in_db := get_meeting_user(
                    self.datastore,
                    meeting_id,
                    self.user["id"],
                    ["group_ids", "structure_level_ids"],
                )
            ):
                mu_exists = True
                mu_instance["structure_level_ids"] = (
                    mu_in_db.get("structure_level_ids") or []
                )
                if (db_group_ids := set(mu_in_db["group_ids"])) - (
                    instance_group_ids := set(mu_instance["group_ids"])
                ):
                    default_group_id = self.datastore.get(
                        fqid_from_collection_and_id("meeting", meeting_id),
                        ["default_group_id"],
                        lock_result=False,
                        use_changed_models=False,
                    )["default_group_id"]
                    if default_group_id in db_group_ids:
                        mu_in_db["group_ids"].remove(default_group_id)
                    if mu_in_db["group_ids"]:
                        if instance_group_ids == {default_group_id}:
                            instance_group_ids = set()
                        mu_instance["group_ids"] = mu_in_db["group_ids"] + sorted(
                            instance_group_ids - db_group_ids
                        )
            else:
                mu_exists = False
            for mapping_id in mapping_ids:
                self.handle_idm_mapping(
                    mappings[mapping_id], instance, mu_instance, mu_exists
                )
        return mu_instances

    def resolve_structure_level_ids(
        self, mu_instances: dict[int, dict[str, Any]]
    ) -> None:
        """Also creates missing structure levels."""
        for meeting_id, mu_instance in mu_instances.items():
            if structure_level_names := sorted(mu_instance.pop("structure_levels", [])):
                found_structure_levels = self.datastore.filter(
                    "structure_level",
                    And(
                        FilterOperator("meeting_id", "=", meeting_id),
                        FilterOperator("name", "in", structure_level_names),
                    ),
                    ["name"],
                )
                if found_structure_levels:
                    found_sl_ids = list(found_structure_levels)
                    if "structure_level_ids" in mu_instance:
                        mu_instance["structure_level_ids"] += found_sl_ids
                    else:
                        mu_instance["structure_level_ids"] = found_sl_ids

                found_structure_level_names = [
                    structure_level.get("name")
                    for structure_level in found_structure_levels.values()
                ]
                to_be_created_structure_levels = [
                    sl_name
                    for sl_name in structure_level_names
                    if sl_name and sl_name not in found_structure_level_names
                ]
                if to_be_created_structure_levels:
                    structure_levels_result = self.execute_other_action(
                        StructureLevelCreateAction,
                        [
                            {"name": structure_level_name, "meeting_id": meeting_id}
                            for structure_level_name in to_be_created_structure_levels
                        ],
                    )
                    self.logger.info(
                        f"Created new structure levels: {to_be_created_structure_levels}"
                    )

                    created_sl_ids = [
                        structure_level["id"]
                        for structure_level in structure_levels_result or []
                        if structure_level
                    ]
                    if "structure_level_ids" in mu_instance:
                        mu_instance["structure_level_ids"] += created_sl_ids
                    else:
                        mu_instance["structure_level_ids"] = created_sl_ids

    def base_update_instance(self, instance: dict[str, Any]) -> PartialModel:
        base_instance = self.transform_to_base_instance(instance)
        base_instance = self.provision_base_user(base_instance)
        base_instance = self.set_committee_orga_level_permissions(
            base_instance, instance
        )

        # Meeting user provisioning
        if idm_mappers := self.datastore.get_all(
            "idm_mapper",
            ["condition_ids", "group_external_ids", "mapping_ids", "weight"],
            lock_result=False,
        ):
            matched_committees = self.match_committees(instance)
            matched_mappers, to_match_groups = self.resolve_conditions(
                instance, idm_mappers
            )

            # filters meeting/enabled_idm_matching
            groups_per_meeting, mappings_per_meeting = self.match_meetings(
                matched_committees, matched_mappers, list(to_match_groups)
            )
            mu_instances = self.get_mapped_mu_data(
                instance, groups_per_meeting, mappings_per_meeting
            )

            if mu_instances:
                present_in_meeting_ids = set(
                    self.user.get("is_present_in_meeting_ids") or []
                )
                for meeting_id, instance_meeting_user in mu_instances.items():
                    if instance_meeting_user.pop("present", None):
                        present_in_meeting_ids.add(meeting_id)
                base_instance["is_present_in_meeting_ids"] = sorted(
                    present_in_meeting_ids
                )

                self.resolve_structure_level_ids(mu_instances)
                self.execute_other_action(UserUpdate, [*mu_instances.values()])
        return base_instance
