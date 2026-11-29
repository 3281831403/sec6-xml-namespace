"""Namespace qualification and policy audit for parsed element trees."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping

XML_NS = "http://www.w3.org/XML/1998/namespace"
DEFAULT_URL_PREFIXES = ("#", "https://", "mailto:")
DEFAULT_DEPTH = 6
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


class _XmlError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class _Errors:
    """Collect problem codes; raise immediately when a caller wants strictness."""

    def __init__(self, strict):
        self.strict = strict
        self.codes = set()

    def add(self, code, message=""):
        self.codes.add(code)
        if self.strict:
            raise _XmlError(code, message or code)


def _split(name):
    if not isinstance(name, str):
        raise _XmlError("bad-name", "a qualified name must be text")
    parts = name.split(":")
    if len(parts) == 1:
        prefix, local = "", parts[0]
    elif len(parts) == 2:
        prefix, local = parts[0], parts[1]
        if not prefix:
            raise _XmlError("bad-name", "a colon needs a non-empty prefix")
    else:
        raise _XmlError("bad-name", "a qualified name has too many colons")
    if not _NAME_RE.match(local) or (prefix and not _NAME_RE.match(prefix)):
        raise _XmlError("bad-name", "a qualified name holds a non-NCName part")
    return prefix, local


def _scope(node, inherited, errors):
    """Return a fresh scope for ``node``; declarations never leak to siblings."""
    declared = node.get("ns")
    if declared is None:
        return dict(inherited)
    if not isinstance(declared, Mapping):
        errors.add("bad-name", "namespace declarations must be a mapping")
        return dict(inherited)
    scope = dict(inherited)
    for prefix, uri in declared.items():
        try:
            if not isinstance(prefix, str):
                raise _XmlError("bad-name", "a namespace prefix must be text")
            if prefix and not _NAME_RE.match(prefix):
                raise _XmlError("bad-name", "a namespace prefix is not an NCName")
            if not isinstance(uri, str):
                raise _XmlError("bad-name", "a namespace address must be text")
            if prefix == "xmlns":
                raise _XmlError("reserved-prefix", "the xmlns prefix is reserved")
            if prefix == "xml":
                if uri != XML_NS:
                    raise _XmlError("reserved-prefix", "the xml binding cannot change")
                continue
            if uri == XML_NS:
                raise _XmlError("reserved-prefix", "the xml namespace cannot be rebound")
            if uri == "":
                if prefix == "":
                    scope.pop("", None)
                else:
                    raise _XmlError(
                        "bad-name", "a prefixed declaration needs a non-empty address"
                    )
            else:
                scope[prefix] = uri
        except _XmlError as exc:
            errors.add(exc.code, str(exc))
    return scope


def _element_uri(prefix, scope):
    if prefix == "xml":
        return XML_NS
    if prefix == "":
        return scope.get("")
    if prefix not in scope:
        raise _XmlError("unbound-prefix", "the prefix is not declared")
    return scope[prefix]


def _attribute_uri(prefix, scope):
    # The default namespace never applies to attributes.
    if prefix == "":
        return None
    if prefix == "xml":
        return XML_NS
    if prefix not in scope:
        raise _XmlError("unbound-prefix", "the prefix is not declared")
    return scope[prefix]


def _qualify_name(name, uri):
    return "{" + uri + "}" + name if uri else name


def _reserved(prefix, local):
    return prefix == "xmlns" or (prefix == "" and local == "xmlns")


def _tag_of(node, scope, errors):
    try:
        prefix, local = _split(node.get("tag"))
        if _reserved(prefix, local):
            raise _XmlError("reserved-prefix", "the xmlns name is reserved")
        return _qualify_name(local, _element_uri(prefix, scope))
    except _XmlError as exc:
        errors.add(exc.code, str(exc))
        return None


def _collect_attrs(node, scope, errors):
    raw = node.get("attrs")
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        errors.add("bad-name", "attributes must be a mapping")
        return {}
    out = {}
    for name, value in raw.items():
        try:
            prefix, local = _split(name)
            if _reserved(prefix, local):
                raise _XmlError("reserved-prefix", "the xmlns name is reserved")
            if not isinstance(value, str):
                raise _XmlError("bad-value", "attribute values must be text")
            key = _qualify_name(local, _attribute_uri(prefix, scope))
            if key in out:
                raise _XmlError(
                    "duplicate-attribute",
                    "two attributes expand to the same qualified name",
                )
            out[key] = value
        except _XmlError as exc:
            errors.add(exc.code, str(exc))
    return out


def _children(node, errors):
    children = node.get("children")
    if children is None:
        return []
    if not isinstance(children, (list, tuple)):
        errors.add("bad-name", "children must be a sequence")
        return []
    return list(children)


def qualify(node):
    """Return the qualified element name and attribute table of one node."""
    if not isinstance(node, Mapping):
        raise ValueError("node must be a mapping")
    errors = _Errors(strict=True)
    scope = _scope(node, {"xml": XML_NS}, errors)
    tag = _tag_of(node, scope, errors)
    return {"tag": tag, "attrs": _collect_attrs(node, scope, errors)}


def walk(document):
    """Return qualified (tag, attrs) pairs in document order."""
    errors = _Errors(strict=True)
    if not isinstance(document, Mapping):
        errors.add("bad-name", "a node must be a mapping")
    collected = []
    stack = [(document, {"xml": XML_NS})]
    while stack:
        node, inherited = stack.pop()
        if not isinstance(node, Mapping):
            errors.add("bad-name", "a node must be a mapping")
            continue
        scope = _scope(node, inherited, errors)
        tag = _tag_of(node, scope, errors)
        attrs = _collect_attrs(node, scope, errors)
        collected.append((tag, attrs))
        # Reversed so the stack pops children left to right.
        for child in reversed(_children(node, errors)):
            stack.append((child, scope))
    return collected


def _settings(policy):
    if policy is None:
        policy = {}
    if not isinstance(policy, Mapping):
        raise ValueError("policy must be a mapping")
    depth = policy.get("max_depth", DEFAULT_DEPTH)
    if not isinstance(depth, int) or isinstance(depth, bool) or depth < 1:
        raise ValueError("max_depth must be a positive integer")
    elements = policy.get("elements")
    attributes = policy.get("attributes")
    prefixes = policy.get("url_prefixes", DEFAULT_URL_PREFIXES)
    if elements is not None:
        elements = frozenset(elements)
    if attributes is not None:
        attributes = frozenset(attributes)
    if not isinstance(prefixes, (list, tuple)):
        raise ValueError("url_prefixes must be a sequence")
    return {
        "max_depth": depth,
        "elements": elements,
        "attributes": attributes,
        "url_prefixes": tuple(prefixes),
    }


def _has_control(value):
    return any(unicodedata.category(ch) == "Cc" for ch in value)


def _url_ok(value, prefixes):
    if _has_control(value):
        return False
    value = value.strip()
    return any(value.startswith(prefix) for prefix in prefixes)


def audit(document, policy=None):
    """Return the sorted problem codes of a parsed element tree.

    Problem codes are de-duplicated and sorted; the audit never raises for
    problems found in the tree itself.
    """
    settings = _settings(policy)
    errors = _Errors(strict=False)
    stack = [(document, {"xml": XML_NS}, 1)]
    while stack:
        node, inherited, depth = stack.pop()
        if not isinstance(node, Mapping):
            errors.add("bad-name", "a node must be a mapping")
            continue
        if depth > settings["max_depth"]:
            errors.add("too-deep", "the tree nests deeper than the policy allows")
            continue
        scope = _scope(node, inherited, errors)
        tag = _tag_of(node, scope, errors)
        attrs = _collect_attrs(node, scope, errors)
        if tag is not None and settings["elements"] is not None:
            # Compared as a whole qualified name, never by local name alone.
            if tag not in settings["elements"]:
                errors.add("unexpected-element", "element is not allowed")
        for name, value in attrs.items():
            if settings["attributes"] is not None:
                if name not in settings["attributes"]:
                    errors.add("unexpected-attribute", "attribute is not allowed")
            if name.rsplit("}", 1)[-1] == "href":
                if not _url_ok(value, settings["url_prefixes"]):
                    errors.add("bad-value", "href value is not acceptable")
        for child in reversed(_children(node, errors)):
            stack.append((child, scope, depth + 1))
    return sorted(errors.codes)
