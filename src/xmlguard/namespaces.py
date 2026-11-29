"""Namespace qualification and policy audit for parsed element trees."""

from __future__ import annotations

import re
from collections.abc import Mapping

XML_NS = "http://www.w3.org/XML/1998/namespace"
DEFAULT_URL_PREFIXES = ("#", "https://", "mailto:")
DEFAULT_DEPTH = 6
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


class _XmlError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _split(name):
    if not isinstance(name, str):
        raise _XmlError("bad-name", "a qualified name must be text")
    parts = name.split(":")
    if len(parts) == 1:
        prefix, local = "", parts[0]
    elif len(parts) == 2:
        prefix, local = parts[0], parts[1]
    else:
        raise _XmlError("bad-name", "a qualified name has too many colons")
    if not _NAME_RE.match(local) or (prefix and not _NAME_RE.match(prefix)):
        raise _XmlError("bad-name", "a qualified name holds a non-NCName part")
    return prefix, local


def _scope(node, inherited):
    declared = node.get("ns") or {}
    if not isinstance(declared, Mapping):
        raise _XmlError("bad-name", "namespace declarations must be a mapping")
    scope = inherited
    for prefix, uri in declared.items():
        if not isinstance(prefix, str) or (prefix and not _NAME_RE.match(prefix)):
            raise _XmlError("bad-name", "a namespace prefix is not an NCName")
        if not isinstance(uri, str):
            raise _XmlError("bad-name", "a namespace address must be text")
        if prefix == "xml":
            scope[prefix] = uri
            continue
        if uri == XML_NS:
            raise _XmlError("reserved-prefix", "the xml namespace cannot be rebound")
        if prefix == "" and uri == "":
            scope.pop("", None)
            continue
        if uri == "":
            raise _XmlError("bad-name", "a prefixed declaration needs a non-empty address")
        scope[prefix] = uri
    return scope


def _element_uri(prefix, scope):
    if prefix == "xml":
        return XML_NS
    if prefix == "":
        return None
    return scope.get(prefix)


def _attribute_uri(prefix, scope):
    if prefix == "xml":
        return XML_NS
    if prefix == "":
        return scope.get("")
    if prefix not in scope:
        raise _XmlError("unbound-prefix", "the prefix is not declared")
    return scope[prefix]


def _qualify_name(name, uri):
    return "{" + uri + "}" + name if uri else name


def _tag_of(node, scope):
    prefix, local = _split(node.get("tag"))
    if prefix == "xmlns":
        raise _XmlError("reserved-prefix", "an element cannot use the xmlns prefix")
    return _qualify_name(local, _element_uri(prefix, scope))


def _attrs_of(node, scope):
    raw = node.get("attrs") or {}
    if not isinstance(raw, Mapping):
        raise _XmlError("bad-name", "attributes must be a mapping")
    out = {}
    for name, value in raw.items():
        prefix, local = _split(name)
        if prefix == "xmlns":
            raise _XmlError("reserved-prefix", "declare namespaces in the ns field")
        if not isinstance(value, str):
            raise _XmlError("bad-value", "attribute values must be text")
        key = _qualify_name(local, _attribute_uri(prefix, scope))
        out[key] = value
    return out


def _children(node):
    children = node.get("children") or ()
    if not isinstance(children, (list, tuple)):
        raise _XmlError("bad-name", "children must be a sequence")
    return list(children)


def qualify(node):
    """Return the qualified element name and attribute table of one node."""
    if not isinstance(node, Mapping):
        raise ValueError("node must be a mapping")
    scope = _scope(node, {"xml": XML_NS})
    return {"tag": _tag_of(node, scope), "attrs": _attrs_of(node, scope)}


def walk(document):
    """Return qualified (tag, attrs) pairs in document order."""
    collected = []
    _walk(document, {"xml": XML_NS}, collected)
    return collected


def _walk(node, inherited, collected):
    scope = _scope(node, inherited)
    collected.append((_tag_of(node, scope), _attrs_of(node, scope)))
    for child in _children(node):
        _walk(child, scope, collected)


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


def _url_ok(value, prefixes):
    return any(value.startswith(prefix) for prefix in prefixes)


def audit(document, policy=None):
    """Return the sorted problem codes of a parsed element tree."""
    settings = _settings(policy)
    codes = set()
    _audit(document, {"xml": XML_NS}, settings, 1, codes)
    return sorted(codes)


def _audit(node, inherited, settings, depth, codes):
    if depth > settings["max_depth"] + 1:
        codes.add("too-deep")
        return
    if not isinstance(node, Mapping):
        codes.add("bad-name")
        return
    try:
        scope = _scope(node, inherited)
    except _XmlError as exc:
        codes.add(exc.code)
        scope = inherited
    try:
        tag = _tag_of(node, scope)
    except _XmlError as exc:
        codes.add(exc.code)
        tag = None
    try:
        attrs = _attrs_of(node, scope)
    except _XmlError as exc:
        codes.add(exc.code)
        attrs = {}
    if tag is not None and settings["elements"] is not None:
        if tag.rsplit("}", 1)[-1] not in settings["elements"]:
            codes.add("unexpected-element")
    for name, value in attrs.items():
        if settings["attributes"] is not None:
            if name not in settings["attributes"]:
                codes.add("unexpected-attribute")
        local = name.rsplit("}", 1)[-1]
        if local == "href" and not _url_ok(value, settings["url_prefixes"]):
            codes.add("bad-value")
    try:
        children = _children(node)
    except _XmlError as exc:
        codes.add(exc.code)
        children = []
    for child in children:
        _audit(child, scope, settings, depth + 1, codes)