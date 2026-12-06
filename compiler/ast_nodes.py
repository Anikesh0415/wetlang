"""
WetLang Compiler - Typed Abstract Syntax Tree (AST) Hierarchy
Hand-crafted from first principles. Complete visitor pattern interfaces.
"""

import itertools
from dataclasses import dataclass, field
from typing import List, Optional, Any, Dict, Union
from compiler.token import Dimension


_NODE_ID_COUNTER = itertools.count(1)


def _alloc_node_id() -> int:
    return next(_NODE_ID_COUNTER)


@dataclass
class SourceSpan:
    """Source location span for precise diagnostics and debug tables."""
    file: str = "<stdin>"
    start_line: int = 0
    start_col: int = 0
    end_line: int = 0
    end_col: int = 0


@dataclass
class ASTNode:
    """Base class for all Abstract Syntax Tree nodes."""
    line: int = 0
    column: int = 0
    span: Optional[SourceSpan] = field(default=None, compare=False)
    node_id: int = field(default_factory=_alloc_node_id, compare=False)

    def __post_init__(self) -> None:
        if self.span is None and (self.line or self.column):
            self.span = SourceSpan(
                file="<stdin>",
                start_line=self.line,
                start_col=self.column,
                end_line=self.line,
                end_col=self.column,
            )
        elif self.span is not None and not self.line and not self.column:
            self.line = self.span.start_line
            self.column = self.span.start_col

    def accept(self, visitor: "ASTVisitor") -> Any:
        method_name = f"visit_{self.__class__.__name__}"
        visitor_fn = getattr(visitor, method_name, visitor.generic_visit)
        return visitor_fn(self)


# =========================================================================
# Top-Level & Declarations
# =========================================================================

@dataclass
class ProgramNode(ASTNode):
    declarations: List[ASTNode] = field(default_factory=list)


@dataclass
class OrganoidDeclNode(ASTNode):
    name: str = ""
    count: Optional[Any] = None  # None for single organoid, or int/expr for organoid array [N]
    cells: Optional[Any] = None
    radius: Optional[Any] = None
    perfusion: Optional[Any] = None
    properties: Dict[str, Any] = field(default_factory=dict)
    kind: str = "organoid"


TissueDeclNode = OrganoidDeclNode


@dataclass
class ConnectDeclNode(ASTNode):
    source: ASTNode = None       # e.g. organoid_A or organoid_A.port
    target: ASTNode = None       # e.g. organoid_B or organoid_B.port
    delay_ms: Optional[Any] = None
    weight: Optional[Any] = None
    plasticity: Optional[str] = None


@dataclass
class PortDeclNode(ASTNode):
    name: str = ""
    channels: Any = None
    mode: Optional[str] = None
    target: Optional[ASTNode] = None
    properties: Dict[str, Any] = field(default_factory=dict)


@dataclass
class HardwareDeclNode(ASTNode):
    kind: str = ""
    name: str = ""
    target: Optional[ASTNode] = None
    properties: Dict[str, ASTNode] = field(default_factory=dict)


@dataclass
class PumpDeclNode(HardwareDeclNode):
    kind: str = "pump"


@dataclass
class ValveDeclNode(HardwareDeclNode):
    kind: str = "valve"


@dataclass
class MotorDeclNode(HardwareDeclNode):
    kind: str = "motor"


@dataclass
class SensorDeclNode(HardwareDeclNode):
    kind: str = "sensor"


@dataclass
class ActuatorDeclNode(HardwareDeclNode):
    kind: str = "actuator"


@dataclass
class RegionDeclNode(ASTNode):
    name: str = ""
    target: Optional[ASTNode] = None
    mode: Optional[str] = None
    properties: Dict[str, ASTNode] = field(default_factory=dict)


@dataclass
class RouteDeclNode(ASTNode):
    name: str = ""
    source: Optional[ASTNode] = None
    target: Optional[ASTNode] = None
    mode: Optional[str] = None
    properties: Dict[str, ASTNode] = field(default_factory=dict)


@dataclass
class SafetyBlockNode(ASTNode):
    properties: Dict[str, ASTNode] = field(default_factory=dict)


@dataclass
class GridDeclNode(ASTNode):
    name: str = ""
    rows: Any = None
    cols: Any = None
    pitch: Optional[Any] = None
    base_voltage: Optional[Any] = None


@dataclass
class ChannelDeclNode(ASTNode):
    name: str = ""
    target: ASTNode = None       # IndexNode, IdentifierNode, or RangeNode
    mode: Optional[str] = None   # "BiphasicStim", "SpikeReadout", etc.


@dataclass
class ParamNode(ASTNode):
    name: str = ""
    type_name: str = ""


@dataclass
class FnDeclNode(ASTNode):
    name: str = ""
    params: List[ParamNode] = field(default_factory=list)
    return_type: Optional[str] = None
    body: "BlockNode" = None


@dataclass
class StreamItemNode(ASTNode):
    kind: str = ""               # "bind_in", "bind_out", "cycle"
    left: Optional[str] = None
    right: Optional[str] = None
    cycle_block: Optional["BlockNode"] = None


@dataclass
class StreamDeclNode(ASTNode):
    name: str = ""
    items: List[StreamItemNode] = field(default_factory=list)

    @property
    def binds(self) -> List[StreamItemNode]:
        return [item for item in self.items if item.kind in ("bind_in", "bind_out")]

    @property
    def cycles(self) -> List[StreamItemNode]:
        return [item for item in self.items if item.kind == "cycle"]


# =========================================================================
# Statements
# =========================================================================

@dataclass
class BlockNode(ASTNode):
    statements: List[ASTNode] = field(default_factory=list)


@dataclass
class LetStmtNode(ASTNode):
    name: str = ""
    is_mut: bool = False
    type_name: Optional[str] = None
    initializer: ASTNode = None
    is_typed_decl: bool = False

    @property
    def has_initializer(self) -> bool:
        return self.initializer is not None


TypedVarDeclNode = LetStmtNode


@dataclass
class ConstDeclNode(LetStmtNode):
    is_mut: bool = False


LValueNode = Union["IdentifierNode", "IndexNode", "MemberAccessNode"]


@dataclass
class AssignStmtNode(ASTNode):
    target: Optional[LValueNode] = None  # IdentifierNode, IndexNode, or MemberAccessNode
    value: ASTNode = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.target is not None and not isinstance(self.target, (IdentifierNode, IndexNode, MemberAccessNode)):
            raise TypeError(
                f"AssignStmtNode.target must be IdentifierNode, IndexNode, or MemberAccessNode, "
                f"got {type(self.target).__name__}"
            )


@dataclass
class StimStmtNode(ASTNode):
    channel: ASTNode = None
    voltage: ASTNode = None
    phase1: ASTNode = None
    phase2: ASTNode = None
    interphase: Optional[ASTNode] = None
    voltage2: Optional[ASTNode] = None


@dataclass
class SetBlankingStmtNode(ASTNode):
    """Janus v2.2: set_blanking(duration_ms) or set_blanking(channel, duration_ms)."""
    channel: Optional[ASTNode] = None   # None means global (0xFFFF)
    duration: ASTNode = None            # duration expression (physical literal or expression)
    enable_spatial: int = 1             # 1 = enable spatial blanking by default

    @property
    def duration_ms(self) -> Optional[float]:
        if isinstance(self.duration, PhysicalLiteralNode):
            if self.duration.dimension == Dimension.TIME:
                return float(self.duration.si_value) * 1000.0
            return float(self.duration.magnitude)
        if isinstance(self.duration, LiteralNode) and self.duration.type_name in ("int", "float"):
            return float(self.duration.value)
        if isinstance(self.duration, UnaryOpNode) and self.duration.op in ("+", "-"):
            if isinstance(self.duration.operand, PhysicalLiteralNode) and self.duration.operand.dimension == Dimension.TIME:
                val = float(self.duration.operand.si_value) * 1000.0
                return -val if self.duration.op == "-" else val
        return None


@dataclass
class ValveStmtNode(ASTNode):
    action: str = "set"                 # "open", "close", or "set"
    valve_id: ASTNode = None
    state: Optional[ASTNode] = None
    op_kind: str = ""                   # "valve_open", "valve_close", or "valve_set"

    def __post_init__(self) -> None:
        super().__post_init__()
        action_to_op = {"open": "valve_open", "close": "valve_close", "set": "valve_set"}
        op_to_action = {"valve_open": "open", "valve_close": "close", "valve_set": "set"}
        if self.op_kind:
            if self.op_kind not in op_to_action:
                raise ValueError(f"Invalid valve op_kind: {self.op_kind!r}")
            if self.action == "set" and self.op_kind != "valve_set":
                self.action = op_to_action[self.op_kind]
        else:
            if self.action not in action_to_op:
                raise ValueError(f"Invalid valve action: {self.action!r}")
            self.op_kind = action_to_op[self.action]


@dataclass
class ModulateStmtNode(ASTNode):
    args: List[ASTNode] = field(default_factory=list)


@dataclass
class SyncTickStmtNode(ASTNode):
    count: Optional[ASTNode] = None


@dataclass
class IfStmtNode(ASTNode):
    condition: ASTNode = None
    then_block: BlockNode = None
    else_block: Optional[ASTNode] = None  # BlockNode or IfStmtNode


@dataclass
class WhileStmtNode(ASTNode):
    condition: ASTNode = None
    body: BlockNode = None
    max_iter: Optional[ASTNode] = None


@dataclass
class ForStmtNode(ASTNode):
    var_name: str = ""
    range_start: ASTNode = None
    range_end: ASTNode = None
    body: BlockNode = None
    max_iter: Optional[ASTNode] = None


@dataclass
class BreakStmtNode(ASTNode):
    pass


@dataclass
class ContinueStmtNode(ASTNode):
    pass


@dataclass
class ReturnStmtNode(ASTNode):
    value: Optional[ASTNode] = None


@dataclass
class ExprStmtNode(ASTNode):
    expr: ASTNode = None


# =========================================================================
# Expressions
# =========================================================================

@dataclass
class BinaryOpNode(ASTNode):
    left: ASTNode = None
    op: str = ""
    right: ASTNode = None


@dataclass
class UnaryOpNode(ASTNode):
    op: str = ""
    operand: ASTNode = None


@dataclass
class LiteralNode(ASTNode):
    value: Any = None
    type_name: str = ""          # "int", "float", "bool", "string"


@dataclass
class PhysicalLiteralNode(ASTNode):
    magnitude: float = 0.0
    dimension: Dimension = Dimension.NONE
    si_value: float = 0.0
    unit_suffix: str = ""


@dataclass
class IdentifierNode(ASTNode):
    name: str = ""


@dataclass
class CallNode(ASTNode):
    callee: ASTNode = None
    args: List[ASTNode] = field(default_factory=list)


@dataclass
class IndexNode(ASTNode):
    target: ASTNode = None
    indices: List[ASTNode] = field(default_factory=list)


@dataclass
class MemberAccessNode(ASTNode):
    obj: ASTNode = None
    member: str = ""


@dataclass
class RegionSliceNode(ASTNode):
    target: ASTNode = None
    slices: List[ASTNode] = field(default_factory=list)


@dataclass
class ArrayLiteralNode(ASTNode):
    elements: List[ASTNode] = field(default_factory=list)


@dataclass
class ArrayRepeatNode(ASTNode):
    value: ASTNode = None
    count: ASTNode = None


@dataclass
class RangeNode(ASTNode):
    start: ASTNode = None
    end: ASTNode = None


@dataclass
class DomainCallNode(ASTNode):
    func_name: str = ""          # "read_spikes", "read_voltage", "pop_firing_rate", "read_population_rate"
    args: List[ASTNode] = field(default_factory=list)


# =========================================================================
# AST Visitor Base Class
# =========================================================================

class ASTVisitor:
    """Base class for AST visitors with double-dispatch."""
    def visit(self, node: ASTNode) -> Any:
        if node is None:
            return None
        return node.accept(self)

    def generic_visit(self, node: ASTNode) -> Any:
        for attr, value in node.__dict__.items():
            if isinstance(value, ASTNode):
                self.visit(value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, ASTNode):
                        self.visit(item)
            elif isinstance(value, dict):
                for item in value.values():
                    if isinstance(item, ASTNode):
                        self.visit(item)
        return None
