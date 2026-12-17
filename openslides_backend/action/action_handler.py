import re
from collections.abc import Callable, Iterable
from copy import deepcopy
from http import HTTPStatus
from time import sleep
from typing import Any, TypeVar, cast

import fastjsonschema
from psycopg.errors import (
    DatabaseError,
    DeadlockDetected,
    ForeignKeyViolation,
    InterfaceError,
    RaiseException,
    SerializationFailure,
)

from openslides_backend.services.database.extended_database import ExtendedDatabase
from openslides_backend.services.postgresql.db_connection_handling import (
    get_new_os_conn,
)
from openslides_backend.shared.patterns import fqid_from_collection_and_id

from ..shared.exceptions import (
    ActionException,
    BadCodingException,
    DatabaseException,
    DatabaseInternalException,
    DatastoreLockedException,
    InvalidData,
    ModelDoesNotExist,
    View400Exception,
    ViewException,
)
from ..shared.handlers.base_handler import BaseHandler
from ..shared.interfaces.env import Env
from ..shared.interfaces.logging import LoggingModule
from ..shared.interfaces.services import Services
from ..shared.interfaces.write_request import WriteRequest
from ..shared.otel import make_span
from ..shared.schema import schema_version
from ..shared.util import json_schema_error_to_str
from . import actions  # noqa
from .relations.relation_manager import RelationManager
from .util.action_name import summarize_action_names
from .util.action_type import ActionType
from .util.actions_map import actions_map
from .util.typing import (
    ActionError,
    ActionResults,
    ActionsResponse,
    ActionsResponseResults,
    Payload,
    PayloadElement,
)

T = TypeVar("T")

action_data_schema = {
    "$schema": schema_version,
    "title": "Action data",
    "type": "array",
    "items": {"type": "object"},
}

payload_schema = fastjsonschema.compile(
    {
        "$schema": schema_version,
        "title": "Schema for action API",
        "description": "An array of actions",
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "action": {
                    "description": "Name of the action to be performed on the server",
                    "type": "string",
                    "minLength": 1,
                },
                "data": action_data_schema,
            },
            "required": ["action", "data"],
            "additionalProperties": False,
        },
    }
)

META_POST_EDIT_FN_KEY = "META_EDIT_FN_GHETZHSRHSRGG"


class ActionHandler(BaseHandler):
    """
    Action handler. It is the concrete implementation of Action interface.
    """

    MAX_RETRY = 3

    on_success: list[Callable[[], None]]
    on_success_transaction_based: list[Callable[[], None]]

    def __init__(self, env: Env, services: Services, logging: LoggingModule) -> None:
        super().__init__(env, services, logging)

    @classmethod
    def get_health_info(cls) -> Iterable[tuple[str, dict[str, Any]]]:
        """
        Returns name and development status of all actions.
        """
        for name in sorted(actions_map):
            action = actions_map[name]
            schema: dict[str, Any] = deepcopy(action_data_schema)
            schema["items"] = action.schema
            if action.is_singular:
                schema["maxItems"] = 1
            info = dict(
                schema=schema,
            )
            yield name, info

    def handle_request(
        self,
        payload: Payload,
        user_id: int,
        atomic: bool = True,
        internal: bool = False,
    ) -> ActionsResponse:
        """
        Takes payload and user id and handles this request by validating and
        parsing all actions. In the end it sends everything to the event store.
        """
        with make_span(self.env, "handle request"):
            self.user_id = user_id
            self.internal = internal

            try:
                payload_schema(payload)
            except fastjsonschema.JsonSchemaException as exception:
                raise ActionException(json_schema_error_to_str(exception))

            retry_count = int(self.env.ACTION_MAX_RETRIES or 1)
            retry_timeout = float(self.env.ACTION_RETRY_TIMEOUT or 0.4)
            for attempt in range(1, retry_count + 1):
                self.on_success = []
                self.on_success_transaction_based = []
                results: ActionsResponseResults = []
                self.post_edit_necessary = False
                if attempt > 1:
                    self.logger.warning(f"Retry attempt #{attempt}:/n{payload}.")
                try:
                    with get_new_os_conn() as conn:
                        self.datastore = ExtendedDatabase(conn, self.logging, self.env)
                        if atomic:
                            results = self.execute_write_requests(
                                self.parse_actions, payload
                            )
                        else:

                            def handle_exception(exception: ViewException) -> None:
                                self.logger.error(str(exception))
                                self.on_success_transaction_based = (
                                    tmp_on_success_transaction_based
                                )
                                self.on_success = tmp_on_success
                                error = cast(ActionError, exception.get_json())
                                results.append(error)

                            def transform_to_list(
                                tuple: tuple[WriteRequest | None, ActionResults | None],
                            ) -> tuple[list[WriteRequest], ActionResults]:
                                return (
                                    [tuple[0]] if tuple[0] is not None else [],
                                    tuple[1] if tuple[1] is not None else [],
                                )

                            tmp_on_success_transaction_based = list(
                                self.on_success_transaction_based
                            )
                            tmp_on_success = list(self.on_success)
                            for payload_element in payload:
                                result: list[Any] | None = None
                                for data_element in payload_element["data"]:
                                    try:
                                        result_element = self.execute_write_requests(
                                            lambda e: transform_to_list(
                                                self.perform_action(e)
                                            ),
                                            {
                                                "action": payload_element["action"],
                                                "data": [data_element],
                                            },
                                        )
                                        self.datastore.connection.commit()
                                        if result is None:
                                            result = []
                                        # using extend to keep the result aligned
                                        # with the result structure of atomic calls
                                        result.extend(result_element)
                                        tmp_on_success_transaction_based = list(
                                            self.on_success_transaction_based
                                        )
                                        tmp_on_success = list(self.on_success)
                                    except (
                                        ActionException,
                                        DatabaseException,
                                    ) as exception:
                                        handle_exception(exception)
                                    except (DatabaseError, InterfaceError) as e:
                                        handle_exception(
                                            DatabaseException(
                                                "Unexpected error in database."
                                            )
                                        )
                                        self.logger.error(str(e))
                                        conn.refresh(type(e))
                                    self.datastore.reset()
                                if result is not None:
                                    results.append(result)

                        # execute database cleanup methods
                        for on_success in self.on_success_transaction_based:
                            on_success()
                except RaiseException as e:
                    # This is raised at the end of transaction as the constraint trigger has to be initially deferred.
                    self.logger.error(str(e))
                    if len(msg_lis := str(e).split(": ")) > 1 and msg_lis[1].startswith(
                        "NOT NULL CONSTRAINT VIOLATED"
                    ):
                        raise InvalidData(f"Relation violates required constraint: {e}")
                    else:
                        # Assume equal_fields error
                        raise InvalidData(str(e).split("\nCONTEXT:")[0]) from e
                except ForeignKeyViolation as e:
                    # This is raised at the end of transaction as the constraint trigger has to be initially deferred.
                    self.logger.error(str(e))
                    pattern = r'Key\s*\(\w+_id\)=\((\d+)\).*?"(\w+)_t"'
                    if match := re.search(pattern, e.args[0]):
                        error_fqid = fqid_from_collection_and_id(
                            match.group(2), match.group(1)
                        )
                        raise ModelDoesNotExist(error_fqid) from e
                    raise e
                except DatabaseInternalException as e:
                    self.logger.error(str(e))
                    if attempt == retry_count:
                        raise e
                except DeadlockDetected as e:
                    self.logger.error(str(e))
                    if attempt == retry_count:
                        raise DatabaseInternalException(
                            f"{summarize_action_names(payload)}: Deadlock detected."
                        ) from e
                except SerializationFailure as e:
                    self.logger.error(str(e))
                    if attempt == retry_count:
                        raise DatabaseInternalException(
                            "Database operation failed due to concurrent conflicting actions. Please try again later."
                        ) from e
                except DatabaseError as e:
                    self.logger.error(str(e))
                    raise DatabaseException("Psycopg encountered a new problem.") from e
                except InterfaceError as e:
                    self.logger.error(str(e))
                    raise DatabaseException(
                        "The user encountered a new problem with psycopg."
                    ) from e
                else:
                    # Connection terminated successfully.
                    # Execute http cleanup methods.
                    for on_success in self.on_success:
                        on_success()

                    # Return action results.
                    self.logger.info("Request was successful. Send response now.")
                    return ActionsResponse(
                        status_code=HTTPStatus.OK.value,
                        success=True,
                        message="Actions handled successfully",
                        results=results,
                    )
                sleep(retry_timeout)
            raise BadCodingException("This code should never execute")

    def execute_internal_action(self, action: str, data: dict[str, Any]) -> None:
        """Helper function to execute an internal action with user id -1."""
        self.handle_request(
            [
                {
                    "action": action,
                    "data": [data],
                }
            ],
            -1,
            internal=True,
        )

    def execute_write_requests(
        self,
        get_write_requests: Callable[..., tuple[list[WriteRequest], T]],
        *args: Any,
    ) -> T:
        with make_span(self.env, "execute write requests"):
            retries = 0
            while True:
                try:
                    write_requests, data = get_write_requests(*args)
                    if write_requests:
                        results = self.datastore.write(write_requests)
                        data = self.update_action_data_with_write_results(data, results)
                    return data
                except DatastoreLockedException as exception:
                    retries += 1
                    if retries >= self.MAX_RETRY:
                        raise ActionException(exception.message)
                    else:
                        self.datastore.reset()

    def update_action_data_with_write_results(
        self, data: T, results: dict[str, dict[str, Any]]
    ) -> T:
        if self.post_edit_necessary:
            if isinstance(data, list):
                for element in data:
                    if element:
                        self.update_action_data_with_write_results(element, results)
            elif isinstance(data, dict):
                edit_fn = data.pop(META_POST_EDIT_FN_KEY, None)
                if edit_fn:
                    return edit_fn(data, results)
        return data

    def parse_actions(
        self, payload: Payload
    ) -> tuple[list[WriteRequest], ActionsResponseResults]:
        """
        Parses actions request send by client. Raises ActionException or
        PermissionDenied if something went wrong.
        """
        write_requests: list[WriteRequest] = []
        action_response_results: ActionsResponseResults = []
        relation_manager = RelationManager(self.datastore)
        action_name_list = []
        for i, element in enumerate(payload):
            with make_span(self.env, f"parse action: {element['action']}"):
                action_name = element["action"]
                if (action := actions_map.get(action_name)) and action.is_singular:
                    if action_name in action_name_list:
                        exception = ActionException(
                            f"Action {action_name} may not appear twice in one request."
                        )
                        exception.action_error_index = i
                        raise exception
                    else:
                        action_name_list.append(action_name)
                try:
                    write_request, results = self.perform_action(
                        element, relation_manager
                    )
                except ActionException as exception:
                    exception.action_error_index = i
                    raise exception

                if write_request:
                    write_requests.append(write_request)
                action_response_results.append(results)

        self.logger.debug("Write request is ready.")
        return (
            write_requests,
            action_response_results,
        )

    def perform_action(
        self,
        action_payload_element: PayloadElement,
        relation_manager: RelationManager | None = None,
    ) -> tuple[WriteRequest | None, ActionResults | None]:
        action_name = action_payload_element["action"]
        ActionClass = actions_map.get(action_name)
        # Actions cannot be accessed in the following three cases:
        # - they do not exist
        # - they are not public and the request is not internal
        # - they are backend internal and the backend is not in dev mode
        if (
            ActionClass is None
            or (ActionClass.action_type != ActionType.PUBLIC and not self.internal)
            or (
                ActionClass.action_type == ActionType.BACKEND_INTERNAL
                and not self.env.is_dev_mode()
            )
        ):
            raise View400Exception(f"Action {action_name} does not exist.")
        if not relation_manager:
            relation_manager = RelationManager(self.datastore)

        self.logger.info(f"Performing action {action_name}.")
        action = ActionClass(
            self.services, self.datastore, relation_manager, self.logging, self.env
        )
        action_data = deepcopy(action_payload_element["data"])

        try:
            with make_span(self.env, "action.perform"):
                write_request, results = action.perform(
                    action_data, self.user_id, internal=self.internal
                )
                if results and (edit_fn := action.get_post_edit_function()):
                    for element in results:
                        if element and isinstance(element, dict):
                            element[META_POST_EDIT_FN_KEY] = edit_fn
                            self.post_edit_necessary = True

            if write_request:
                action.validate_write_request(write_request)

            # add on_success routine
            if on_success := action.get_on_success(action_data):
                self.on_success.append(on_success)
            if on_success := action.get_on_success_transaction_based(action_data):
                self.on_success_transaction_based.append(on_success)

            return (write_request, results)
        except ActionException as exception:
            self.logger.error(
                f"Error occured on index {action.index}: {exception.message}"
            )
            # -1: error which cannot be directly associated with a single action data
            if action.index > -1:
                exception.action_data_error_index = action.index
            if on_failure := action.get_on_failure(action_data):
                on_failure()
            raise exception
