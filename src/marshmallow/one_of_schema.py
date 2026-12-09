"""Schema that multiplexes other schemas by a discriminator field."""

# ruff: noqa: SLF001
from __future__ import annotations

import copy
import typing
from collections.abc import Mapping

from marshmallow.constants import missing
from marshmallow.exceptions import ValidationError
from marshmallow.schema import Schema
from marshmallow.utils import is_sequence_but_not_string


class OneOfSchema(Schema):
    """Select a schema from ``type_schemas`` using ``type_field``.

    Configuration is intentionally compatible with ``marshmallow-oneofschema``:

    .. code-block:: python

        class MessageSchema(OneOfSchema):
            type_field = "type"
            type_schemas = {
                "text": TextSchema,
                "image": ImageSchema,
            }

    The type field is read from the object on dump and from the raw mapping on
    load. It does not need to be declared as a schema field.
    """

    type_field = "type"
    type_field_remove = True
    type_schemas: typing.Mapping[typing.Any, type[Schema] | Schema] = {}

    def __init__(self, *args, **kwargs):
        self._type_schema_cache: dict[typing.Any, Schema] = {}
        super().__init__(*args, **kwargs)
        self._type_schema_cache = {}

    def _normalize_nested_options(self) -> None:
        # Dotted options are passed through to the selected schema, which owns
        # the actual field tree.
        return None

    def _init_fields(self) -> None:
        if not self.declared_fields:
            self.fields = self.dict_class()
            self.load_fields = self.dict_class()
            self.dump_fields = self.dict_class()
            return
        super()._init_fields()

    def get_obj_type(self, obj: typing.Any) -> typing.Any:
        """Return the discriminator value for an object being dumped."""
        if isinstance(obj, Mapping) and self.type_field in obj:
            return obj[self.type_field]
        value = getattr(obj, self.type_field, missing)
        if value is not missing:
            return value
        return obj.__class__.__name__

    def get_data_type(self, data: dict[str, typing.Any]) -> typing.Any:
        """Return the discriminator value for a mapping being loaded."""
        data_type = data.get(self.type_field)
        if self.type_field_remove and self.type_field in data:
            data.pop(self.type_field)
        return data_type

    @staticmethod
    def _is_known_type(type_schemas: Mapping[typing.Any, typing.Any], value) -> bool:
        try:
            return value in type_schemas
        except TypeError:
            return False

    def _schema_for(self, type_name: typing.Any) -> Schema | None:
        if not self._is_known_type(self.type_schemas, type_name):
            return None
        try:
            return self._type_schema_cache[type_name]
        except KeyError:
            pass

        selected = self.type_schemas[type_name]
        if isinstance(selected, Schema):
            schema = copy.copy(selected)
            if self.only is not None:
                original = (
                    schema.only if schema.only is not None else schema.fields.keys()
                )
                schema.only = schema.set_class(self.only) & schema.set_class(original)
            if self.exclude:
                schema.exclude = typing.cast(
                    "set[typing.Any]",
                    schema.set_class(self.exclude) | schema.set_class(schema.exclude),
                )
            schema._init_fields()
        else:
            schema = selected(
                only=typing.cast("typing.Any", self.only),
                exclude=self.exclude,
                load_only=self.load_only,
                dump_only=self.dump_only,
            )
        self._type_schema_cache[type_name] = schema
        return schema

    def _serialize(self, obj: typing.Any, *, many: bool = False):
        if many:
            return [self._serialize(item, many=False) for item in obj]
        type_name = self.get_obj_type(obj)
        schema = self._schema_for(type_name)
        if schema is None:
            raise ValidationError(
                {self.type_field: [f"Unsupported value: {type_name}"]}
            )
        result = schema.dump(obj, many=False)
        if result is not None:
            result[self.type_field] = type_name
        return result

    def _deserialize(  # noqa: PLR0911
        self,
        data,
        *,
        error_store,
        many: bool = False,
        partial=None,
        unknown=None,
        index=None,
    ):
        index = index if self.opts.index_errors else None
        if many:
            if not is_sequence_but_not_string(data):
                error_store.store_error([self.error_messages["type"]], index=index)
                return []
            return [
                self._deserialize(
                    item,
                    error_store=error_store,
                    many=False,
                    partial=partial,
                    unknown=unknown,
                    index=idx,
                )
                for idx, item in enumerate(data)
            ]

        if not isinstance(data, Mapping):
            error_store.store_error([self.error_messages["type"]], index=index)
            return self.dict_class()

        raw_data = dict(data)
        type_name = self.get_data_type(raw_data)
        if type_name is None or type_name is missing:
            error_store.store_error(
                {self.type_field: ["Missing data for required field."]},
                index=index,
            )
            return self.dict_class()

        schema = self._schema_for(type_name)
        if schema is None:
            error_store.store_error(
                {self.type_field: [f"Unsupported value: {type_name}"]},
                index=index,
            )
            return self.dict_class()

        try:
            return schema.load(
                raw_data,
                many=False,
                partial=partial,
                unknown=unknown,
            )
        except ValidationError as error:
            error_store.store_error(error.messages, index=index)
            return error.valid_data or self.dict_class()


__all__ = ["OneOfSchema"]
