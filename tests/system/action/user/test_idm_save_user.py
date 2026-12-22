from decimal import Decimal

from psycopg.types.json import Jsonb

from openslides_backend.permissions.management_levels import OrganizationManagementLevel
from openslides_backend.shared.patterns import fqid_from_collection_and_id
from tests.system.action.base import BaseActionTestCase


class UserBaseSamlAccount(BaseActionTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.set_models(
            {
                "organization/1": {
                    "saml_enabled": True,
                    "saml_attr_mapping": Jsonb(
                        {
                            "saml_id": "username",
                            "title": "title",
                            "first_name": "firstName",
                            "last_name": "lastName",
                            "email": "email",
                            "gender": "gender",
                            "pronoun": "pronoun",
                            "is_active": "is_active",
                            "is_physical_person": "is_person",
                        }
                    ),
                    "gender_ids": [1, 2, 3, 4],
                },
                "gender/1": {"organization_id": 1, "name": "male"},
                "gender/2": {"organization_id": 1, "name": "female"},
                "gender/3": {"organization_id": 1, "name": "diverse"},
                "gender/4": {"organization_id": 1, "name": "non-binary"},
            }
        )


class UserCommonSamlAccount(UserBaseSamlAccount):
    def test_sso_disabled_error(self) -> None:
        self.update_model("organization/1", {"saml_enabled": False})
        response = self.request("user.idm_save_user", {})
        self.assert_status_code(response, 400)
        self.assertIn(
            "SingleSignOn is not enabled in OpenSlides configuration",
            response.json["message"],
        )

    def test_saml_attr_mapping_empty(self) -> None:
        self.update_model("organization/1", {"saml_attr_mapping": Jsonb({})})
        response = self.request("user.idm_save_user", {})
        self.assert_status_code(response, 400)
        self.assertIn(
            "SingleSignOn field attributes are not configured in OpenSlides",
            response.json["message"],
        )

    def test_save_attr_no_saml_id_provided(self) -> None:
        response = self.request(
            "user.idm_save_user", {"firstName": "Joe", "lastName": "Cartwright"}
        )
        self.assert_status_code(response, 400)
        self.assertIn(
            "data must contain ['username'] properties",
            response.json["message"],
        )

    def test_save_attr_empty_saml_id_provided(self) -> None:
        response = self.request(
            "user.idm_save_user", {"username": "", "lastName": "Cartwright"}
        )
        self.assert_status_code(response, 400)
        self.assertIn(
            "data.username must be valid exactly by one definition (0 matches found)",
            response.json["message"],
        )

    def test_save_attr_empty_saml_id_list_provided(self) -> None:
        response = self.request(
            "user.idm_save_user", {"username": [], "lastName": "Cartwright"}
        )
        self.assert_status_code(response, 400)
        self.assertIn(
            "data.username must be valid exactly by one definition (0 matches found)",
            response.json["message"],
        )
        self.logger.warning.assert_any_call(
            "No saml_id sent by idp. [{'username': [], 'lastName': 'Cartwright'}]"
        )

    def test_save_more_than_one_user_instances_provided(self) -> None:
        response = self.request_multi(
            "user.idm_save_user", [{"username": "Joe"}, {"username": "Ben"}]
        )
        self.assert_status_code(response, 400)
        self.assertIn(
            "data must contain less than or equal to 1 items",
            response.json["message"],
        )

    def test_suppress_not_allowed_field(self) -> None:
        self.set_models(
            {
                "organization/1": {
                    "saml_enabled": True,
                    "saml_attr_mapping": Jsonb(
                        {
                            "saml_id": "username",
                            "default_number": "default_number",
                        }
                    ),
                }
            }
        )
        response = self.request(
            "user.idm_save_user",
            {"username": "Joe", "default_number": "Cartwright"},
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists("user/2", {"username": "Joe", "default_number": None})

    def test_create_new_gender(self) -> None:
        response = self.request(
            "user.idm_save_user",
            {
                "username": "111222333",
                "gender": "cloud",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "username": "111222333",
                "gender_id": 5,
            },
        )
        self.assert_model_exists("gender/5", {"name": "cloud"})
        self.assert_any_debug_call("No idm mappers configured.")
        self.assert_any_debug_call(
            "Discarding %s/%s for general account information.", "email", "email"
        )
        self.assert_any_debug_call(
            "Not allowed organization management level %s.", None
        )


class UserCreateSamlAccount(UserBaseSamlAccount):
    def test_create_saml_account_all_fields(self) -> None:
        response = self.request(
            "user.idm_save_user",
            {
                "username": "111222333",
                "title": "Dr.",
                "firstName": "Max",
                "lastName": "Mustermann",
                "email": "test@example.com",
                "gender": "male",
                "pronoun": "er",
                "is_active": True,
                "is_person": True,
            },
        )
        self.assert_status_code(response, 200)
        assert (
            response.json["results"][0][0]["user_id"] == 2
        ), "Missing user_id in result"
        self.assert_model_exists(
            "user/2",
            {
                "username": "111222333",
                "saml_id": "111222333",
                "title": "Dr.",
                "first_name": "Max",
                "last_name": "Mustermann",
                "email": "test@example.com",
                "gender_id": 1,
                "pronoun": "er",
                "is_active": True,
                "is_physical_person": True,
                "can_change_own_password": False,
                "default_password": None,
                "password": None,
            },
        )

    def test_create_saml_account_all_fields_as_list(self) -> None:
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111222333", "second"],
                "title": ["Dr."],
                "firstName": ["Max"],
                "lastName": ["Mustermann"],
                "email": ["test@example.com"],
                "gender": ["male"],
                "pronoun": ["er"],
                "is_active": [True],
                "is_person": [True],
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "username": "111222333",
                "saml_id": "111222333",
                "title": "Dr.",
                "first_name": "Max",
                "last_name": "Mustermann",
                "email": "test@example.com",
                "gender_id": 1,
                "pronoun": "er",
                "is_active": True,
                "is_physical_person": True,
            },
        )
        self.assert_any_debug_call(
            "IDP sent additional unused data. %s", ["111222333", "second"]
        )

    def test_create_saml_account_username_exists(self) -> None:
        self.set_models(
            {
                "user/78": {
                    "username": "SAMLID",
                }
            }
        )
        response = self.request(
            "user.idm_save_user",
            {
                "username": "SAMLID",
                "firstName": "Max",
                "lastName": "Mustermann",
                "email": "max@mustermann.com",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/79",
            {
                "saml_id": "SAMLID",
                "username": "SAMLID1",
                "first_name": "Max",
                "last_name": "Mustermann",
                "email": "max@mustermann.com",
            },
        )
        self.assert_model_exists(
            "user/78",
            {
                "saml_id": None,
                "username": "SAMLID",
            },
        )


class UserUpdateSamlAccount(UserBaseSamlAccount):

    def test_update_saml_account_correct(self) -> None:
        self.set_models({"user/78": {"username": "111222333", "saml_id": "111222333"}})
        response = self.request(
            "user.idm_save_user",
            {
                "username": "111222333",
                "title": "Dr.",
                "firstName": "Max",
                "lastName": "Mustermann",
            },
        )
        self.assert_status_code(response, 200)
        assert (
            response.json["results"][0][0]["user_id"] == 78
        ), "Missing user_id in result"
        self.assert_model_exists(
            "user/78",
            {
                "saml_id": "111222333",
                "username": "111222333",
                "title": "Dr.",
                "first_name": "Max",
                "last_name": "Mustermann",
            },
        )

    def test_update_saml_account_all_fields(self) -> None:
        self.set_models(
            {
                "user/78": {"username": "Saml", "saml_id": "111222333", "gender_id": 4},
            }
        )
        response = self.request(
            "user.idm_save_user",
            {
                "username": "111222333",
                "title": "Dr.",
                "firstName": "Max",
                "lastName": "Mustermann",
                "email": "test@example.com",
                "gender": "male",
                "pronoun": "er",
                "is_active": True,
                "is_person": True,
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/78",
            {
                "saml_id": "111222333",
                "username": "Saml",
                "title": "Dr.",
                "first_name": "Max",
                "last_name": "Mustermann",
                "email": "test@example.com",
                "gender_id": 1,
                "pronoun": "er",
                "is_active": True,
                "is_physical_person": True,
            },
        )

    def test_update_saml_account_change_nothing(self) -> None:
        user_data = {
            "saml_id": "111222333",
            "username": "Saml",
            "title": "Dr.",
            "first_name": "Max",
            "last_name": "Mustermann",
            "email": "test@example.com",
            "gender_id": 1,
            "pronoun": "er",
            "is_active": True,
            "is_physical_person": True,
        }

        self.set_models({"user/78": user_data})
        response = self.request(
            "user.idm_save_user",
            {
                "username": "111222333",
                "title": "Dr.",
                "firstName": "Max",
                "lastName": "Mustermann",
                "email": "test@example.com",
                "gender": "male",
                "pronomen": "er",
                "is_active": True,
                "is_person": True,
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists("user/78", user_data)
        self.assert_any_debug_call("No changes to user/%s. Skipping UserUpdate.", 78)

    def test_create_saml_account_all_fields_mixed_changes(self) -> None:
        self.set_models(
            {
                "user/2": {
                    "saml_id": "111222333",
                    "username": "Saml",
                    "title": "Dr.",
                    "first_name": "Max",
                    "last_name": "Mustermann",
                    "email": "test@example.com",
                    "gender_id": 1,
                    "pronoun": "er",
                    "is_active": True,
                    "is_physical_person": True,
                }
            }
        )
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111222333"],
                "title": "Drx.",
                "firstName": ["Maxx"],
                "lastName": [],  # don't change
                "email": [""],
                "pronoun": [None],  # don't change
                "is_active": False,
                "is_person": None,  # don't change
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "username": "Saml",
                "saml_id": "111222333",
                "title": "Drx.",
                "first_name": "Maxx",
                "last_name": "Mustermann",
                "email": "",
                "gender_id": 1,
                "pronoun": "er",
                "is_active": False,
                "is_physical_person": True,
            },
        )
        self.assert_any_debug_call(
            "Discarding %s/%s for general account information because it's empty.",
            "pronoun",
            "pronoun",
        )

    def test_gender_to_none(self) -> None:
        self.set_models(
            {
                "user/78": {"username": "Saml", "saml_id": "111222333", "gender_id": 4},
            }
        )
        response = self.request(
            "user.idm_save_user",
            {
                "username": "111222333",
                "title": "Dr.",
                "firstName": "Max",
                "lastName": "Mustermann",
                "gender": "",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/78",
            {
                "saml_id": "111222333",
                "username": "Saml",
                "title": "Dr.",
                "first_name": "Max",
                "last_name": "Mustermann",
                "gender_id": None,
            },
        )


class UserSamlAccountBoolean(UserBaseSamlAccount):
    def test_create_saml_account_boolean_defaults(self) -> None:
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111222333"],
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "username": "111222333",
                "saml_id": "111222333",
                "title": None,
                "first_name": None,
                "last_name": None,
                "email": None,
                "gender_id": None,
                "pronoun": None,
                "is_active": True,
                "is_physical_person": True,
            },
        )

    def test_create_saml_account_boolean_string_types_true_N(self) -> None:
        response = self.request(
            "user.idm_save_user",
            {"username": ["111"], "is_active": "true", "is_person": "N"},
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "username": "111",
                "saml_id": "111",
                "is_active": True,
                "is_physical_person": False,
            },
        )

    def test_create_saml_account_boolean_string_types_error(self) -> None:
        response = self.request(
            "user.idm_save_user", {"username": ["111"], "is_active": "tru"}
        )
        self.assert_status_code(response, 400)
        self.assertIn("Could not parse tru, expect boolean", response.json["message"])

    def test_create_saml_account_boolean_integer_types_1_0(self) -> None:
        response = self.request(
            "user.idm_save_user",
            {"username": ["111"], "is_active": 1, "is_person": 0},
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "username": "111",
                "saml_id": "111",
                "is_active": True,
                "is_physical_person": False,
            },
        )

    def test_create_saml_account_boolean_integer_types_error(self) -> None:
        response = self.request(
            "user.idm_save_user", {"username": ["111"], "is_active": 2}
        )
        self.assert_status_code(response, 400)
        self.assertIn("Could not parse 2, expect boolean", response.json["message"])


class UserAddToGroup(UserBaseSamlAccount):
    def setUp(self) -> None:
        super().setUp()
        self.mappers = {
            1: {"group_external_ids": ["Delegates"], "weight": 10000},
            2: {"group_external_ids": ["Admin", "Delegates"], "weight": 10000},
        }
        self.conditions = {
            1: {"idm_field": "member_number", "regex": "LV_.*", "mapper_id": 1},
            2: {
                "idm_field": "email",
                "regex": "[\\w\\.]+@([\\w-]+\\.)+[\\w]{2,4}",
                "mapper_id": 1,
            },
            3: {"idm_field": "kv_member_number", "regex": "KV_.*", "mapper_id": 2},
        }
        self.mappings = {
            1: {
                "idm_field": "structure",
                "os_field": "structure_level_ids",
                "default_value": "structure1",
                "allow_update": False,
                "mapper_id": 1,
            },
            2: {
                "idm_field": "kv_structure",
                "os_field": "structure_level_ids",
                "default_value": "structure1",
                "allow_update": True,
                "mapper_id": 2,
            },
            3: {
                "idm_field": "vw",
                "os_field": "vote_weight",
                "default_value": "1.000000",
                "allow_update": True,
                "override_default": True,
                "mapper_id": 1,
            },
            4: {
                "idm_field": "kv_vw",
                "os_field": "vote_weight",
                "default_value": "1.0",
                "allow_update": True,
                "override_default": True,
                "mapper_id": 2,
            },
            5: {
                "idm_field": "participant_number",
                "os_field": "number",
                "allow_update": False,
                "mapper_id": 1,
            },
            6: {
                "idm_field": "participant_kv_number",
                "os_field": "number",
                "allow_update": True,
                "mapper_id": 2,
            },
            7: {
                "idm_field": "idp_commentary",
                "os_field": "comment",
                "default_value": "Vote weight, groups and structure levels set via SSO.",
                "allow_update": True,
                "mapper_id": 1,
            },
            8: {
                "idm_field": "idp_commentary",
                "os_field": "comment",
                "default_value": "Vote weight, groups and structure levels set via SSO.",
                "allow_update": True,
                "mapper_id": 2,
            },
            9: {
                "idm_field": "presence",
                "os_field": "present",
                "default_value": "True",
                "allow_update": True,
                "mapper_id": 1,
            },
            10: {
                "idm_field": "kv_presence",
                "os_field": "present",
                "default_value": "True",
                "allow_update": True,
                "mapper_id": 2,
            },
        }
        self.saml_attr_mapping = {
            "member_number": "member_number",
            "saml_id": "username",
            "title": "title",
            "first_name": "firstName",
            "last_name": "lastName",
            "email": "email",
            "gender": "gender",
            "pronoun": "pronoun",
            "is_active": "is_active",
            "is_physical_person": "is_person",
        }
        self.create_meeting(
            meeting_data={"enable_idm_matching": True, "default_group_id": 1}
        )
        self.create_meeting(
            4, meeting_data={"enable_idm_matching": True, "default_group_id": 4}
        )
        self.set_models(
            {
                "organization/1": {
                    "idm_identity_key": "idpskeyforcommitteemembership",
                    "saml_enabled": True,
                    "saml_attr_mapping": Jsonb(self.saml_attr_mapping),
                },
                "committee/60": {"identity_key": "42"},
                "committee/63": {"identity_key": "4223"},
                "group/1": {"external_id": "Default"},
                "group/2": {"external_id": "Delegates"},
                "group/3": {"external_id": "Admin"},
                "group/4": {"external_id": "Default4"},
                "group/5": {"external_id": "Delegates"},
                "group/6": {"external_id": "@min"},
                "user/1": {"saml_id": "admin_saml"},
            }
        )

    def setup_idm_models(self) -> None:
        self.set_models(
            {
                **{
                    fqid_from_collection_and_id("idm_mapper", id_): model
                    for id_, model in self.mappers.items()
                },
                **{
                    fqid_from_collection_and_id("idm_mapping", id_): model
                    for id_, model in self.mappings.items()
                },
                **{
                    fqid_from_collection_and_id("idm_condition", id_): model
                    for id_, model in self.conditions.items()
                },
            }
        )

    def test_idm_attribute_key_not_sent(self) -> None:
        self.set_models({"organization/1": {"idm_identity_key": ""}})
        self.setup_idm_models()
        response = self.request("user.idm_save_user", {"username": "Joe"})
        self.assert_status_code(response, 200)
        self.logger.warning.assert_any_call(
            "SSO login enabled but idm identity key not set in organization."
        )

    def test_idm_attribute_not_sent(self) -> None:
        self.setup_idm_models()
        response = self.request("user.idm_save_user", {"username": "Joe"})
        self.assert_status_code(response, 400)
        self.assertIn(
            "Data for identity management key idpskeyforcommitteemembership not sent by IDP.",
            response.json["message"],
        )

    def test_no_matched_committee(self) -> None:
        self.set_models({"user/2": {"username": "2", "saml_id": "111"}})
        self.base_no_matched_committee(use_super_admin=False)
        self.assert_any_debug_call(
            "No committee matched with identity value in %s for user/%s", ["1337"], 2
        )

    def test_no_matched_committee_superadmin(self) -> None:
        self.base_no_matched_committee(use_super_admin=True)

    def base_no_matched_committee(self, use_super_admin: bool) -> None:
        """
        * Committee and orga level permissions still granted.
        * Old committee management rights retained.
        """
        user_id = 1 if use_super_admin else 2
        self.set_models(
            {
                "committee/1": {"name": "com1", "manager_ids": [user_id]},
                "organization/1": {
                    "idm_organization_management_key": "orga_rights",
                    "idm_committee_management_key": "committee_rights",
                },
            }
        )
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": "admin_saml" if use_super_admin else "111",
                "orga_rights": OrganizationManagementLevel.CAN_MANAGE_ORGANIZATION,
                "committee_rights": "42, 4223",
                "idpskeyforcommitteemembership": "1337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_not_exists("meeting_user/1")
        self.assert_model_exists(
            f"user/{user_id}",
            {
                "organization_management_level": (
                    OrganizationManagementLevel.SUPERADMIN
                    if use_super_admin
                    else OrganizationManagementLevel.CAN_MANAGE_ORGANIZATION
                ),
                "committee_management_ids": [1, 60, 63],
            },
        )

    def test_no_meeting_in_committee(self) -> None:
        """But still gets added to managers."""
        self.create_committee()
        self.set_models(
            {
                "organization/1": {
                    "idm_committee_management_key": "committee_rights",
                },
                "committee/1": {"identity_key": "42"},
                "committee/63": {"identity_key": "1337"},
            }
        )
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": "111",
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "kv_member_number": "KV_Könighols",
                "idpskeyforcommitteemembership": "42231337",
                "committee_rights": "42, 4223",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists("user/2", {"committee_management_ids": [1, 60]})

    def test_match_one_committee_many_meetings(self) -> None:
        """Also tests multiple meetings per committee."""
        self.create_meeting(7, {"committee_id": 63, "enable_idm_matching": True})
        self.set_models(
            {
                "committee/60": {"identity_key": "1337"},
                "group/8": {"external_id": "Delegates"},
            }
        )
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": "111",
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "kv_member_number": "KV_Könighols",
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "structure_level/1",
            {"meeting_user_ids": [1], "name": "structure1", "meeting_id": 4},
        )
        self.assert_model_exists(
            "structure_level/2",
            {"meeting_user_ids": [2], "name": "structure1", "meeting_id": 7},
        )
        self.assert_model_not_exists("structure_level/3")
        self.assert_model_exists("meeting_user/1", {"meeting_id": 4})
        self.assert_model_exists("meeting_user/2", {"meeting_id": 7})
        self.assert_model_not_exists("meeting_user/3")

    def test_no_matched_group(self) -> None:
        """
        No groups added or removed no mapping applied.
        Committee and orga level permission keys set in org but not sent by idp.
        """
        self.set_models(
            {
                "organization/1": {
                    "idm_organization_management_key": "orga_rights",
                    "idm_committee_management_key": "committee_rights",
                }
            }
        )
        self.set_user_groups(1, [4])
        self.mappers = {
            1: {"group_external_ids": ["Venusians"], "weight": 10000},
            2: {"group_external_ids": ["Venerians"], "weight": 10000},
        }
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": "111",
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "kv_member_number": "KV_Könighols",
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "meeting_user/1", {"group_ids": [4], "structure_level_ids": None}
        )
        self.assert_model_not_exists("meeting_user/2")
        self.assert_any_debug_call("No groups found in idm matching.")

    def test_meeting_disabled(self) -> None:
        self.set_models({"meeting/1": {"enable_idm_matching": False}})
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": "111",
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "kv_member_number": "KV_Könighols",
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "structure_level/1",
            {"meeting_user_ids": [1], "name": "structure1", "meeting_id": 4},
        )
        self.assert_model_not_exists("structure_level/2")
        self.assert_model_exists("meeting_user/1", {"meeting_id": 4})
        self.assert_model_not_exists("meeting_user/2")
        self.assert_any_debug_call("Meetings %s not enabled for idm matching.", {1})

    def test_create_user_with_multi_membership(self) -> None:
        """
        Shows:
            * generally works for multiple matching mappers on different meetings
            * vote weight accepts integers
            * user present status is removed
        """
        self.set_models(
            {
                "user/2": {
                    "username": "111",
                    "saml_id": "111",
                    "is_present_in_meeting_ids": [4],
                }
            }
        )
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111"],
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "participant_number": "MG_1254",
                "kv_member_number": "KV_Könighols",
                "kv_email": "hols@holz.de",
                "participant_kv_number": "MG_1575",
                "kv_structure": "structure2",
                "idp_commentary": "normal data used",
                "vw": 42,
                "kv_vw": 13.0,
                "kv_presence": False,
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "saml_id": "111",
                "username": "111",
                "email": "holzi@holz.de",
                "meeting_user_ids": [1, 2],
                "meeting_ids": [1, 4],
                "is_present_in_meeting_ids": None,
            },
        )
        self.assert_model_exists(
            "meeting_user/1",
            {
                "user_id": 2,
                "meeting_id": 1,
                "group_ids": [2, 3],
                "structure_level_ids": [1, 2],
                "vote_weight": Decimal(42),
                "number": "MG_1575",
                "comment": "normal data used normal data used",
            },
        )
        self.assert_model_exists(
            "meeting_user/2",
            {
                "user_id": 2,
                "group_ids": [5],
                "meeting_id": 4,
                "comment": "normal data used normal data used",
                "structure_level_ids": [3, 4],
                "vote_weight": Decimal(42),
                "number": "MG_1575",
            },
        )
        self.assert_model_exists(
            "group/2", {"meeting_user_ids": [1], "external_id": "Delegates"}
        )
        self.assert_model_exists(
            "structure_level/1",
            {"meeting_user_ids": [1], "name": "structure1"},
        )
        self.assert_model_exists(
            "structure_level/2",
            {"meeting_user_ids": [1], "name": "structure2"},
        )
        self.assert_model_exists(
            "structure_level/3",
            {"meeting_user_ids": [2], "name": "structure1"},
        )
        self.assert_model_exists(
            "structure_level/4",
            {"meeting_user_ids": [2], "name": "structure2"},
        )

    def test_create_user_with_multi_membership_multi(self) -> None:
        """
        Shows:
            * idm_mapper weight is respected
            * structure levels can be multiple values in concatenated, comma separated list string for:
                * default values
                * saml datas values
            * multiple entries in structure level lists are respected.
            * multiple values can be repeated
            * vote weight accepts no leading zeros but integer as string
        """
        self.mappers[1]["weight"] = 2
        self.mappers[2]["weight"] = 1
        self.mappings[1]["idm_field"] = "use_default"
        self.mappings[1]["default_value"] = "structure3, structure4"
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111"],
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "participant_number": "MG_1575",
                "kv_member_number": "KV_Könighols",
                "participant_kv_number": "MG_1254",
                "kv_structure": "structure2, structure2, structure3",
                "vw": "042",
                "kv_vw": "2",
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "saml_id": "111",
                "username": "111",
                "meeting_user_ids": [1, 2],
                "meeting_ids": [1, 4],
            },
        )
        self.assert_model_exists(
            "meeting_user/1",
            {
                "user_id": 2,
                "group_ids": [2, 3],
                "meeting_id": 1,
                "vote_weight": Decimal("2"),
                "number": "MG_1575",
            },
        )
        self.assert_model_exists(
            "meeting_user/2",
            {
                "user_id": 2,
                "group_ids": [5],
                "meeting_id": 4,
                "vote_weight": Decimal("2"),
                "number": "MG_1575",
            },
        )
        self.assert_model_exists(
            "group/2", {"meeting_user_ids": [1], "external_id": "Delegates"}
        )
        self.assert_model_exists(
            "structure_level/1",
            {"meeting_user_ids": [1], "name": "structure2"},
        )
        self.assert_model_exists(
            "structure_level/2",
            {"meeting_user_ids": [1], "name": "structure3"},
        )
        self.assert_model_exists(
            "structure_level/3",
            {"meeting_user_ids": [1], "name": "structure4"},
        )
        self.assert_model_exists(
            "structure_level/4",
            {"meeting_user_ids": [2], "name": "structure2"},
        )
        self.assert_model_exists(
            "structure_level/5",
            {"meeting_user_ids": [2], "name": "structure3"},
        )
        self.assert_model_exists(
            "structure_level/6",
            {"meeting_user_ids": [2], "name": "structure4"},
        )

    def test_create_user_with_multi_membership_not_matching(self) -> None:
        """
        shows:
        * matching only one committee -> creating only one meeting user
        * using vote weight as decimal string of the shape 0.*
        """
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111"],
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "participant_number": "MG_1254",
                "idp_group_attribute": "Delegates",
                "kv_member_number": "LV_Königholz",
                "kv_email": "hols@holz.de",
                "participant_kv_number": "MG_1254",
                "idp_kv_group_attribute": "Delegates",
                "kv_structure": "structure2",
                "vw": "0.000001",
                "idpskeyforcommitteemembership": "42731337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "saml_id": "111",
                "username": "111",
                "meeting_user_ids": [1],
                "meeting_ids": [1],
            },
        )
        self.assert_model_exists(
            "meeting_user/1",
            {
                "user_id": 2,
                "group_ids": [2],
                "meeting_id": 1,
                "vote_weight": Decimal("0.000001"),
            },
        )
        self.assert_model_exists(
            "group/2", {"meeting_user_ids": [1], "external_id": "Delegates"}
        )
        self.assert_model_exists(
            "structure_level/1",
            {"meeting_user_ids": [1], "name": "structure1"},
        )
        self.assert_model_not_exists("structure_level/2")
        self.assert_model_not_exists("meeting_user/2")

    def test_create_user_mapping_no_mapper(self) -> None:
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111"],
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "participant_number": "MG_1254",
                "idp_group_attribute": "Delegates",
                "kv_member_number": "KV_Könighols",
                "kv_email": "hols@holz.de",
                "participant_kv_number": "MG_1254",
                "idp_kv_group_attribute": "Delegates",
                "kv_structure": "structure2",
                "kv_presence": "True",
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "saml_id": "111",
                "username": "111",
            },
        )
        self.assert_model_not_exists("meeting_user/1")
        self.assert_model_not_exists("structure_level/1")

    def test_create_user_condition_non_string_condition_attribute(self) -> None:
        """Shows that the condition check works with numbers and lists and list entries are checked individually."""
        self.conditions = {
            1: {
                "idm_field": "membership-list",
                "regex": "Del.*Admin",  # doesn't map since every entry is checked individually
                "mapper_id": 1,
            },
            2: {"idm_field": "eery_number", "regex": "6", "mapper_id": 2},
            3: {"idm_field": "membership-list", "regex": "Delegates", "mapper_id": 2},
        }
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111"],
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "participant_number": "MG_1254",
                "idp_group_attribute": "Delegates",
                "kv_member_number": "KV_Könighols",
                "eery_number": 666,
                "membership-list": ["Delegates", "Admin"],
                "kv_email": "hols@holz.de",
                "participant_kv_number": "MG_1254",
                "idp_kv_group_attribute": "Delegates",
                "kv_structure": "structure2",
                "kv_presence": "True",
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "saml_id": "111",
                "username": "111",
                "email": "holzi@holz.de",
                "meeting_user_ids": [1, 2],
                "meeting_ids": [1, 4],
                "is_present_in_meeting_ids": [1, 4],
            },
        )
        self.assert_model_exists(
            "meeting_user/1",
            {
                "user_id": 2,
                "meeting_id": 1,
                "group_ids": [2, 3],
                "structure_level_ids": [1],
                "vote_weight": Decimal("1"),
                "number": "MG_1254",
                "comment": "Vote weight, groups and structure levels set via SSO.",
            },
        )
        self.assert_model_exists(
            "meeting_user/2",
            {
                "user_id": 2,
                "meeting_id": 4,
                "group_ids": [5],
                "structure_level_ids": [2],
                "vote_weight": Decimal("1"),
                "number": "MG_1254",
                "comment": "Vote weight, groups and structure levels set via SSO.",
            },
        )
        self.assert_model_exists(
            "group/2", {"meeting_user_ids": [1], "external_id": "Delegates"}
        )
        self.assert_model_exists(
            "group/3", {"meeting_user_ids": [1], "external_id": "Admin"}
        )
        self.assert_model_exists(
            "group/5", {"meeting_user_ids": [2], "external_id": "Delegates"}
        )
        # Mapper 1 would have added the user to "structure1".
        self.assert_model_exists(
            "structure_level/1",
            {"meeting_user_ids": [1], "name": "structure2"},
        )
        self.assert_model_exists(
            "structure_level/2",
            {"meeting_user_ids": [2], "name": "structure2"},
        )
        self.assert_any_debug_call(
            "No entry in committee_management_list %s for user/%s.", None, 0
        )
        self.assert_any_debug_call(
            "mapper/%ss IdP value %s did not satisfy the condition. %s",
            1,
            ["Delegates", "Admin"],
            {
                "id": 1,
                "idm_field": "membership-list",
                "regex": "Del.*Admin",
                "mapper_id": 1,
            },
        )
        self.assert_any_debug_call(
            "mapper/%ss successful, however, IdP value %s did not satisfy the condition when full matching. %s",
            2,
            [666],
            {
                "id": 2,
                "idm_field": "eery_number",
                "regex": "6",
                "mapper_id": 2,
            },
        )

    def test_create_user_mapping_no_mapping(self) -> None:
        self.mappings = {}
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111"],
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "participant_number": "MG_1254",
                "idp_group_attribute": "Delegates",
                "kv_member_number": "KV_Könighols",
                "kv_email": "hols@holz.de",
                "participant_kv_number": "MG_1254",
                "idp_kv_group_attribute": "Delegates",
                "kv_structure": "structure2",
                "kv_presence": "True",
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "saml_id": "111",
                "username": "111",
            },
        )
        self.assert_model_exists(
            "meeting_user/1", {"user_id": 2, "group_ids": [2, 3], "meeting_id": 1}
        )
        self.assert_model_exists(
            "meeting_user/2", {"user_id": 2, "group_ids": [5], "meeting_id": 4}
        )
        self.assert_model_not_exists("structure_level/1")

    def test_create_user_only_one_sl_exists(self) -> None:
        """
        Shows:
            * No errors if one structure level exists and the other doesn't. Latter being created.
            * Lists for structure levels are also accepted.
        """
        self.create_model("structure_level/1", {"name": "structure1", "meeting_id": 1})
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111"],
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "participant_number": "MG_1254",
                "kv_member_number": "KV_Könighols",
                "kv_email": "hols@holz.de",
                "participant_kv_number": "MG_1254",
                "kv_structure": ["structure2"],
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.logger.info.assert_any_call("Created new structure levels: ['structure2']")
        self.logger.info.assert_any_call(
            "Created new structure levels: ['structure1', 'structure2']"
        )
        self.assert_model_exists(
            "user/2",
            {
                "saml_id": "111",
                "username": "111",
                "meeting_user_ids": [1, 2],
                "meeting_ids": [1, 4],
            },
        )
        self.assert_model_exists(
            "meeting_user/1", {"user_id": 2, "group_ids": [2, 3], "meeting_id": 1}
        )
        self.assert_model_exists(
            "meeting_user/2", {"user_id": 2, "group_ids": [5], "meeting_id": 4}
        )
        self.assert_model_exists(
            "group/2", {"meeting_user_ids": [1], "external_id": "Delegates"}
        )
        self.assert_model_exists(
            "structure_level/1",
            {"meeting_user_ids": [1], "name": "structure1"},
        )
        self.assert_model_exists(
            "structure_level/2",
            {"meeting_user_ids": [1], "name": "structure2", "meeting_id": 1},
        )
        self.assert_model_exists(
            "structure_level/3",
            {"meeting_user_ids": [2], "name": "structure1", "meeting_id": 4},
        )
        self.assert_model_exists(
            "structure_level/4",
            {"meeting_user_ids": [2], "name": "structure2", "meeting_id": 4},
        )

    def test_update_user_with_default_membership(self) -> None:
        """
        Shows:
            * matching to existing default group via mapper works (only other groups despite default)
            * works also for already set default group
            * deleting all conditions of a single mapper defaults this mapper to true
        """
        self.conditions = {1: {"idm_field": "yes", "regex": ".*", "mapper_id": 1}}
        self.mappers[1] = {"group_external_ids": ["Default", "Delegates"]}
        self.set_user_groups(1, [4])
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["admin_saml"],
                "yes": "to_all",
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/1",
            {
                "saml_id": "admin_saml",
                "username": "admin",
                "meeting_user_ids": [1, 2],
                "meeting_ids": [1, 4],
            },
        )
        self.assert_model_exists(
            "meeting_user/2", {"user_id": 1, "group_ids": [2, 3], "meeting_id": 1}
        )
        self.assert_model_exists(
            "meeting_user/1", {"user_id": 1, "group_ids": [5], "meeting_id": 4}
        )

    def test_update_user_participant_already_in_another_meeting(self) -> None:
        """
        Shows:
            * user stays in group 6
            * structure_level/1 not added for meeting_user/2 as update is not allowed for mapping/1.
            * structure_level/2 added in both meetings as allowed.
            * structure_level/1 left as set for meeting_user/1 since update is not allowed for mapping/1 but user already in that structure level.
            * mapper/1 mappings are used in spite of allow_update being False
            * since the user is not yet in 'Landtag' meeting and the meeting_user will therefore be created.
        """
        self.set_user_groups(1, [6])
        self.set_models(
            {
                "structure_level/1": {
                    "name": "structure1",
                    "meeting_user_ids": [1],
                    "meeting_id": 4,
                },
                "meeting_user/1": {"structure_level_ids": [1]},
            }
        )
        # Disallowing update for mapper/1s mappings.
        for id_ in range(1, 10, 2):
            self.mappings[id_]["allow_update"] = False
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["admin_saml"],
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "participant_number": "MG_1254",
                "idp_group_attribute": "Delegates",
                "kv_member_number": "KV_Könighols",
                "kv_email": "hols@holz.de",
                "participant_kv_number": "MG_1254",
                "kv_group_attribute": "Delegates",
                "kv_structure": "structure2",
                "structure": "structure2",
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/1",
            {
                "saml_id": "admin_saml",
                "username": "admin",
                "meeting_user_ids": [1, 2],
                "meeting_ids": [1, 4],
            },
        )
        self.assert_model_exists(
            "meeting_user/1",
            {
                "user_id": 1,
                "group_ids": [5, 6],
                "meeting_id": 4,
                "structure_level_ids": [1, 3],
            },
        )
        self.assert_model_exists(
            "meeting_user/2",
            {
                "user_id": 1,
                "group_ids": [2, 3],
                "meeting_id": 1,
                "structure_level_ids": [2],
            },
        )
        self.assert_model_not_exists("meeting_user/3")
        self.assert_model_exists(
            "structure_level/1",
            {"name": "structure1", "meeting_user_ids": [1], "meeting_id": 4},
        )
        self.assert_model_exists(
            "structure_level/2",
            {"name": "structure2", "meeting_user_ids": [2], "meeting_id": 1},
        )
        self.assert_model_exists(
            "structure_level/3",
            {"name": "structure2", "meeting_user_ids": [1], "meeting_id": 4},
        )
        self.assert_model_not_exists("structure_level/4")

    def test_update_user_participant_already_in_not_mapped_meeting(self) -> None:
        """
        Shows:
            * user stays in group 2
            * user stays in structure_level 1 even though not mapped
            * second mapper is used in spite of allow_update being false since the user is not yet in 'Kreistag' meeting and the meeting_user will therefore be created.
        """
        self.set_user_groups(1, [5])
        self.set_models(
            {
                "structure_level/1": {
                    "name": "structure1",
                    "meeting_user_ids": [1],
                    "meeting_id": 4,
                },
                "meeting_user/1": {"structure_level_ids": [1]},
            }
        )
        # Disallowing update for mapper/1s mappings.
        for id_ in range(1, 10, 2):
            self.mappings[id_]["allow_update"] = False
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["admin_saml"],
                "email": "holzi@holz.de",
                "kv_member_number": "KV_Könighols",
                "kv_email": "hols@holz.de",
                "participant_kv_number": "MG_1254",
                "kv_group_attribute": "Delegates",
                "kv_structure": "structure2",
                "idpskeyforcommitteemembership": "42371337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/1",
            {
                "saml_id": "admin_saml",
                "username": "admin",
                "meeting_user_ids": [1, 2],
                "meeting_ids": [1, 4],
            },
        )
        self.assert_model_exists(
            "meeting_user/1",
            {
                "user_id": 1,
                "group_ids": [5],
                "meeting_id": 4,
                "structure_level_ids": [1],
            },
        )
        self.assert_model_exists(
            "meeting_user/2",
            {
                "user_id": 1,
                "group_ids": [2, 3],
                "meeting_id": 1,
                "structure_level_ids": [2],
            },
        )
        self.assert_model_not_exists("meeting_user/3")
        self.assert_model_exists(
            "structure_level/1", {"name": "structure1", "meeting_user_ids": [1]}
        )
        self.assert_model_exists(
            "structure_level/2", {"name": "structure2", "meeting_user_ids": [2]}
        )
        self.assert_model_not_exists("structure_level/3")

    def test_update_user_add_group_to_existing_groups(self) -> None:
        """
        Shows:
            * Matches committees from later element in list.
            * group added
            * vote_weight is accepted despite override_default = False and because of missing default vote weight.
            * silent fail if vote weight not decimal eg. string
            * silent fail if present not accepted value
            * user created and logged in
            * default group removed as it's not legal next to other groups
        """
        self.set_user_groups(1, [1, 3])
        self.set_models({"user/1": {"default_vote_weight": None}})
        self.mappings[3]["override_default"] = False
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["admin_saml"],
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "idp_group_attribute": "Delegates",
                "kv_member_number": "KV_Könighols",
                "kv_group_attribute": "Delegates",
                "kv_structure": "structure2",
                "idpskeyforcommitteemembership": ["rrr", "42231337"],
                "vw": "Iwillfailsilently",
                "presence": "hontou",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/1",
            {
                "saml_id": "admin_saml",
                "username": "admin",
                "meeting_user_ids": [1, 2],
                "meeting_ids": [1, 4],
                "default_vote_weight": None,
            },
        )
        self.assert_model_exists(
            "meeting_user/1", {"user_id": 1, "group_ids": [2, 3], "meeting_id": 1}
        )
        self.assert_model_exists(
            "meeting_user/2", {"user_id": 1, "group_ids": [5], "meeting_id": 4}
        )
        self.assert_model_exists(
            "group/2", {"meeting_user_ids": [1], "external_id": "Delegates"}
        )
        self.logger.error.assert_any_call(
            "Saml user with invalid value Iwillfailsilently for vote_weight tried to log in."
        )
        self.logger.error.assert_any_call(
            "Saml user with invalid value hontou for present tried to log in."
        )
        self.assert_any_debug_call(
            "Neither value nor default for %s and mapping/%s.", "structure_level_ids", 1
        )
        self.assert_any_debug_call(
            "Removed the default group for user/%s in meeting/%s since other groups exist for this user.",
            1,
            1,
        )

    def test_create_user_with_float_vote_weight(self) -> None:
        """
        Shows:
            * vote weight accepts no floats
            * Matches both committees from string list.
        """
        del self.mappers[1]
        for id_ in range(1, 10, 2):
            del self.mappings[id_]
        del self.conditions[1]
        del self.conditions[2]
        self.setup_idm_models()
        self.set_models({"committee/63": {"identity_key": "1337"}})
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111"],
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "participant_number": "MG_1254",
                "kv_member_number": "KV_Könighols",
                "kv_email": "hols@holz.de",
                "participant_kv_number": "MG_1254",
                "kv_structure": "structure2",
                "idp_commentary": "normal data used",
                "vw": 42,
                "kv_vw": 13.0,
                "idpskeyforcommitteemembership": "4223, 1337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "user/2",
            {
                "saml_id": "111",
                "username": "111",
                "email": "holzi@holz.de",
                "meeting_user_ids": [1, 2],
                "meeting_ids": [1, 4],
                "is_present_in_meeting_ids": [1, 4],
            },
        )
        self.assert_model_exists(
            "meeting_user/1",
            {
                "user_id": 2,
                "meeting_id": 1,
                "group_ids": [2, 3],
                "structure_level_ids": [1],
                "vote_weight": None,
                "number": "MG_1254",
                "comment": "normal data used",
            },
        )
        self.assert_model_exists(
            "meeting_user/2",
            {
                "user_id": 2,
                "group_ids": [5],
                "meeting_id": 4,
                "comment": "normal data used",
                "structure_level_ids": [2],
                "vote_weight": None,
                "number": "MG_1254",
            },
        )
        self.assert_model_exists(
            "group/2", {"meeting_user_ids": [1], "external_id": "Delegates"}
        )
        self.assert_model_exists(
            "structure_level/1",
            {"meeting_user_ids": [1], "name": "structure2"},
        )
        self.assert_model_exists(
            "structure_level/2",
            {"meeting_user_ids": [2], "name": "structure2"},
        )

    def test_create_user_no_override_vote_weight(self) -> None:
        """
        Shows:
            * vote weight cannot be set because default vote weight set
        """
        self.set_models({"user/2": {"username": "111", "saml_id": "111"}})
        self.mappings[4]["override_default"] = False
        for id_ in range(1, 10, 2):
            del self.mappings[id_]
        del self.conditions[1]
        del self.conditions[2]
        del self.mappers[1]
        self.setup_idm_models()
        response = self.request(
            "user.idm_save_user",
            {
                "username": ["111"],
                "member_number": "LV_Königholz",
                "email": "holzi@holz.de",
                "participant_number": "MG_1254",
                "kv_member_number": "KV_Könighols",
                "kv_email": "hols@holz.de",
                "participant_kv_number": "MG_1254",
                "kv_structure": "structure2",
                "idp_commentary": "normal data used",
                "kv_vw": 13,
                "idpskeyforcommitteemembership": "42231337",
            },
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "meeting_user/1",
            {
                "user_id": 2,
                "meeting_id": 1,
                "group_ids": [2, 3],
                "structure_level_ids": [1],
                "vote_weight": None,
                "number": "MG_1254",
                "comment": "normal data used",
            },
        )
        self.assert_model_exists(
            "meeting_user/2",
            {
                "user_id": 2,
                "group_ids": [5],
                "meeting_id": 4,
                "comment": "normal data used",
                "structure_level_ids": [2],
                "vote_weight": None,
                "number": "MG_1254",
            },
        )
        self.assert_any_debug_call(
            "mapping/%s: override_default not allowed for user/%s with set default_vote_weight.",
            4,
            2,
        )
