#!/usr/bin/env python3
"""Static check of call arity for the desktop's own functions: module functions and self.method() calls inside a class must match the
definition (positional count, keyword names). Catches calls like debug(msg, file=sys.stderr) against def debug(msg), which turned every
error path into a TypeError and went unnoticed because it only runs when something fails."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def is_python_command(path):
    if not path.is_file():
        return False
    with open(path, errors='ignore') as handle:
        first = handle.readline()
    return first.startswith('#!') and 'python' in first


FILES = ([ROOT / 'desktop/config/hyprdesk/hyprdesk.py'] + sorted((ROOT / 'desktop/lib/windoesnot').glob('*.py'))
         + [p for p in sorted((ROOT / 'desktop/bin').iterdir()) if is_python_command(p)])


def problems(path):
    tree = ast.parse(path.read_text())
    module_functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    found = []

    def check(call, function, label, skip_self):
        args = function.args
        names = [a.arg for a in args.args][1 if skip_self else 0:]
        kwonly = [a.arg for a in args.kwonlyargs]
        required = len(names) - len(args.defaults)
        if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
            return
        positional = len(call.args)
        keywords = [k.arg for k in call.keywords]
        if positional > len(names) and not args.vararg:
            found.append(f'{path.name}:{call.lineno}: {label} gets {positional} positional arguments, takes {len(names)}')
        for keyword in keywords:
            if keyword not in names and keyword not in kwonly and not args.kwarg:
                found.append(f'{path.name}:{call.lineno}: {label} has no parameter {keyword!r}')
        missing = [n for n in names[positional:required] if n not in keywords]
        if missing:
            found.append(f'{path.name}:{call.lineno}: {label} lacks {missing}')

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in module_functions:
            check(node, module_functions[node.func.id], node.func.id + '()', False)
    for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
        methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)
                   and not any(isinstance(d, (ast.Name, ast.Attribute)) and getattr(d, 'id', getattr(d, 'attr', '')) in ('staticmethod', 'classmethod', 'property') for d in n.decorator_list)}
        for node in ast.walk(cls):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == 'self' and node.func.attr in methods):
                check(node, methods[node.func.attr], f'{cls.name}.{node.func.attr}()', True)
    return found


issues = [line for path in FILES for line in problems(path)]
if issues:
    print('\n'.join(issues))
    sys.exit(1)
print('PASS: calls to the desktop\'s own functions and methods match their definitions')
