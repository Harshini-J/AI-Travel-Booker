"""A deliberately small Python-data interpreter, run in an isolated subprocess.

No exec/eval, imports, arbitrary attributes, functions, files or sockets are
available to the submitted program. The only external operation is call(name,args),
an RPC to the parent registry. This is a Python subset, not unrestricted Python.
"""
import ast
import json
import operator
import resource
import sys

resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
# Darwin rejects RLIMIT_AS changes. The interpreter also bounds every
# sequence growth operation, so the portable language boundary is authoritative.
if sys.platform != "darwin":
    resource.setrlimit(resource.RLIMIT_AS, (256*1024*1024, 256*1024*1024))


def emit(value):
    data = json.dumps(value)
    if len(data) > 1000000:
        raise ValueError("output exceeds limit")
    print(data, flush=True)


class BreakLoop(Exception):
    pass


class Interpreter:
    def __init__(self):
        self.env = {}
        self.steps = 0
        self.output = None

    def tick(self):
        self.steps += 1
        if self.steps > 50000:
            raise ValueError("program step limit reached")

    def expr(self, node):
        self.tick()
        if isinstance(node, ast.Constant): return node.value
        if isinstance(node, ast.Name): return self.env[node.id]
        if isinstance(node, (ast.List, ast.Tuple)): return [self.expr(x) for x in node.elts]
        if isinstance(node, ast.Dict): return {self.expr(k): self.expr(v) for k,v in zip(node.keys,node.values)}
        if isinstance(node, ast.Subscript): return self.expr(node.value)[self.expr(node.slice)]
        if isinstance(node, ast.Slice): return slice(self.expr(node.lower) if node.lower else None, self.expr(node.upper) if node.upper else None)
        if isinstance(node, ast.UnaryOp):
            value=self.expr(node.operand)
            if isinstance(node.op,ast.Not): return not value
            if isinstance(node.op,ast.USub): return -value
        if isinstance(node, ast.BoolOp):
            values = node.values
            value = self.expr(values[0])
            for part in values[1:]:
                if isinstance(node.op,ast.And) and not value: return value
                if isinstance(node.op,ast.Or) and value: return value
                value=self.expr(part)
            return value
        if isinstance(node, ast.BinOp):
            operations={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,ast.Mod:operator.mod}
            left, right = self.expr(node.left), self.expr(node.right)
            if isinstance(node.op, ast.Mult):
                seq, count = (left, right) if isinstance(left, (str, list)) else (right, left)
                if isinstance(seq, (str, list)) and isinstance(count, int) and len(seq)*max(count,0)>100000:
                    raise ValueError("sequence limit reached")
            if isinstance(node.op, ast.Add) and isinstance(left, (str,list)) and len(left)+len(right)>100000:
                raise ValueError("sequence limit reached")
            value = operations[type(node.op)](left, right)
            if isinstance(value,int) and value.bit_length()>4096:
                raise ValueError("integer limit reached")
            return value
        if isinstance(node, ast.Compare):
            operations={ast.Eq:operator.eq,ast.NotEq:operator.ne,ast.Lt:operator.lt,ast.LtE:operator.le,
                        ast.Gt:operator.gt,ast.GtE:operator.ge,ast.In:lambda a,b:a in b,ast.NotIn:lambda a,b:a not in b,
                        ast.Is:operator.is_,ast.IsNot:operator.is_not}
            left=self.expr(node.left)
            for op,right_node in zip(node.ops,node.comparators):
                right=self.expr(right_node)
                if not operations[type(op)](left,right): return False
                left=right
            return True
        if isinstance(node, ast.Call):
            args=[self.expr(x) for x in node.args]
            kwargs={x.arg:self.expr(x.value) for x in node.keywords}
            if isinstance(node.func,ast.Name):
                name=node.func.id
                if name=="call":
                    if kwargs or len(args)!=2 or not isinstance(args[0],str) or not isinstance(args[1],dict):
                        raise ValueError("call takes a tool name and argument dict")
                    emit({"type":"call","name":args[0],"arguments":args[1]})
                    answer=json.loads(sys.stdin.readline())
                    if "error" in answer: raise ValueError(str(answer["error"]))
                    return answer["result"]
                if name=="print":
                    self.output=args[0] if len(args)==1 else args
                    return None
                builtins={"len":len,"sorted":sorted,"sum":sum,"min":min,"max":max,"str":str,"int":int,"float":float,"list":list}
                if name in builtins: return builtins[name](*args,**kwargs)
                if name=="range":
                    value=range(*args)
                    if len(value)>10000: raise ValueError("range exceeds limit")
                    return value
            if isinstance(node.func,ast.Attribute):
                obj=self.expr(node.func.value)
                name=node.func.attr
                if isinstance(obj,dict) and name=="get": return obj.get(*args,**kwargs)
                if isinstance(obj,list) and name in {"append","extend"}:
                    extra = 1 if name == "append" else len(args[0])
                    if len(obj)+extra>100000: raise ValueError("sequence limit reached")
                    if name == "append" and isinstance(args[0], (list,dict)):
                        # Deep-copy through JSON forbids cycles/shared exponential graphs.
                        args = [json.loads(json.dumps(args[0]))]
                    return getattr(obj,name)(*args,**kwargs)
                if isinstance(obj,str) and name in {"startswith","endswith","lower","upper","split","join"}: return getattr(obj,name)(*args,**kwargs)
            raise ValueError("function is not available")
        raise ValueError("unsupported expression: "+type(node).__name__)

    def assign(self,node,value):
        if isinstance(node,ast.Name): self.env[node.id]=value
        else: raise ValueError("only named variables can be assigned")

    def block(self,nodes):
        for node in nodes:
            self.tick()
            if isinstance(node,ast.Assign):
                value=self.expr(node.value)
                for target in node.targets: self.assign(target,value)
            elif isinstance(node,ast.AugAssign):
                self.assign(node.target,self.expr(ast.BinOp(left=node.target,op=node.op,right=node.value)))
            elif isinstance(node,ast.Expr): self.expr(node.value)
            elif isinstance(node,ast.If): self.block(node.body if self.expr(node.test) else node.orelse)
            elif isinstance(node,ast.For):
                for value in self.expr(node.iter):
                    self.assign(node.target,value)
                    try: self.block(node.body)
                    except BreakLoop: break
            elif isinstance(node,ast.While):
                while self.expr(node.test):
                    try: self.block(node.body)
                    except BreakLoop: break
            elif isinstance(node,ast.Break): raise BreakLoop()
            else: raise ValueError("unsupported statement: "+type(node).__name__)


try:
    request=json.loads(sys.stdin.readline())
    tree=ast.parse(request["program"])
    allowed=(ast.Module,ast.Assign,ast.AugAssign,ast.Expr,ast.If,ast.For,ast.While,ast.Break,
             ast.Name,ast.Load,ast.Store,ast.Constant,ast.List,ast.Tuple,ast.Dict,ast.Subscript,ast.Slice,
             ast.UnaryOp,ast.Not,ast.USub,ast.BoolOp,ast.And,ast.Or,ast.BinOp,ast.Add,ast.Sub,ast.Mult,ast.Div,ast.Mod,
             ast.Compare,ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE,ast.In,ast.NotIn,ast.Is,ast.IsNot,
             ast.Call,ast.Attribute,ast.keyword)
    for node in ast.walk(tree):
        if not isinstance(node,allowed): raise ValueError("operation not permitted: "+type(node).__name__)
        if isinstance(node,ast.Name) and node.id.startswith("_"): raise ValueError("private names are unavailable")
        if isinstance(node,ast.Attribute) and node.attr not in {"get","append","extend","startswith","endswith","lower","upper","split","join"}:
            raise ValueError("attribute is unavailable")
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id not in {"call","print","len","sorted","sum","min","max","str","int","float","list","range"}:
            raise ValueError("function is unavailable")
    interpreter=Interpreter()
    interpreter.block(tree.body)
    emit({"type":"result","value":interpreter.output if interpreter.output is not None else interpreter.env.get("result")})
except Exception as exc:
    emit({"type":"error","message":str(exc)[:600]})
