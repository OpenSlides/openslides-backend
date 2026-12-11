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


@register_action("user.idm_save_user", action_type=ActionType.STACK_INTERNAL)
class IdmSaveUser(
    EmailCheckMixin,
    UsernameMixin,
    SingularActionMixin,
):
    """
    Internal action to save (create or update) a saml account.
    It should be called from the auth service.
    """

    organization: PartialModel
    saml_attr_mapping: dict[str, str]
    model = User()
    schema: Schema = {}
    skip_archived_meeting_check = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.user: PartialModel = {}
        self.saml_user_id = 0

    def split_string_list(self, to_split: list | str) -> list:
        if isinstance(to_split, str):
            return [v.strip() for v in to_split.split(",")]
        else:
            return to_split

    def log_debug(self, *args: Any) -> None:
        # mypy would raise a call-arg error without this method.
        self.logger.debug(*args)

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
        if isinstance(to_unwrap, list):
            if len_ := len(to_unwrap):
                if len_ > 1:
                    self.log_debug("IDP sent additional unused data. %s", to_unwrap)
                return to_unwrap[0]
        return to_unwrap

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
                    raise ActionException(
                        f"More than one existing user found in database with saml_id {saml_id}"
                    )
            else:
                self.logger.warning(f"No saml_id sent by idp. {action_data}")

    def create_events(self, instance: dict[str, Any]) -> Iterable[Event]:
        """
        delegated to execute_other_action
        """
        return []

    def create_action_result_element(
        self, instance: dict[str, Any]
    ) -> ActionResultElement | None:
        return {"user_id": instance["id"]}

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
                else:
                    self.log_debug(
                        "Discarding %s/%s for general account information because it's empty.",
                        model_field,
                        payload_field,
                    )
            else:
                self.log_debug(
                    "Discarding %s/%s for general account information.",
                    model_field,
                    payload_field,
                )
        return instance

    def set_defaults(self, instance: dict[str, Any]) -> None:
        instance.setdefault("is_active", True)
        instance.setdefault("is_physical_person", True)
        instance["can_change_own_password"] = False
        instance["username"] = self.generate_usernames([instance.get("saml_id", "")])[0]

    def provision_base_user(self, instance: dict[str, Any]) -> None:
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
                    f"idm_save_user could neither find nor create {gender}. Not handling gender."
                )
        # Empty string: remove gender_id
        elif gender == "":
            instance["gender_id"] = None

        if self.user:
            # User existed already.
            for k, v in self.user.items():
                if k in instance and v == instance.get(k):
                    del instance[k]
            self.saml_user_id = instance["id"] = self.user["id"]

            if len(instance) > 1:
                # New orga level user data exists.
                self.execute_other_action(UserUpdate, [instance])
            else:
                self.log_debug(
                    "No changes to user/%s. Skipping UserUpdate.", self.saml_user_id
                )
        else:
            # New User
            self.set_defaults(instance)
            response = self.execute_other_action(UserCreate, [instance])
            if response and response[0]:
                self.saml_user_id = cast(int, response[0].get("id"))

    def set_committee_orga_level_permissions(
        self, base_instance: PartialModel, instance: dict[str, Any]
    ) -> None:
        allowed_orga_management = [
            OrganizationManagementLevel.CAN_MANAGE_ORGANIZATION,
            OrganizationManagementLevel.CAN_MANAGE_USERS,
        ]
        orga_level_string = instance.get(
            self.organization.get("idm_organization_management_key", "")
        )
        orga_level = OrganizationManagementLevel(orga_level_string)
        if orga_level in allowed_orga_management:
            if not self.user or orga_level > OrganizationManagementLevel(
                self.user.get("organization_management_level")
            ):
                base_instance["organization_management_level"] = orga_level
        else:
            self.log_debug(
                "Not allowed organization management level %s.", orga_level_string
            )

        committee_management_key = self.organization.get(
            "idm_committee_management_key", ""
        )
        if committee_management_list := instance.get(committee_management_key):
            committee_management_list = self.split_string_list(
                committee_management_list
            )
            to_manage_committees = self.datastore.filter(
                "committee",
                FilterOperator("identity_key", "in", committee_management_list),
                [],
                lock_result=False,
            )
            if not base_instance.get("committee_management_ids"):
                base_instance["committee_management_ids"] = list(
                    self.user.get("committee_management_ids") or []
                )
            base_instance["committee_management_ids"] += sorted(
                set(to_manage_committees)
                - set(base_instance["committee_management_ids"])
            )
        else:
            self.log_debug(
                "No entry in committee_management_list %s for user/%s.",
                committee_management_list,
                self.saml_user_id,  # 0 if user doesn't exist yet.
            )

    def match_committees(self, instance: dict[str, Any]) -> list[PartialModel]:
        """Matches all committees that the instances identity_attribute starts with."""
        identity_attribute = self.organization.get("idm_identity_key")
        if not identity_attribute:
            self.logger.warning(
                "SSO login enabled but idm identity key not set in organization."
            )
            return []
        if not (identity_value := instance.get(identity_attribute)):
            raise ActionException(
                f"Data for identity management key {identity_attribute} not sent by IDP."
            )
        identity_value = self.split_string_list(identity_value)
        query = SQL("""id, meeting_ids FROM committee WHERE EXISTS (
                SELECT 1 FROM unnest(%s::text[]) AS v(val)
                WHERE v.val ILIKE identity_key || '%%'
            )""")
        matched_committees = self.datastore.execute_custom_select(
            query, lock_result=False, arguments=(identity_value,)
        )
        if not matched_committees:
            self.log_debug(
                "No committee matched with identity value in %s for user/%s",
                identity_value,
                self.saml_user_id,
            )
        return matched_committees

    def resolve_conditions(
        self, instance: dict[str, Any], idm_mappers: dict[int, PartialModel]
    ) -> tuple[list[PartialModel], set[str]]:
        """Returns the group external ids by which should be matched to the groups."""
        mappers = []
        group_ext_ids = set()
        conditions = self.datastore.get_all("idm_condition", [], lock_result=False)

        for mapper_id, idm_mapper in idm_mappers.items():
            # If a condition isn't True don't add the mappers; else do.
            # True if no condition.
            for condition_id in idm_mapper.get("condition_ids") or []:
                condition = conditions[condition_id]
                regex = re.compile(condition["regex"])
                idp_value = instance.get(condition["idm_field"], "")
                if not isinstance(idp_value, list):
                    idp_value = [idp_value]
                if not any(regex.search(str(entry)) for entry in idp_value):
                    self.log_debug(
                        "mapper/%ss IdP value %s did not satisfy the condition. %s",
                        mapper_id,
                        idp_value,
                        condition,
                    )
                    break
                if self.env.OPENSLIDES_LOGLEVEL in ("NOTSET", "DEBUG") and not any(
                    regex.fullmatch(str(entry)) for entry in idp_value
                ):
                    self.log_debug(
                        "mapper/%ss successful, however, IdP value %s did not satisfy the condition when full matching. %s",
                        mapper_id,
                        idp_value,
                        condition,
                    )
            else:
                mappers.append(idm_mapper)
                group_ext_ids.update(idm_mapper["group_external_ids"])
        mappers = sorted(mappers, key=lambda x: (x.get("weight") or 10000, x["id"]))
        return mappers, group_ext_ids

    def match_meetings(
        self,
        matched_committees: list[PartialModel],
        matched_mappers: list[PartialModel],
        to_match_groups: list[str],
    ) -> tuple[dict[int, dict[str, list[PartialModel] | int]], dict[int, list[int]]]:
        """
        Returns the groups matched per matched meeting plus the mapping ids per matched meeting.
        """
        to_match_meetings: set[int] = set()
        for committee in matched_committees:
            to_match_meetings.update(committee.get("meeting_ids") or [])
        meetings = self.datastore.filter(
            "meeting",
            And(
                FilterOperator("enable_idm_matching", "=", True),
                FilterOperator("id", "in", list(to_match_meetings)),
            ),
            ["default_group_id"],
            lock_result=False,
            use_changed_models=False,
        )
        if len(to_match_meetings) != len(meetings):
            if self.env.OPENSLIDES_LOGLEVEL in ("NOTSET", "DEBUG"):
                self.log_debug(
                    "Meetings %s not enabled for idm matching.",
                    to_match_meetings - set(meetings),
                )
        matched_groups = self.datastore.filter(
            "group",
            And(
                FilterOperator("meeting_id", "in", list(meetings)),
                FilterOperator("external_id", "in", to_match_groups),
            ),
            ["id", "meeting_id", "external_id"],
            lock_result=False,
            use_changed_models=False,
        )
        if to_match_groups and not matched_groups:
            self.log_debug("No groups found in idm matching.")
        groups_per_meeting: dict[int, PartialModel] = {}
        for group in matched_groups.values():
            meeting = meetings[group["meeting_id"]]
            entry = groups_per_meeting.setdefault(
                group["meeting_id"],
                {"groups": [], "default_group_id": meeting["default_group_id"]},
            )
            entry["groups"].append(group)
        mappings_per_meeting: dict[int, list[int]] = defaultdict(list)
        for mapper in matched_mappers:
            for meeting_id, meetings_groups in groups_per_meeting.items():
                mappings_per_meeting[meeting_id].extend(mapper.get("mapping_ids") or [])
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
                    self.log_debug(
                        "The data '%s' send for vote_weight of user '%s' must be invalid, eg. float or badly formatted string.",
                        value,
                        saml_id,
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
                raise BadCodingException(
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
                    mu_instance["structure_levels"].update(
                        self.split_string_list(value)
                    )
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
                    else:
                        self.log_debug(
                            "mapping/%s: override_default not allowed for user/%s with set default_vote_weight.",
                            idm_mapping["id"],
                            self.saml_user_id,
                        )
                case "present":
                    value = (
                        default_value
                        if idm_value is None or idm_value == ""
                        else idm_value
                    )
                    # BooleanField is just used for transformation in this place.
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
        else:
            self.log_debug(
                "Neither value nor default for %s and mapping/%s.",
                os_field,
                idm_mapping["id"],
            )

    def resolve_group_ids(
        self,
        matched_groups: list[PartialModel],
        default_group_id: int,
        mu_in_db: dict[str, Any],
    ) -> list[int]:
        matched_ids = {group["id"] for group in matched_groups}
        existing_ids = set(mu_in_db.get("group_ids") or [])
        result = matched_ids | existing_ids
        if default_group_id in result:
            result.remove(default_group_id)
            if self.env.OPENSLIDES_LOGLEVEL in ("NOTSET", "DEBUG"):
                self.log_debug(
                    "Removed the default group for user/%s in meeting/%s since other groups exist for this user.",
                    self.saml_user_id,
                    next(iter(matched_groups))["meeting_id"],
                )
        return sorted(result)

    def get_mapped_mu_data(
        self,
        instance: dict[str, Any],
        groups_per_meeting: dict[int, dict[str, list[PartialModel] | int]],
        mapping_ids_per_meeting: dict[int, list[int]],
    ) -> dict[int, dict[str, Any]]:
        """Creates and returns a dict of meeting user instances per meeting id. Also creates missing structure levels."""
        mu_exists_per_meeting: dict[int, bool] = {}
        mu_instances: dict[int, dict[str, Any]] = {}
        for meeting_id, matched_groups in sorted(groups_per_meeting.items()):
            mu_in_db = {}
            if self.user:
                mu_in_db = (
                    get_meeting_user(
                        self.datastore,
                        meeting_id,
                        self.saml_user_id,
                        ["group_ids", "structure_level_ids"],
                    )
                    or {}
                )
            mu_exists_per_meeting[meeting_id] = bool(mu_in_db)
            mu_instances[meeting_id] = {
                # id used by UserUpdate
                "id": self.saml_user_id,
                "meeting_id": meeting_id,
                "group_ids": self.resolve_group_ids(
                    matched_groups["groups"],  # type: ignore [arg-type]
                    matched_groups["default_group_id"],  # type: ignore [arg-type]
                    mu_in_db,
                ),
                "structure_level_ids": (mu_in_db.get("structure_level_ids") or []),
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
            for mapping_id in mapping_ids:
                self.handle_idm_mapping(
                    mappings[mapping_id],
                    instance,
                    mu_instances[meeting_id],
                    mu_exists_per_meeting[meeting_id],
                )
        return mu_instances

    def resolve_structure_level_ids(
        self, mu_instances: dict[int, dict[str, Any]]
    ) -> None:
        """Also creates missing structure levels."""
        for meeting_id, mu_instance in mu_instances.items():
            if structure_level_names := sorted(mu_instance.pop("structure_levels", {})):
                found_structure_levels = self.datastore.filter(
                    "structure_level",
                    And(
                        FilterOperator("meeting_id", "=", meeting_id),
                        FilterOperator("name", "in", list(structure_level_names)),
                    ),
                    ["name"],
                )
                if found_structure_levels:
                    found_sl_ids = list(found_structure_levels)
                    mu_instance["structure_level_ids"] += found_sl_ids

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
                    mu_instance["structure_level_ids"] += created_sl_ids

    def base_update_instance(self, instance: dict[str, Any]) -> PartialModel:
        base_instance = self.transform_to_base_instance(instance)
        self.set_committee_orga_level_permissions(base_instance, instance)
        self.provision_base_user(base_instance)

        # Meeting user provisioning
        if idm_mappers := self.datastore.get_all(
            "idm_mapper",
            ["id", "condition_ids", "group_external_ids", "mapping_ids", "weight"],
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
                    if (p := instance_meeting_user.pop("present", None)) is not None:
                        if p:
                            present_in_meeting_ids.add(meeting_id)
                        else:
                            present_in_meeting_ids.discard(meeting_id)
                base_instance["is_present_in_meeting_ids"] = sorted(
                    present_in_meeting_ids
                )

                self.resolve_structure_level_ids(mu_instances)
                self.execute_other_action(UserUpdate, list(mu_instances.values()))
        else:
            self.log_debug("No idm mappers configured.")
        return base_instance
