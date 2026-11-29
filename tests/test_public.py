"""Public smoke tests for namespace qualification."""

from __future__ import annotations

import pytest

from xmlguard import qualify, walk


def test_default_namespace_applies_to_the_element() -> None:
    node = {"tag": "order", "ns": {"": "urn:shop"}, "attrs": {"id": "1"}}
    assert qualify(node)["tag"] == "{urn:shop}order"


def test_default_namespace_does_not_apply_to_attributes() -> None:
    node = {"tag": "order", "ns": {"": "urn:shop"}, "attrs": {"id": "1"}}
    assert qualify(node)["attrs"] == {"id": "1"}


def test_declarations_shadow_only_inside_the_subtree() -> None:
    document = {
        "tag": "root",
        "ns": {"a": "urn:outer"},
        "children": [
            {"tag": "a:one"},
            {"tag": "a:two", "ns": {"a": "urn:inner"}},
            {"tag": "a:three"},
        ],
    }
    assert [tag for tag, _ in walk(document)] == [
        "root",
        "{urn:outer}one",
        "{urn:inner}two",
        "{urn:outer}three",
    ]


def test_reserved_prefixes_are_refused() -> None:
    with pytest.raises(ValueError):
        qualify({"tag": "x", "ns": {"xml": "urn:other"}})
    with pytest.raises(ValueError):
        qualify({"tag": "x", "ns": {"xmlns": "urn:x"}})


def test_undeclared_prefix_is_refused() -> None:
    with pytest.raises(ValueError):
        qualify({"tag": "missing:order"})