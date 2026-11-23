import re
from collections import defaultdict
from collections.abc import Generator, Iterable
from decimal import Decimal, InvalidOperation
from types import UnionType
from typing import Any, cast

import fastjsonschema

from openslides_backend.shared.patterns import DECIMAL_PATTERN
from openslides_backend.shared.util import ONE_ORGANIZATION_FQID

from ....models.fields import TRUE_VALUES, BooleanField
from ....models.models import User
from ....shared.exceptions import ActionException
from ....shared.filters import And, FilterOperator, Or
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
    saml_attr_mapping: dict[str, str]
    check_email_field = "email"
    model = User()
    schema: Schema = {}
    skip_archived_meeting_check = True

    def validate_instance(self, instance: dict[str, Any]) -> None:
        organization = self.datastore.get(
            ONE_ORGANIZATION_FQID,
            ["saml_enabled", "saml_attr_mapping"],
            lock_result=False,
        )
        if not organization.get("saml_enabled"):
            raise ActionException(
                "SingleSignOn is not enabled in OpenSlides configuration"
            )
        self.saml_attr_mapping: dict[str, Any] = organization.get(
            "saml_attr_mapping", dict()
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

    def validate_fields(self, instance_old: dict[str, Any]) -> dict[str, Any]:
        """
        Transforms the payload fields into model fields, removes the possible array-wrapped format.
        """
        instance: dict[str, Any] = dict()
        for model_field, payload_field in self.saml_attr_mapping.items():
            if (
                isinstance(payload_field, str)
                and payload_field in instance_old
                and model_field in allowed_user_fields
            ):
                payload_value = (
                    tx[0]
                    if isinstance((tx := instance_old[payload_field]), list) and len(tx)
                    else tx
                )
                if payload_value not in (None, []):
                    instance[model_field] = payload_value
        return super().validate_fields(instance)

    def prepare_action_data(self, action_data: ActionData) -> ActionData:
        """Necessary to prevent id reservation in CreateAction's prepare_action_data"""
        return action_data

    def check_permissions(self, instance: dict[str, Any]) -> None:
        pass

    def base_update_instance(self, instance: dict[str, Any]) -> dict[str, Any]:
        users = self.datastore.filter(
            "user",
            FilterOperator("saml_id", "=", instance["saml_id"]),
            [
                "id",
                "meeting_user_ids",
                "is_present_in_meeting_ids",
                "gender_id",
                *allowed_user_fields.values(),
            ],
        )
        if gender := instance.pop("gender", None):
            gender_dict = self.datastore.filter(
                "gender",
                FilterOperator("name", "=", gender),
                ["id"],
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

        if len(users) == 1:
            self.user = next(iter(users.values()))
            instance["id"] = (user_id := self.user["id"])
            instance = {
                k: v for k, v in instance.items() if k == "id" or v != self.user.get(k)
            }
            if len(instance) > 1:
                self.execute_other_action(UserUpdate, [instance])
        elif len(users) == 0:
            instance = self.set_defaults(instance)
            response = self.execute_other_action(UserCreate, [instance])
        else:
            ActionException(
                f"More than one existing user found in database with saml_id {instance['saml_id']}"
            )
        return instance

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
