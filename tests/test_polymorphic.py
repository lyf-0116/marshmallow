import pytest

from marshmallow import EXCLUDE, INCLUDE, RAISE, Schema, ValidationError, fields
from marshmallow.one_of_schema import OneOfSchema


class TextContentSchema(Schema):
    body = fields.String(required=True)


class ImageContentSchema(Schema):
    url = fields.String(required=True)
    width = fields.Integer(required=True)
    height = fields.Integer(required=True)


class ReplyContentSchema(Schema):
    body = fields.String(required=True)
    reply_to = fields.Integer(required=True)


CONTENT_SCHEMAS = {
    "text": TextContentSchema,
    "image": ImageContentSchema,
    "reply": ReplyContentSchema,
}

CONTENT_DATA = [
    {"type": "text", "content": {"body": "hello"}},
    {
        "type": "image",
        "content": {"url": "https://example.com/image.png", "width": 10, "height": 20},
    },
    {"type": "reply", "content": {"body": "hello", "reply_to": 42}},
]


class DynamicMessageSchema(Schema):
    content = fields.Dynamic(type_field="type", schemas=CONTENT_SCHEMAS)


class TextMessageSchema(Schema):
    content = fields.Nested(TextContentSchema)


class ImageMessageSchema(Schema):
    content = fields.Nested(ImageContentSchema)


class ReplyMessageSchema(Schema):
    content = fields.Nested(ReplyContentSchema)


class OneOfMessageSchema(OneOfSchema):
    type_schemas = {
        "text": TextMessageSchema,
        "image": ImageMessageSchema,
        "reply": ReplyMessageSchema,
    }


@pytest.mark.parametrize(
    ("schema", "data"),
    [
        (DynamicMessageSchema(), CONTENT_DATA),
        (OneOfMessageSchema(), CONTENT_DATA),
    ],
)
def test_mixed_content_types_round_trip(schema, data):
    loaded = schema.load(data, many=True)
    dumped = schema.dump(data, many=True)
    assert len(loaded) == len(CONTENT_DATA)
    assert len(dumped) == len(CONTENT_DATA)


def test_dynamic_field_selects_schema_and_keeps_known_fields():
    result = DynamicMessageSchema().load(CONTENT_DATA, many=True)
    assert result == [
        {"content": {"body": "hello"}},
        {
            "content": {
                "url": "https://example.com/image.png",
                "width": 10,
                "height": 20,
            }
        },
        {"content": {"body": "hello", "reply_to": 42}},
    ]


def test_dynamic_field_unknown_type_has_one_error_at_its_index():
    data = [CONTENT_DATA[0], {"type": "unknown", "content": {}}, CONTENT_DATA[1]]
    with pytest.raises(ValidationError) as excinfo:
        DynamicMessageSchema().load(data, many=True)
    assert excinfo.value.messages == {1: {"content": ["Unknown type: unknown."]}}


@pytest.mark.parametrize("unknown", (RAISE, INCLUDE, EXCLUDE))
def test_dynamic_field_unknown_policy_applies_to_selected_schema(unknown):
    data = {"type": "text", "content": {"body": "hello", "typo": 1}}
    schema = DynamicMessageSchema(unknown=unknown)
    if unknown == RAISE:
        with pytest.raises(ValidationError) as excinfo:
            schema.load(data)
        assert excinfo.value.messages == {"content": {"typo": ["Unknown field."]}}
    elif unknown == INCLUDE:
        assert schema.load(data)["content"]["typo"] == 1
    else:
        assert "typo" not in schema.load(data)["content"]


def test_dynamic_field_does_not_treat_discriminator_as_unknown():
    assert DynamicMessageSchema().load(
        {"type": "image", "content": CONTENT_DATA[1]["content"]}
    ) == {"content": CONTENT_DATA[1]["content"]}


def test_dynamic_field_follows_partial_and_only():
    partial = DynamicMessageSchema(partial=("content.body",))
    assert partial.load({"type": "text", "content": {}}) == {"content": {}}

    only = DynamicMessageSchema(only=("content.body",))
    assert only.load({"type": "text", "content": {"body": "hello"}}) == {
        "content": {"body": "hello"}
    }


def test_one_of_schema_only_is_passed_to_selected_schema():
    schema = OneOfMessageSchema(only=("content.body",))
    assert schema.load(CONTENT_DATA[0]) == {"content": {"body": "hello"}}
    assert schema.dump(CONTENT_DATA[0]) == {
        "content": {"body": "hello"},
        "type": "text",
    }


def test_dynamic_field_dump_selects_schema_by_object_type():
    result = DynamicMessageSchema().dump(CONTENT_DATA, many=True)
    assert result == [{"content": row["content"]} for row in CONTENT_DATA]


def test_dynamic_field_supports_selector_callable_with_parent_data_and_context():
    class SelectorSchema(Schema):
        def resolve_field(self, data, context):
            return fields.Nested(CONTENT_SCHEMAS[data["section"]])

        section = fields.String(required=True)
        data = fields.DynamicField(dynamic=resolve_field)

    data = [
        {"section": "text", "data": {"body": "hello"}},
        {"section": "image", "data": CONTENT_DATA[1]["content"]},
    ]
    schema = SelectorSchema()
    assert schema.load(data, many=True) == [
        {"section": "text", "data": {"body": "hello"}},
        {"section": "image", "data": CONTENT_DATA[1]["content"]},
    ]


def test_one_of_schema_unknown_type_has_one_error_at_its_index():
    data = [CONTENT_DATA[0], {"type": "unknown"}, CONTENT_DATA[1]]
    with pytest.raises(ValidationError) as excinfo:
        OneOfMessageSchema().load(data, many=True)
    assert excinfo.value.messages == {1: {"type": ["Unsupported value: unknown"]}}


@pytest.mark.parametrize("unknown", (RAISE, INCLUDE, EXCLUDE))
def test_one_of_schema_unknown_policy_applies_to_selected_schema(unknown):
    class DirectOneOfMessageSchema(OneOfSchema):
        type_schemas = CONTENT_SCHEMAS

    data = {"type": "text", "body": "hello", "typo": 1}
    schema = DirectOneOfMessageSchema(unknown=unknown)
    if unknown == RAISE:
        with pytest.raises(ValidationError) as excinfo:
            schema.load(data)
        assert excinfo.value.messages == {"typo": ["Unknown field."]}
    elif unknown == INCLUDE:
        assert schema.load(data)["typo"] == 1
    else:
        assert "typo" not in schema.load(data)


def test_one_of_schema_dump_selects_schema_by_object_type():
    result = OneOfMessageSchema().dump(CONTENT_DATA, many=True)
    assert result == CONTENT_DATA
