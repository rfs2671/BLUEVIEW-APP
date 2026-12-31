"""TAKEOFF & MODEL IS FOR ADMINS AND SITE MANAGERS / PMs, NEVER A SUPER OR A CP.

Roy, 2026-12-14: "all those pages are for admins only {and admin permission
account like pm and sm, not super cp etc}". The Site Manager and the PM are one
role here (ROLE_PM). So every read route the screen uses, and the height a
person confirms, carries get_project_admin_user (admin, owner, pm) AND
require_project_access, which scopes a PM on "Assigned jobs only" to his own
projects. The superintendent and the CP never pass.

Starting a plan reading is NOT in this list: its route keeps get_admin_user
(admin and a "Same as admin" PM), because a pass is heavy work on the server.

Read from the source (the route table) and from the gate itself, so a route that
quietly moves back to another gate, or a gate that starts admitting a super,
fails here.
"""
import ast
import asyncio
import os
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://example.test")

import server  # noqa: E402
from fastapi import HTTPException  # noqa: E402

PATHS = {
    ("get", "/projects/{project_id}/takeoff.xlsx"),
    ("get", "/projects/{project_id}/takeoff.pdf"),
    ("get", "/projects/{project_id}/takeoff-summary"),
    ("get", "/projects/{project_id}/takeoff-list"),
    ("get", "/projects/{project_id}/plan-model3d"),
    ("get", "/projects/{project_id}/plan-model3d/{track}.glb"),
    ("get", "/projects/{project_id}/plan-model3d/floor/{page_id}.webp"),
    ("get", "/projects/{project_id}/plan-settings"),
    ("put", "/projects/{project_id}/plan-settings"),
    ("get", "/projects/{project_id}/plan-clash"),
    ("get", "/projects/{project_id}/plan-clash.xlsx"),
    ("post", "/projects/{project_id}/plan-clash/answers"),
    ("get", "/projects/{project_id}/plan-glyphs/status"),
    ("get", "/projects/{project_id}/sleeve-drawings"),
    ("put", "/projects/{project_id}/sleeve-drawings/ask"),
    ("put", "/projects/{project_id}/sleeve-drawings/rule"),
    ("put", "/projects/{project_id}/sleeve-drawings/spread"),
    ("put", "/projects/{project_id}/sleeve-drawings/{floor}/answer"),
    ("get", "/projects/{project_id}/sleeve-drawings/{floor}/place-map"),
    ("post", "/projects/{project_id}/sleeve-drawings/{floor}/risers/{riser_id}"),
    ("put", "/projects/{project_id}/sleeve-drawings/{floor}/risers/{riser_id}"),
    ("delete", "/projects/{project_id}/sleeve-drawings/{floor}/risers/{riser_id}"),
    ("get", "/projects/{project_id}/sleeve-drawings/all/sheets.pdf"),
    ("get", "/projects/{project_id}/sleeve-drawings/all/schedule.xlsx"),
    ("get", "/projects/{project_id}/sleeve-drawings/{floor}"),
    ("get", "/projects/{project_id}/sleeve-drawings/{floor}/picture"),
    ("get", "/projects/{project_id}/sleeve-drawings/{floor}/sheet.pdf"),
    ("get", "/projects/{project_id}/sleeve-drawings/{floor}/schedule.xlsx"),
    ("get", "/projects/{project_id}/sleeve-drawings/{floor}/drawing.dxf"),
}


def _routes():
    tree = ast.parse((BACKEND / "server.py").read_text(encoding="utf-8"))
    out = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.AsyncFunctionDef):
            continue
        for d in node.decorator_list:
            if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                    and d.func.attr in ("get", "put", "post", "delete") and d.args
                    and isinstance(d.args[0], ast.Constant)):
                deps = ast.unparse(d)
                params = ast.unparse(node.args)
                out[(d.func.attr, d.args[0].value)] = (node.name, deps, params)
    return out


class TheRoutesCarryTheSiteManagerGate(unittest.TestCase):
    def test_every_plan_tools_route_admits_admin_and_pm_scoped_to_the_project(self):
        routes = _routes()
        for key in sorted(PATHS):
            self.assertIn(key, routes, key)
            name, deps, params = routes[key]
            with self.subTest(route=key):
                self.assertIn("Depends(get_project_admin_user)", params, name)
                self.assertNotIn("Depends(get_admin_user)", params, name)
                self.assertIn("require_project_access", deps, name)
                self.assertIn("require_approved", deps, name)


class TheGateAdmitsTheRightRoles(unittest.TestCase):
    def _admits(self, user):
        try:
            asyncio.run(server.get_project_admin_user(user))
            return True
        except HTTPException as e:
            self.assertEqual(e.status_code, 403)
            return False

    def test_admin_and_site_manager_in_super_and_cp_out(self):
        self.assertTrue(self._admits({"role": "admin"}))
        self.assertTrue(self._admits({"role": server.ROLE_PM}))
        self.assertTrue(self._admits({"role": server.ROLE_PM, "pm_access": "assigned"}))
        self.assertFalse(self._admits({"role": server.ROLE_SUPERINTENDENT}))
        self.assertFalse(self._admits({"role": "cp"}))
        self.assertFalse(self._admits({"role": "worker"}))


if __name__ == "__main__":
    unittest.main()
