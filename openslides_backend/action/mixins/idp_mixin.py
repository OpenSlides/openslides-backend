import base64
import logging
import os
from typing import Any
import requests

from openslides_backend.shared.exceptions import ActionException
from requests import Response

from ...shared.interfaces.event import Event, EventType
from ...shared.interfaces.write_request import WriteRequest
from ..action import Action

logger = logging.getLogger(__name__)


class IDPMixin(Action):
    """
    Provides a mixin for an external Identity Provider concerning user integration
    """

    admin_token_path = "/zitadel/bootstrap/admin.pat"
    organization_id_path = "/zitadel/bootstrap/org-id"

    external_url = os.getenv("IDP_URL_EXTERNAL", "https://localhost:8800")
    external_host = os.getenv("IDP_EXTERNAL_HOST", "localhost:8800")

    idp_route = os.getenv("IDP_URL_INTERNAL", "http://zitadel-api:8080")
    zitadel_enabled = os.getenv("IDP_ENABLE_ZITADEL", "true")

    idp_admin_route = f"{idp_route}/v2/"
    idp_scim_route = f"{idp_route}/scim/v2/"

    _idp_admin_access_token = ""
    _idp_organization_id = ""

    def _get_admin_key(self) -> str:
        if not self.zitadel_enabled:
            return ""

        if self._idp_admin_access_token != "":
            return self._idp_admin_access_token

        # Fetch key from admin file
        try:
            with open(self.admin_token_path) as file:
                self._idp_admin_access_token = file.read().replace("\n", "")
                return self._idp_admin_access_token
        except Exception as e:
            raise ActionException(f"Error reading admin pat file: {e}") from e

    def _get_organization_id(self) -> str:
        if not self.zitadel_enabled:
            return ""

        if self._idp_organization_id != "":
            return self._idp_organization_id

        # Fetch key from organization id file
        try:
            with open(self.organization_id_path) as file:
                self._idp_organization_id = file.read().replace("\n", "")
                return self._idp_organization_id
        except Exception as e:
            raise ActionException(f"Error reading organization id file: {e}") from e

    def find_and_remove_similar_idp_users(self, user: dict[str, Any]) -> None:
        ## Finds IDP users that share the same identifying keys in IDP and deletes them
        idp_admin_access_token = self._get_admin_key()

        try:
            idp_org_id = self._get_organisation_id()
            response = requests.get(
                f'{self.idp_scim_route}{idp_org_id}/Users?filter=externalId eq "{str(user["id"])}"',
                headers={
                    'Authorization': f'Bearer {idp_admin_access_token}',
                    'Host': f'{self.external_host}'
                },
                timeout=3,
            )

            if response.status_code != 200:
                self.idp_error(response)

            json_response = response.json()

            if (
                "totalResult" not in json_response
                or int(json_response["totalResult"]) <= 0
            ):
                # User does not exist
                return

            found_users = json_response["Resources"]

            for user_to_delete in found_users:
                self.delete_user(user_to_delete)

        except Exception as e:
            raise ActionException(f"Error finding user: {e}") from e

    def _scim_user_request_body(
        self,
        os_id: int,
        password: str,
        username: str,
        givenname: str,
        familyname: str,
        email: str,
    ) -> Any | None:
        return {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
            "externalId": str(os_id),
            **({"password": password} if password else {}),
            "username": username,
            "name": {
                "givenName": givenname,
                "familyName": familyname,
            },
            "emails": [
                {
                    "value": email,
                }
            ],
        }

    def create_user(
        self, user: dict[str, Any], password: str = ""
    ) -> str:
        idp_admin_access_token = self._get_admin_key()

        # Check if there is already a IDP User with the identifying keys and delete those accounts
        self.find_and_remove_similar_idp_users(user)

        os_id = user.get("id")
        username = user.get("username")
        email = user.get("email") or f"{username}@openslides.local"
        givenname = user.get("first_name") or username
        familyname = user.get("last_name") or username
        idp_org_id = self._get_organisation_id()

        try:
            ## Upload OS user to IDP
            response = requests.post(
                f"{self.idp_scim_route}{idp_org_id}/Users",
                json=self._scim_user_request_body(
                    os_id, password, username, givenname, familyname, email
                ),
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )
            if response.status_code >= 400:
                raise ActionException(
                    f"Error creating User in IDP: {response.json()['detail']}"
                )
        except Exception as e:
            raise ActionException(f"Error creating user: {e}") from e

    def create_user_bulk(self, users: list[dict[str, Any]]) -> None:
        if len(users) == 0:
            return
        elif len(users) == 1:
            self.create_user(users[0])
            return

        idp_admin_access_token = self._get_admin_key()
        idp_org_id = self._get_organisation_id()

        operations = []
        for ndx, user in enumerate(users):
            self.find_and_remove_similar_idp_users(user)
            external_id = user.get("id")
            username = user.get("username")
            email = user.get("email") or f"{username}@openslides.local"
            givenname = user.get("first_name") or username
            familyname = user.get("last_name") or username
            password = user.get("password") or ""

            item = {
                "method": "POST",
                "path": "/Users",
                "bulkId": f"user-{ndx}",
                "data": self._scim_user_request_body(
                    os_id, password, username, givenname, familyname, email
                ),
            }
            operations.append(item)

        operation_bulks = self.chunk_operations(operations)
        for bulk in operation_bulks:
            try:
                ## Upload OS user to IDP
                response = requests.post(
                    f"{self.idp_scim_route}{idp_org_id}/Bulk",
                    json={
                        "schemas": [
                            "urn:ietf:params:scim:api:messages:2.0:BulkRequest"
                        ],
                        "failOnErrors": 1,
                        **({"Operations": bulk}),
                    },
                    headers={
                        "Authorization": f"Bearer {idp_admin_access_token}",
                        "Host": f"{self.external_host}",
                    },
                    timeout=30,
                )
                if response.status_code >= 400:
                    raise ActionException(
                        f"Error creating User in IDP: {response.json()['detail']}"
                    )
            except Exception as e:
                raise ActionException(f"Error creating user: {e}") from e

    def chunk_operations(
        self, operations: list[dict[str, Any]]
    ) -> list[list[dict[str, Any]]]:
        return [operations[i : i + 100] for i in range(0, len(operations), 100)]

    # Deletes the OIDC user belonging to the given os user.
    def delete_user(self, instance):
        idp_admin_access_token = self._get_admin_key()
        idp_org_id = self._get_organisation_id()

        try:
            # Request the users id from idp to have the correct id to build the SCIM delete url
            filter_response = requests.get(
                f'{self.idp_scim_route}{idp_org_id}/Users?filter=externalId eq "{str(instance["id"])}"',
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )
            idp_id = self.get_idp_id(filter_response)

            # Logout user
            self.revoke_all_sessions_of_user(idp_id)

            ## Delete OS user from IDP
            response = requests.delete(
                self.idp_scim_route + idp_org_id + "/Users/" + idp_id,
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )

            if response.status_code != 204:
                self.idp_error(response)
        except Exception as e:
            raise ActionException(f"Error deleting user: {e}") from e

    # Logs user out and thereby revokes any active session of user
    def revoke_all_sessions_of_user(self, instance: dict[str, Any]) -> None:
        idp_admin_access_token = self._get_admin_key()
        self.logger.warning(f"Revoke sessions for {instance['id']}")
        try:
            response = requests.post(
                f"{self.idp_admin_route}sessions/search",
                json={
                    "query": {"offset": 0, "limit": 100, "asc": True},
                    "queries": [
                        {"userIdQuery": {"id": f"{instance['id']}"}},
                    ],
                },
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )
            if response.status_code != 200:
                self.idp_error(response)

            json_response = response.json()

            if "sessions" not in json_response:
                self.logger.warning("No session has been found")
                return

            for session in json_response["sessions"]:
                self.logger.warning(f"Removing Session: {session['id']}")
                response = requests.delete(
                    self.idp_admin_route + "sessions/" + session["id"],
                    json={},
                    headers={
                        "Authorization": f"Bearer {idp_admin_access_token}",
                        "Host": f"{self.external_host}",
                    },
                    timeout=3,
                )

                if response.status_code != 200:
                    self.idp_error(response)

        except Exception as e:
            raise ActionException(f"Error logout of user: {e}") from e

    # Enables or disables login access in IDP for the user
    def set_user_enable_status(self, instance: dict[str, Any], enabled: bool) -> None:
        idp_org_id = self._get_organisation_id()
        idp_admin_access_token = self._get_admin_key()

        try:
            # Request the users id from idp to have the correct id to build the SCIM user disable url
            filter_response = requests.get(
                f'{self.idp_scim_route}{idp_org_id}/Users?filter=externalId eq "{str(instance["id"])}"',
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )

            idp_id = self.get_idp_id(filter_response)

            # Logout user
            self.revoke_all_sessions_of_user(idp_id)

            ## Change enable status of IDP user
            response = requests.patch(
                f"{self.idp_scim_route}{idp_org_id}/Users/{idp_id}",
                json={
                    "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
                    "Operations": [
                        {"op": "replace", "path": "active", "value": f"{enabled}"}
                    ],
                },
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )
            if response.status_code != 204:
                if response.status_code == 400 and response.json()["code"] == 9:
                    self.logger.warning(
                        "User was supposed to be activated/deactivated, but was already active/inactive in IDP"
                    )
                    return

                self.idp_error(response)
        except Exception as e:
            raise ActionException(f"Error setting enable status of user: {e}") from e

    # Resets users password. User has to create new password.
    # An email will be send with necessary information
    # User will be logged out
    def force_reset_password(self, instance: dict[str, Any]) -> None:
        idp_org_id = self._get_organisation_id()
        idp_admin_access_token = self._get_admin_key()

        try:
            # Request the users id from idp to have the correct id to build the SCIM user force reset url
            filter_response = requests.get(
                f'{self.idp_scim_route}{idp_org_id}/Users?filter=externalId eq "{str(instance["id"])}"',
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )

            idp_id = self.get_idp_id(filter_response)

            # Logout user
            self.revoke_all_sessions_of_user(idp_id)

            response = requests.post(
                f"{self.idp_admin_route}users/{idp_id}/password_reset",
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )

            if response.status_code != 200:
                raise ActionException(f"{response.status_code}, {response.json()}")

        except Exception as e:
            raise ActionException(
                f"Error sending password reset email to user {idp_id}: {e}"
            ) from e

    # Updates email of user
    def update_email(self, instance: dict[str, Any], email: str) -> None:
        idp_org_id = self._get_organisation_id()
        idp_admin_access_token = self._get_admin_key()

        try:
            filter_response = requests.get(
                f'{self.idp_scim_route}{idp_org_id}/Users?filter=externalId eq "{str(instance["id"])}"',
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )
            idp_id = self.get_idp_id(filter_response)

            ## Change email of IDP user
            response = requests.patch(
                f"{self.idp_scim_route}{idp_org_id}/Users/{idp_id}",
                json={
                    "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
                    "Operations": [
                        {
                            "op": "replace",
                            "path": "emails[primary eq true].value",
                            "value": email,
                        }
                    ],
                },
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )
            if response.status_code != 204:
                self.idp_error(response)
        except Exception as e:
            raise ActionException(f"Error updating email of user: {e}") from e

    # Updates username of user
    def update_username(self, instance: dict[str, Any], username: str) -> None:
        idp_org_id = self._get_organisation_id()
        idp_admin_access_token = self._get_admin_key()

        try:
            filter_response = requests.get(
                f'{self.idp_scim_route}{idp_org_id}/Users?filter=externalId eq "{str(instance["id"])}"',
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )
            idp_id = self.get_idp_id(filter_response)

            ## Change username of IDP user
            response = requests.patch(
                f"{self.idp_scim_route}{idp_org_id}/Users/{idp_id}",
                json={
                    "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
                    "Operations": [
                        {
                            "op": "replace",
                            "path": "username",
                            "value": username,
                        }
                    ],
                },
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )
            if response.status_code != 204:
                self.idp_error(response)
        except Exception as e:
            raise ActionException(f"Error updating username of user: {e}") from e

    def update_password(self, instance: dict[str, Any], password: str) -> None:
        idp_org_id = self._get_organisation_id()
        idp_admin_access_token = self._get_admin_key()

        try:
            # Request the users id from idp to have the correct id to build the SCIM user update password url
            filter_response = requests.get(
                f'{self.idp_scim_route}{idp_org_id}/Users?filter=externalId eq "{str(instance["id"])}"',
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )

            idp_id = self.get_idp_id(filter_response)

            # Logout user
            self.revoke_all_sessions_of_user(idp_id)

            ## Change password of IDP user
            response = requests.patch(
                f"{self.idp_scim_route}{idp_org_id}/Users/{idp_id}",
                json={
                    "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
                    "Operations": [
                        {
                            "op": "replace",
                            "path": "password",
                            "value": password,
                        }
                    ],
                },
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )
            if response.status_code != 204:
                self.idp_error(response)
        except Exception as e:
            raise ActionException(f"Error updating password: {e}") from e

    def user_changes_password(
        self, instance: dict[str, Any], new_password: str, old_password: str
    ) -> None:
        idp_org_id = self._get_organisation_id()
        idp_admin_access_token = self._get_admin_key()

        try:
            filter_response = requests.get(
                f'{self.idp_scim_route}{idp_org_id}/Users?filter=externalId eq "{str(instance["id"])}"',
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )
            idp_id = self.get_idp_id(filter_response)

            ## Change password of IDP user
            response = requests.patch(
                f"{self.idp_admin_route}users/{idp_id}",
                json={
                    "human": {
                        "password": {
                            "password": {"password": f"{new_password}"},
                            "currentPassword": f"{old_password}",
                        }
                    }
                },
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
                timeout=3,
            )

            # Logout user
            self.revoke_all_sessions_of_user(idp_id)

            if response.status_code != 200:
                error_response = response.json()["message"]
                if "COMMAND-3M0fs" in error_response: # This is zitadel-specifc
                    raise ActionException("Old password is not correct")
                else:
                    raise ActionException(f"Error updating password: {response.text}")

        except Exception as e:
            raise ActionException("Error changing password: {e}") from e

    def get_idp_id(self, response: requests.models.Response) -> str:
        resources = response.json().get("Resources")
        if resources is None or len(resources) == 0:
            raise ActionException("Could not get idp id from user. No user found")
        idp_id = resources[0].get("id", -1)

        if idp_id == -1:
            raise ActionException("Could not get idp id from user. User has no ID")
        return idp_id

    def generate_password_reset_link(self, idp_id: str) -> str:
        idp_admin_access_token = self._get_admin_key()
        organization_id = self._get_organization_id()

        if not idp_id:
            raise ActionException("Generating password reset link couldn't be done: no IDP ID")

        try:
            # Request password reset verification code
            response = requests.post(
                self.idp_admin_route + "users/" + idp_id + "/password_reset",
                json={"returnCode": {}},
                headers={
                    "Authorization": f"Bearer {idp_admin_access_token}",
                    "Host": f"{self.external_host}",
                },
            )
            if response.status_code != 200:
                self.idp_error(response)

            verification_code = response.json()["verificationCode"]
            if not verification_code:
                raise ActionException("No verifiction code")

            return f"{self.external_url}/ui/v2/login/password/set?code={verification_code}&userId={idp_id}&organization={organization_id}"
        except Exception as e:
            raise ActionException(f"Error generating password reset link: {e}")


    # Throws a generic error to the client while logging the real issue
    def idp_error(self, from_response: Response) -> None:
        self.logger.error(f"{from_response.status_code} - {from_response.text}")
        raise ActionException(
            "An IDP error occurred. Please contact your administrator"
        )
