"""Public smoke tests for namespace qualification."""

from __future__ import annotations

import pytest

from xmlguard import audit, qualify, walk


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

# --- qualification rules -------------------------------------------------


def test_default_namespace_can_be_unbound_for_a_subtree() -> None:
    document = {
        "tag": "root",
        "ns": {"": "urn:outer"},
        "children": [{"tag": "plain", "ns": {"": ""}}],
    }
    assert [tag for tag, _ in walk(document)] == ["{urn:outer}root", "plain"]


def test_null_prefix_attribute_never_takes_a_namespace() -> None:
    node = {"tag": "r", "ns": {"": "urn:d", "a": "urn:d"}, "attrs": {"id": "1", "a:id": "2"}}
    assert set(qualify(node)["attrs"]) == {"id", "{urn:d}id"}


def test_sibling_declarations_do_not_leak() -> None:
    document = {
        "tag": "root",
        "children": [
            {"tag": "x", "ns": {"a": "urn:a"}, "children": [{"tag": "a:in"}]},
            {"tag": "a:out", "ns": {"a": "urn:outer"}},
        ],
        "ns": {"a": "urn:outer"},
    }
    assert [tag for tag, _ in walk(document)] == [
        "root",
        "x",
        "{urn:a}in",
        "{urn:outer}out",
    ]


@pytest.mark.parametrize(
    "declared",
    [
        {"a": ""},          # prefixed declaration bound to the empty string
        {"xml": "urn:x"},   # xml rebound
        {"xmlns": "urn:x"}, # xmlns used as a declaration prefix
        {"a": "http://www.w3.org/XML/1998/namespace"},
    ],
)
def test_forbidden_declarations_are_refused(declared) -> None:
    with pytest.raises(ValueError):
        qualify({"tag": "x", "ns": declared})


@pytest.mark.parametrize(
    "node",
    [
        {"tag": "xmlns"},
        {"tag": "xmlns:x"},
        {"tag": "x", "attrs": {"xmlns": "v"}},
        {"tag": "x", "attrs": {"xmlns:p": "v"}},
        {"tag": "a:b:c"},
        {"tag": ":x"},
        {"tag": "a:"},
    ],
)
def test_illegal_names_are_refused(node) -> None:
    with pytest.raises(ValueError):
        qualify(node)


def test_duplicate_attributes_are_refused() -> None:
    node = {"tag": "r", "ns": {"a": "urn:d", "b": "urn:d"}, "attrs": {"a:i": "1", "b:i": "2"}}
    with pytest.raises(ValueError):
        qualify(node)
    # Same local name under different namespaces is fine.
    ok = {"tag": "r", "ns": {"a": "urn:a", "b": "urn:b"}, "attrs": {"a:i": "1", "b:i": "2"}}
    assert set(qualify(ok)["attrs"]) == {"{urn:a}i", "{urn:b}i"}


# --- audit codes ---------------------------------------------------------


def test_audit_reports_sorted_unique_codes() -> None:
    document = {"tag": "p:x", "attrs": {"href": "ftp://e/x"}}
    assert audit(document) == ["bad-value", "unbound-prefix"]
    assert audit(document) == audit(document)


def test_audit_detects_each_problem_family() -> None:
    assert audit({"tag": "x", "ns": {"xmlns": "urn:x"}}) == ["reserved-prefix"]
    assert audit({"tag": "a:b:c"}) == ["bad-name"]
    dup = {"tag": "r", "ns": {"a": "urn:d", "b": "urn:d"}, "attrs": {"a:i": "1", "b:i": "2"}}
    assert audit(dup) == ["duplicate-attribute"]


def test_audit_policy_compares_whole_qualified_names() -> None:
    node = {"tag": "o", "ns": {"": "urn:s"}}
    assert audit(node, {"elements": {"{urn:s}o"}}) == []
    assert audit(node, {"elements": {"o"}}) == ["unexpected-element"]

    attr = {"tag": "o", "ns": {"a": "urn:a"}, "attrs": {"a:id": "1"}}
    assert audit(attr, {"attributes": {"{urn:a}id"}}) == []
    assert audit(attr, {"attributes": {"id"}}) == ["unexpected-attribute"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://e/x", []),
        ("  https://e/x  ", []),
        ("javascript:alert(1)", ["bad-value"]),
        ("https://e/\x01", ["bad-value"]),
        ("https://e/\u0085", ["bad-value"]),
    ],
)
def test_audit_href_values(value, expected) -> None:
    assert audit({"tag": "a", "attrs": {"href": value}}) == expected


def test_audit_href_is_matched_by_local_name() -> None:
    node = {"tag": "a", "ns": {"a": "urn:a"}, "attrs": {"a:href": "#ok"}}
    assert audit(node) == []
    assert audit(node, {"url_prefixes": ()}) == ["bad-value"]


def test_audit_depth_limit() -> None:
    def chain(n):
        root = {"tag": "n"}
        cur = root
        for _ in range(n - 1):
            nxt = {"tag": "n"}
            cur["children"] = [nxt]
            cur = nxt
        return root

    assert audit(chain(3), {"max_depth": 3}) == []
    assert audit(chain(4), {"max_depth": 3}) == ["too-deep"]
