import os
import string
from argparse import Namespace
from collections import ChainMap
from textwrap import dedent
from typing import Any, Optional

from cli.util.util import (
    ROOT,
    assert_equal,
    get_view_field_state_write_fields,
    open_output,
    parse_arguments,
)
from meta.dev.src.helper_get_names import (
    DEFAULT_COLLECTION_META,
    HelperGetNames,
    InternalHelper,
)
from openslides_backend.models.base import Model as BaseModel
from openslides_backend.models.fields import OnDelete
from openslides_backend.models.mixins import (
    AgendaItemModelMixin,
    MeetingModelMixin,
    MeetingPollSettingModelMixin,
    PollModelMixin,
)
from openslides_backend.shared.patterns import KEYSEPARATOR, Collection

DESTINATION = os.path.abspath(
    os.path.join(
        ROOT,
        "openslides_backend",
        "models",
        "models.py",
    )
)

COMMON_FIELD_CLASSES = {
    "string": "CharField",
    "number": "IntegerField",
    "boolean": "BooleanField",
    "JSON": "JSONField",
    "HTMLStrict": "HTMLStrictField",
    "HTMLPermissive": "HTMLPermissiveField",
    "float": "FloatField",
    "decimal(6)": "DecimalField",
    "timestamp": "TimestampField",
    "color": "ColorField",
    "string[]": "CharArrayField",
    "number[]": "NumberArrayField",
    "text": "TextField",
    "text[]": "TextArrayField",
    "timezone": "TimezoneField",
}

RELATION_FIELD_CLASSES = {
    "relation": "RelationField",
    "relation-list": "RelationListField",
    "generic-relation": "GenericRelationField",
    "generic-relation-list": "GenericRelationListField",
}

MODEL_MIXINS: dict[str, type] = {
    "agenda_item": AgendaItemModelMixin,
    "meeting": MeetingModelMixin,
    "meeting_poll_setting": MeetingPollSettingModelMixin,
    "poll": PollModelMixin,
}

FILE_TEMPLATE = dedent("""\
    # Code generated. DO NOT EDIT.

    from . import fields
    from .base import Model
    """)


def main() -> None:
    """
    Main entry point for this script to generate the models.py from models.yml.

    Example: The FQField some_model/some_attribute and its reverse part are defined
    like this:

        some_model:
          some_attribute:
            type: relation
            to:
              collection: another_model
              field:
                type: relation
                name: another_attribute

        another_model:
          another_attribute:
            type: relation_list
            to: some_model/some_attribute_id
    """
    args: Namespace = parse_arguments(DEFAULT_COLLECTION_META)

    InternalHelper.read_models_yml()

    # Load and parse models.yml
    with open_output(DESTINATION, args.check) as dest:
        dest.write(FILE_TEMPLATE)
        dest.write(
            "from .mixins import "
            + ", ".join(mixin.__name__ for mixin in MODEL_MIXINS.values())
            + "\n"
        )
        for collection, data in InternalHelper.MODELS.items():
            if collection.startswith("_"):
                continue
            model = Model(
                collection,
                data["fields"],
                [
                    *data.get("unique_together", []),
                    *data.get("unique_together_strict", []),
                ],
            )
            dest.write(model.get_code())

        if args.check:
            assert_equal(dest, DESTINATION)
            print("Models file up-to-date.")
        else:
            print(f"Models file {DESTINATION} successfully created.")


class Node:
    """
    We walk down the YML tree and parse the elements in this order (if appropriate):

    Model -> Attribute -> To -> RelationField
    """

    # Empty parent class perhaps to be used later.


class Model(Node):
    collection: str
    attributes: dict[str, "Attribute"]

    MODEL_TEMPLATE = string.Template(dedent("""
            class ${class_name}(${base_classes}):
                collection = "${collection}"
                verbose_name = "${verbose_name}"${unique_together_fields}
            """))

    def __init__(
        self,
        collection: str,
        fields: dict[str, dict[str, Any]],
        unique_together_fields: list[str] | None = None,
    ) -> None:
        self.collection = collection
        self.unique_together_fields = unique_together_fields
        assert collection
        self.attributes = {}
        for field_name, field in fields.items():
            if field_name == "_meta":
                continue
            if field.get("calculated"):
                continue
            self.attributes[field_name] = Attribute(
                field.copy(), collection, field_name
            )

    def get_code(self) -> str:
        verbose_name = " ".join(self.collection.split("_"))
        base_classes: list[type] = [BaseModel]
        if self.collection in MODEL_MIXINS:
            base_classes.append(MODEL_MIXINS[self.collection])
        code = (
            self.MODEL_TEMPLATE.substitute(
                {
                    "class_name": self.get_class_name(),
                    "base_classes": ", ".join(cls.__name__ for cls in base_classes),
                    "collection": self.collection,
                    "verbose_name": verbose_name,
                    "unique_together_fields": (
                        f"\n    unique_together_fields = {self.unique_together_fields}"
                        if self.unique_together_fields
                        else ""
                    ),
                }
            )
            + "\n"
        )
        for field_name, attribute in self.attributes.items():
            code += attribute.get_code(field_name)
        return code

    def get_class_name(self) -> str:
        return "".join([part.capitalize() for part in self.collection.split("_")])


class Attribute(Node):
    type: str
    to: Optional["To"] = None
    fields: Optional["Attribute"] = None
    required: bool = False
    unique: bool = False
    read_only: bool = False
    constant: bool = False
    default: Any = None
    on_delete: OnDelete | None = None
    constraints: dict[str, Any]
    is_view_field: bool = False
    is_primary: bool = False
    write_fields: tuple[str, str, str, list[str]] | None = None

    FIELD_TEMPLATE = string.Template(
        "    ${field_name} = fields.${field_class}(${properties})\n"
    )

    def __init__(
        self, value: str | dict, collection_name: str, field_name: str
    ) -> None:
        self.FIELD_CLASSES = {
            **COMMON_FIELD_CLASSES,
            **RELATION_FIELD_CLASSES,
        }
        self.constraints = {}
        self.in_array_constraints = {}
        if isinstance(value, str):
            self.type = value
        else:
            self.type = value.get("type", "")
            if self.type in RELATION_FIELD_CLASSES.keys():
                self.is_view_field, self.is_primary, self.write_fields = (
                    get_view_field_state_write_fields(
                        collection_name, field_name, value
                    )
                )
                self.to = To(value.pop("to"))
                self.on_delete = value.pop("on_delete", None)
            else:
                assert self.type in COMMON_FIELD_CLASSES.keys(), (
                    "Invalid type: " + self.type
                )
            value.pop("type")
            self.required = value.pop("required", False)
            self.unique = value.pop("unique", False)
            self.read_only = value.pop("read_only", False)
            self.constant = value.pop("constant", False) or value.pop(
                "constant_legacy", False
            )
            self.default = value.pop("default", None)
            for k, v in value.items():
                if k not in (
                    "items",
                    "restriction_mode",
                    # database metadata
                    "reference",
                    "sql",
                    "unique",
                    "equal_fields",
                    "log_triggers",
                ):
                    if k == "enum" and isinstance(v, str):
                        enum_name = HelperGetNames.get_enum_name(v)
                        self.constraints[k] = InternalHelper.ENUMS[enum_name]
                    else:
                        self.constraints[k] = v
                elif self.type in ("string[]", "text[]") and k == "items":
                    enum = v["enum"]
                    if isinstance(enum, str):
                        enum_name = HelperGetNames.get_enum_name(enum)
                        enum = InternalHelper.ENUMS[enum_name]
                    else:
                        enum_name = HelperGetNames.get_enum_name_for_column(
                            collection_name, field_name
                        )
                    self.in_array_constraints.update(
                        {"enum": enum, "enum_name": f"{enum_name}[]"}
                    )

    def get_code(self, field_name: str) -> str:
        if field_name == "organization_id":
            field_class = "OrganizationField"
        else:
            field_class = self.FIELD_CLASSES[self.type]
        properties = ""
        if self.to:
            properties += self.to.get_properties()
        if self.on_delete:
            assert self.on_delete in OnDelete
            properties += f"on_delete=fields.OnDelete.{self.on_delete}, "
        if self.is_view_field:
            properties += "is_view_field=True, "
        if self.is_primary:
            properties += "is_primary=True, "
        if self.required:
            properties += "required=True, "
        if self.unique:
            properties += "unique=True, "
        if self.read_only:
            properties += "read_only=True, "
        if self.constant:
            properties += "constant=True, "
        if self.default is not None:
            properties += f"default={repr(self.default)}, "
        if self.constraints:
            properties += f"constraints={repr(self.constraints)}, "
        if self.write_fields is not None:
            properties += f"write_fields={repr(self.write_fields)}, "
        if self.in_array_constraints and self.type in (
            "string[]",
            "number[]",
            "text[]",
        ):
            properties += f"in_array_constraints={repr(self.in_array_constraints)}"

        return self.FIELD_TEMPLATE.substitute(
            dict(
                field_name=field_name,
                field_class=field_class,
                properties=properties.rstrip(", "),
            )
        )


class To(Node):
    to: dict[Collection, str]  # collection <-> field_name

    def __init__(self, value: str | dict) -> None:
        if isinstance(value, str):
            self.to = self.parse_collectionfield(value)
        elif isinstance(value, list):
            self.to = dict(ChainMap(*[self.parse_collectionfield(cf) for cf in value]))
        else:
            assert isinstance(value, dict)
            collections = value.get("collections")
            assert isinstance(collections, list)
            self.to = {c: value["field"] for c in collections}

    def parse_collectionfield(self, collectionfield: str) -> dict[Collection, str]:
        """
        Parses the given collectionfield into its parts and returns a dict consisting of a single
        respective entry.
        """
        collection, field = collectionfield.split(KEYSEPARATOR)
        return {collection: field}

    def get_properties(self) -> str:
        return "to=" + repr(self.to) + ","


if __name__ == "__main__":
    main()
