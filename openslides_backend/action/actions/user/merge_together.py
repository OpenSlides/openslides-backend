from collections import defaultdict
from typing import Any

from openslides_backend.services.database.interface import PartialModel
from openslides_backend.shared.history_events import (
    update_history_information,
    update_history_information_multi,
)

from ....action.mixins.archived_meeting_check_mixin import CheckForArchivedMeetingMixin
from ....models.models import User
from ....permissions.management_levels import OrganizationManagementLevel
from ....permissions.permission_helper import has_organization_management_level
from ....services.database.commands import GetManyRequest
from ....shared.exceptions import ActionException, BadCodingException, MissingPermission
from ....shared.filters import And, FilterOperator, Or
from ....shared.patterns import (
    Collection,
    CollectionField,
    Id,
    collection_and_id_from_fqid,
    fqid_from_collection_and_id,
)
from ....shared.schema import id_list_schema
from ....shared.typing import HistoryInformation
from ...generics.update import UpdateAction
from ...util.default_schema import DefaultSchema
from ...util.register import register_action
from ...util.typing import ActionData
from ..assignment_candidate.delete import AssignmentCandidateDelete
from ..assignment_candidate.update import AssignmentCandidateUpdate
from ..meeting_user.update import MeetingUserUpdate
from ..motion_editor.delete import MotionEditorDeleteAction
from ..motion_editor.update import MotionEditorUpdateAction
from ..motion_submitter.delete import MotionSubmitterDeleteAction
from ..motion_submitter.update import MotionSubmitterUpdateAction
from ..motion_supporter.delete import MotionSupporterDeleteAction
from ..motion_supporter.update import MotionSupporterUpdateAction
from ..motion_working_group_speaker.delete import MotionWorkingGroupSpeakerDeleteAction
from ..motion_working_group_speaker.update import MotionWorkingGroupSpeakerUpdateAction
from ..personal_note.create import PersonalNoteCreateAction
from ..personal_note.update import PersonalNoteUpdateAction
from ..poll_entitled_user.update import PollEntitledUserUpdate
from ..speaker.create_for_merge import SpeakerCreateForMerge
from ..speaker.delete import SpeakerDeleteAction
from ..speaker.update import SpeakerUpdate
from .base_merge_mixin import MergeUpdateOperations
from .delete import UserDelete
from .merge_mixins import MeetingUserMergeMixin
from .update import UserUpdate
from .user_mixins import UserMixin


@register_action("user.merge_together")
class UserMergeTogether(
    MeetingUserMergeMixin, UpdateAction, CheckForArchivedMeetingMixin
):
    """
    Action to merge users together.
    """

    model = User()
    schema = DefaultSchema(User()).get_default_schema(
        required_properties=["id"],
        optional_properties=[
            "username",
            "title",
            "first_name",
            "last_name",
            "is_active",
            "is_physical_person",
            "default_password",
            "gender_id",
            "email",
            "default_vote_weight",
            "pronoun",
            "member_number",
        ],
        additional_required_fields={
            "user_ids": {
                "description": "A list of user ids to merge into a user.",
                **id_list_schema,
            },
        },
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.add_collection_field_groups(
            User,
            {
                "ignore": [
                    "password",
                    "default_password",
                    "organization_id",
                    "last_email_sent",
                    "last_login",
                    "meeting_ids",
                    "committee_ids",
                    "username",
                    "is_active",
                    "is_physical_person",
                    "pronoun",
                    "title",
                    "first_name",
                    "last_name",
                    "gender_id",
                    "email",
                    "default_vote_weight",
                    "external",
                    "home_committee_id",
                ],
                "error": [
                    "is_demo_user",
                ],
                "merge": [
                    "committee_management_ids",
                    "history_entry_ids",
                    "history_position_ids",
                    "poll_option_ids",  # throw error if conflict on same poll, also check related meeting_users
                ],
                "deep_create_merge": {
                    "meeting_user_ids": "meeting_user",
                },
                "special_function": [
                    "is_present_in_meeting_ids",  # union of primary user data and the meetings from the other users where primary is not a member
                    "organization_management_level",
                    "saml_id",  # error if set on secondary users, otherwise ignore the field
                    "member_number",
                    "can_change_own_password",  # ignore on secondary users if primary has a saml_id, else highest
                ],
            },
        )

    def check_permissions(self, instance: dict[str, Any]) -> None:
        selected_users = self.datastore.get_many(
            [
                GetManyRequest(
                    "user",
                    [instance["id"], *instance["user_ids"]],
                    ["organization_management_level"],
                )
            ]
        )["user"]
        all_omls = [
            OrganizationManagementLevel(oml)
            for user in selected_users.values()
            if (oml := user.get("organization_management_level"))
        ]
        min_oml = max([*all_omls, OrganizationManagementLevel.CAN_MANAGE_USERS])
        if not has_organization_management_level(
            self.datastore,
            self.user_id,
            min_oml,
        ):
            raise MissingPermission(min_oml)

    def prefetch(self, action_data: ActionData) -> None:
        self.mass_prefetch_for_merge(
            {
                "user": [
                    id_
                    for instance in action_data
                    for id_ in {instance.get("id"), *instance.get("user_ids", [])}
                    if id_
                ]
            }
        )

    def get_updated_instances(self, action_data: ActionData) -> ActionData:
        user_ids = [
            id_
            for instance in action_data
            for id_ in {*instance.get("user_ids", []), instance["id"]}
        ]
        if len(user_ids) != len(set(user_ids)):
            raise ActionException(
                "Users cannot be part of different merges at the same time"
            )
        return super().get_updated_instances(action_data)

    def update_instance(self, instance: dict[str, Any]) -> dict[str, Any]:
        instance = super().update_instance(instance)
        update_operations: dict[Collection, MergeUpdateOperations] = {
            coll: {"create": [], "update": [], "delete": []}
            for coll in self._collection_field_groups
        }
        if self.user_id in instance["user_ids"]:
            raise ActionException("Operator may not merge himself into others.")

        models = self.get_merge_by_rank_models(
            "user", [instance["id"], *instance["user_ids"]]
        )
        into, other_models = self.split_merge_by_rank_models(
            instance["id"], instance["user_ids"], models
        )

        self.check_polls(into, other_models)
        self.check_speakers(
            list(
                {
                    meeting_user_id
                    for model in [into, *other_models]
                    for meeting_user_id in model.get("meeting_user_ids", [])
                }
            )
        )

        update_operations["user"]["update"].append(
            self.merge_by_rank("user", into, other_models, instance, update_operations)
        )

        if deleted_meeting_users := update_operations["meeting_user"]["delete"]:
            self.cleanup_delegations(deleted_meeting_users)
        self.call_other_actions(update_operations)

        result = {"id": into["id"]}
        self._history_replacement_groups["user"].append(
            (result, [into["id"], *instance["user_ids"]], False)
        )
        return result

    def cleanup_delegations(self, delegatees_to_remove: list[int]) -> None:
        """Remove delegations to ranked_others to ensure correct validation"""
        delegators = self.datastore.filter(
            "meeting_user",
            Or(
                FilterOperator("vote_delegated_to_ids", "has", delegatee_id)
                for delegatee_id in delegatees_to_remove
            ),
            ["vote_delegated_to_ids"],
        )
        for id_, delegator in delegators.items():
            self.datastore.apply_changed_model(
                fqid_from_collection_and_id("meeting_user", id_),
                {
                    "vote_delegated_to_ids": list(
                        set(delegator["vote_delegated_to_ids"])
                        - set(delegatees_to_remove)
                    )
                },
            )

    def call_other_actions(
        self, update_operations: dict[Collection, MergeUpdateOperations]
    ) -> None:
        if len(update_operations["user"]["update"]) != 1:
            raise BadCodingException("Calculated wrong amount of user payloads")
        main_user_payload = update_operations["user"]["update"][0]
        main_user_id = main_user_payload["id"]
        meeting_user_create_payloads = update_operations["meeting_user"]["create"]
        if len(
            update_payloads := [
                *update_operations["meeting_user"]["update"],
                *meeting_user_create_payloads,
            ]
        ):
            meeting_user_via_user_payloads = []
            for payload in update_payloads:
                meeting_user_via_user_payloads.append(
                    {
                        "id": main_user_id,
                        "meeting_id": payload["meeting_id"],
                        **{
                            field: payload.pop(field)
                            for field in UserMixin.transfer_field_list
                            if field in payload
                        },
                    }
                )
            self.execute_other_action(UserUpdate, meeting_user_via_user_payloads)

            meeting_user_update_payloads = [
                payload
                for payload in update_operations["meeting_user"]["update"]
                if len(payload) > 1
            ]
            new_meeting_ids = [
                m_user["meeting_id"] for m_user in meeting_user_create_payloads
            ]
            if len(new_meeting_ids):
                new_meeting_users = self.datastore.filter(
                    "meeting_user",
                    And(
                        FilterOperator("user_id", "=", main_user_id),
                        Or(
                            FilterOperator("meeting_id", "=", meeting_id)
                            for meeting_id in new_meeting_ids
                        ),
                    ),
                    ["meeting_id"],
                )
            else:
                new_meeting_users = {}
            meeting_user_ids_by_meeting_ids = {
                m_user["meeting_id"]: id_ for id_, m_user in new_meeting_users.items()
            }
            for payload in meeting_user_create_payloads:
                if len(payload):
                    payload["id"] = meeting_user_ids_by_meeting_ids[
                        payload["meeting_id"]
                    ]
                    meeting_user_update_payloads.append(payload)
            if len(meeting_user_update_payloads):
                for payload in meeting_user_update_payloads:
                    payload.pop("meeting_id")
                self.handle_poll_entitled_users(meeting_user_update_payloads)
                self.execute_other_action(
                    MeetingUserUpdate, meeting_user_update_payloads
                )

            update_operations["personal_note"]["create"] = [
                payload
                for payload in update_operations["personal_note"]["create"]
                if payload.get("star") or payload.get("note")
            ]

            meeting_user_id_by_meeting_id = {
                model["meeting_id"]: id_
                for id_, model in self.datastore.filter(
                    "meeting_user",
                    FilterOperator("user_id", "=", main_user_id),
                    ["meeting_id"],
                ).items()
            }

            create_deep_merge_actions_per_collection: dict[str, dict[str, Any]] = {
                "personal_note": {
                    "update": PersonalNoteUpdateAction,
                    "create": PersonalNoteCreateAction,
                },
                "speaker": {
                    "update": SpeakerUpdate,
                    "create": SpeakerCreateForMerge,
                    "delete": SpeakerDeleteAction,
                },
                "assignment_candidate": {
                    "update": AssignmentCandidateUpdate,
                    "delete": AssignmentCandidateDelete,
                },
                "motion_supporter": {
                    "update": MotionSupporterUpdateAction,
                    "delete": MotionSupporterDeleteAction,
                },
                "motion_submitter": {
                    "update": MotionSubmitterUpdateAction,
                    "delete": MotionSubmitterDeleteAction,
                },
                "motion_editor": {
                    "update": MotionEditorUpdateAction,
                    "delete": MotionEditorDeleteAction,
                },
                "motion_working_group_speaker": {
                    "update": MotionWorkingGroupSpeakerUpdateAction,
                    "delete": MotionWorkingGroupSpeakerDeleteAction,
                },
            }

            for collection, actions in create_deep_merge_actions_per_collection.items():
                if "create" in actions and len(
                    to_create := update_operations[collection]["create"]
                ):
                    for payload in to_create:
                        meeting_id = payload.pop("meeting_id")
                        payload["meeting_user_id"] = meeting_user_id_by_meeting_id[
                            meeting_id
                        ]
                    self.execute_other_action(
                        actions["create"],
                        to_create,
                    )
                if "update" in actions and len(
                    to_update := [
                        payload
                        for payload in update_operations[collection]["update"]
                        if len(payload) > 1
                    ]
                ):
                    self.execute_other_action(
                        actions["update"],
                        to_update,
                    )
                if "delete" in actions and len(
                    to_delete := update_operations[collection]["delete"]
                ):
                    self.execute_other_action(
                        actions["delete"],
                        [{"id": id_} for id_ in to_delete],
                    )

        self.execute_other_action(UserUpdate, [main_user_payload])
        if len(to_delete := update_operations["user"]["delete"]):
            self.execute_other_action(
                UserDelete,
                [{"id": id_} for id_ in to_delete],
            )

    def handle_poll_entitled_users(
        self, meeting_user_update_payloads: list[PartialModel]
    ) -> None:
        entitled_user_id_to_primary_mu_id: dict[Id, PartialModel] = defaultdict(dict)
        relation_sides = [
            (
                "poll_entitled_user_ids",
                "meeting_user_id",
            ),
            (
                "poll_delegated_entitled_user_ids",
                "delegated_meeting_user_id",
            ),
        ]
        entitled_user_relations_map = {
            "meeting_user_id": "original_user_id",
            "delegated_meeting_user_id": "original_delegated_user_id",
        }
        for payload in meeting_user_update_payloads:
            for meeting_user_field, poll_entitled_user_field in relation_sides:
                for id_ in payload.pop(meeting_user_field, []):
                    entitled_user_id_to_primary_mu_id[id_][poll_entitled_user_field] = (
                        payload["id"]
                    )
        if entitled_user_id_to_primary_mu_id:
            db_entitled_users = self.datastore.get_many(
                [
                    GetManyRequest(
                        "poll_entitled_user",
                        list(entitled_user_id_to_primary_mu_id.keys()),
                        [
                            "meeting_user_id",
                            "delegated_meeting_user_id",
                            "original_user_id",
                            "original_delegated_user_id",
                        ],
                    )
                ]
            )["poll_entitled_user"]

            poll_entitled_user_payloads = []
            mu_ids = set()
            for db_user in db_entitled_users.values():
                for current, original in entitled_user_relations_map.items():
                    if original not in db_user and (
                        current_value := db_user.get(current)
                    ):
                        mu_ids.add(current_value)
            mu_id_to_user_id = self.datastore.filter(
                "meeting_user",
                FilterOperator("id", "in", list(mu_ids)),
                ["user_id"],
            )

            for id_, db_model in db_entitled_users.items():
                instance_data = {}
                for field in ["meeting_user_id", "delegated_meeting_user_id"]:
                    if (
                        primary_mu_id := entitled_user_id_to_primary_mu_id[id_].get(
                            field
                        )
                    ) and primary_mu_id != (db_mu_id := db_model.get(field)):
                        instance_data[field] = primary_mu_id
                        original_value_field = entitled_user_relations_map[field]
                        if (
                            db_mu_id is not None
                            and original_value_field not in db_model
                        ):
                            instance_data[original_value_field] = mu_id_to_user_id[
                                db_mu_id
                            ]["user_id"]
                if instance_data:
                    poll_entitled_user_payloads.append({"id": id_, **instance_data})
            self.execute_other_action(
                PollEntitledUserUpdate, poll_entitled_user_payloads
            )

    def check_polls(self, into: PartialModel, other_models: list[PartialModel]) -> None:
        messages: list[str] = self.check_polls_helper(into, other_models)

        all_users = {model["id"]: model for model in [into, *other_models]}
        option_poll_ids_per_user_id: dict[int, set[int]] = defaultdict(set)

        meeting_users = self.datastore.get_many(
            [
                GetManyRequest(
                    "meeting_user",
                    [
                        mu_id
                        for user in all_users.values()
                        for mu_id in user.get("meeting_user_ids", [])
                    ],
                    ["user_id", "poll_option_ids"],
                )
            ]
        )["meeting_user"]
        poll_options = self.datastore.get_many(
            [
                GetManyRequest(
                    "poll_option",
                    [
                        id_
                        for model in [*all_users.values(), *meeting_users.values()]
                        for id_ in model.get("poll_option_ids", [])
                    ],
                    ["poll_id", "content_object_id"],
                ),
            ]
        )["poll_option"]
        for option in poll_options.values():
            collection, id_ = collection_and_id_from_fqid(option["content_object_id"])
            user_id = id_ if collection == "user" else meeting_users[id_]["user_id"]
            option_poll_ids_per_user_id[user_id].add(option["poll_id"])

        option_conflicts = self._get_conflicts_between_users(
            option_poll_ids_per_user_id
        )
        if len(option_conflicts):
            messages.append(
                f"multiple of the selected users are among the options in poll(s) {', '.join([str(id_) for id_ in option_conflicts])}"
            )
        if len(messages):
            raise ActionException(
                f"Cannot carry out merge into user/{into['id']}, because {' and '.join(messages)}"
            )

    def _get_conflicts_between_users(self, ids_map: dict[int, set[int]]) -> set[int]:
        seen_ids: set[int] = set()
        duplicates: set[int] = set()
        for ids in ids_map.values():
            duplicates.update(seen_ids.intersection(ids))
            seen_ids.update(ids)
        return duplicates

    def get_merge_comparison_hash(
        self, collection: Collection, model: PartialModel
    ) -> int | str | tuple[int | str, ...]:
        match collection:
            case "meeting_user":
                return model["meeting_id"]
            case _:
                return super().get_merge_comparison_hash(collection, model)

    def handle_special_field(
        self,
        collection: Collection,
        field: CollectionField,
        into_: PartialModel,
        ranked_others: list[PartialModel],
        update_operations: dict[Collection, MergeUpdateOperations],
    ) -> Any | None:
        if collection == "user":
            match field:
                case "organization_management_level":
                    all_omls = [
                        OrganizationManagementLevel(oml)
                        for model in [into_, *ranked_others]
                        if (oml := model.get(field))
                    ]
                    if len(all_omls) == 0:
                        return None
                    return max(all_omls)
                case "saml_id":
                    # error if set on secondary users, otherwise ignore the field
                    if any([field in model for model in ranked_others]):
                        raise ActionException(
                            f"Merge of user/{into_['id']}: Saml_id may not exist on any user except target."
                        )
                    return None
                case "is_present_in_meeting_ids":
                    all_meeting_ids = {
                        user["id"]: set(user.get("meeting_ids", []))
                        for user in [into_, *ranked_others]
                    }
                    check_meeting_ids = all_meeting_ids[into_["id"]]
                    present_meeting_ids: set[int] = set(into_.get(field, []))
                    for other in ranked_others:
                        present_meeting_ids.update(
                            set(other.get(field, [])).difference(check_meeting_ids)
                        )
                        check_meeting_ids.update(all_meeting_ids[other["id"]])
                    return list(present_meeting_ids)
                case "member_number":
                    self.check_equality(
                        collection, into_, ranked_others, into_["id"], field
                    )
                    return None
                case "can_change_own_password":
                    if into_.get("saml_id"):
                        return None
                    if len(
                        comp_data := [
                            date
                            for model in [into_, *ranked_others]
                            if (date := model.get("can_change_own_password"))
                            is not None
                        ]
                    ):
                        return any(comp_data)
                    return None
        return super().handle_special_field(
            collection, field, into_, ranked_others, update_operations
        )

    def get_full_history_information(self) -> HistoryInformation | None:
        information = super().get_full_history_information() or {}
        for data, ids, is_transfer in self._history_replacement_groups["user"]:
            main_id = data.get("id")
            if main_id:
                main_fqid = fqid_from_collection_and_id("user", main_id)
                deleted_fqids = [
                    fqid_from_collection_and_id("user", id_)
                    for id_ in ids
                    if id_ != main_id
                ]
                if len(deleted_fqids) > 2:
                    deleted_string = (
                        ", ".join(["{}" for i in range(len(deleted_fqids) - 1)])
                        + " and {}"
                    )
                else:
                    deleted_string = " and ".join(
                        ["{}" for i in range(len(deleted_fqids))]
                    )
                update_history_information(
                    information,
                    main_fqid,
                    [
                        "Updated with data from " + deleted_string,
                        *deleted_fqids,
                    ],
                )
                update_history_information_multi(
                    information, deleted_fqids, ["Merged into {}", main_fqid]
                )
            else:
                raise BadCodingException("No id found for user history generation")
        return information
