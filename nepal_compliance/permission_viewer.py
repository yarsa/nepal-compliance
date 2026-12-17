import importlib
import inspect
import re
from pathlib import Path

import frappe
from frappe.core.doctype.custom_role.custom_role import get_custom_allowed_roles
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.permissions import _pop_debug_log, get_allowed_docs_for_doctype, get_role_permissions, has_permission, rights
from frappe.utils import strip_html

APP = "nepal_compliance"
CHECK_PATTERNS = {
    "only_for": re.compile(r"only_for\(\s*([^)]*)\)"),
    "document check": re.compile(r"\.check_permission\(|has_permission\("),
    "permission error": re.compile(r"PermissionError"),
    "get_list": re.compile(r"get_list\("),
}


def check_access():
    frappe.only_for("System Manager")


@frappe.whitelist()
def get_permission_map() -> dict:
    check_access()
    modules = frappe.get_module_list(APP)
    doctypes = [doctype_access(d) for d in frappe.get_all(
        "DocType",
        filters={"module": ["in", modules]},
        fields=["name", "istable", "issingle", "is_submittable"],
        order_by="name asc",
    )]
    roles = {p["role"] for d in doctypes for p in d["perms"]}
    sections = {key: role_items(doctype, modules) for key, doctype in (
        ("reports", "Report"), ("pages", "Page"), ("workspaces", "Workspace"), ("charts", "Dashboard Chart")
    )}
    for items in sections.values():
        roles.update(r for item in items for r in item["roles"])
    extended = extended_doctypes(modules)
    roles.update(p["role"] for d in extended for p in d["perms"])
    return {
        "doctypes": doctypes,
        "extended": extended,
        **sections,
        "methods": whitelisted_methods(),
        "shares": shares([d["name"] for d in doctypes] + [d["name"] for d in extended]),
        "roles": role_holders(roles),
        "site": site_settings(),
        "app_tile": [p["role"] for p in doctypes_by_name(doctypes, APP_TILE_DOCTYPE)["perms"] if "read" in p["rights"] and not p["permlevel"]],
        "user_permissions": frappe.get_all(
            "User Permission",
            fields=["user", "allow", "for_value", "applicable_for", "apply_to_all_doctypes", "is_default"],
            order_by="user asc, allow asc",
        ),
    }


APP_TILE_DOCTYPE = "Nepal Compliance Settings"


def doctypes_by_name(doctypes, name):
    return next((d for d in doctypes if d["name"] == name), {"perms": []})


def site_settings():
    # both change what Frappe's own check decides for every doctype
    return {
        "strict_user_permissions": frappe.get_system_settings("apply_strict_user_permissions"),
        "sharing_disabled": frappe.get_system_settings("disable_document_sharing"),
    }


def code_hooks(doctype):
    # these can only take away access that roles give
    hooks = {key: frappe.get_hooks(key, {}) for key in ("has_permission", "permission_query_conditions")}
    found = [
        {"kind": kind, "method": method}
        for key, kind in (("has_permission", "record"), ("permission_query_conditions", "list"))
        for method in hooks[key].get(doctype, []) + hooks[key].get("*", [])
    ]
    found += [
        {"kind": "list", "method": f"Server Script: {name}"}
        for name in frappe.get_all(
            "Server Script",
            filters={"script_type": "Permission Query", "reference_doctype": doctype, "disabled": 0},
            pluck="name",
        )
    ]
    return found


def perm_rows(meta):
    return [
        {
            "role": p.role,
            "permlevel": p.permlevel,
            "if_owner": p.if_owner,
            "rights": [r for r in rights if p.get(r)],
        }
        for p in meta.permissions
        if any(p.get(r) for r in rights)
    ]


def doctype_access(d):
    meta = frappe.get_meta(d.name)
    return {
        "name": d.name,
        "kind": "Child table" if d.istable else "Single" if d.issingle else "Submittable" if d.is_submittable else "",
        "customized": bool(frappe.db.exists("Custom DocPerm", {"parent": d.name})),
        # a child table has no access of its own; its parent's applies
        "perms": [] if d.istable else perm_rows(meta),
        "hooks": code_hooks(d.name),
        "restricted_by": sorted(
            {f.options for f in meta.get_link_fields() if not f.ignore_user_permissions and f.options}
        ),
        "levels": [
            {"fieldname": f.fieldname, "label": f.label, "permlevel": f.permlevel}
            for f in meta.fields
            if f.permlevel
        ],
    }


def extended_doctypes(modules):
    fields = frappe.get_all(
        "Custom Field",
        filters={"module": ["in", modules]},
        fields=["dt", "fieldname", "label", "permlevel"],
        order_by="dt asc, idx asc",
    )
    by_doctype = {}
    for f in fields:
        by_doctype.setdefault(f.dt, []).append(f)
    return [
        {
            "name": dt,
            "fields": len(rows),
            "levels": [{"fieldname": f.fieldname, "label": f.label, "permlevel": f.permlevel} for f in rows if f.permlevel],
            "perms": perm_rows(frappe.get_meta(dt)),
            "hooks": code_hooks(dt),
        }
        for dt, rows in by_doctype.items()
        if frappe.db.exists("DocType", dt)
    ]


def role_items(doctype, modules):
    fields = ["name"] + [f for f in ("report_type", "ref_doctype", "disabled", "is_hidden", "public", "for_user") if frappe.get_meta(doctype).has_field(f)]
    items = frappe.get_all(doctype, filters={"module": ["in", modules]}, fields=fields, order_by="name asc")
    roles = frappe.get_all(
        "Has Role",
        filters={"parenttype": doctype, "parent": ["in", [i.name for i in items] or [""]]},
        fields=["parent", "role"],
    )
    for item in items:
        item["roles"] = sorted(r.role for r in roles if r.parent == item.name)
        # Custom Role replaces a report's roles and adds to a page's, as Frappe's is_permitted does
        if doctype in ("Report", "Page") and (custom := get_custom_allowed_roles(doctype.lower(), item.name)):
            item["roles"] = sorted(set(custom) | (set(item["roles"]) if doctype == "Page" else set()))
    return items


def workspace_open(workspace, user, roles):
    # same rule as Frappe's Workspace has_permission: private pages are for their owner
    return workspace.public or not workspace.for_user or workspace.for_user == user or "Workspace Manager" in roles


def whitelisted_methods():
    # walk files, not packages: folders such as setup/ and api/ have no __init__.py
    root = Path(importlib.import_module(APP).__file__).parent
    for file in root.rglob("*.py"):
        parts = file.relative_to(root).with_suffix("").parts
        name = ".".join((APP, *parts)).removesuffix(".__init__")
        if ".test" in name or ".patches" in name or any(p.startswith(".") for p in parts):
            continue
        try:
            importlib.import_module(name)
        except Exception:
            continue
    methods = []
    for fn in frappe.whitelisted:
        path = f"{fn.__module__}.{fn.__qualname__}"
        if not path.startswith(f"{APP}."):
            continue
        methods.append(
            {
                "path": path,
                "guest": fn in frappe.guest_methods,
                "http": frappe.allowed_http_methods_for_whitelisted_func.get(fn) or ["GET", "POST", "PUT", "DELETE"],
                "checks": code_checks(fn),
            }
        )
    return sorted(methods, key=lambda m: m["path"])


def code_checks(fn):
    # the function's own code and the helpers it calls from the same module, one level deep
    fn = inspect.unwrap(fn)
    try:
        source = inspect.getsource(fn)
    except (OSError, TypeError):
        return []
    found = scan(source)
    module = inspect.getmodule(fn)
    for name in set(re.findall(r"\b(\w+)\(", source)):
        helper = getattr(module, name, None)
        if helper is fn or not inspect.isfunction(helper) or not helper.__module__.startswith(APP):
            continue
        try:
            found += [f"{check} (in {name})" for check in scan(inspect.getsource(helper))]
        except (OSError, TypeError):
            continue
    return sorted(set(found))


def scan(source):
    found = []
    for name, pattern in CHECK_PATTERNS.items():
        for match in pattern.finditer(source):
            found.append(f"only_for {match.group(1).strip()}" if name == "only_for" else name)
    return found


SHARE_FIELDS = ["user", "everyone", "share_doctype", "share_name", "read", "write", "submit", "share", "owner", "creation"]


def shares(doctypes, user=None):
    # a shared record is open to that user whatever their roles allow
    rows = frappe.get_all(
        "DocShare",
        filters={"share_doctype": ["in", doctypes or [""]]},
        or_filters={"user": user, "everyone": 1} if user else None,
        fields=SHARE_FIELDS,
        order_by="share_doctype asc, share_name asc",
    )
    # Frappe shares every user's own User record with them
    return [r for r in rows if not (r.share_doctype == "User" and r.share_name == r.user)]


def role_holders(roles):
    holders = frappe.get_all(
        "Has Role",
        filters={"parenttype": "User", "role": ["in", list(roles) or [""]]},
        fields=["parent", "role"],
    )
    users = {
        u.name: u
        for u in frappe.get_all(
            "User",
            filters={"name": ["in", list({h.parent for h in holders}) or [""]]},
            fields=["name", "full_name", "enabled", "user_type"],
        )
    }
    result = []
    for role in sorted(roles):
        members = [users[h.parent] for h in holders if h.role == role and h.parent in users]
        result.append({"role": role, "users": sorted(members, key=lambda u: u.name)})
    return result


def limited_to(doctype, user_perms):
    # the record itself, then its link fields and those of its child tables, as Frappe's has_user_permission checks
    if not user_perms:
        return []
    meta = frappe.get_meta(doctype)
    fields = {doctype: [frappe._("The record itself")]} if doctype in user_perms else {}
    for m in [meta] + [frappe.get_meta(t.options) for t in meta.get_table_fields()]:
        for f in m.get_link_fields():
            if f.options in user_perms and not f.ignore_user_permissions:
                label = frappe._(f.label or f.fieldname)
                fields.setdefault(f.options, []).append(label if m is meta else f"{frappe._(m.name)}: {label}")
    result = []
    for allow, labels in fields.items():
        if values := get_allowed_docs_for_doctype(user_perms[allow], doctype):
            result.append({"allow": allow, "values": sorted(values), "fields": labels})
    return result


@frappe.whitelist()
def get_user_access(user: str) -> dict:
    check_access()
    info = frappe.db.get_value("User", user, ["name", "full_name", "enabled", "user_type"], as_dict=True)
    if not info:
        frappe.throw(frappe._("User {0} not found.").format(user))
    roles = set(frappe.get_roles(user))
    modules = frappe.get_module_list(APP)
    blocked = set(frappe.get_all("Block Module", filters={"parent": user, "parenttype": "User"}, pluck="module"))
    user_perms = get_user_permissions(user)
    doctypes = []
    for name in frappe.get_all("DocType", filters={"module": ["in", modules], "istable": 0}, pluck="name", order_by="name asc"):
        # if_owner rights only show when is_owner is set; without it read looks unrestricted
        perms = get_role_permissions(frappe.get_meta(name), user=user, is_owner=True)
        owner_only = [r for r in rights if (perms.get("if_owner") or {}).get(r)]
        granted = [r for r in rights if perms.get(r) and r not in owner_only]
        doctypes.append({"name": name, "rights": granted, "owner_only": owner_only, "limited_to": limited_to(name, user_perms)})
    # reports, pages and workspaces open only in the desk, which website users and Guest can't reach
    desk = info.user_type == "System User"
    allowed = lambda items: [i.name for i in items if desk and (not i["roles"] or roles & set(i["roles"]))]
    reports = [
        r
        for r in role_items("Report", modules)
        if not r.disabled and (not r["roles"] or roles & set(r["roles"]))
        and (not r.ref_doctype or frappe.has_permission(r.ref_doctype, "report", user=user))
    ]
    return {
        "user": info,
        "roles": sorted(roles),
        # mirrors nepal_compliance.utils.check_app_permission, which only reads the session user
        "app_tile": desk and (user == "Administrator" or has_permission(APP_TILE_DOCTYPE, "read", user=user, raise_exception=False)),
        "blocked_modules": sorted(blocked & set(modules)),
        "doctypes": doctypes,
        "reports": [r.name for r in reports] if desk else [],
        "pages": allowed(role_items("Page", modules)),
        "workspaces": allowed([w for w in role_items("Workspace", modules) if workspace_open(w, user, roles)]),
        "shares": shares(
            frappe.get_all("DocType", filters={"module": ["in", modules]}, pluck="name")
            + [d["name"] for d in extended_doctypes(modules)],
            user=user,
        ),
        "user_permissions": frappe.get_all(
            "User Permission",
            filters={"user": user},
            fields=["allow", "for_value", "applicable_for", "apply_to_all_doctypes", "is_default"],
            order_by="allow asc",
        ),
    }


@frappe.whitelist()
def explain_access(ref_doctype: str, user: str, ptype: str = "read", docname: str | None = None) -> dict:
    check_access()
    if ptype not in rights:
        frappe.throw(frappe._("Unknown right {0}.").format(ptype))
    if not frappe.db.exists("User", user) or not frappe.db.exists("DocType", ref_doctype):
        frappe.throw(frappe._("User or doctype not found."))
    if frappe.get_meta(ref_doctype).issingle:
        docname = ref_doctype
    elif docname and not frappe.db.exists(ref_doctype, docname):
        frappe.throw(frappe._("{0} {1} not found.").format(ref_doctype, docname))
    _pop_debug_log()
    # debug=True is the point: it records Frappe's reasons, as Permission Inspector does
    # nosemgrep: frappe-semgrep-rules.rules.frappe-query-debug-statement
    allowed = has_permission(ref_doctype, ptype=ptype, doc=docname or None, user=user, raise_exception=False, debug=True)
    return {"allowed": bool(allowed), "steps": [strip_html(step) for step in _pop_debug_log()]}
