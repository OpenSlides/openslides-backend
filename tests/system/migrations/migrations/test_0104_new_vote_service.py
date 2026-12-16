from collections import defaultdict
from decimal import Decimal
from json import dumps
from typing import Any, Literal
from unittest.mock import call

from psycopg.types.json import Jsonb

from openslides_backend.action.util.crypto import get_random_string
from openslides_backend.migrations.migration_helper import MigrationState
from openslides_backend.services.postgresql.db_connection_handling import os_conn_pool
from openslides_backend.shared.filters import FilterOperator
from openslides_backend.shared.typing import ModelMap, PartialModel
from tests.system.migrations.base_migration_test import (
    BaseMigrationTestCase,
    TableFullQualifiedId,
)

PolPollmethod = Literal["Y", "YN", "YNA", "N"]
PollOnehundredPercentBase = Literal[
    "Y",
    "YN",
    "YNA",
    "N",
    "valid",
    "cast",
    "entitled",
    "entitled_present",
    "disabled",
]
PollType = Literal["analog", "named", "pseudoanonymous", "cryptographic"]
PollState = Literal["created", "started", "finished", "published"]


def get_meeting_data(
    base: int = 1, extra_data: dict[TableFullQualifiedId, PartialModel] | None = None
) -> dict[TableFullQualifiedId, PartialModel]:
    result: dict[TableFullQualifiedId, PartialModel] = {}
    extra_data = extra_data or {}
    result.update(
        {
            **({"committee_t/60": {"name": "Committee 60"}} if base == 1 else {}),
            f"meeting_t/{base}": {
                "default_group_id": base,
                "admin_group_id": base + 1,
                "motions_default_workflow_id": base,
                "motions_default_amendment_workflow_id": base,
                "reference_projector_id": base,
                "committee_id": 60,
                "is_active_in_organization_id": 1,
                "language": "en",
            },
            f"projector_t/{base}": {
                "meeting_id": base,
                "name": f"Projector {base}",
                **{
                    f"used_as_default_projector_for_{option}_in_meeting_id": base
                    for option in (
                        "agenda_item_list",
                        "topic",
                        "list_of_speakers",
                        "current_los",
                        "motion",
                        "amendment",
                        "motion_block",
                        "assignment",
                        "mediafile",
                        "message",
                        "countdown",
                        "assignment_poll",
                        "motion_poll",
                        "poll",
                    )
                },
            },
            f"group_t/{base}": {"meeting_id": base, "name": f"group{base}"},
            f"group_t/{base+1}": {"meeting_id": base, "name": f"group{base+1}"},
            f"group_t/{base+2}": {"meeting_id": base, "name": f"group{base+2}"},
            f"motion_workflow_t/{base}": {
                "name": "flo",
                "meeting_id": base,
                "first_state_id": base,
            },
            f"motion_state_t/{base}": {
                "name": "stasis",
                "weight": 36,
                "meeting_id": base,
                "workflow_id": base,
            },
        }
    )
    for fqid, data in extra_data.items():
        if fqid in result:
            result[fqid].update(data)
        else:
            result[fqid] = data
    return result


def get_motion_data(
    base: int = 1,
    meeting_id: int = 1,
    motion_data: PartialModel = {},
) -> dict[TableFullQualifiedId, PartialModel]:
    return {
        f"motion_t/{base}": {
            "title": f"Motion {base}",
            "meeting_id": meeting_id,
            "state_id": meeting_id,
            **motion_data,
        },
        f"list_of_speakers_t/{base + 100}": {
            "content_object_id": f"motion/{base}",
            "meeting_id": meeting_id,
        },
    }


def get_assignment_data(
    base: int = 1,
    meeting_id: int = 1,
    assignment_data: PartialModel = {},
) -> dict[TableFullQualifiedId, PartialModel]:
    return {
        f"assignment_t/{base}": {
            "title": f"Assignment {base}",
            "meeting_id": meeting_id,
            **assignment_data,
        },
        f"list_of_speakers_t/{base + 200}": {
            "content_object_id": f"assignment/{base}",
            "meeting_id": meeting_id,
        },
    }


def get_topic_data(
    base: int = 1,
    meeting_id: int = 1,
    topic_data: PartialModel = {},
) -> dict[TableFullQualifiedId, PartialModel]:
    return {
        f"topic_t/{base}": {
            "title": f"Topic {base}",
            "meeting_id": meeting_id,
            **topic_data,
        },
        f"agenda_item_t/{base}": {
            "meeting_id": meeting_id,
            "content_object_id": f"topic/{base}",
        },
        f"list_of_speakers_t/{base + 300}": {
            "content_object_id": f"topic/{base}",
            "meeting_id": meeting_id,
        },
    }


def get_users_data(user_ids: list[int]) -> dict[TableFullQualifiedId, PartialModel]:
    return {
        f"user_t/{user_id}": {"username": f"user-{user_id}"} for user_id in user_ids
    }


def get_users_data_for_meeting(
    user_ids: list[int],
    group_ids: list[int],
    meeting_id: int = 1,
) -> tuple[dict[TableFullQualifiedId, PartialModel], dict[str, list[PartialModel]]]:
    data = {
        **get_users_data(user_ids),
        **{
            f"meeting_user_t/{meeting_id * 100 + user_id}": {
                "user_id": user_id,
                "meeting_id": meeting_id,
            }
            for user_id in user_ids
        },
    }
    return (
        data,
        {
            "nm_group_meeting_user_ids_meeting_user_t": [
                {
                    "meeting_user_id": meeting_id * 100 + user_id,
                    "group_id": group_id,
                }
                for user_id in user_ids
                for group_id in group_ids
            ]
        },
    )


class TestMigration104(BaseMigrationTestCase):
    migration_number = 104

    def setUp(self) -> None:
        super().setUp()
        self.set_up_organization()

    def _create_users(self, user_ids: list[int]) -> None:
        self.create_entries(get_users_data(user_ids))

    def _create_meeting_with_users(
        self,
        user_ids: list[int],
        add_to_group_ids: list[int],
        extra_data: dict[TableFullQualifiedId, PartialModel] = {},
        meeting_id: int = 1,
    ) -> None:
        mu_data, mu_intermediate_table_data = get_users_data_for_meeting(
            [1, 2, 3, 4], [1]
        )
        result = {**get_meeting_data(), **mu_data}
        for table_fqid, data in extra_data.items():
            if table_fqid in result:
                result[table_fqid].update(data)
            else:
                result[table_fqid] = data
        self.create_entries(result, mu_intermediate_table_data)

    @staticmethod
    def _get_poll_data(
        poll_id: int,
        content_object_id: str,
        pollmethod: PolPollmethod = "N",
        onehundred_percent_base: PollOnehundredPercentBase | None = None,
        type_: PollType = "named",
        state: PollState = "published",
        is_pseudoanonymized: bool = False,
        extra_data: PartialModel = {},
    ) -> dict[TableFullQualifiedId, PartialModel]:
        return {
            f"poll_t/{poll_id}": {
                "title": f"Poll {poll_id}",
                "meeting_id": 1,
                "backend": "fast",
                "pollmethod": pollmethod,
                "onehundred_percent_base": onehundred_percent_base
                or ("Y" if content_object_id.startswith("topic/") else "valid"),
                "type": type_,
                "content_object_id": content_object_id,
                "state": state,
                "is_pseudoanonymized": is_pseudoanonymized,
                **extra_data,
            }
        }

    @staticmethod
    def _get_option_data(
        base: int,
        poll_id: int,
        content_object_id: str | None = None,
        text: str | None = None,
        extra_data: PartialModel = {},
    ) -> dict[TableFullQualifiedId, PartialModel]:
        return {
            f"option_t/{base}": {
                "poll_id": poll_id,
                "meeting_id": 1,
                "content_object_id": content_object_id,
                "text": text,
                **extra_data,
            }
        }

    @staticmethod
    def _get_vote_data(
        base: int,
        option_id: int,
        value: Literal["Y", "N", "A"],
        user_id: int | None = None,
        delegated_user_id: int | None = None,
        weight: int = 1,
        user_token: str | None = None,
    ) -> dict[TableFullQualifiedId, PartialModel]:
        if not delegated_user_id:
            delegated_user_id = user_id
        result: dict[str, Any] = {
            f"vote_t/{base}": {
                "meeting_id": 1,
                "option_id": option_id,
                "value": Jsonb(value) if isinstance(value, dict) else value,
                "weight": Decimal(weight),
                "user_token": user_token
                or (
                    f"pseudo-token-for-{user_id}-{delegated_user_id}"
                    if user_id and delegated_user_id
                    else get_random_string(16)
                ),
            }
        }
        for field_name, field_value in (
            ("user_id", user_id),
            ("delegated_user_id", delegated_user_id),
        ):
            if field_value:
                result[f"vote_t/{base}"][field_name] = field_value
        return result

    def test_migration_correct(self) -> None:
        """
        Ensures the correct migration of:
            - All types of poll + the related collections
            - meeting_user/vote_delegated_to_id
            - group/permissions
            - meeting_poll_setting
            - renamed fields of meeting and projector
        """
        self._create_users([21, 22, 23])
        self._create_meeting_with_users(
            user_ids=[1, 2, 3, 4],
            add_to_group_ids=[1],
            extra_data={
                "meeting_t/1": {
                    "assignment_poll_default_method": "yna",
                    "assignment_poll_default_onehundred_percent_base": "YNA",
                    "assignment_poll_default_type": "named",
                    "assignment_poll_enable_max_votes_per_option": True,
                    "assignment_poll_sort_poll_result_by_votes": False,
                    "motion_poll_default_method": "YNA",
                    "motion_poll_default_onehundred_percent_base": "valid",
                    "motion_poll_default_type": "named",
                    "motion_poll_projection_max_columns": 8,
                    "motion_poll_projection_name_order_first": "first_name",
                    "poll_default_live_voting_enabled": True,
                    "poll_default_method": "N",
                    "poll_default_onehundred_percent_base": "valid",
                    "poll_default_type": "analog",
                    "poll_sort_poll_result_by_votes": False,
                },
                "group_t/1": {
                    "permissions": ["poll.can_manage"],
                    "used_as_assignment_poll_default_id": 1,
                },
                "group_t/2": {
                    "permissions": ["poll.can_manage", "motion.can_manage_polls"]
                },
                "group_t/3": {
                    "permissions": ["motion.can_see", "mediafile.can_see"],
                    "used_as_assignment_poll_default_id": 1,
                    "used_as_motion_poll_default_id": 1,
                    "used_as_topic_poll_default_id": 1,
                },
                "group_t/4": {"meeting_id": 1, "name": "group4", "permissions": []},
                "meeting_user_t/102": {"vote_delegated_to_id": 101},
                "meeting_user_t/104": {"vote_delegated_to_id": 101},
            },
        )

        polls_data = {
            # Motion
            **get_motion_data(1),
            **self._get_poll_data(
                poll_id=1,
                pollmethod="YNA",
                onehundred_percent_base="YNA",
                content_object_id="motion/1",
                extra_data={
                    "votescast": Decimal(2),
                    "votesvalid": Decimal(2),
                    "votesinvalid": Decimal(1),
                    "entitled_users_at_stop": Jsonb(
                        [
                            {
                                "user_id": 1,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 2,
                                "vote_delegated_to_user_id": 1,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 3,
                                "voted": False,
                                "present": True,
                            },
                        ]
                    ),
                },
            ),
            **self._get_option_data(
                1,
                poll_id=1,
                content_object_id="motion/1",
                extra_data={"yes": 1, "no": 1},
            ),
            **self._get_vote_data(1, option_id=1, value="Y"),
            **self._get_vote_data(
                2, option_id=1, value="N", user_id=2, delegated_user_id=1
            ),
            # Assignment with poll_candidate_list
            **get_assignment_data(1),
            **self._get_poll_data(
                poll_id=2,
                pollmethod="YN",
                onehundred_percent_base="YN",
                content_object_id="assignment/1",
                extra_data={
                    "votescast": Decimal(2),
                    "votesvalid": Decimal(2),
                    "entitled_users_at_stop": Jsonb(
                        [
                            {
                                "user_id": 1,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 2,
                                "vote_delegated_to_user_id": 1,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 3,
                                "voted": False,
                                "present": False,
                            },
                        ]
                    ),
                },
            ),
            "poll_candidate_list/1": {"meeting_id": 1},
            "poll_candidate_t/1": {
                "id": 1,
                "weight": 1,
                "user_id": 21,
                "meeting_id": 1,
                "poll_candidate_list_id": 1,
            },
            "poll_candidate_t/2": {
                "id": 2,
                "weight": 2,
                "user_id": 22,
                "meeting_id": 1,
                "poll_candidate_list_id": 1,
            },
            "poll_candidate_t/3": {
                "id": 3,
                "weight": 2,
                "user_id": 23,
                "meeting_id": 1,
                "poll_candidate_list_id": 1,
            },
            **self._get_option_data(
                2,
                poll_id=2,
                content_object_id="poll_candidate_list/1",
                extra_data={"yes": 1, "no": 1},
            ),
            **self._get_vote_data(11, option_id=2, value="Y"),
            **self._get_vote_data(
                12, option_id=2, value="N", user_id=2, delegated_user_id=1
            ),
            # Topic
            **get_topic_data(1),
            **self._get_poll_data(
                poll_id=3,
                pollmethod="N",
                onehundred_percent_base="N",
                content_object_id="topic/1",
                extra_data={
                    "min_votes_amount": 1,
                    "max_votes_amount": 3,
                    "global_option_id": 14,
                    "global_yes": True,
                    "global_abstain": True,
                    "votescast": Decimal(3),
                    "votesvalid": Decimal(3),
                    "votesinvalid": Decimal(1),
                    "entitled_users_at_stop": Jsonb(
                        [
                            {
                                "user_id": 1,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 2,
                                "vote_delegated_to_user_id": 1,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 3,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 5,
                                "voted": True,
                                "present": True,
                            },
                        ]
                    ),
                },
            ),
            **self._get_option_data(
                11, poll_id=3, text="Option 3/1", extra_data={"no": 1}
            ),
            **self._get_option_data(
                12, poll_id=3, text="Option 3/2", extra_data={"no": 0}
            ),
            **self._get_option_data(
                13, poll_id=3, text="Option 3/3", extra_data={"no": 2}
            ),
            **self._get_option_data(
                14, poll_id=3, text="Nota-Option", extra_data={"yes": 1, "abstain": 1}
            ),
            **self._get_vote_data(
                21, option_id=11, value="N", user_id=2, delegated_user_id=1
            ),
            **self._get_vote_data(
                22, option_id=13, value="N", user_id=2, delegated_user_id=1
            ),
            **self._get_vote_data(
                23, option_id=13, value="N", user_id=1, delegated_user_id=1
            ),
            **self._get_vote_data(
                24, option_id=14, value="Y", user_id=3, delegated_user_id=3
            ),
            **self._get_vote_data(25, option_id=14, value="A"),
            # Assignment with max_votes_per_option > 1
            **get_assignment_data(2),
            **self._get_poll_data(
                poll_id=4,
                pollmethod="Y",
                onehundred_percent_base="cast",
                content_object_id="assignment/2",
                extra_data={
                    "min_votes_amount": 1,
                    "max_votes_amount": 4,
                    "max_votes_per_option": 2,
                    "votescast": Decimal(2),
                    "votesvalid": Decimal(2),
                    "entitled_users_at_stop": Jsonb(
                        [
                            {
                                "user_id": 1,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 2,
                                "vote_delegated_to_user_id": 1,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 3,
                                "voted": False,
                                "present": False,
                            },
                        ]
                    ),
                },
            ),
            **self._get_option_data(
                16, poll_id=4, content_object_id="user/21", extra_data={"yes": 1}
            ),
            **self._get_option_data(
                17, poll_id=4, content_object_id="user/22", extra_data={"yes": 2}
            ),
            **self._get_option_data(
                18, poll_id=4, content_object_id="user/23", extra_data={"yes": 2}
            ),
            **self._get_vote_data(
                31, option_id=16, value="Y", user_id=2, delegated_user_id=2
            ),
            **self._get_vote_data(
                32, option_id=17, value="Y", user_id=2, delegated_user_id=2
            ),
            **self._get_vote_data(
                33, option_id=18, value="Y", user_id=2, delegated_user_id=2, weight=2
            ),
            **self._get_vote_data(
                34, option_id=17, value="Y", user_id=1, delegated_user_id=2, weight=1
            ),
            # Assignments with Y/N
            # Assignment with Y
            **get_assignment_data(3),
            **self._get_poll_data(
                poll_id=5,
                pollmethod="Y",
                onehundred_percent_base="Y",
                content_object_id="assignment/3",
                extra_data={
                    "min_votes_amount": 1,
                    "max_votes_amount": 4,
                    "max_votes_per_option": 1,
                    "votescast": Decimal(3),
                    "votesvalid": Decimal(3),
                    "entitled_users_at_stop": Jsonb(
                        [
                            {
                                "user_id": 1,
                                "voted": True,
                                "present": False,
                            },
                            {
                                "user_id": 2,
                                "vote_delegated_to_user_id": 1,
                                "voted": True,
                                "present": False,
                            },
                            {
                                "user_id": 3,
                                "voted": False,
                            },
                        ]
                    ),
                },
            ),
            **self._get_option_data(
                21, poll_id=5, content_object_id="user/22", extra_data={"yes": 1}
            ),
            **self._get_option_data(
                22, poll_id=5, content_object_id="user/21", extra_data={"yes": 2}
            ),
            **self._get_vote_data(
                41, option_id=21, value="Y", user_id=2, delegated_user_id=2
            ),
            **self._get_vote_data(
                42, option_id=22, value="Y", user_id=2, delegated_user_id=2
            ),
            **self._get_vote_data(
                43, option_id=22, value="Y", user_id=1, delegated_user_id=1
            ),
            # Assignment with N
            **get_assignment_data(4),
            **self._get_poll_data(
                poll_id=6,
                pollmethod="Y",
                onehundred_percent_base="Y",
                content_object_id="assignment/4",
                extra_data={
                    "min_votes_amount": 1,
                    "max_votes_amount": 4,
                    "max_votes_per_option": 1,
                    "votescast": Decimal(3),
                    "votesvalid": Decimal(3),
                    "entitled_users_at_stop": Jsonb(
                        [
                            {
                                "user_id": 1,
                                "voted": True,
                                "present": False,
                            },
                            {
                                "user_id": 2,
                                "vote_delegated_to_user_id": 1,
                                "voted": True,
                                "present": False,
                            },
                            {
                                "user_id": 3,
                            },
                        ]
                    ),
                },
            ),
            **self._get_option_data(
                26, poll_id=6, content_object_id="user/21", extra_data={"yes": 1}
            ),
            **self._get_option_data(
                27, poll_id=6, content_object_id="user/22", extra_data={"yes": 2}
            ),
            **self._get_vote_data(
                51, option_id=26, value="Y", user_id=2, delegated_user_id=2
            ),
            **self._get_vote_data(
                52, option_id=27, value="Y", user_id=2, delegated_user_id=2
            ),
            **self._get_vote_data(
                53, option_id=27, value="Y", user_id=1, delegated_user_id=1
            ),
            # Assignment - other
            **get_assignment_data(4),
            **self._get_poll_data(
                poll_id=7,
                pollmethod="YN",
                onehundred_percent_base="entitled",
                content_object_id="assignment/4",
                state="finished",
                extra_data={
                    "min_votes_amount": 1,
                    "max_votes_amount": 4,
                    "global_option_id": 39,
                    "global_abstain": True,
                    "votescast": Decimal(3),
                    "votesvalid": Decimal(3),
                    "entitled_users_at_stop": Jsonb(
                        [
                            {
                                "user_id": 1,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 2,
                                "vote_delegated_to_user_id": 1,
                                "voted": False,
                                "present": False,
                            },
                            {
                                "user_id": 3,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 4,
                                "vote_delegated_to_user_id": 1,
                                "voted": True,
                                "present": True,
                            },
                            {
                                "user_id": 14,
                                "vote_delegated_to_user_id": 22,
                                "voted": True,
                                "present": True,
                                "user_merged_into_id": 4,
                                "delegation_user_merged_into_id": 1,
                            },
                            {
                                "user_id": 17,
                                "vote_delegated_to_user_id": 41,
                                "voted": False,
                                "present": False,
                            },
                        ]
                    ),
                },
            ),
            **self._get_option_data(
                36,
                poll_id=7,
                content_object_id="user/21",
                extra_data={"yes": 2, "no": 2, "abstain": 0, "weight": Decimal(1)},
            ),
            **self._get_option_data(
                37,
                poll_id=7,
                content_object_id="user/22",
                extra_data={"yes": 0, "no": 3, "abstain": 0, "weight": Decimal(1)},
            ),
            **self._get_option_data(
                38,
                poll_id=7,
                content_object_id="user/23",
                extra_data={"yes": 0, "no": 2, "abstain": 0, "weight": Decimal(1)},
            ),
            **self._get_option_data(
                39,
                poll_id=7,
                text="Global abstain",
                extra_data={"abstain": 1, "weight": Decimal(1)},
            ),
            **self._get_option_data(40, poll_id=7),
            **self._get_vote_data(
                61, option_id=36, value="Y", user_id=2, delegated_user_id=1
            ),
            **self._get_vote_data(
                62, option_id=37, value="N", user_id=2, delegated_user_id=1
            ),
            **self._get_vote_data(
                63, option_id=38, value="Y", user_id=2, delegated_user_id=1
            ),
            **self._get_vote_data(
                64, option_id=36, value="Y", user_id=1, delegated_user_id=1
            ),
            **self._get_vote_data(
                65, option_id=37, value="N", user_id=1, delegated_user_id=1
            ),
            **self._get_vote_data(
                66, option_id=38, value="N", user_id=1, delegated_user_id=1
            ),
            **self._get_vote_data(
                67, option_id=36, value="N", user_id=3, delegated_user_id=3
            ),
            **self._get_vote_data(
                68, option_id=37, value="N", user_id=3, delegated_user_id=3
            ),
            **self._get_vote_data(69, option_id=36, value="N"),
            **self._get_vote_data(70, option_id=39, value="A"),
        }
        self.create_entries(polls_data)
        self.make_migration_request(self.create_migration_manager())

        with os_conn_pool.connection() as conn:
            with conn.cursor() as cur:
                for collection, count, last_value in (
                    ("poll_ballot", 19, 19),
                    ("poll_ballot_user", 19, 70),
                    ("poll_config_approval", 2, 2),
                    ("poll_config_rating_score", 1, 4),
                    ("poll_config_selection", 3, 6),
                    ("poll_config_rating_approval", 1, 7),
                    ("poll_entitled_user", 25, 25),
                    ("poll_option", 17, 43),
                ):
                    self.assert_entries_count(cur, f"{collection}_t", count)
                    self.assert_content_not_none(
                        cur,
                        f"SELECT last_value FROM {collection}_t_id_seq;",
                        {"last_value": last_value},
                    )
                for table_name in [
                    "aggregated_votes_m",
                    "poll_result_source_m",
                    "meeting_m",
                    "meeting_user_m",
                    "option_m",
                    "poll_m",
                    "poll_candidate_m",
                    "poll_candidate_list_m",
                    "vote_m",
                    "option_t",
                    "poll_candidate_t",
                    "poll_candidate_list_t",
                    "vote_t",
                    "option",
                    "poll_candidate",
                    "poll_candidate_list",
                    "vote",
                ]:
                    self.assert_table_not_exists(cur, table_name)

        base_poll_fields = {
            "anonymized": False,
            "allow_invalid": False,
            "allow_vote_split": False,
        }
        self.check_entries(
            {
                "group": {
                    1: {
                        "permissions": ["agenda_item.can_manage_polls"],
                        "used_in_meeting_poll_setting_ids": [1],
                    },
                    2: {
                        "permissions": [
                            "agenda_item.can_manage_polls",
                            "motion.can_manage_polls",
                        ],
                        "used_in_meeting_poll_setting_ids": [],
                    },
                    3: {
                        "permissions": ["motion.can_see", "mediafile.can_see"],
                        "used_in_meeting_poll_setting_ids": [1, 2, 3],
                    },
                    4: {"permissions": [], "used_in_meeting_poll_setting_ids": []},
                },
                "meeting_user": {
                    101: {
                        "vote_delegated_to_ids": [],
                        "vote_delegations_from_ids": [102, 104],
                    },
                    102: {
                        "vote_delegated_to_ids": [101],
                        "vote_delegations_from_ids": [],
                    },
                    103: {
                        "vote_delegated_to_ids": [],
                        "vote_delegations_from_ids": [],
                    },
                    104: {
                        "vote_delegated_to_ids": [101],
                        "vote_delegations_from_ids": [],
                    },
                },
                "projector": {
                    1: {"used_as_default_projector_for_topic_poll_in_meeting_id": 1}
                },
                "meeting": {
                    1: {
                        "poll_projection_name_order_first": "first_name",
                        "poll_projection_max_columns": 8,
                        "default_projector_topic_poll_ids": [1],
                        "poll_setting_ids": [1, 2, 3],
                        "assignment_poll_config_id": 1,
                        "motion_poll_config_id": 2,
                        "topic_poll_config_id": 3,
                    }
                },
                "meeting_poll_setting": {
                    1: {
                        "meeting_id": 1,
                        "used_as_assignment_poll_config_in_meeting_id": 1,
                        "used_as_motion_poll_config_in_meeting_id": None,
                        "used_as_topic_poll_config_in_meeting_id": None,
                        "group_ids": [1, 3],
                        "allow_live_voting": True,
                        "enable_cumulative_voting": True,
                        "enable_live_voting": True,
                        "enable_majorities": True,
                        "method": "rating_approval.yes_no_abstain",
                        "onehundred_percent_base": "yes_no_abstain",
                        "sort_result_by_votes": False,
                        "visibility": "open",
                    },
                    2: {
                        "meeting_id": 1,
                        "used_as_assignment_poll_config_in_meeting_id": None,
                        "used_as_motion_poll_config_in_meeting_id": 1,
                        "used_as_topic_poll_config_in_meeting_id": None,
                        "group_ids": [3],
                        "allow_live_voting": True,
                        "enable_live_voting": True,
                        "enable_majorities": True,
                        "method": "approval.yes_no_abstain",
                        "onehundred_percent_base": "valid",
                        "visibility": "open",
                    },
                    3: {
                        "meeting_id": 1,
                        "used_as_assignment_poll_config_in_meeting_id": None,
                        "used_as_motion_poll_config_in_meeting_id": None,
                        "used_as_topic_poll_config_in_meeting_id": 1,
                        "group_ids": [3],
                        "allow_live_voting": True,
                        "enable_live_voting": True,
                        "enable_majorities": True,
                        "method": "selection.yes",
                        "onehundred_percent_base": "valid",
                        "sort_result_by_votes": False,
                        "visibility": "manually",
                    },
                },
            },
            {"group": ["permissions"]},
        )

        # Short description of the migration logic and ids generation for different collections:
        #   poll_config_*:
        #       For each poll an entry of poll_config_* is created. It's id is equal to the poll id.
        #   Options:
        #       No poll_options are created for motion polls.
        #       No poll_options are created for the global options. But votes for them are used in poll_ballot/value and poll/result.
        #       Options of multiple-options polls (3-7) get migrated first and keep their ids.
        #       For each poll_candidate a separate poll_option is created. Their ids are generated automatically.
        #       Within this grouping (multi/single-option polls) polls are ordered by the original ids.
        #   Vote:
        #       poll_ballot_user has the id of the vote it was generated from.
        #       Ids of poll_ballot get generated automatically. Votes of multi-option polls (3-7) get migrated first.
        #       Within this grouping (multi/single-option polls) poll_ballot_users are ordered by the original vote ids
        #       and poll_ballots - by their value in ascending order.
        #       For multi-option polls votes with same poll_id + user_token get merged. Such a vote gets the lowest id of the merged votes.

        # Motion -> poll_config_approval
        self.check_entries(
            {
                "poll": {
                    1: {
                        **base_poll_fields,
                        "allow_empty": False,
                        "config_id": "poll_config_approval/1",
                        "content_object_id": "motion/1",
                        "visibility": "open",
                        "state": "finished",
                        "published": True,
                        "result": dumps(
                            {
                                "no": "1.000000",
                                "yes": "1.000000",
                                "total_ballots": 2,
                                "entitled_users": 3,
                                "entitled_users_present": 3,
                            }
                        ),
                        "option_ids": [],
                        "ballot_ids": [16, 17],
                        "ballot_user_ids": [1, 2],
                        "entitled_user_ids": [1, 2, 3],
                    },
                },
                "poll_config_approval": {
                    1: {
                        "poll_id": 1,
                        "allow_abstain": True,
                        "onehundred_percent_base": "yes_no_abstain",
                        "required_majority": "no_majority",
                    },
                },
                "poll_entitled_user": {
                    1: {
                        "poll_id": 1,
                        "meeting_user_id": 101,
                        "delegated_meeting_user_id": None,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    2: {
                        "poll_id": 1,
                        "meeting_user_id": 102,
                        "delegated_meeting_user_id": 101,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    3: {
                        "poll_id": 1,
                        "meeting_user_id": 103,
                        "delegated_meeting_user_id": None,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                },
                "poll_ballot_user": {
                    1: {
                        "poll_id": 1,
                        "poll_ballot_id": 17,
                        "represented_meeting_user_id": None,
                        "acting_meeting_user_id": None,
                    },
                    2: {
                        "poll_id": 1,
                        "poll_ballot_id": 16,
                        "represented_meeting_user_id": 102,
                        "acting_meeting_user_id": 101,
                    },
                },
                "poll_ballot": {
                    17: {
                        "poll_id": 1,
                        "value": "yes",
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 1,
                    },
                    16: {
                        "poll_id": 1,
                        "value": "no",
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 2,
                    },
                },
            }
        )

        # Assignment with poll_candidate_list -> poll_config_approval
        self.check_entries(
            {
                "poll": {
                    2: {
                        **base_poll_fields,
                        "allow_empty": False,
                        "config_id": "poll_config_approval/2",
                        "content_object_id": "assignment/1",
                        "visibility": "open",
                        "state": "finished",
                        "published": True,
                        "result": dumps(
                            {
                                "no": "1.000000",
                                "yes": "1.000000",
                                "total_ballots": 2,
                                "entitled_users": 3,
                                "entitled_users_present": 2,
                            }
                        ),
                        "option_ids": [41, 42, 43],
                        "ballot_ids": [18, 19],
                        "ballot_user_ids": [11, 12],
                        "entitled_user_ids": [4, 5, 6],
                    },
                },
                "poll_config_approval": {
                    2: {
                        "poll_id": 2,
                        "allow_abstain": False,
                        "onehundred_percent_base": "yes_no",
                        "required_majority": "no_majority",
                    },
                },
                "poll_entitled_user": {
                    4: {
                        "poll_id": 2,
                        "meeting_user_id": 101,
                        "delegated_meeting_user_id": None,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    5: {
                        "poll_id": 2,
                        "meeting_user_id": 102,
                        "delegated_meeting_user_id": 101,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    6: {
                        "poll_id": 2,
                        "meeting_user_id": 103,
                        "delegated_meeting_user_id": None,
                        "present": False,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                },
                "poll_option": {
                    41: {
                        "poll_id": 2,
                        "weight": 1,
                        "text": None,
                        "content_object_id": "user/21",
                    },
                    42: {
                        "poll_id": 2,
                        "weight": 2,
                        "text": None,
                        "content_object_id": "user/22",
                    },
                    43: {
                        "poll_id": 2,
                        "weight": 2,
                        "text": None,
                        "content_object_id": "user/23",
                    },
                },
                "poll_ballot_user": {
                    11: {
                        "poll_id": 2,
                        "poll_ballot_id": 19,
                        "represented_meeting_user_id": None,
                        "acting_meeting_user_id": None,
                    },
                    12: {
                        "poll_id": 2,
                        "poll_ballot_id": 18,
                        "represented_meeting_user_id": 102,
                        "acting_meeting_user_id": 101,
                    },
                },
                "poll_ballot": {
                    19: {
                        "poll_id": 2,
                        "value": "yes",
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 11,
                    },
                    18: {
                        "poll_id": 2,
                        "value": "no",
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 12,
                    },
                },
            }
        )

        # Topic -> poll_config_selection
        self.check_entries(
            {
                "poll": {
                    3: {
                        **base_poll_fields,
                        "allow_empty": True,
                        "config_id": "poll_config_selection/3",
                        "content_object_id": "topic/1",
                        "visibility": "open",
                        "state": "finished",
                        "published": True,
                        "result": dumps(
                            {
                                "11": "1.000000",
                                "13": "2.000000",
                                "nota": "1.000000",
                                "empty": "1.000000",
                                "total_ballots": 3,
                                "entitled_users": 4,
                                "entitled_users_present": 4,
                            }
                        ),
                        "option_ids": [11, 12, 13],
                        "ballot_ids": [1, 2, 3, 4],
                        "ballot_user_ids": [21, 23, 24, 25],
                        "entitled_user_ids": [7, 8, 9, 10],
                    },
                },
                "poll_config_selection": {
                    3: {
                        "poll_id": 3,
                        "min_options_amount": 1,
                        "max_options_amount": 3,
                        "allow_nota": True,
                        "strike_out": True,
                        "onehundred_percent_base": "no_general",
                        "required_majority": "no_majority",
                        "display_chart": "pie",
                    },
                },
                "poll_entitled_user": {
                    7: {
                        "poll_id": 3,
                        "meeting_user_id": 101,
                        "delegated_meeting_user_id": None,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    8: {
                        "poll_id": 3,
                        "meeting_user_id": 102,
                        "delegated_meeting_user_id": 101,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    9: {
                        "poll_id": 3,
                        "meeting_user_id": 103,
                        "delegated_meeting_user_id": None,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    10: {
                        "poll_id": 3,
                        "meeting_user_id": None,
                        "delegated_meeting_user_id": None,
                        "present": True,
                        "original_user_id": 5,
                        "original_delegated_user_id": None,
                    },
                },
                "poll_option": {
                    11: {
                        "poll_id": 3,
                        "weight": 10000,
                        "text": "Option 3/1",
                        "content_object_id": None,
                    },
                    12: {
                        "poll_id": 3,
                        "weight": 10000,
                        "text": "Option 3/2",
                        "content_object_id": None,
                    },
                    13: {
                        "poll_id": 3,
                        "weight": 10000,
                        "text": "Option 3/3",
                        "content_object_id": None,
                    },
                },
                "poll_ballot_user": {
                    21: {
                        "poll_id": 3,
                        "poll_ballot_id": 1,
                        "represented_meeting_user_id": 102,
                        "acting_meeting_user_id": 101,
                    },
                    23: {
                        "poll_id": 3,
                        "poll_ballot_id": 2,
                        "represented_meeting_user_id": 101,
                        "acting_meeting_user_id": 101,
                    },
                    24: {
                        "poll_id": 3,
                        "poll_ballot_id": 3,
                        "represented_meeting_user_id": 103,
                        "acting_meeting_user_id": 103,
                    },
                    25: {
                        "poll_id": 3,
                        "poll_ballot_id": 4,
                        "represented_meeting_user_id": None,
                        "acting_meeting_user_id": None,
                    },
                },
                "poll_ballot": {
                    1: {
                        "poll_id": 3,
                        "value": "11, 13",
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 21,
                    },
                    2: {
                        "poll_id": 3,
                        "value": "13",
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 23,
                    },
                    3: {
                        "poll_id": 3,
                        "value": "nota",
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 24,
                    },
                    4: {
                        "poll_id": 3,
                        "value": None,
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 25,
                    },
                },
            }
        )

        # Assignment with max_votes_per_option > 1 -> poll_config_rating_score
        self.check_entries(
            {
                "poll": {
                    4: {
                        **base_poll_fields,
                        "allow_empty": False,
                        "config_id": "poll_config_rating_score/4",
                        "content_object_id": "assignment/2",
                        "visibility": "open",
                        "state": "finished",
                        "published": True,
                        "result": dumps(
                            {
                                "16": "1.000000",
                                "17": "2.000000",
                                "18": "2.000000",
                                "total_ballots": 2,
                                "entitled_users": 3,
                                "entitled_users_present": 2,
                            }
                        ),
                        "option_ids": [16, 17, 18],
                        "ballot_ids": [5, 6],
                        "ballot_user_ids": [31, 34],
                        "entitled_user_ids": [11, 12, 13],
                    },
                },
                "poll_config_rating_score": {
                    4: {
                        "poll_id": 4,
                        "min_options_amount": 0,
                        "max_options_amount": 0,
                        "max_votes_per_option": 2,
                        "max_vote_sum": 1,
                        "min_vote_sum": 4,
                        "onehundred_percent_base": "cast",
                        "required_majority": "no_majority",
                    },
                },
                "poll_entitled_user": {
                    11: {
                        "poll_id": 4,
                        "meeting_user_id": 101,
                        "delegated_meeting_user_id": None,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    12: {
                        "poll_id": 4,
                        "meeting_user_id": 102,
                        "delegated_meeting_user_id": 101,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    13: {
                        "poll_id": 4,
                        "meeting_user_id": 103,
                        "delegated_meeting_user_id": None,
                        "present": False,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                },
                "poll_option": {
                    16: {
                        "poll_id": 4,
                        "weight": 10000,
                        "text": None,
                        "content_object_id": "user/21",
                    },
                    17: {
                        "poll_id": 4,
                        "weight": 10000,
                        "text": None,
                        "content_object_id": "user/22",
                    },
                    18: {
                        "poll_id": 4,
                        "weight": 10000,
                        "text": None,
                        "content_object_id": "user/23",
                    },
                },
                "poll_ballot_user": {
                    31: {
                        "poll_id": 4,
                        "poll_ballot_id": 5,
                        "represented_meeting_user_id": 102,
                        "acting_meeting_user_id": 102,
                    },
                    34: {
                        "poll_id": 4,
                        "poll_ballot_id": 6,
                        "represented_meeting_user_id": 101,
                        "acting_meeting_user_id": 102,
                    },
                },
                "poll_ballot": {
                    5: {
                        "poll_id": 4,
                        "value": dumps(
                            {
                                "16": "1.000000",
                                "17": "1.000000",
                                "18": "2.000000",
                            }
                        ),
                        "weight": Decimal(4),
                        "split": False,
                        "poll_ballot_user_id": 31,
                    },
                    6: {
                        "poll_id": 4,
                        "value": dumps({"17": "1.000000"}),
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 34,
                    },
                },
            }
        )

        # Assignment with Y -> poll_config_selection
        self.check_entries(
            {
                "poll": {
                    5: {
                        **base_poll_fields,
                        "allow_empty": False,
                        "config_id": "poll_config_selection/5",
                        "content_object_id": "assignment/3",
                        "visibility": "open",
                        "state": "finished",
                        "published": True,
                        "result": dumps(
                            {
                                "21": "1.000000",
                                "22": "2.000000",
                                "total_ballots": 3,
                                "entitled_users": 3,
                                "entitled_users_present": 0,
                            }
                        ),
                        "option_ids": [21, 22],
                        "ballot_ids": [7, 8],
                        "ballot_user_ids": [41, 43],
                        "entitled_user_ids": [14, 15, 16],
                    },
                },
                "poll_config_selection": {
                    5: {
                        "poll_id": 5,
                        "min_options_amount": 1,
                        "max_options_amount": 4,
                        "allow_nota": False,
                        "strike_out": False,
                        "onehundred_percent_base": "no_general",
                        "required_majority": "no_majority",
                        "display_chart": None,
                    },
                },
                "poll_entitled_user": {
                    14: {
                        "poll_id": 5,
                        "meeting_user_id": 101,
                        "delegated_meeting_user_id": None,
                        "present": False,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    15: {
                        "poll_id": 5,
                        "meeting_user_id": 102,
                        "delegated_meeting_user_id": 101,
                        "present": False,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    16: {
                        "poll_id": 5,
                        "meeting_user_id": 103,
                        "delegated_meeting_user_id": None,
                        "present": False,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                },
                "poll_option": {
                    21: {
                        "poll_id": 5,
                        "weight": 10000,
                        "text": None,
                        "content_object_id": "user/22",
                    },
                    22: {
                        "poll_id": 5,
                        "weight": 10000,
                        "text": None,
                        "content_object_id": "user/21",
                    },
                },
                "poll_ballot_user": {
                    41: {
                        "poll_id": 5,
                        "poll_ballot_id": 7,
                        "represented_meeting_user_id": 102,
                        "acting_meeting_user_id": 102,
                    },
                    43: {
                        "poll_id": 5,
                        "poll_ballot_id": 8,
                        "represented_meeting_user_id": 101,
                        "acting_meeting_user_id": 101,
                    },
                },
                "poll_ballot": {
                    7: {
                        "poll_id": 5,
                        "value": "21, 22",
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 41,
                    },
                    8: {
                        "poll_id": 5,
                        "value": "22",
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 43,
                    },
                },
            }
        )

        # Assignment with N -> poll_config_selection
        self.check_entries(
            {
                "poll": {
                    6: {
                        **base_poll_fields,
                        "allow_empty": False,
                        "config_id": "poll_config_selection/6",
                        "content_object_id": "assignment/4",
                        "visibility": "open",
                        "state": "finished",
                        "published": True,
                        "result": dumps(
                            {
                                "26": "1.000000",
                                "27": "2.000000",
                                "total_ballots": 3,
                                "entitled_users": 3,
                                "entitled_users_present": 0,
                            }
                        ),
                        "option_ids": [26, 27],
                        "ballot_ids": [9, 10],
                        "ballot_user_ids": [51, 53],
                        "entitled_user_ids": [17, 18, 19],
                    },
                },
                "poll_config_selection": {
                    6: {
                        "poll_id": 6,
                        "min_options_amount": 1,
                        "max_options_amount": 4,
                        "allow_nota": False,
                        "strike_out": False,
                        "onehundred_percent_base": "no_general",
                        "required_majority": "no_majority",
                        "display_chart": None,
                    },
                },
                "poll_entitled_user": {
                    17: {
                        "poll_id": 6,
                        "meeting_user_id": 101,
                        "delegated_meeting_user_id": None,
                        "present": False,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    18: {
                        "poll_id": 6,
                        "meeting_user_id": 102,
                        "delegated_meeting_user_id": 101,
                        "present": False,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    19: {
                        "poll_id": 6,
                        "meeting_user_id": 103,
                        "delegated_meeting_user_id": None,
                        "present": False,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                },
                "poll_option": {
                    26: {
                        "poll_id": 6,
                        "weight": 10000,
                        "text": None,
                        "content_object_id": "user/21",
                    },
                    27: {
                        "poll_id": 6,
                        "weight": 10000,
                        "text": None,
                        "content_object_id": "user/22",
                    },
                },
                "poll_ballot_user": {
                    51: {
                        "poll_id": 6,
                        "poll_ballot_id": 9,
                        "represented_meeting_user_id": 102,
                        "acting_meeting_user_id": 102,
                    },
                    53: {
                        "poll_id": 6,
                        "poll_ballot_id": 10,
                        "represented_meeting_user_id": 101,
                        "acting_meeting_user_id": 101,
                    },
                },
                "poll_ballot": {
                    9: {
                        "poll_id": 6,
                        "value": "26, 27",
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 51,
                    },
                    10: {
                        "poll_id": 6,
                        "value": "27",
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 53,
                    },
                },
            }
        )

        # Assignment - other -> poll_config_rating_approval
        self.check_entries(
            {
                "poll": {
                    7: {
                        **base_poll_fields,
                        "allow_empty": True,
                        "config_id": "poll_config_rating_approval/7",
                        "content_object_id": "assignment/4",
                        "visibility": "open",
                        "state": "finished",
                        "published": False,
                        "result": dumps(
                            {
                                "36": {"no": "2.000000", "yes": "2.000000"},
                                "37": {"no": "3.000000"},
                                "38": {"no": "2.000000"},
                                "40": {},
                                "empty": "1.000000",
                                "total_ballots": 3,
                                "entitled_users": 6,
                                "entitled_users_present": 4,
                            }
                        ),
                        "option_ids": [36, 37, 38, 40],
                        "ballot_ids": [11, 12, 13, 14, 15],
                        "ballot_user_ids": [61, 64, 67, 69, 70],
                        "entitled_user_ids": [20, 21, 22, 23, 24, 25],
                    },
                },
                "poll_config_rating_approval": {
                    7: {
                        "poll_id": 7,
                        "min_options_amount": 1,
                        "max_options_amount": 4,
                        "max_yes_amount": None,
                        "allow_abstain": False,
                        "onehundred_percent_base": "entitled",
                        "required_majority": "no_majority",
                    },
                },
                "poll_entitled_user": {
                    20: {
                        "poll_id": 7,
                        "meeting_user_id": 101,
                        "delegated_meeting_user_id": None,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    21: {
                        "poll_id": 7,
                        "meeting_user_id": 102,
                        "delegated_meeting_user_id": 101,
                        "present": False,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    22: {
                        "poll_id": 7,
                        "meeting_user_id": 103,
                        "delegated_meeting_user_id": None,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    23: {
                        "poll_id": 7,
                        "meeting_user_id": 104,
                        "delegated_meeting_user_id": 101,
                        "present": True,
                        "original_user_id": 14,
                        "original_delegated_user_id": 22,
                    },
                    24: {
                        "poll_id": 7,
                        "meeting_user_id": 104,
                        "delegated_meeting_user_id": 101,
                        "present": True,
                        "original_user_id": None,
                        "original_delegated_user_id": None,
                    },
                    25: {
                        "poll_id": 7,
                        "meeting_user_id": None,
                        "delegated_meeting_user_id": None,
                        "present": False,
                        "original_user_id": 17,
                        "original_delegated_user_id": 41,
                    },
                },
                "poll_option": {
                    36: {
                        "poll_id": 7,
                        "weight": 1,
                        "text": None,
                        "content_object_id": "user/21",
                    },
                    37: {
                        "poll_id": 7,
                        "weight": 1,
                        "text": None,
                        "content_object_id": "user/22",
                    },
                    38: {
                        "poll_id": 7,
                        "weight": 1,
                        "text": None,
                        "content_object_id": "user/23",
                    },
                    40: {
                        "poll_id": 7,
                        "weight": 10000,
                        "text": None,
                        "content_object_id": None,
                    },
                },
                "poll_ballot_user": {
                    61: {
                        "poll_id": 7,
                        "poll_ballot_id": 14,
                        "represented_meeting_user_id": 102,
                        "acting_meeting_user_id": 101,
                    },
                    64: {
                        "poll_id": 7,
                        "poll_ballot_id": 13,
                        "represented_meeting_user_id": 101,
                        "acting_meeting_user_id": 101,
                    },
                    67: {
                        "poll_id": 7,
                        "poll_ballot_id": 12,
                        "represented_meeting_user_id": 103,
                        "acting_meeting_user_id": 103,
                    },
                    69: {
                        "poll_id": 7,
                        "poll_ballot_id": 11,
                        "represented_meeting_user_id": None,
                        "acting_meeting_user_id": None,
                    },
                    70: {
                        "poll_id": 7,
                        "poll_ballot_id": 15,
                        "represented_meeting_user_id": None,
                        "acting_meeting_user_id": None,
                    },
                },
                "poll_ballot": {
                    11: {
                        "poll_id": 7,
                        "value": dumps(
                            {
                                "36": "no",
                            }
                        ),
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 69,
                    },
                    12: {
                        "poll_id": 7,
                        "value": dumps(
                            {
                                "36": "no",
                                "37": "no",
                            }
                        ),
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 67,
                    },
                    13: {
                        "poll_id": 7,
                        "value": dumps(
                            {
                                "36": "yes",
                                "37": "no",
                                "38": "no",
                            }
                        ),
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 64,
                    },
                    14: {
                        "poll_id": 7,
                        "value": dumps(
                            {
                                "36": "yes",
                                "37": "no",
                                "38": "yes",
                            }
                        ),
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 61,
                    },
                    15: {
                        "poll_id": 7,
                        "value": None,
                        "weight": Decimal(1),
                        "split": False,
                        "poll_ballot_user_id": 70,
                    },
                },
            }
        )

    def test_result_and_ballots(self) -> None:
        """
        Ensures the correct migration by migrating and checking 2 polls
        for each special case:
            motion - as single option poll
            topic - as multiple options poll
        Cases:
            1. is_pseudoanonymized: True -> no link between ballot and ballot_user
            2. type: analog -> no ballots, no ballot users, invalid votes in poll/result
            3. state: created -> no poll/result
        """

        self._create_meeting_with_users(user_ids=[1], add_to_group_ids=[1])

        test_data: dict[TableFullQualifiedId, PartialModel] = {}
        extra_data_dicts: tuple[dict[str, Any], ...] = (
            {"is_pseudoanonymized": True},
            {"type": "analog"},
            {"state": "created"},
        )
        for base, extra_data in enumerate(extra_data_dicts):
            has_votes = base < 2
            # Single option poll
            motion_id = base + 1
            motion_poll_id = base * 2 + 1
            motion_option_id = base * 3 + 1
            test_data.update(
                {
                    **get_motion_data(motion_id),
                    **self._get_poll_data(
                        poll_id=motion_poll_id,
                        content_object_id=f"motion/{motion_id}",
                        extra_data={
                            "votesinvalid": Decimal(3),
                            "votescast": Decimal(2),
                            **extra_data,
                        },
                    ),
                    **self._get_option_data(
                        base=motion_option_id,
                        poll_id=motion_poll_id,
                        content_object_id=f"motion/{motion_id}",
                        extra_data=({"yes": 1, "no": 1} if has_votes else {}),
                    ),
                }
            )
            if has_votes:
                test_data.update(
                    {
                        **self._get_vote_data(
                            base=base * 5 + 1,
                            option_id=motion_option_id,
                            value="Y",
                            user_id=1,
                            delegated_user_id=1,
                        ),
                        **self._get_vote_data(
                            base=base * 5 + 2,
                            option_id=motion_option_id,
                            value="N",
                        ),
                    }
                )
            # Multiple options poll
            topic_id = base + 1
            topic_poll_id = base * 2 + 2
            topic_option_id_1 = base * 3 + 2
            topic_option_id_2 = base * 3 + 3
            test_data.update(
                {
                    **get_topic_data(topic_id),
                    **self._get_poll_data(
                        poll_id=topic_poll_id,
                        onehundred_percent_base="Y",
                        pollmethod="Y",
                        content_object_id=f"topic/{topic_id}",
                        extra_data={
                            "votesinvalid": Decimal(2),
                            "votescast": Decimal(2),
                            **extra_data,
                        },
                    ),
                    **self._get_option_data(
                        base=topic_option_id_1,
                        poll_id=topic_poll_id,
                        text="Option 1",
                        extra_data=({"yes": 1} if has_votes else {}),
                    ),
                    **self._get_option_data(
                        base=topic_option_id_2,
                        poll_id=topic_poll_id,
                        text="Option 2",
                        extra_data=({"yes": 2} if has_votes else {}),
                    ),
                }
            )
            if has_votes:
                test_data.update(
                    {
                        **self._get_vote_data(
                            base=base * 5 + 3,
                            option_id=topic_option_id_1,
                            value="Y",
                            user_id=1,
                            delegated_user_id=1,
                        ),
                        **self._get_vote_data(
                            base=base * 5 + 4,
                            option_id=topic_option_id_2,
                            value="Y",
                            user_id=1,
                            delegated_user_id=1,
                        ),
                        **self._get_vote_data(
                            base=base * 5 + 5,
                            option_id=topic_option_id_2,
                            value="Y",
                        ),
                    }
                )

        self.create_entries(test_data)
        self.make_migration_request(self.create_migration_manager())

        expected_data: ModelMap = defaultdict(dict)
        for base in range(2):
            poll_data = (
                {}
                if base
                else {
                    "anonymized": True,
                    "visibility": "open" if base == 0 else "secret",
                }
            )
            expected_data["poll"][base * 2 + 1] = {
                **poll_data,
                "option_ids": [],
                "ballot_ids": [] if base else [3, 4],
                "ballot_user_ids": [] if base else [1, 2],
                "result": dumps(
                    {
                        "no": "1.000000",
                        "yes": "1.000000",
                        **({"invalid": 3} if base else {}),
                        "total_ballots": 2,
                        "entitled_users": 0,
                        "entitled_users_present": 0,
                    }
                ),
            }
            expected_data["poll"][base * 2 + 2] = {
                **poll_data,
                "option_ids": [base * 3 + 2, base * 3 + 3],
                "ballot_ids": [] if base else [1, 2],
                "ballot_user_ids": [] if base else [3, 5],
                "result": dumps(
                    {
                        str(base * 3 + 2): "1.000000",
                        str(base * 3 + 3): "2.000000",
                        **({"invalid": 2} if base else {}),
                        "total_ballots": 2,
                        "entitled_users": 0,
                        "entitled_users_present": 0,
                    }
                ),
            }
        expected_data["poll"][5] = {
            "option_ids": [],
            "ballot_ids": [],
            "ballot_user_ids": [],
            "result": None,
        }
        expected_data["poll"][6] = {
            "option_ids": [8, 9],
            "ballot_ids": [],
            "ballot_user_ids": [],
            "result": None,
        }
        expected_data["poll_ballot"] = {
            ballot_id: {
                "poll_id": poll_id,
                "value": value,
                "poll_ballot_user_id": None,
            }
            for poll_id, ballot_ids in {
                1: [(3, "no"), (4, "yes")],
                2: [(1, "2, 3"), (2, "3")],
            }.items()
            for ballot_id, value in ballot_ids
        }
        expected_data["poll_ballot_user"] = {
            ballot_user_id: {
                "poll_id": poll_id,
                "acting_meeting_user_id": meeting_user_id,
                "represented_meeting_user_id": meeting_user_id,
                "poll_ballot_id": None,
            }
            for poll_id, ballot_user_ids in {
                1: [(1, 101), (2, None)],
                2: [(3, 101), (5, None)],
            }.items()
            for ballot_user_id, meeting_user_id in ballot_user_ids
        }
        for collection in ["poll_ballot", "poll_ballot_user"]:
            self.assert_entries_not_exist(
                collection, FilterOperator("poll_id", "in", list(range(3, 7)))
            )

        self.check_entries(expected_data)

    def test_poll_meeting_setting(self) -> None:
        """
        Checks that:
            - defaults are set for empty fields
            - defaults are set for fields with incorrect values
            - values are transformed correctly
        """
        methods = (
            (None, None, None),
            ("nya", "Y", "YNA"),
            ("YN", "YN", None),
            ("YNA", "YNA", None),
            ("yna", None, None),
            ("Y", None, None),
            ("N", None, None),
        )
        types = (None, "analog", "named", "pseudoanonymous", "cryptographic")
        onehundred_percent_bases = (None, "Y", "N", "YN", "YNA")

        meetings_data = {}
        for i, method in enumerate(methods):
            extra_data = {
                "assignment_poll_default_method": method[0],
                "motion_poll_default_method": method[1],
                "poll_default_method": method[2],
            }
            if i <= 4:
                for poll_type in ("assignment_", "motion_", ""):
                    extra_data.update(
                        {
                            f"{poll_type}poll_default_type": types[i],
                            f"{poll_type}poll_default_onehundred_percent_base": onehundred_percent_bases[
                                i
                            ],
                        }
                    )
            meetings_data.update(
                get_meeting_data(i + 1, {f"meeting_t/{i + 1}": extra_data})
            )
        self.create_entries(meetings_data)
        self.make_migration_request(self.create_migration_manager())

        expected_data = {}
        defaults = {
            "assignment": {
                "method": "selection.yes",
                "visibility": "secret",
                "onehundred_percent_base": "valid",
            },
            "motion": {
                "method": "approval.yes_no_abstain",
                "visibility": "secret",
                "onehundred_percent_base": "yes_no_abstain",
            },
            "topic": {
                "method": "selection.yes",
                "visibility": "manually",
                "onehundred_percent_base": "yes_no_abstain",
            },
        }
        for i, data in enumerate(
            (
                {},
                {
                    "all": {
                        "visibility": "manually",
                        "onehundred_percent_base": "no_general",
                    }
                },
                {
                    "all": {
                        "visibility": "open",
                        "onehundred_percent_base": "no_general",
                    },
                    "assignment": {"method": "rating_approval.yes_no"},
                    "motion": {"method": "approval.yes_no"},
                },
                {
                    "all": {"onehundred_percent_base": "yes_no"},
                    "assignment": {"method": "rating_approval.yes_no_abstain"},
                    "motion": {"method": "approval.yes_no_abstain"},
                    "topic": {"visibility": "secret"},
                },
                {
                    "all": {"onehundred_percent_base": "yes_no_abstain"},
                    "assignment": {"method": "rating_approval.yes_no_abstain"},
                    "topic": {"visibility": "secret"},
                },
                {},
                {"assignment": {"method": "selection.no"}},
            )
        ):
            expected_data[i + 1] = {
                "meeting_id": i + 1,
                "used_as_assignment_poll_config_in_meeting_id": i + 1,
                **defaults["assignment"],
                **data.get("assignment", {}),
                **data.get("all", {}),
            }
            expected_data[i + 8] = {
                "meeting_id": i + 1,
                "used_as_motion_poll_config_in_meeting_id": i + 1,
                **defaults["motion"],
                **data.get("motion", {}),
                **data.get("all", {}),
            }
            expected_data[i + 15] = {
                "meeting_id": i + 1,
                "used_as_topic_poll_config_in_meeting_id": i + 1,
                **defaults["topic"],
                **data.get("topic", {}),
                **data.get("all", {}),
            }
        self.check_entries(
            {
                "meeting_poll_setting": expected_data,
                "meeting": {
                    id_: {
                        "poll_setting_ids": [i * 7 + id_ for i in [0, 1, 2]],
                        "assignment_poll_config_id": id_,
                        "motion_poll_config_id": id_ + 7,
                        "topic_poll_config_id": id_ + 14,
                    }
                    for id_ in range(1, 8)
                },
            }
        )

    def base_test_check_db_prerequisites(self, is_analog_poll: bool) -> None:
        self._create_meeting_with_users(user_ids=[1, 2, 3], add_to_group_ids=[1])
        self._create_users([21, 22, 23])

        type_: Literal["analog", "named", "pseudoanonymous", "cryptographic"] = (
            "analog" if is_analog_poll else "named"
        )
        polls_data = {
            # ----- Running poll, is_pseudoanonymized = False
            **get_motion_data(),
            **self._get_poll_data(
                poll_id=1,
                content_object_id="motion/1",
                type_="analog" if is_analog_poll else "pseudoanonymous",
                state="started",
            ),
            **self._get_poll_data(
                poll_id=2,
                content_object_id="motion/1",
                type_="analog" if is_analog_poll else "cryptographic",
                state="started",
            ),
            # ----- Incorrect onehundred_percent_base + (for selection polls) pollmethod
            # Motion (+ global option is not included to the single option check)
            **self._get_poll_data(
                poll_id=3,
                content_object_id="motion/1",
                type_=type_,
                onehundred_percent_base="Y",
                extra_data={"global_option_id": 103, "global_abstain": True},
            ),
            **self._get_option_data(102, poll_id=3, content_object_id="motion/1"),
            **self._get_option_data(103, poll_id=3),
            # Assignment with poll_candidate_list (+ global option is not included to the single option check)
            **get_assignment_data(),
            **self._get_poll_data(
                poll_id=4,
                content_object_id="assignment/1",
                type_=type_,
                onehundred_percent_base="N",
                extra_data={"global_option_id": 104, "global_abstain": True},
            ),
            "poll_candidate_list/1": {"meeting_id": 1},
            **self._get_option_data(
                1, poll_id=4, content_object_id="poll_candidate_list/1"
            ),
            **self._get_option_data(104, poll_id=4),
            # Topic
            **get_topic_data(),
            **self._get_poll_data(
                poll_id=5,
                content_object_id="topic/1",
                type_=type_,
                pollmethod="YN",
                onehundred_percent_base="YN",
            ),
            # Assignment with max_votes_per_option > 1
            **self._get_poll_data(
                poll_id=6,
                content_object_id="assignment/1",
                type_=type_,
                pollmethod="YNA",
                onehundred_percent_base="YN",
                extra_data={"max_votes_per_option": 2},
            ),
            **self._get_option_data(2, poll_id=6, content_object_id="user/1"),
            # Assignment with selection
            **self._get_poll_data(
                poll_id=7,
                content_object_id="assignment/1",
                type_=type_,
                pollmethod="Y",
                onehundred_percent_base="YNA",
            ),
            **self._get_option_data(3, poll_id=7, content_object_id="user/1"),
            # Assignment - other
            **self._get_poll_data(
                poll_id=8,
                content_object_id="assignment/1",
                type_=type_,
                pollmethod="YN",
                onehundred_percent_base="Y",
            ),
            **self._get_option_data(4, poll_id=8, content_object_id="user/1"),
            # ----- options
            # Option not linked to poll
            **self._get_option_data(
                9, poll_id=11, text="Wild option", extra_data={"poll_id": None}
            ),
            # Invalid option/content_object_id
            # # Motion
            **self._get_poll_data(
                poll_id=9,
                content_object_id="motion/1",
                type_=type_,
            ),
            **self._get_option_data(5, poll_id=9, content_object_id="user/1"),
            "poll_candidate_list/5": {"meeting_id": 1},
            **self._get_option_data(
                151, poll_id=9, content_object_id="poll_candidate_list/5"
            ),
            **self._get_option_data(152, poll_id=9),
            # # Assignment
            **self._get_poll_data(
                poll_id=10,
                content_object_id="assignment/1",
                type_=type_,
            ),
            **self._get_option_data(6, poll_id=10, content_object_id="motion/1"),
            **self._get_option_data(7, poll_id=10),
            # Invalid option/text
            # # Topic
            **self._get_poll_data(
                poll_id=11,
                content_object_id="topic/1",
                type_=type_,
            ),
            **self._get_option_data(8, poll_id=11, content_object_id="motion/1"),
            **self._get_option_data(108, poll_id=11),
            # ----- global_option
            # Missing global option on global_yes/global_no = True
            **self._get_poll_data(
                poll_id=12,
                content_object_id="motion/1",
                type_=type_,
                extra_data={"global_yes": True},
            ),
            # option/poll_id != option/used_as_global_option_in_poll_id
            **self._get_poll_data(
                poll_id=13,
                content_object_id="motion/1",
                type_=type_,
                extra_data={"global_option_id": 20},
            ),
            **self._get_option_data(20, poll_id=2, content_object_id="motion/1"),
            # (split-)vote for regular and global option
            **self._get_poll_data(
                poll_id=14,
                content_object_id="assignment/1",
                type_=type_,
                extra_data={
                    "global_yes": True,
                    "global_option_id": 32,
                    "max_votes_amount": 3,
                    "max_votes_per_option": 2,
                },
            ),
            **self._get_option_data(30, poll_id=14, content_object_id="user/1"),
            **self._get_option_data(31, poll_id=14, content_object_id="user/2"),
            **self._get_option_data(32, poll_id=14, text="Nota-Option"),
            **self._get_vote_data(50, option_id=30, value="Y", user_id=1),
            **self._get_vote_data(51, option_id=31, value="Y", user_id=1),
            **self._get_vote_data(52, option_id=30, value="Y", user_id=2),
            **self._get_vote_data(53, option_id=32, value="Y", user_id=2),
            # ----- single option polls: multiple options + multiple votes per user
            # # Motion
            **get_motion_data(7),
            **self._get_poll_data(
                poll_id=15,
                content_object_id="motion/7",
                type_=type_,
            ),
            **self._get_option_data(35, poll_id=15, content_object_id="motion/7"),
            **self._get_option_data(36, poll_id=15, content_object_id="motion/1"),
            **self._get_vote_data(
                58, option_id=35, value="Y", user_id=2, delegated_user_id=1
            ),
            **self._get_vote_data(
                59, option_id=35, value="Y", user_id=1, delegated_user_id=1
            ),
            **self._get_vote_data(
                60, option_id=35, value="N", user_id=1, delegated_user_id=1
            ),
            # # Assignment
            **self._get_poll_data(
                poll_id=16,
                content_object_id="assignment/1",
                type_=type_,
            ),
            "poll_candidate_list/2": {"meeting_id": 1},
            **self._get_option_data(
                38, poll_id=16, content_object_id="poll_candidate_list/2"
            ),
            **self._get_option_data(39, poll_id=16, content_object_id="user/1"),
            **self._get_vote_data(
                61, option_id=38, value="Y", user_id=1, delegated_user_id=1
            ),
            **self._get_vote_data(
                62, option_id=38, value="N", user_id=1, delegated_user_id=1
            ),
            **self._get_vote_data(
                63, option_id=38, value="N", user_id=2, delegated_user_id=1
            ),
            # ----- vote/value
            **self._get_vote_data(64, option_id=38, value="no"),  # type: ignore
            # ----- split_vote_same_weight
            **self._get_poll_data(
                poll_id=18,
                content_object_id="topic/1",
                type_=type_,
            ),
            **self._get_option_data(40, poll_id=18, text="Option 10"),
            **self._get_option_data(41, poll_id=18, text="Option 20"),
            **self._get_vote_data(
                68,
                option_id=40,
                value="Y",
                user_id=1,
                delegated_user_id=1,
                weight=1,
            ),
            **self._get_vote_data(
                69,
                option_id=41,
                value="N",
                user_id=1,
                delegated_user_id=2,
                weight=1,
            ),
            **self._get_vote_data(
                70,
                option_id=40,
                value="Y",
                user_id=2,
            ),
            **self._get_vote_data(
                71,
                option_id=41,
                value="N",
                user_id=2,
            ),
            **self._get_vote_data(
                72,
                option_id=40,
                value="Y",
                user_id=3,
                delegated_user_id=3,
                weight=2,
            ),
            **self._get_vote_data(
                73,
                option_id=41,
                value="N",
                user_id=3,
                delegated_user_id=3,
                weight=2,
            ),
            **self._get_vote_data(
                74,
                option_id=41,
                value="A",
                user_id=3,
                delegated_user_id=3,
                weight=3,
            ),
            # ----- split_vote_same_users
            **self._get_poll_data(
                poll_id=19,
                content_object_id="topic/1",
                type_=type_,
            ),
            **self._get_option_data(42, poll_id=19, text="Option 10"),
            **self._get_vote_data(
                78,
                option_id=42,
                value="Y",
                user_id=1,
                delegated_user_id=1,
                user_token="pseudo-token-10-1",
            ),
            **self._get_vote_data(
                79,
                option_id=42,
                value="N",
                user_id=1,
                delegated_user_id=2,
                user_token="pseudo-token-10-1",
            ),
            **self._get_vote_data(
                80,
                option_id=42,
                value="Y",
                user_id=2,
                delegated_user_id=1,
                user_token="pseudo-token-10-2",
            ),
            **self._get_vote_data(
                81,
                option_id=42,
                value="N",
                user_id=3,
                delegated_user_id=1,
                user_token="pseudo-token-10-2",
            ),
            **self._get_vote_data(
                82,
                option_id=42,
                value="Y",
                user_id=2,
                delegated_user_id=1,
                user_token="pseudo-token-10-3",
            ),
            **self._get_vote_data(
                83,
                option_id=42,
                value="N",
                user_id=3,
                delegated_user_id=1,
                user_token="pseudo-token-10-3",
            ),
            **self._get_vote_data(
                84,
                option_id=42,
                value="A",
                user_id=3,
                delegated_user_id=2,
                user_token="pseudo-token-10-3",
            ),
        }
        self.create_entries(polls_data)

        result = self.make_migration_request(
            self.create_migration_manager(), True, "Expected pre-checks to fail"
        )

        expected_errors = (
            "openslides_backend.migrations.exceptions.MigrationException: "
            "Data integrity check for migration 0104_new_vote_service failed.\n"
            "Some entries contain forbidden values and can not be migrated:\n\n"
            "Invalid values in poll/state for ids: [1, 2].\n"
            "Value must be one of: ['created', 'finished', 'published'].\n"
            "Found invalid values: ['started'].\n\n"
        )
        if not is_analog_poll:
            expected_errors += (
                "Polls with types 'pseudoanonymous' and 'cryptographic' must have is_pseudoanonymized = 't'.\n"
                "Affected option ids: [1, 2].\n\n"
            )
        expected_errors += (
            "Invalid values in poll/onehundred_percent_base for ids: [3, 4, 8].\n"
            "Value must be one of: ['YN', 'YNA', 'valid', 'cast', 'entitled', 'entitled_present', 'disabled'].\n"
            "Found invalid values: ['Y', 'N'].\n\n"
            "Invalid values in poll/onehundred_percent_base for ids: [5].\n"
            "Value must be one of: ['Y', 'N'].\n"
            "Found invalid values: ['YN'].\n\n"
            "Invalid values in poll/onehundred_percent_base for ids: [6].\n"
            "Value must be one of: ['Y', 'valid', 'cast', 'entitled', 'entitled_present', 'disabled'].\n"
            "Found invalid values: ['YN'].\n\n"
            "Invalid values in poll/onehundred_percent_base for ids: [7].\n"
            "Value must be one of: ['Y', 'N', 'valid', 'cast', 'entitled', 'entitled_present', 'disabled'].\n"
            "Found invalid values: ['YNA'].\n\n"
            "Invalid values in poll/pollmethod for ids: [5].\n"
            "Value must be one of: ['Y', 'N'].\n"
            "Found invalid values: ['YN'].\n\n"
            "Either poll_id or used_as_global_option_in_poll_id must be defined for an option.\n"
            "Affected option ids: [9].\n\n"
            "Invalid option/content_object_id: collection must be 'motion' if collection of poll/content_object_id is 'motion'.\n"
            "Affected option ids: [5, 151, 152].\n\n"
            "Invalid option/content_object_id: collection must be 'user' or 'poll_candidate_list' if collection of poll/content_object_id is 'assignment'.\n"
            "Affected option ids: [6].\n\n"
            "Invalid option/text: can not be empty if collection of poll/content_object_id is 'topic'.\n"
            "Affected option ids: [8, 108].\n\n"
            "poll/global_yes, poll/global_no and poll/global_abstain can be set to 'True' only if poll/global_option_id is defined.\n"
            "Affected poll ids: [12].\n\n"
            "option/used_as_global_option_in_poll_id must be equal to option/poll_id or Null.\n"
            "Affected option ids: [20].\n\n"
        )
        expected_errors += (
            "poll and option content_object_id must match for the motion polls.\n"
            "Affected option ids: [5, 36, 151].\n\n"
            "Only one not global option should exist when poll/content_object_id collection is 'motion' or option/content_object_id collection is 'poll_candidate_list'.\n"
            "Affected poll ids: [9, 15, 16].\n\n"
        )
        if not is_analog_poll:
            expected_errors += (
                "Only one vote per user should exist when poll/content_object_id collection is 'motion' or poll/content_object_id collection is 'assignment' and option/content_object_id collection is 'poll_candidate_list'.\n"
                "Affected vote ids groups: [[59, 60], [61, 62]].\n\n"
                "When global option is selected, it must be the only selected option in a split vote.\n"
                "Affected vote ids groups: [[52, 53]].\n\n"
            )
        expected_errors += (
            "Invalid values in vote/value for ids: [64].\n"
            "Value must be one of: ['Y', 'N', 'A'].\n"
            "Found invalid values: ['no']."
        )
        if not is_analog_poll:
            expected_errors += (
                "\n\nAll parts of a split vote must have the same weight.\n"
                "Affected vote ids groups: [[72, 73, 74]].\n\n"
                "vote/user_id must be the same for all the votes with the same poll_id + user_token. \n"
                "Affected vote ids groups: [[80, 81], [82, 83, 84]].\n\n"
                "vote/delegated_user_id must be the same for all the votes with the same poll_id + user_token. \n"
                "Affected vote ids groups: [[78, 79], [82, 83, 84]]."
            )
        assert result["exception"] == expected_errors

    def test_check_db_prerequisites_all_errors(self) -> None:
        self.base_test_check_db_prerequisites(False)

    def test_check_db_prerequisites_analog(self) -> None:
        self.base_test_check_db_prerequisites(True)

    def test_pre_check_route(self) -> None:
        # Pre-checks run successfully
        result = self.run_pre_checks(self.create_migration_manager_with_logger())
        assert result == {
            "status": MigrationState.MIGRATION_REQUIRED,
            "output": "Pre check for migration 0104_new_vote_service finished successfully.\n",
        }
        self.assertEqual(self.get_migration_state(), MigrationState.MIGRATION_REQUIRED)
        self.logger.info.assert_called_with(
            "Pre check for migration 0104_new_vote_service finished successfully."
        )
        assert not any(
            ["failed" in str(mock_call) for mock_call in self.logger.mock_calls]
        )

        # Pre-checks fail
        self.create_entries(
            {
                **get_meeting_data(),
                **get_motion_data(),
                **self._get_poll_data(1, "motion/1", state="started"),
            }
        )
        result = self.run_pre_checks(self.create_migration_manager_with_logger())

        expected_error = (
            "Some entries contain forbidden values and can not be migrated:\n"
            "\n"
            "Invalid values in poll/state for ids: [1].\n"
            "Value must be one of: ['created', 'finished', 'published'].\n"
            "Found invalid values: ['started']."
        )
        assert result == {
            "status": MigrationState.MIGRATION_REQUIRED,
            "output": f"{expected_error}\n",
        }
        self.assertEqual(self.get_migration_state(), MigrationState.MIGRATION_REQUIRED)
        self.logger.info.assert_called_with(
            f"Data integrity check for migration 0104_new_vote_service failed.\n{expected_error}"
        )
        self.assertNotIn(
            call(
                "Pre check for migration 0104_new_vote_service finished successfully."
            ),
            self.logger.mock_calls,
        )
