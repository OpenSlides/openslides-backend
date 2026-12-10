from ....models.models import PollEntitledUser
from ...generics.update import UpdateAction
from ...util.action_type import ActionType
from ...util.default_schema import DefaultSchema
from ...util.register import register_action


@register_action("poll_entitled_user.update", action_type=ActionType.BACKEND_INTERNAL)
class PollEntitledUserUpdate(UpdateAction):
    """
    Action to update a poll_entitled_user.
    """

    model = PollEntitledUser()
    schema = DefaultSchema(PollEntitledUser()).get_update_schema(
        optional_properties=[
            "meeting_user_id",
            "delegated_meeting_user_id",
            "original_meeting_user_id",
            "original_delegated_meeting_user_id",
        ]
    )
