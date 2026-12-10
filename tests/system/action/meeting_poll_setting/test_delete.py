from typing import Literal

from tests.system.action.base import BaseActionTestCase


class MeetingPollSettingUpdateActionTest(BaseActionTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.create_meeting(17)

    def base_test_delete_protected(
        self, poll_type: Literal["assignment", "motion", "topic"]
    ) -> None:
        self.set_models(
            {
                "meeting_poll_setting/21": {"meeting_id": 17},
                "meeting/17": {f"{poll_type}_poll_config_id": 21},
            }
        )
        response = self.request("meeting_poll_setting.delete", {"id": 21})
        self.assert_status_code(response, 400)
        self.assert_model_exists("meeting_poll_setting/21")
        self.assertEqual(
            "You can not delete meeting_poll_setting/21 because you have to delete the following related models first: ['meeting/17']",
            response.json["message"],
        )

    def test_delete_protected_assignment(self) -> None:
        self.base_test_delete_protected("assignment")

    def test_delete_protected_motion(self) -> None:
        self.base_test_delete_protected("motion")

    def test_delete_protected_topic(self) -> None:
        self.base_test_delete_protected("topic")
