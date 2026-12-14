"""Every setup screen and menu option has its async_step_ method.

Newer Home Assistant versions refuse a form or menu whose step_id has no async_step_<id>
("Handler ... doesn't support step next"); older ones allowed it. Run: python dev/test_flow_steps.py
"""
import ast, pathlib

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "config_flow.py").exists() else _here / "custom_components" / "iptv_manager"
CONST = {}
for node in ast.parse((PKG / "const.py").read_text()).body:
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
        for target in node.targets:
            if isinstance(target, ast.Name):
                CONST[target.id] = node.value.value

ok = 0
for path in sorted(PKG.glob("*.py")):
    tree = ast.parse(path.read_text())
    classes = {c.name: c for c in tree.body if isinstance(c, ast.ClassDef)}

    def methods(cls):
        own = {f.name for f in cls.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for base in cls.bases:
            if isinstance(base, ast.Name) and base.id in classes:
                own |= methods(classes[base.id])
        return own

    def value(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return CONST.get(node.id)
        return None

    for cls in classes.values():
        have = methods(cls)
        # A helper that takes the step id as an argument (the limit form): check what its callers pass.
        funcs = {f.name: f for f in ast.walk(cls) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
        def passed(func, param):
            args = [a.arg for a in funcs[func].args.args][1:]
            index = args.index(param)
            return [value(c.args[index]) for c in ast.walk(cls)
                    if isinstance(c, ast.Call) and getattr(c.func, "attr", "") == func and len(c.args) > index]
        owner = {id(n): f.name for f in funcs.values() for n in ast.walk(f)}
        for call in ast.walk(cls):
            if not (isinstance(call, ast.Call) and getattr(call.func, "attr", "") in ("async_show_form", "async_show_menu")):
                continue
            for kw in call.keywords:
                steps = []
                if kw.arg == "step_id":
                    steps = ([value(kw.value.body), value(kw.value.orelse)] if isinstance(kw.value, ast.IfExp)
                             else [value(kw.value)])
                    if steps == [None] and isinstance(kw.value, ast.Name):
                        steps = passed(owner[id(call)], kw.value.id)
                        assert steps, f"{path.name}:{call.lineno} no callers pass {kw.value.id}"
                elif kw.arg == "menu_options" and isinstance(kw.value, (ast.List, ast.Tuple)):
                    steps = [value(e) for e in kw.value.elts]
                for step in steps:
                    assert step is not None, f"{path.name}:{call.lineno} step id not a literal or const: add it to this test"
                    assert f"async_step_{step}" in have, f"{path.name}:{call.lineno} {cls.name} shows step {step!r} without async_step_{step}"
                    ok += 1
print(f"flow steps: {ok} checks passed")
