"""Safe expression evaluator using Python AST.
Replaces exec()/eval() with a restricted evaluator that only allows
arithmetic, comparison, boolean ops, and column references.
"""
import ast
import operator


class SafeExpressionError(Exception):
    """Raised when an expression is invalid or uses forbidden operations."""


_ALLOWED_NODES = {
    ast.Expression, ast.Expr, ast.Module,
    ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
    ast.USub, ast.UAdd, ast.Not,
    ast.And, ast.Or,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
    ast.In, ast.NotIn, ast.Is, ast.IsNot,
    ast.Name, ast.Constant, ast.Load,
    ast.List, ast.Tuple, ast.Dict, ast.Set,
    ast.Num, ast.Str, ast.NameConstant,  # Python < 3.8 compat
}

_BIN_OP = {
    ast.Add: operator.add, ast.Sub: operator.sub,
    ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OP = {
    ast.USub: operator.neg, ast.UAdd: operator.pos,
    ast.Not: operator.not_,
}

_CMP_OP = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne,
    ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}


def safe_eval(expression: str, context: dict) -> bool:
    """Evaluate a restricted expression string safely.
    
    Args:
        expression: Python expression string (e.g. "margin >= -0.10 and margin <= 0.90")
        context: Dict of variable names to values (column data)
    
    Returns:
        Boolean result of the expression
        
    Raises:
        SafeExpressionError: If the expression uses forbidden constructs
    """
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as e:
        raise SafeExpressionError(f"Syntax error in expression '{expression}': {e}")

    # Validate all nodes are allowed
    for node in ast.walk(tree):
        node_type = type(node)
        if node_type not in _ALLOWED_NODES:
            raise SafeExpressionError(
                f"Forbidden construct '{node_type.__name__}' in expression '{expression}'"
            )
        if isinstance(node, ast.Name):
            if node.id not in context and node.id not in ("True", "False", "None"):
                raise SafeExpressionError(
                    f"Unknown variable '{node.id}' in expression '{expression}'"
                )

    # Evaluate safely using the restricted evaluator
    try:
        result = _eval_node(tree.body, context)
        return bool(result)
    except Exception as e:
        raise SafeExpressionError(f"Evaluation error in expression '{expression}': {e}")


def _eval_node(node, context):
    """Recursively evaluate an AST node with the restricted operator set."""
    if isinstance(node, ast.Constant):
        return node.value
    elif isinstance(node, ast.Name):
        if node.id == "True":
            return True
        if node.id == "False":
            return False
        if node.id == "None":
            return None
        return context[node.id]
    elif isinstance(node, ast.BinOp):
        op_func = _BIN_OP.get(type(node.op))
        if op_func is None:
            raise SafeExpressionError(f"Unsupported binary operator: {type(node.op).__name__}")
        return op_func(_eval_node(node.left, context), _eval_node(node.right, context))
    elif isinstance(node, ast.UnaryOp):
        op_func = _UNARY_OP.get(type(node.op))
        if op_func is None:
            raise SafeExpressionError(f"Unsupported unary operator: {type(node.op).__name__}")
        return op_func(_eval_node(node.operand, context))
    elif isinstance(node, ast.BoolOp):
        values = [_eval_node(v, context) for v in node.values]
        if isinstance(node.op, ast.And):
            return all(values)
        elif isinstance(node.op, ast.Or):
            return any(values)
    elif isinstance(node, ast.Compare):
        left = _eval_node(node.left, context)
        for op, comparator in zip(node.ops, node.comparators):
            op_func = _CMP_OP.get(type(op))
            if op_func is None:
                raise SafeExpressionError(f"Unsupported comparison operator: {type(op).__name__}")
            right = _eval_node(comparator, context)
            if not op_func(left, right):
                return False
            left = right
        return True
    elif isinstance(node, ast.List):
        return [_eval_node(el, context) for el in node.elts]
    elif isinstance(node, ast.Tuple):
        return tuple(_eval_node(el, context) for el in node.elts)
    elif isinstance(node, ast.Dict):
        return {_eval_node(k, context): _eval_node(v, context) for k, v in zip(node.keys, node.elts)}

    raise SafeExpressionError(f"Unsupported node type: {type(node).__name__}")
