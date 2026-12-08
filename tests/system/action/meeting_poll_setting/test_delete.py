from typing import Any

from tests.system.action.base import BaseActionTestCase


class MeetingPollSettingUpdateActionTest(BaseActionTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.create_meeting(17)
        self.set_models(
            {
                "meeting_poll_setting/21": {"meeting_id": 17},
                "meeting/17": {"topic_poll_config_id": 21},
            }
        )

    def test_update_correctly(self) -> None:
        response = self.request("meeting_poll_setting.delete", {"id": 21})
        self.assert_status_code(response, 400)
        self.assert_model_exists("meeting_poll_setting/21")
        self.assertEqual(
            "You can not delete meeting_poll_setting/21 because you have to delete the following related models first: ['meeting/17']",
            response.json["message"],
        )
