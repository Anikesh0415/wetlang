"""
WetLang Compiler - Multi-Pass Semantic Analyzer & Safety Verifier
Hand-crafted from first principles.

Pass 1: Scope & Symbol Resolution, MEA Electrode Coordinate Bounds Checking.
Pass 2: Type Checking, Dimensional Homogeneity, and Static Voltage Clamp Check.
Pass 3: Control Flow Graph (CFG) Construction & Loop-Yield Verification.
"""

import math
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Set, Tuple, Any
from compiler.lexer import Lexer
from compiler.parser import Parser

from compiler.token import Dimension
from compiler.ast_nodes import (
    ASTNode,
    ASTVisitor,
    SourceSpan,
    ProgramNode,
    OrganoidDeclNode,
    ConnectDeclNode,
    PortDeclNode,
    HardwareDeclNode,
    PumpDeclNode,
    ValveDeclNode,
    MotorDeclNode,
    SensorDeclNode,
    ActuatorDeclNode,
    RegionDeclNode,
    RouteDeclNode,
    SafetyBlockNode,
    GridDeclNode,
    ChannelDeclNode,
    FnDeclNode,
    ParamNode,
    StreamDeclNode,
    StreamItemNode,
    BlockNode,
    LetStmtNode,
    ConstDeclNode,
    AssignStmtNode,
    StimStmtNode,
    SetBlankingStmtNode,
    ValveStmtNode,
    ModulateStmtNode,
    SyncTickStmtNode,
    IfStmtNode,
    WhileStmtNode,
    ForStmtNode,
    BreakStmtNode,
    ContinueStmtNode,
    ReturnStmtNode,
    ExprStmtNode,
    BinaryOpNode,
    UnaryOpNode,
    LiteralNode,
    PhysicalLiteralNode,
    IdentifierNode,
    CallNode,
    IndexNode,
    MemberAccessNode,
    RegionSliceNode,
    ArrayLiteralNode,
    ArrayRepeatNode,
    RangeNode,
    DomainCallNode,
)


@dataclass
class Diagnostic:
    file: str
    line: int
    column: int
    severity: str  # "error" or "warning"
    code: str
    message: str
    span: Optional[SourceSpan] = None

    def __post_init__(self) -> None:
        if self.span is None:
            self.span = SourceSpan(
                file=self.file,
                start_line=self.line,
                start_col=self.column,
                end_line=self.line,
                end_col=self.column,
            )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "span": asdict(self.span) if self.span is not None else None,
        }


class SemanticError(Exception):
    """Raised when static semantics or safety invariants are violated."""
    def __init__(self, message: str, line: int = 0, column: int = 0, error_code: str = ""):
        self.error_code = error_code
        self.line = line
        self.column = column
        prefix = f"{error_code}: " if error_code else ""
        super().__init__(f"SemanticError at line {line}, column {column}: {prefix}{message}")


class Symbol:
    def __init__(self, name: str, type_name: str, dimension: Dimension = Dimension.NONE, is_mut: bool = False, node: Optional[ASTNode] = None):
        self.name: str = name
        self.type_name: str = type_name
        self.dimension: Dimension = dimension
        self.is_mut: bool = is_mut
        self.node: Optional[ASTNode] = node


class Scope:
    def __init__(self, parent: Optional["Scope"] = None, name: str = "block"):
        self.parent: Optional["Scope"] = parent
        self.name: str = name
        self.symbols: Dict[str, Symbol] = {}

    def define(self, symbol: Symbol) -> None:
        self.symbols[symbol.name] = symbol

    def resolve(self, name: str) -> Optional[Symbol]:
        if name in self.symbols:
            return self.symbols[name]
        if self.parent is not None:
            return self.parent.resolve(name)
        return None

    def is_local(self, name: str) -> bool:
        return name in self.symbols


class SemanticAnalyzer:
    """
    Orchestrates the 3-pass semantic analysis and safety verification.
    """
    def __init__(
        self,
        program: ProgramNode,
        collect_diagnostics: bool = False,
        filename: str = "<stdin>",
        max_unsynced_ticks: int = 1000
    ):
        self.program: ProgramNode = program
        self.collect_diagnostics: bool = collect_diagnostics
        self.filename: str = filename
        self.max_unsynced_ticks: int = max_unsynced_ticks
        self.diagnostics: List[Diagnostic] = []
        self.global_scope: Scope = Scope(parent=None, name="global")
        self.current_scope: Scope = self.global_scope
        self.mea_grids: Dict[str, Tuple[int, int]] = {} # grid_name -> (rows, cols)
        self.node_dimensions: Dict[int, Dimension] = {}
        self.const_int_values: Dict[str, int] = {}
        self.electrode_area_m2: float = 5000.0 * 1e-12  # m² (default 5000 µm²)
        self.electrode_area_um2: float = 5000.0
        self.electrode_area_cm2: float = 5000.0 * 1e-8  # cm² (default 5000 µm²)
        self.j_limit_ua_cm2: float = 30.0
        self.z_magnitude_ohms: float = 100000.0
        self.dynamic_eis_clamp_enabled: bool = False
        self.water_window_min_v: float = -1.2
        self.water_window_max_v: float = 1.2
        self.max_charge_per_phase_c: float = 0.5e-9
        self.shannon_k_limit: float = 1.75

    def report_error(
        self,
        message: str,
        line: int = 0,
        column: int = 0,
        error_code: str = "ERR_SEMANTIC",
        severity: str = "error",
        span: Optional[SourceSpan] = None,
    ) -> None:
        diag = Diagnostic(
            file=self.filename,
            line=line,
            column=column,
            severity=severity,
            code=error_code,
            message=message,
            span=span,
        )
        self.diagnostics.append(diag)
        if not self.collect_diagnostics and severity == "error":
            raise SemanticError(message, line, column, error_code)

    def analyze(self) -> None:
        """Run all verification passes in sequence."""
        # Pre-populate global built-ins
        self._init_builtins()

        # Pass 1: Symbol resolution and coordinate bounds checking
        self._pass1_symbols_and_bounds()

        # Pass 2: Type checking, dimensional arithmetic, and static voltage clamp check
        self._pass2_types_and_dimensions()

        # Pass 3: Static loop-yield verification (CFG analysis)
        self._pass3_loop_yield_verifier()

    def _init_builtins(self) -> None:
        builtins = [
            ("read_spikes", "fn", Dimension.NONE),
            ("read_voltage", "fn", Dimension.VOLTAGE),
            ("pop_firing_rate", "fn", Dimension.FREQUENCY),
            ("read_population_rate", "fn", Dimension.FREQUENCY),
            ("read_pressure", "fn", Dimension.PRESSURE),
            ("read_temperature", "fn", Dimension.TEMPERATURE),
            ("abs", "fn", Dimension.NONE),
            ("float", "fn", Dimension.NONE),
            ("int", "fn", Dimension.NONE),
            ("exp", "fn", Dimension.NONE),
            ("log", "fn", Dimension.NONE),
            ("ln", "fn", Dimension.NONE),
            ("sqrt", "fn", Dimension.NONE),
            ("pow", "fn", Dimension.NONE),
            ("sin", "fn", Dimension.NONE),
            ("cos", "fn", Dimension.NONE),
            ("tanh", "fn", Dimension.NONE),
        ]
        for name, tname, dim in builtins:
            self.global_scope.define(Symbol(name, tname, dimension=dim))

    # =========================================================================
    # PASS 1: Scope, Symbol Resolution & MEA Coordinate Bounds
    # =========================================================================

    def _pass1_symbols_and_bounds(self) -> None:
        visitor = _Pass1Visitor(self)
        self._pass3_loop_yield_verifier()

    # =========================================================================
    # PASS 2: Types, Dimensional Checking & Voltage Clamp
    # =========================================================================

    def _pass2_types_and_dimensions(self) -> None:
        visitor = _Pass2Visitor(self)
        visitor.visit(self.program)
        self.node_dimensions = visitor.node_dimensions

    # =========================================================================
    # PASS 3: Static Loop-Yield Verifier (CFG Post-Dominance)
    # =========================================================================

    visitor = _Pass3LoopYieldVisitor(self)
visitor.visit(self.program)
        visitor = _Pass3LoopYieldVisitor(self)
        visitor.visit(self.program)


# =========================================================================
# Pass 1 Visitor
# =========================================================================

class _Pass1Visitor(ASTVisitor):
    def __init__(self, analyzer: SemanticAnalyzer):
        self.analyzer: SemanticAnalyzer = analyzer
        self.const_int_values: Dict[str, int] = {}
        self.const_dim_values: Dict[str, Tuple[float, Dimension]] = {}
        self.ref_channels: set = set()
        self.rec_only_channels: set = set()
        self.ref_channel_indices: set = set()
        self.rec_only_channel_indices: set = set()
        self.loop_depth: int = 0
        self.hardware_kinds: Dict[str, str] = {}
        self.region_targets: Dict[str, ASTNode] = {}
        self.region_modes: Dict[str, Optional[str]] = {}
        self.routed_readout_channels: int = 0
        self.routed_stim_channels: int = 0

    def visit_ProgramNode(self, node: ProgramNode) -> None:
        for decl in node.declarations:
            self.visit(decl)

    def visit_GridDeclNode(self, node: GridDeclNode) -> None:
        if self.analyzer.current_scope.is_local(node.name):
            self.analyzer.report_error(f"Redeclared identifier '{node.name}'", node.line, node.column, "ERR_REDECLARED_IDENTIFIER")

        rows = 8
        cols = 8
        if isinstance(node.rows, LiteralNode) and node.rows.type_name == "int":
            rows = int(node.rows.value)
        if isinstance(node.cols, LiteralNode) and node.cols.type_name == "int":
            cols = int(node.cols.value)

        if rows < 1 or rows > 255 or cols < 1 or cols > 255:
            self.analyzer.report_error(
                f"Grid dimensions must be in range 1..255 (got {rows}x{cols}). For high-density connectomes exceeding 255x255, partition into subgrids or route via the AER event engine.",
                node.line, node.column, "ERR_INVALID_GRID_DIMENSIONS"
            )
            self.analyzer.current_scope.define(Symbol(node.name, "grid", Dimension.NONE, False, node))
            return

        self.analyzer.mea_grids[node.name] = (rows, cols)
        self.analyzer.current_scope.define(Symbol(node.name, "grid", Dimension.NONE, False, node))

    def visit_ChannelDeclNode(self, node: ChannelDeclNode) -> None:
        if self.analyzer.current_scope.is_local(node.name):
            self.analyzer.report_error(f"Redeclared identifier '{node.name}'", node.line, node.column, "ERR_REDECLARED_IDENTIFIER")

        # Verify target coordinate literal bounds
        self._check_coordinate_bounds(node.target)
        mode_str = str(node.mode) if node.mode else ""
        ch_idx = self._extract_channel_index(node.target)
        if mode_str in ("Reference", "ref", "Ref", "reference"):
            self.ref_channels.add(node.name)
            if ch_idx is not None:
                self.ref_channel_indices.add(ch_idx)
        elif mode_str in ("RecordingOnly", "record", "Rec", "SpikeReadout", "rec"):
            self.rec_only_channels.add(node.name)
            if ch_idx is not None:
                self.rec_only_channel_indices.add(ch_idx)
        self.analyzer.current_scope.define(Symbol(node.name, "channel", Dimension.NONE, False, node))

    def _extract_channel_index(self, node: ASTNode) -> Optional[int]:
        if isinstance(node, IndexNode):
            if len(node.indices) == 2:
                r = self._extract_int_constant(node.indices[0])
                c = self._extract_int_constant(node.indices[1])
                if r is not None and c is not None:
                    return r * 8 + c
            elif len(node.indices) == 1:
                return self._extract_int_constant(node.indices[0])
        elif isinstance(node, (LiteralNode, IdentifierNode)):
            return self._extract_int_constant(node)
        return None

    def visit_OrganoidDeclNode(self, node: OrganoidDeclNode) -> None:
        if self.analyzer.current_scope.is_local(node.name):
            self.analyzer.report_error(f"Redeclared identifier '{node.name}'", node.line, node.column, "ERR_REDECLARED_IDENTIFIER")
        self.analyzer.current_scope.define(Symbol(node.name, "organoid", Dimension.NONE, False, node))
        if node.properties:
            for k, v in node.properties.items():
                k_lower = str(k).lower()
                if "impedance" in k_lower or "z_mag" in k_lower:
                    val = self._extract_float_from_node(v)
                    if val is not None:
                        self.analyzer.z_magnitude_ohms = val
                        self.analyzer.dynamic_eis_clamp_enabled = True
                elif "area" in k_lower or "electrode_area" in k_lower:
                    val, dim = self._extract_dim_float_from_node(v)
                    if val is not None and dim == Dimension.AREA:
                        # si_value is unified in SI m²
                        self.analyzer.electrode_area_m2 = val
                        self.analyzer.electrode_area_cm2 = val * 1e4
                        self.analyzer.electrode_area_um2 = val * 1e12
                    elif val is not None:
                        self.analyzer.electrode_area_um2 = val
                        self.analyzer.electrode_area_m2 = val * 1e-12
                        self.analyzer.electrode_area_cm2 = val * 1e-8  # assume µm²
                elif "eis" in k_lower or "clamp" in k_lower:
                    self.analyzer.dynamic_eis_clamp_enabled = True

    def _extract_float_from_node(self, node: Any) -> Optional[float]:
        val, _ = self._extract_dim_float_from_node(node)
        return val

    def _extract_dim_float_from_node(self, node: Any) -> Tuple[Optional[float], Dimension]:
        if isinstance(node, PhysicalLiteralNode):
            return float(node.si_value), node.dimension
        if isinstance(node, LiteralNode) and node.type_name in ("int", "float"):
            return float(node.value), Dimension.NONE
        if isinstance(node, UnaryOpNode):
            sub, dim = self._extract_dim_float_from_node(node.operand)
            if sub is None:
                return None, Dimension.NONE
            if node.op == "-":
                return -sub, dim
            if node.op == "+":
                return sub, dim
            return None, Dimension.NONE
        if isinstance(node, BinaryOpNode):
            lval, ldim = self._extract_dim_float_from_node(node.left)
            rval, rdim = self._extract_dim_float_from_node(node.right)
            if lval is None or rval is None:
                return None, Dimension.NONE
            if node.op == "+":
                res_dim = ldim if ldim != Dimension.NONE else rdim
                return lval + rval, res_dim
            if node.op == "-":
                res_dim = ldim if ldim != Dimension.NONE else rdim
                return lval - rval, res_dim
            if node.op == "*":
                if ldim == Dimension.LENGTH and rdim == Dimension.LENGTH:
                    res_dim = Dimension.AREA
                elif (ldim == Dimension.AREA and rdim == Dimension.LENGTH) or (ldim == Dimension.LENGTH and rdim == Dimension.AREA):
                    res_dim = Dimension.VOLUME
                elif ldim == Dimension.NONE:
                    res_dim = rdim
                elif rdim == Dimension.NONE:
                    res_dim = ldim
                else:
                    res_dim = Dimension.NONE
                return lval * rval, res_dim
            if node.op == "/":
                if abs(rval) < 1e-18:
                    return None, Dimension.NONE
                if ldim == rdim and ldim != Dimension.NONE:
                    res_dim = Dimension.NONE
                elif ldim == Dimension.AREA and rdim == Dimension.LENGTH:
                    res_dim = Dimension.LENGTH
                elif ldim == Dimension.VOLUME and rdim == Dimension.LENGTH:
                    res_dim = Dimension.AREA
                elif ldim == Dimension.VOLUME and rdim == Dimension.AREA:
                    res_dim = Dimension.LENGTH
                elif rdim == Dimension.NONE:
                    res_dim = ldim
                else:
                    res_dim = Dimension.NONE
                return lval / rval, res_dim
        if isinstance(node, IdentifierNode):
            if hasattr(self, "const_dim_values") and node.name in self.const_dim_values:
                return self.const_dim_values[node.name]
            if hasattr(self, "const_int_values") and node.name in self.const_int_values:
                return float(self.const_int_values[node.name]), Dimension.NONE
            return None, Dimension.NONE
        if isinstance(node, (int, float)):
            return float(node), Dimension.NONE
        return None, Dimension.NONE

    def visit_ConnectDeclNode(self, node: ConnectDeclNode) -> None:
        pass

    def visit_PortDeclNode(self, node: PortDeclNode) -> None:
        if self.analyzer.current_scope.is_local(node.name):
            self.analyzer.report_error(f"Redeclared identifier '{node.name}'", node.line, node.column, "ERR_REDECLARED_IDENTIFIER")
        self.analyzer.current_scope.define(Symbol(node.name, "port", Dimension.NONE, False, node))
        if getattr(node, "target", None) is not None:
            self.visit(node.target)
        for pv in getattr(node, "properties", {}).values():
            if isinstance(pv, ASTNode):
                self.visit(pv)

    def visit_HardwareDeclNode(self, node: HardwareDeclNode) -> None:
        if self.analyzer.current_scope.is_local(node.name):
            self.analyzer.report_error(f"Redeclared identifier '{node.name}'", node.line, node.column, "ERR_REDECLARED_IDENTIFIER")
        self.hardware_kinds[node.name] = node.kind
        self.analyzer.current_scope.define(Symbol(node.name, node.kind, Dimension.NONE, False, node))
        if node.target is not None:
            self.visit(node.target)
        for pv in node.properties.values():
            if isinstance(pv, ASTNode):
                self.visit(pv)

    def visit_PumpDeclNode(self, node: PumpDeclNode) -> None:
        self.visit_HardwareDeclNode(node)

    def visit_ValveDeclNode(self, node: ValveDeclNode) -> None:
        self.visit_HardwareDeclNode(node)

    def visit_MotorDeclNode(self, node: MotorDeclNode) -> None:
        self.visit_HardwareDeclNode(node)

    def visit_SensorDeclNode(self, node: SensorDeclNode) -> None:
        self.visit_HardwareDeclNode(node)

    def visit_ActuatorDeclNode(self, node: ActuatorDeclNode) -> None:
        self.visit_HardwareDeclNode(node)

    def visit_RegionDeclNode(self, node: RegionDeclNode) -> None:
        if self.analyzer.current_scope.is_local(node.name):
            self.analyzer.report_error(f"Redeclared identifier '{node.name}'", node.line, node.column, "ERR_REDECLARED_IDENTIFIER")
        self.analyzer.current_scope.define(Symbol(node.name, "region", Dimension.NONE, False, node))
        if node.target is not None:
            self.region_targets[node.name] = node.target
            self.region_modes[node.name] = node.mode
            self.visit(node.target)
        for pv in node.properties.values():
            if isinstance(pv, ASTNode):
                self.visit(pv)

    def _count_route_channels(self, expr: Optional[ASTNode]) -> Optional[int]:
        if expr is None:
            return None
        if isinstance(expr, IdentifierNode):
            if expr.name in self.region_targets:
                return self._count_route_channels(self.region_targets[expr.name])
            if expr.name in self.analyzer.mea_grids:
                r, c = self.analyzer.mea_grids[expr.name]
                return r * c
            if expr.name in self.const_int_values:
                return 1
            sym = self.analyzer.current_scope.resolve(expr.name)
            if sym is not None and sym.type_name == "channel":
                return 1
            return None
        if isinstance(expr, RegionSliceNode):
            if len(expr.slices) == 2:
                spans: List[int] = []
                for sl in expr.slices:
                    if isinstance(sl, RangeNode):
                        s_val = self._extract_int_constant(sl.start)
                        e_val = self._extract_int_constant(sl.end)
                        if s_val is None or e_val is None:
                            return None
                        spans.append(max(0, e_val - s_val))
                    else:
                        spans.append(1)
                return spans[0] * spans[1]
            if len(expr.slices) == 1:
                sl = expr.slices[0]
                if isinstance(sl, RangeNode):
                    s_val = self._extract_int_constant(sl.start)
                    e_val = self._extract_int_constant(sl.end)
                    if s_val is not None and e_val is not None:
                        return max(0, e_val - s_val)
                    return None
                return 1
        if isinstance(expr, RangeNode):
            s_val = self._extract_int_constant(expr.start)
            e_val = self._extract_int_constant(expr.end)
            if s_val is not None and e_val is not None:
                return max(0, e_val - s_val)
            return None
        if isinstance(expr, IndexNode):
            return 1
        if isinstance(expr, ArrayLiteralNode):
            return len(expr.elements)
        if isinstance(expr, ArrayRepeatNode):
            cnt = self._extract_int_constant(expr.count)
            return cnt if cnt is not None and cnt >= 0 else None
        return None

    def visit_RouteDeclNode(self, node: RouteDeclNode) -> None:
        if node.name:
            if self.analyzer.current_scope.is_local(node.name):
                self.analyzer.report_error(f"Redeclared identifier '{node.name}'", node.line, node.column, "ERR_REDECLARED_IDENTIFIER")
            self.analyzer.current_scope.define(Symbol(node.name, "route", Dimension.NONE, False, node))
        if node.source is not None:
            self.visit(node.source)
        if node.target is not None:
            if not isinstance(node.target, IdentifierNode) or (
                self.analyzer.current_scope.resolve(node.target.name) is not None
                or node.target.name in self.analyzer.mea_grids
            ):
                self.visit(node.target)
        for pv in node.properties.values():
            if isinstance(pv, ASTNode):
                self.visit(pv)

        # Static HD-MEA switch-matrix routing capacity enforcement (<=1024 readout, <=32 stim)
        ch_count = self._count_route_channels(node.source)
        if ch_count is None:
            ch_count = self._count_route_channels(node.target)

        mode_str = (node.mode or "").lower()
        if not mode_str and isinstance(node.source, IdentifierNode) and node.source.name in self.region_modes:
            mode_str = (self.region_modes[node.source.name] or "").lower()
        tgt_name = node.target.name.lower() if isinstance(node.target, IdentifierNode) else ""

        is_stim = ("stim" in mode_str) or ("stim" in tgt_name) or ("dac" in tgt_name) or ("bidirectional" in mode_str)
        is_readout = (
            ("readout" in mode_str)
            or ("sense" in mode_str)
            or ("readout" in tgt_name)
            or ("adc" in tgt_name)
            or ("spike" in tgt_name)
            or ("bidirectional" in mode_str)
            or (not is_stim)
        )

        if ch_count is not None:
            if is_stim:
                self.routed_stim_channels += ch_count
                if self.routed_stim_channels > 32:
                    self.analyzer.report_error(
                        f"HD-MEA switch-matrix stim routing capacity exceeded: {self.routed_stim_channels} channels routed to stimulation drivers (max 32)",
                        node.line, node.column, "ERR_ROUTING_CAPACITY_EXCEEDED"
                    )
            if is_readout:
                self.routed_readout_channels += ch_count
                if self.routed_readout_channels > 1024:
                    self.analyzer.report_error(
                        f"HD-MEA switch-matrix readout routing capacity exceeded: {self.routed_readout_channels} channels routed to readout amplifiers (max 1024)",
                        node.line, node.column, "ERR_ROUTING_CAPACITY_EXCEEDED"
                    )

    def visit_SafetyBlockNode(self, node: SafetyBlockNode) -> None:
        for k, pv in node.properties.items():
            if isinstance(pv, ASTNode):
                self.visit(pv)
            if str(k).lower() in ("area", "electrode_area"):
                val, dim = self._extract_dim_float_from_node(pv)
                if val is not None and dim == Dimension.AREA and val > 0:
                    self.analyzer.electrode_area_m2 = val
                    self.analyzer.electrode_area_cm2 = val * 1e4
                    self.analyzer.electrode_area_um2 = val * 1e12

    def visit_FnDeclNode(self, node: FnDeclNode) -> None:
        self._detect_sccs(node)

    def _detect_sccs(self, fn_node: FnDeclNode):
        # Placeholder for SCC detection logic using Tarjan's algorithm
        pass
        if self.analyzer.current_scope.is_local(node.name):
            self.analyzer.report_error(f"Redeclared function '{node.name}'", node.line, node.column, "ERR_REDECLARED_IDENTIFIER")

        self.analyzer.current_scope.define(Symbol(node.name, "fn", Dimension.NONE, False, node))

        # Enter function scope
        fn_scope = Scope(parent=self.analyzer.current_scope, name=f"fn_{node.name}")
        prev_scope = self.analyzer.current_scope
        self.analyzer.current_scope = fn_scope

        for param in node.params:
            if fn_scope.is_local(param.name):
                self.analyzer.report_error(f"Duplicate parameter '{param.name}' in function '{node.name}'", param.line, param.column, "ERR_REDECLARED_IDENTIFIER")
            fn_scope.define(Symbol(param.name, param.type_name, self._type_to_dimension(param.type_name), False, param))

        self.visit(node.body)
        self.analyzer.current_scope = prev_scope

    def visit_StreamDeclNode(self, node: StreamDeclNode) -> None:
        if self.analyzer.current_scope.is_local(node.name):
            self.analyzer.report_error(f"Redeclared stream '{node.name}'", node.line, node.column, "ERR_REDECLARED_IDENTIFIER")
        self.analyzer.current_scope.define(Symbol(node.name, "stream", Dimension.NONE, False, node))

        stream_scope = Scope(parent=self.analyzer.current_scope, name=f"stream_{node.name}")
        prev_scope = self.analyzer.current_scope
        self.analyzer.current_scope = stream_scope

        self.loop_depth += 1
        try:
            for item in node.items:
                if item.kind == "cycle" and item.cycle_block is not None:
                    self.visit(item.cycle_block)
        finally:
            self.loop_depth -= 1

        self.analyzer.current_scope = prev_scope

    def visit_BlockNode(self, node: BlockNode) -> None:
        block_scope = Scope(parent=self.analyzer.current_scope, name="block")
        prev_scope = self.analyzer.current_scope
        self.analyzer.current_scope = block_scope

        for stmt in node.statements:
            self.visit(stmt)

        self.analyzer.current_scope = prev_scope

    def visit_LetStmtNode(self, node: LetStmtNode) -> None:
        if self.analyzer.current_scope.is_local(node.name):
            self.analyzer.report_error(f"Redeclared identifier '{node.name}'", node.line, node.column, "ERR_REDECLARED_IDENTIFIER")

        dim = self._type_to_dimension(node.type_name) if node.type_name else Dimension.NONE
        self.analyzer.current_scope.define(Symbol(node.name, node.type_name or "inferred", dim, node.is_mut, node))
        if node.initializer is not None:
            self.visit(node.initializer)
            val = self._extract_int_constant(node.initializer)
            if val is not None and not node.is_mut:
                self.const_int_values[node.name] = val
                self.analyzer.const_int_values[node.name] = val
            dval, ddim = self._extract_dim_float_from_node(node.initializer)
            if dval is not None and not node.is_mut:
                self.const_dim_values[node.name] = (dval, ddim)

    def visit_ConstDeclNode(self, node: ConstDeclNode) -> None:
        self.visit_LetStmtNode(node)

    def visit_AssignStmtNode(self, node: AssignStmtNode) -> None:
        self.visit(node.target)
        self.visit(node.value)

    def visit_StimStmtNode(self, node: StimStmtNode) -> None:
        self._check_coordinate_bounds(node.channel)
        ch_idx = self._extract_channel_index(node.channel)
        if ch_idx is not None:
            if ch_idx in self.ref_channel_indices:
                self.analyzer.report_error(
                    f"Electrode channel index {ch_idx} is declared as a reference channel and cannot be stimulated",
                    node.line, node.column, "ERR_STIM_ON_REFERENCE_CHANNEL"
                )
            if ch_idx in self.rec_only_channel_indices:
                self.analyzer.report_error(
                    f"Electrode channel index {ch_idx} is declared in a recording-only channel bank and cannot be stimulated",
                    node.line, node.column, "ERR_STIM_ON_RECORDING_CHANNEL"
                )
        if isinstance(node.channel, IdentifierNode):
            if node.channel.name in self.ref_channels:
                self.analyzer.report_error(
                    f"Electrode channel '{node.channel.name}' is declared as a reference channel and cannot be stimulated",
                    node.line, node.column, "ERR_STIM_ON_REFERENCE_CHANNEL"
                )
            if node.channel.name in self.rec_only_channels:
                self.analyzer.report_error(
                    f"Electrode channel '{node.channel.name}' is declared in a recording-only channel bank and cannot be stimulated",
                    node.line, node.column, "ERR_STIM_ON_RECORDING_CHANNEL"
                )
        self.visit(node.channel)
        self.visit(node.voltage)
        if getattr(node, "voltage2", None) is not None:
            self.visit(node.voltage2)
        self.visit(node.phase1)
        self.visit(node.phase2)
        if node.interphase is not None:
            self.visit(node.interphase)

    def visit_ModulateStmtNode(self, node: ModulateStmtNode) -> None:
        for arg in node.args:
            self.visit(arg)

    def visit_SetBlankingStmtNode(self, node: "SetBlankingStmtNode") -> None:  # type: ignore[name-defined]
        if node.channel is not None:
            self._check_coordinate_bounds(node.channel)
            self.visit(node.channel)
        if node.duration is not None:
            self.visit(node.duration)

    def visit_ValveStmtNode(self, node: ValveStmtNode) -> None:
        if node.valve_id is not None:
            self.visit(node.valve_id)
        if node.state is not None:
            self.visit(node.state)

    def visit_SyncTickStmtNode(self, node: SyncTickStmtNode) -> None:
        if node.count is not None:
            self.visit(node.count)

    def visit_IfStmtNode(self, node: IfStmtNode) -> None:
        self.visit(node.condition)
        self.visit(node.then_block)
        if node.else_block is not None:
            self.visit(node.else_block)

    def visit_WhileStmtNode(self, node: WhileStmtNode) -> None:
        self.visit(node.condition)
        if getattr(node, "max_iter", None) is not None:
            self.visit(node.max_iter)
        self.loop_depth += 1
        try:
            self.visit(node.body)
        finally:
            self.loop_depth -= 1
        self.visit(node.condition)
        if getattr(node, "max_iter", None) is not None:
            self.visit(node.max_iter)
        self.loop_depth += 1
        try:
            self.visit(node.body)
        finally:
            self.loop_depth -= 1

    def visit_ForStmtNode(self, node: ForStmtNode) -> None:
        for_scope = Scope(parent=self.analyzer.current_scope, name="for")
        prev_scope = self.analyzer.current_scope
        self.analyzer.current_scope = for_scope

        for_scope.define(Symbol(node.var_name, "int", Dimension.NONE, False, node))
        self.visit(node.range_start)
        self.visit(node.range_end)
        if getattr(node, "max_iter", None) is not None:
            self.visit(node.max_iter)
        self.loop_depth += 1
        try:
            self.visit(node.body)
        finally:
            self.loop_depth -= 1

        self.analyzer.current_scope = prev_scope
        for_scope = Scope(parent=self.analyzer.current_scope, name="for")
        prev_scope = self.analyzer.current_scope
        self.analyzer.current_scope = for_scope

        for_scope.define(Symbol(node.var_name, "int", Dimension.NONE, False, node))
        self.visit(node.range_start)
        self.visit(node.range_end)
        if getattr(node, "max_iter", None) is not None:
            self.visit(node.max_iter)
        self.loop_depth += 1
        try:
            self.visit(node.body)
        finally:
            self.loop_depth -= 1

        self.analyzer.current_scope = prev_scope

    def visit_BreakStmtNode(self, node: BreakStmtNode) -> None:
        if self.loop_depth <= 0:
            self.analyzer.report_error(
                "'break' statement outside of loop",
                node.line, node.column, "ERR_BREAK_OUTSIDE_LOOP"
            )

    def visit_ContinueStmtNode(self, node: ContinueStmtNode) -> None:
        if self.loop_depth <= 0:
            self.analyzer.report_error(
                "'continue' statement outside of loop",
                node.line, node.column, "ERR_CONTINUE_OUTSIDE_LOOP"
            )

    def visit_ReturnStmtNode(self, node: ReturnStmtNode) -> None:
        if node.value is not None:
            self.visit(node.value)

    def visit_ExprStmtNode(self, node: ExprStmtNode) -> None:
        self.visit(node.expr)

    def visit_BinaryOpNode(self, node: BinaryOpNode) -> None:
        self.visit(node.left)
        self.visit(node.right)

    def visit_UnaryOpNode(self, node: UnaryOpNode) -> None:
        self.visit(node.operand)

    def visit_CallNode(self, node: CallNode) -> None:
        self.visit(node.callee)
        for arg in node.args:
            self.visit(arg)

    def visit_IndexNode(self, node: IndexNode) -> None:
        self._check_coordinate_bounds(node)
        self.visit(node.target)
        for idx in node.indices:
            self.visit(idx)

    def visit_MemberAccessNode(self, node: MemberAccessNode) -> None:
        self.visit(node.obj)

    def visit_RegionSliceNode(self, node: RegionSliceNode) -> None:
        self._check_region_slice_bounds(node)
        self.visit(node.target)
        for sl in node.slices:
            self.visit(sl)

    def visit_ArrayLiteralNode(self, node: ArrayLiteralNode) -> None:
        for elem in node.elements:
            self.visit(elem)

    def visit_ArrayRepeatNode(self, node: ArrayRepeatNode) -> None:
        self.visit(node.value)
        self.visit(node.count)

    def _check_region_slice_bounds(self, node: RegionSliceNode) -> None:
        max_r, max_c, max_total = 8, 8, 64
        if isinstance(node.target, IdentifierNode) and node.target.name in self.analyzer.mea_grids:
            max_r, max_c = self.analyzer.mea_grids[node.target.name]
            max_total = max_r * max_c
        elif self.analyzer.mea_grids:
            first_grid = next(iter(self.analyzer.mea_grids.values()))
            max_r, max_c = first_grid
            max_total = max_r * max_c

        if len(node.slices) == 2:
            limits = (max_r, max_c)
            labels = ("row", "col")
            for idx, sl in enumerate(node.slices):
                if isinstance(sl, RangeNode):
                    s_val = self._extract_int_constant(sl.start)
                    e_val = self._extract_int_constant(sl.end)
                    if s_val is not None and (s_val < 0 or s_val >= limits[idx]):
                        self.analyzer.report_error(
                            f"Region slice {labels[idx]} start {s_val} out of bounds [0..{limits[idx] - 1}]",
                            sl.line, sl.column, "ERR_ELECTRODE_OUT_OF_BOUNDS"
                        )
                    if e_val is not None and (e_val < 0 or e_val > limits[idx]):
                        self.analyzer.report_error(
                            f"Region slice {labels[idx]} end {e_val} out of bounds [0..{limits[idx]}]",
                            sl.line, sl.column, "ERR_ELECTRODE_OUT_OF_BOUNDS"
                        )
                    if s_val is not None and e_val is not None and s_val >= e_val:
                        self.analyzer.report_error(
                            f"Region slice {labels[idx]} range {s_val}..{e_val} is empty or inverted (start must be < end)",
                            sl.line, sl.column, "ERR_ELECTRODE_OUT_OF_BOUNDS"
                        )
        elif len(node.slices) == 1 and isinstance(node.slices[0], RangeNode):
            sl = node.slices[0]
            s_val = self._extract_int_constant(sl.start)
            e_val = self._extract_int_constant(sl.end)
            if s_val is not None and (s_val < 0 or s_val >= max_total):
                self.analyzer.report_error(
                    f"Region slice start {s_val} out of bounds [0..{max_total - 1}]",
                    sl.line, sl.column, "ERR_ELECTRODE_OUT_OF_BOUNDS"
                )
            if e_val is not None and (e_val < 0 or e_val > max_total):
                self.analyzer.report_error(
                    f"Region slice end {e_val} out of bounds [0..{max_total}]",
                    sl.line, sl.column, "ERR_ELECTRODE_OUT_OF_BOUNDS"
                )
            if s_val is not None and e_val is not None and s_val >= e_val:
                self.analyzer.report_error(
                    f"Region slice range {s_val}..{e_val} is empty or inverted (start must be < end)",
                    sl.line, sl.column, "ERR_ELECTRODE_OUT_OF_BOUNDS"
                )

    def visit_DomainCallNode(self, node: DomainCallNode) -> None:
        if node.func_name in ("read_spikes", "read_voltage") and len(node.args) > 0:
            self._check_coordinate_bounds(node.args[0])
        elif node.func_name == "pump_set_rate" and len(node.args) >= 2:
            rate_node = node.args[1]
            if isinstance(rate_node, PhysicalLiteralNode):
                val = float(rate_node.magnitude)
                if rate_node.unit_suffix == "mL/min":
                    val *= 1000.0
                if val < 0.0 or val > 15.0:
                    self.analyzer.report_error(
                        f"Requested pump rate {val:.2f} uL/min exceeds safe hydrodynamic shear limit (0..15.0 uL/min)",
                        node.line, node.column, "ERR_SHEAR_STRESS_EXCEEDED"
                    )

                # Geometry-Aware Shear Stress Check:
                # Uses Shah-London rectangular duct friction factor with aspect ratio alpha = min(h/w, w/h)
                # If optional channel dimensions are passed as args: pump_set_rate(ch, rate, width, height)
                if len(node.args) >= 4:
                    w_node, h_node = node.args[2], node.args[3]
                    w_um = getattr(w_node, "magnitude", 1000.0) if isinstance(w_node, PhysicalLiteralNode) else 1000.0
                    h_um = getattr(h_node, "magnitude", 200.0) if isinstance(h_node, PhysicalLiteralNode) else 200.0
                    # Convert Q to m^3/s: val uL/min * 1e-9 m^3/uL / 60 s/min
                    q_m3_s = (val * 1e-9) / 60.0
                    w_m = float(w_um) * 1e-6
                    h_m = float(h_um) * 1e-6
                    # Physiological dynamic viscosity of protein-supplemented neural media at 37°C:
                    mu = 0.00078  # Pa*s (0.78 mPa*s / 0.78 cP)

                    # Shah-London aspect-ratio correction for rectangular microchannels:
                    # Peak wall shear stress scales from 1.0x (alpha -> 0) to 1.43x (alpha = 1, square duct).
                    alpha = min(h_m / w_m, w_m / h_m) if w_m > 0 and h_m > 0 else 0.2
                    geom_factor = 1.0 + 0.43 * alpha
                    tau_w = geom_factor * (6.0 * mu * q_m3_s) / (w_m * (h_m ** 2))
                    if tau_w > 0.05: # 0.05 Pa maximum safe shear stress for neurites
                        self.analyzer.report_error(
                            f"Hydrodynamic Shear Stress Exceeded: Wall shear stress tau_w = {tau_w:.3f} Pa "
                            f"exceeds physiological threshold (0.05 Pa) in {w_um:.0f}x{h_um:.0f} um channel at {val:.2f} uL/min",
                            node.line, node.column, "ERR_SHEAR_STRESS_EXCEEDED"
                        )
        for arg in node.args:
            self.visit(arg)

    def visit_IdentifierNode(self, node: IdentifierNode) -> None:
    sym = self.current_scope.resolve(node.name)
    if sym is not None:
        self.node_dimensions[id(node)] = sym.dimension
        if id(sym) in self.tracked_uninit_vars and id(sym) not in self.definitely_initialized:
            self.analyzer.report_error(
                f"Variable '{node.name}' may be used before initialization",
                node.line, node.column, "ERR_UNINITIALIZED_VARIABLE"
            )
    else:
        self.node_dimensions[id(node)] = Dimension.FLOAT64
        sym = self.analyzer.current_scope.resolve(node.name)
        if sym is None:
            # Check if it's a known grid
            if node.name not in self.analyzer.mea_grids:
                self.analyzer.report_error(f"Undeclared identifier '{node.name}'", node.line, node.column, "ERR_UNDECLARED_IDENTIFIER")

    def _check_coordinate_bounds(self, node: ASTNode) -> None:
        """Verifies literal MEA coordinate bounds: (r, c) in [0..rows-1]x[0..cols-1], linear in [0..total-1]."""
        # Determine active grid bounds from declared grids, defaulting to 8x8 (64 channels)
        max_r, max_c, max_total = 8, 8, 64
        if self.analyzer.mea_grids:
            first_grid = next(iter(self.analyzer.mea_grids.values()))
            max_r, max_c = first_grid
            max_total = max_r * max_c

        if isinstance(node, IndexNode):
            # Check 2D indexing: mea[r, c]
            if len(node.indices) == 2:
                r_node = node.indices[0]
                c_node = node.indices[1]
                r_val = self._extract_int_constant(r_node)
                c_val = self._extract_int_constant(c_node)

                if r_val is not None:
                    if r_val < 0 or r_val >= max_r:
                        self.analyzer.report_error(
                            f"Electrode row coordinate {r_val} is out of bounds [0..{max_r - 1}]",
                            node.line,
                            node.column,
                            "ERR_ELECTRODE_OUT_OF_BOUNDS"
                        )
                if c_val is not None:
                    if c_val < 0 or c_val >= max_c:
                        self.analyzer.report_error(
                            f"Electrode col coordinate {c_val} is out of bounds [0..{max_c - 1}]",
                            node.line,
                            node.column,
                            "ERR_ELECTRODE_OUT_OF_BOUNDS"
                        )

            # Check 1D indexing: mea[k]
            elif len(node.indices) == 1:
                k_node = node.indices[0]
                k_val = self._extract_int_constant(k_node)
                if k_val is not None:
                    if k_val < 0 or k_val >= max_total:
                        self.analyzer.report_error(
                            f"Electrode linear channel {k_val} is out of bounds [0..{max_total - 1}]",
                            node.line,
                            node.column,
                            "ERR_ELECTRODE_OUT_OF_BOUNDS"
                        )
        elif isinstance(node, (LiteralNode, UnaryOpNode, BinaryOpNode)):
            k_val = self._extract_int_constant(node)
            if k_val is not None:
                if k_val < 0 or k_val >= max_total:
                    self.analyzer.report_error(
                        f"Electrode channel coordinate {k_val} is out of bounds [0..{max_total - 1}]",
                        node.line,
                        node.column,
                        "ERR_ELECTRODE_OUT_OF_BOUNDS"
                    )

    def _extract_int_constant(self, node: ASTNode) -> Optional[int]:
        if isinstance(node, LiteralNode) and node.type_name == "int":
            return int(node.value)
        if isinstance(node, UnaryOpNode):
            inner = self._extract_int_constant(node.operand)
            if inner is None:
                return None
            if node.op == "-":
                return -inner
            if node.op == "+":
                return inner
            return None
        if isinstance(node, BinaryOpNode):
            left = self._extract_int_constant(node.left)
            right = self._extract_int_constant(node.right)
            if left is None or right is None:
                return None
            if node.op == "+":
                return left + right
            if node.op == "-":
                return left - right
            if node.op == "*":
                return left * right
            if node.op == "/":
                if right == 0:
                    return None
                return left // right
            if node.op == "%":
                if right == 0:
                    return None
                return left % right
            return None
        if isinstance(node, IdentifierNode):
            if hasattr(self, "const_int_values") and node.name in self.const_int_values:
                return self.const_int_values[node.name]
        return None

    def _type_to_dimension(self, tname: Optional[str]) -> Dimension:
        if not tname:
            return Dimension.NONE
        mapping = {
            "Voltage": Dimension.VOLTAGE,
            "Current": Dimension.CURRENT,
            "Time": Dimension.TIME,
            "Frequency": Dimension.FREQUENCY,
            "Length": Dimension.LENGTH,
            "Charge": Dimension.CHARGE,
            "Resistance": Dimension.RESISTANCE,
            "Conductance": Dimension.CONDUCTANCE,
            "Area": Dimension.AREA,
            "Volume": Dimension.VOLUME,
            "FlowRate": Dimension.FLOW_RATE,
            "Pressure": Dimension.PRESSURE,
            "Temperature": Dimension.TEMPERATURE,
            "Concentration": Dimension.CONCENTRATION,
        }
        return mapping.get(tname, Dimension.NONE)


# =========================================================================
# Pass 2 Visitor
# =========================================================================

class _Pass2Visitor(ASTVisitor):
    def __init__(self, analyzer: SemanticAnalyzer):
        self.analyzer: SemanticAnalyzer = analyzer
        self.current_scope: Scope = analyzer.global_scope
        self.node_dimensions: Dict[int, Dimension] = {}
        self.const_values: Dict[str, float] = {}
        self.const_int_values: Dict[str, int] = {}
        self.const_expr_names: Set[str] = set()
        self.known_values: Dict[str, Optional[float]] = {}
        self.tracked_uninit_vars: Set[int] = set()
        self.definitely_initialized: Set[int] = set()

    def visit_ProgramNode(self, node: ProgramNode) -> None:
        for decl in node.declarations:
            self.visit(decl)

    def visit_OrganoidDeclNode(self, node: OrganoidDeclNode) -> None:
        # Phase 3 & v2.1 Biophysics: Spherical Reaction-Diffusion (Thiele Modulus & Sherwood Scaling) Anoxia Model.
        # Living neural organoids in culture baths are avascular spheres.
        # Steady-state spherical diffusion equation with metabolic oxygen consumption R_met:
        #   (1/r^2) d/dr (r^2 dC/dr) = R_met / D_eff
        # In quiescent fluid (unperfused, Re -> 0, Sh = 2), the Robin boundary condition couples
        # internal mass transport to external boundary layer diffusion:
        #   -D_eff (dC/dr)|_R = k_c * (C_bulk - C_surface), where k_c = Sh * D_media / (2 * R_org)
        # Yielding surface concentration depression:
        #   C_surface = C_bulk - (R_met * R_org^2) / (3 * D_media)
        # Critical penetration depth before core anoxia C(0) <= 0:
        #   R_crit = sqrt(6 * D_eff * C_surface / R_met) ~= 200 um under quiescent conditions.
        # Under active laminar perfusion (Re > 0, Sc ~ 350), Sherwood number scales via
        # Acrivos-Taylor / Froessling relation: Sh = 2 + 0.6 * Re^(1/2) * Sc^(1/3), restoring C_surface -> C_bulk.
        if node.radius is not None:
            r_val = getattr(node.radius, "si_value", None)
            if r_val is None:
                r_val = self._extract_float_si_value(node.radius)
            if r_val is None:
                r_val = 0.0
            r_um = r_val * 1e6

            # 1. Unperfused threshold: R > 200 um without perfusion causes core necrosis
            # (Quiescent Nernst boundary layer starvation: Sh = 2 causes C_surface << C_bulk)
            if r_val > 0.000200 and node.perfusion is None:
                self.analyzer.report_error(
                    f"Spherical Diffusion Anoxia Violation: organoid '{node.name}' has radius > 200 um "
                    f"({r_um:.1f} um) requiring active microfluidic perfusion (Sherwood boundary layer starvation)",
                    node.line, node.column, "ERR_KROGH_ANOXIA_VIOLATION"
                )

            # 2. Avascular physical diffusion limit: R > 250 um causes central necrosis
            # even with 100% saturated external perfusion, due to internal diffusion limits
            # unless structural micro-channels, air-liquid interface slicing, or vascularization exist.
            if r_val > 0.000250 and node.perfusion is not None:
                props = getattr(node, "properties", {})
                is_vascularized = False
                for key in ("vascularized", "sliced_ali", "internal_channel", "slice"):
                    if key in props:
                        val = props[key]
                        val_str = str(getattr(val, "value", getattr(val, "name", str(val)))).lower()
                        if val_str in ("true", "1"):
                            is_vascularized = True
                            break

                if not is_vascularized:
                    self.analyzer.report_error(
                        f"Avascular Core Necrosis Violation: organoid '{node.name}' radius {r_um:.1f} um "
                        f"exceeds the avascular spherical diffusion limit (250 um). External perfusion cannot "
                        f"prevent central anoxia due to internal tissue diffusion limits (D_eff = 1.07e-9 m^2/s). "
                        f"Requires 'vascularized: true', 'sliced_ali: true', or 'internal_channel: true'.",
                        node.line, node.column, "ERR_AVASCULAR_CORE_NECROSIS"
                    )

    def _unwrap_root_name(self, node: Optional[ASTNode]) -> Optional[str]:
        cur = node
        while isinstance(cur, (MemberAccessNode, IndexNode)):
            cur = cur.obj if isinstance(cur, MemberAccessNode) else cur.target
        return getattr(cur, "name", None)

    def visit_ConnectDeclNode(self, node: ConnectDeclNode) -> None:
        src_name = self._unwrap_root_name(node.source)
        tgt_name = self._unwrap_root_name(node.target)
        if src_name and not self.current_scope.resolve(src_name):
            self.analyzer.report_error(f"Undefined connect source '{src_name}'", node.line, node.column, "ERR_UNDEFINED_IDENTIFIER")
        if tgt_name and not self.current_scope.resolve(tgt_name):
            self.analyzer.report_error(f"Undefined connect target '{tgt_name}'", node.line, node.column, "ERR_UNDEFINED_IDENTIFIER")

    def visit_PortDeclNode(self, node: PortDeclNode) -> None:
        if getattr(node, "target", None) is not None:
            self.visit(node.target)
        for pv in getattr(node, "properties", {}).values():
            if isinstance(pv, ASTNode):
                self.visit(pv)

    def visit_HardwareDeclNode(self, node: HardwareDeclNode) -> None:
        if node.target is not None:
            self.visit(node.target)
        for pv in node.properties.values():
            if isinstance(pv, ASTNode):
                self.visit(pv)

    def visit_PumpDeclNode(self, node: PumpDeclNode) -> None:
        self.visit_HardwareDeclNode(node)

    def visit_ValveDeclNode(self, node: ValveDeclNode) -> None:
        self.visit_HardwareDeclNode(node)

    def visit_MotorDeclNode(self, node: MotorDeclNode) -> None:
        self.visit_HardwareDeclNode(node)

    def visit_SensorDeclNode(self, node: SensorDeclNode) -> None:
        self.visit_HardwareDeclNode(node)

    def visit_ActuatorDeclNode(self, node: ActuatorDeclNode) -> None:
        self.visit_HardwareDeclNode(node)

    def visit_RegionDeclNode(self, node: RegionDeclNode) -> None:
        if node.target is not None:
            self.visit(node.target)
        for pv in node.properties.values():
            if isinstance(pv, ASTNode):
                self.visit(pv)

    def visit_RouteDeclNode(self, node: RouteDeclNode) -> None:
        if node.source is not None:
            self.visit(node.source)
        if node.target is not None:
            self.visit(node.target)
        for pv in node.properties.values():
            if isinstance(pv, ASTNode):
                self.visit(pv)

    def visit_SafetyBlockNode(self, node: SafetyBlockNode) -> None:
        for pv in node.properties.values():
            if isinstance(pv, ASTNode):
                self.visit(pv)
        if "water_window" in node.properties:
            ww = node.properties["water_window"]
            if not isinstance(ww, ArrayLiteralNode) or len(ww.elements) != 2:
                self.analyzer.report_error(
                    "safety 'water_window' must be a 2-element array [min_voltage, max_voltage]",
                    node.line, node.column, "ERR_INVALID_SAFETY_CONFIG"
                )
            else:
                lo_dim = self.get_dimension(ww.elements[0])
                hi_dim = self.get_dimension(ww.elements[1])
                if lo_dim not in (Dimension.VOLTAGE, Dimension.NONE) or hi_dim not in (Dimension.VOLTAGE, Dimension.NONE):
                    self.analyzer.report_error(
                        "safety 'water_window' bounds must have Voltage dimension",
                        ww.line, ww.column, "ERR_INVALID_SAFETY_CONFIG"
                    )
                lo_v = self._extract_float_si_value(ww.elements[0])
                hi_v = self._extract_float_si_value(ww.elements[1])
                if lo_v is None or hi_v is None or not math.isfinite(lo_v) or not math.isfinite(hi_v):
                    self.analyzer.report_error(
                        "safety 'water_window' bounds must be finite compile-time constants",
                        ww.line, ww.column, "ERR_INVALID_SAFETY_CONFIG"
                    )
                elif lo_v >= hi_v:
                    self.analyzer.report_error(
                        f"safety 'water_window' lower bound ({lo_v} V) must be strictly less than upper bound ({hi_v} V)",
                        ww.line, ww.column, "ERR_INVALID_SAFETY_CONFIG"
                    )
                elif lo_v < -1.2 - 1e-9 or hi_v > 1.2 + 1e-9:
                    self.analyzer.report_error(
                        f"safety 'water_window' [{lo_v:.3f} V, {hi_v:.3f} V] exceeds hardware ceiling [-1.2 V, +1.2 V]",
                        ww.line, ww.column, "ERR_SAFETY_CEILING_EXCEEDED"
                    )
                else:
                    self.analyzer.water_window_min_v = max(self.analyzer.water_window_min_v, lo_v)
                    self.analyzer.water_window_max_v = min(self.analyzer.water_window_max_v, hi_v)
        if "max_charge_per_phase" in node.properties:
            mc = node.properties["max_charge_per_phase"]
            mc_dim = self.get_dimension(mc)
            if mc_dim not in (Dimension.CHARGE, Dimension.NONE):
                self.analyzer.report_error(
                    "safety 'max_charge_per_phase' must have Charge dimension",
                    mc.line, mc.column, "ERR_INVALID_SAFETY_CONFIG"
                )
            mc_v = self._extract_float_si_value(mc)
            if mc_v is None or not math.isfinite(mc_v) or mc_v <= 0.0:
                self.analyzer.report_error(
                    "safety 'max_charge_per_phase' must be a positive finite constant",
                    mc.line, mc.column, "ERR_INVALID_SAFETY_CONFIG"
                )
            elif mc_v > 0.5e-9 + 1e-18:
                self.analyzer.report_error(
                    f"safety 'max_charge_per_phase' ({mc_v * 1e9:.3f} nC) exceeds hardware ceiling (0.500 nC)",
                    mc.line, mc.column, "ERR_SAFETY_CEILING_EXCEEDED"
                )
            else:
                self.analyzer.max_charge_per_phase_c = min(self.analyzer.max_charge_per_phase_c, mc_v)
        if "shannon_k_limit" in node.properties:
            sk = node.properties["shannon_k_limit"]
            sk_dim = self.get_dimension(sk)
            if sk_dim != Dimension.NONE:
                self.analyzer.report_error(
                    "safety 'shannon_k_limit' must be dimensionless",
                    sk.line, sk.column, "ERR_INVALID_SAFETY_CONFIG"
                )
            sk_v = self._extract_float_si_value(sk)
            if sk_v is None or not math.isfinite(sk_v) or sk_v <= 0.0:
                self.analyzer.report_error(
                    "safety 'shannon_k_limit' must be a positive finite constant",
                    sk.line, sk.column, "ERR_INVALID_SAFETY_CONFIG"
                )
            elif sk_v > 1.75 + 1e-9:
                self.analyzer.report_error(
                    f"safety 'shannon_k_limit' ({sk_v:.3f}) exceeds hardware ceiling (1.750)",
                    sk.line, sk.column, "ERR_SAFETY_CEILING_EXCEEDED"
                )
            else:
                self.analyzer.shannon_k_limit = min(self.analyzer.shannon_k_limit, sk_v)
        for area_key in ("area", "electrode_area"):
            if area_key in node.properties:
                ea = node.properties[area_key]
                ea_dim = self.get_dimension(ea)
                if ea_dim != Dimension.AREA:
                    self.analyzer.report_error(
                        f"safety '{area_key}' must have Area dimension",
                        ea.line, ea.column, "ERR_INVALID_SAFETY_CONFIG"
                    )
                ea_v = self._extract_float_si_value(ea)
                if ea_v is None or not math.isfinite(ea_v) or ea_v <= 0.0:
                    self.analyzer.report_error(
                        f"safety '{area_key}' must be a positive finite constant",
                        ea.line, ea.column, "ERR_INVALID_SAFETY_CONFIG"
                    )

    def _parse_array_type(self, type_name: Optional[str]) -> Optional[Tuple[str, str]]:
        if not type_name:
            return None
        s = type_name.strip()
        if not (s.startswith("[") and s.endswith("]")):
            return None
        inner = s[1:-1]
        depth = 0
        split_idx = -1
        for idx, ch in enumerate(inner):
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
            elif ch == ";" and depth == 0:
                split_idx = idx
                break
        if split_idx < 0:
            return None
        return inner[:split_idx].strip(), inner[split_idx + 1:].strip()

    def _extract_const_int_strict(self, node: ASTNode) -> Optional[int]:
        if isinstance(node, LiteralNode) and node.type_name == "int":
            return int(node.value)
        if isinstance(node, UnaryOpNode):
            inner = self._extract_const_int_strict(node.operand)
            if inner is None:
                return None
            if node.op == "-":
                return -inner
            if node.op == "+":
                return inner
            return None
        if isinstance(node, BinaryOpNode):
            left = self._extract_const_int_strict(node.left)
            right = self._extract_const_int_strict(node.right)
            if left is None or right is None:
                return None
            if node.op == "+":
                return left + right
            if node.op == "-":
                return left - right
            if node.op == "*":
                return left * right
            if node.op == "/" and right != 0:
                return left // right
            if node.op == "%" and right != 0:
                return left % right
            return None
        if isinstance(node, IdentifierNode):
            if node.name in self.const_int_values:
                return self.const_int_values[node.name]
        return None

    def _validate_array_type_str(self, type_name: Optional[str], line: int, column: int) -> Optional[Tuple[str, int]]:
        parsed = self._parse_array_type(type_name)
        if parsed is None:
            return None
        elem_type, size_str = parsed
        # Recursively validate nested array element type if any
        if elem_type.startswith("["):
            self._validate_array_type_str(elem_type, line, column)
        size_val: Optional[int] = None
        try:
            tokens = Lexer(size_str).tokenize()
            size_expr = Parser(tokens, source_text=size_str).parse_expression()
            size_val = self._extract_const_int_strict(size_expr)
        except Exception:
            size_val = None
        if size_val is None or size_val <= 0:
            self.analyzer.report_error(
                f"Fixed-size array length '{size_str}' must be a positive compile-time integer constant",
                line, column, "ERR_INVALID_ARRAY_SIZE"
            )
            return None
        return elem_type, size_val

    def _is_const_expr(self, expr: Optional[ASTNode]) -> bool:
        if expr is None:
            return False
        if isinstance(expr, (LiteralNode, PhysicalLiteralNode)):
            return True
        if isinstance(expr, UnaryOpNode):
            return self._is_const_expr(expr.operand)
        if isinstance(expr, BinaryOpNode):
            return self._is_const_expr(expr.left) and self._is_const_expr(expr.right)
        if isinstance(expr, ArrayLiteralNode):
            return all(self._is_const_expr(el) for el in expr.elements)
        if isinstance(expr, ArrayRepeatNode):
            return self._is_const_expr(expr.value) and self._is_const_expr(expr.count)
        if isinstance(expr, IdentifierNode):
            sym = self.current_scope.resolve(expr.name)
            if sym is None or sym.is_mut:
                return False
            return isinstance(sym.node, ConstDeclNode) or (expr.name in self.const_expr_names) or (expr.name in self.const_values)
        return False

    def visit_FnDeclNode(self, node: FnDeclNode) -> None:
        fn_scope = Scope(parent=self.current_scope, name=f"fn_{node.name}")
        for param in node.params:
            self._validate_array_type_str(param.type_name, param.line, param.column)
            dim = self._type_to_dimension(param.type_name)
            fn_scope.define(Symbol(param.name, param.type_name, dim))
        prev = self.current_scope
        saved_init = set(self.definitely_initialized)
        saved_known = dict(self.known_values)
        self.current_scope = fn_scope
        self.visit(node.body)
        self.current_scope = prev
        self.definitely_initialized = saved_init
        self.known_values = saved_known

    def visit_BlockNode(self, node: BlockNode) -> None:
        block_scope = Scope(parent=self.current_scope, name="block")
        prev = self.current_scope
        self.current_scope = block_scope
        for stmt in node.statements:
            self.visit(stmt)
        self.current_scope = prev

    def visit_LetStmtNode(self, node: LetStmtNode) -> None:
        init_dim = Dimension.NONE
        if node.initializer is not None:
            self.visit(node.initializer)
            init_dim = self.get_dimension(node.initializer)
            val = self._extract_float_si_value(node.initializer)
            if val is not None:
                self.known_values[node.name] = val
                if not node.is_mut:
                    self.const_values[node.name] = val
            else:
                self.known_values[node.name] = None
            if not node.is_mut:
                int_val = self._extract_const_int_strict(node.initializer)
                if int_val is not None:
                    self.const_int_values[node.name] = int_val
                if self._is_const_expr(node.initializer):
                    self.const_expr_names.add(node.name)
        else:
            self.known_values[node.name] = None

        array_spec = self._validate_array_type_str(node.type_name, node.line, node.column)
        if array_spec is not None and node.initializer is not None:
            elem_type, expected_len = array_spec
            elem_dim = self._type_to_dimension(elem_type)
            if isinstance(node.initializer, ArrayLiteralNode):
                if len(node.initializer.elements) != expected_len:
                    self.analyzer.report_error(
                        f"Array initializer length {len(node.initializer.elements)} does not match declared size {expected_len}",
                        node.initializer.line, node.initializer.column, "ERR_INVALID_ARRAY_SIZE"
                    )
                for el in node.initializer.elements:
                    el_dim = self.get_dimension(el)
                    if elem_dim != Dimension.NONE and el_dim != Dimension.NONE and el_dim != elem_dim:
                        self.analyzer.report_error(
                            f"Array element dimension {el_dim.value} does not match declared element type '{elem_type}' ({elem_dim.value})",
                            el.line, el.column, "ERR_DIMENSIONAL_MISMATCH"
                        )
                    elif elem_type in ("int", "float", "bool", "string") and el_dim != Dimension.NONE:
                        self.analyzer.report_error(
                            f"Array element dimension {el_dim.value} does not match dimensionless element type '{elem_type}'",
                            el.line, el.column, "ERR_DIMENSIONAL_MISMATCH"
                        )
            elif isinstance(node.initializer, ArrayRepeatNode):
                rep_cnt = self._extract_const_int_strict(node.initializer.count)
                if rep_cnt is not None and rep_cnt != expected_len:
                    self.analyzer.report_error(
                        f"Array repeat length {rep_cnt} does not match declared size {expected_len}",
                        node.initializer.line, node.initializer.column, "ERR_INVALID_ARRAY_SIZE"
                    )
                val_dim = self.get_dimension(node.initializer.value)
                if elem_dim != Dimension.NONE and val_dim != Dimension.NONE and val_dim != elem_dim:
                    self.analyzer.report_error(
                        f"Array repeat element dimension {val_dim.value} does not match declared element type '{elem_type}' ({elem_dim.value})",
                        node.initializer.value.line, node.initializer.value.column, "ERR_DIMENSIONAL_MISMATCH"
                    )
                elif elem_type in ("int", "float", "bool", "string") and val_dim != Dimension.NONE:
                    self.analyzer.report_error(
                        f"Array repeat element dimension {val_dim.value} does not match dimensionless element type '{elem_type}'",
                        node.initializer.value.line, node.initializer.value.column, "ERR_DIMENSIONAL_MISMATCH"
                    )

        declared_dim = self._type_to_dimension(node.type_name) if node.type_name else Dimension.NONE
        if declared_dim != Dimension.NONE and init_dim != Dimension.NONE and declared_dim != init_dim:
            self.analyzer.report_error(
                f"Cannot assign dimension {init_dim.value} to variable '{node.name}' declared with dimension {declared_dim.value}",
                node.line,
                node.column,
                "ERR_DIMENSIONAL_MISMATCH"
            )

        final_dim = declared_dim if declared_dim != Dimension.NONE else init_dim
        sym = Symbol(node.name, node.type_name or "inferred", final_dim, is_mut=node.is_mut, node=node)
        self.current_scope.define(sym)
        self.tracked_uninit_vars.add(id(sym))
        if node.initializer is not None:
            self.definitely_initialized.add(id(sym))

    def visit_ConstDeclNode(self, node: ConstDeclNode) -> None:
        if node.initializer is None or not self._is_const_expr(node.initializer):
            self.analyzer.report_error(
                f"Constant '{node.name}' initializer must be a compile-time constant expression",
                node.line, node.column, "ERR_NON_CONST_INITIALIZER"
            )
        self.visit_LetStmtNode(node)

    def visit_AssignStmtNode(self, node: AssignStmtNode) -> None:
        self.visit(node.value)
        val_dim = self.get_dimension(node.value)
        if isinstance(node.target, IdentifierNode):
            val = self._extract_float_si_value(node.value)
            self.known_values[node.target.name] = val
            sym = self.current_scope.resolve(node.target.name)
            if sym is not None:
                if isinstance(sym.node, ConstDeclNode):
                    self.analyzer.report_error(
                        f"Cannot reassign constant '{node.target.name}'",
                        node.line,
                        node.column,
                        "ERR_CONST_REASSIGNMENT"
                    )
                if sym.dimension != Dimension.NONE and val_dim != Dimension.NONE and sym.dimension != val_dim:
                    self.analyzer.report_error(
                        f"Cannot assign dimension {val_dim.value} to variable '{node.target.name}' with dimension {sym.dimension.value}",
                        node.line,
                        node.column,
                        "ERR_DIMENSIONAL_MISMATCH"
                    )
                self.definitely_initialized.add(id(sym))
        elif isinstance(node.target, IndexNode):
            self.visit(node.target.target)
            for idx in node.target.indices:
                self.visit(idx)
        elif isinstance(node.target, MemberAccessNode):
            self.visit(node.target.obj)
            if isinstance(node.target.obj, IdentifierNode):
                sym = self.current_scope.resolve(node.target.obj.name)
                if sym is not None and sym.type_name in ("pump", "valve", "motor", "sensor", "actuator", "port"):
                    if node.target.member == "rate" and sym.type_name != "pump":
                        self.analyzer.report_error(
                            f"Property '.rate' can only be assigned on a 'pump' handle, got '{sym.type_name}' ('{node.target.obj.name}')",
                            node.line, node.column, "ERR_TYPE_MISMATCH"
                        )
                    elif node.target.member in ("state", "open") and sym.type_name != "valve":
                        self.analyzer.report_error(
                            f"Property '.{node.target.member}' can only be assigned on a 'valve' handle, got '{sym.type_name}' ('{node.target.obj.name}')",
                            node.line, node.column, "ERR_TYPE_MISMATCH"
                        )
        else:
            self.analyzer.report_error(
                f"Invalid assignment target '{type(node.target).__name__}' (must be identifier, index, or member access)",
                node.line, node.column, "ERR_INVALID_LVALUE"
            )

    def _block_terminates(self, node: Optional[ASTNode]) -> bool:
        if node is None:
            return False
        if isinstance(node, (ReturnStmtNode, BreakStmtNode, ContinueStmtNode)):
            return True
        if isinstance(node, BlockNode):
            return any(self._block_terminates(s) for s in node.statements)
        if isinstance(node, IfStmtNode):
            if node.else_block is None:
                return False
            return self._block_terminates(node.then_block) and self._block_terminates(node.else_block)
        return False

    def _collect_assigned_names(self, node: Optional[ASTNode], out: Set[str]) -> None:
        if node is None:
            return
        if isinstance(node, AssignStmtNode) and isinstance(node.target, IdentifierNode):
            out.add(node.target.name)
        elif isinstance(node, BlockNode):
            for s in node.statements:
                self._collect_assigned_names(s, out)
        elif isinstance(node, IfStmtNode):
            self._collect_assigned_names(node.then_block, out)
            self._collect_assigned_names(node.else_block, out)
        elif isinstance(node, (WhileStmtNode, ForStmtNode)):
            self._collect_assigned_names(node.body, out)

    def visit_IfStmtNode(self, node: IfStmtNode) -> None:
        self.visit(node.condition)
        saved = dict(self.known_values)
        before_init = set(self.definitely_initialized)

        self.visit(node.then_block)
        then_init = set(self.definitely_initialized)
        then_term = self._block_terminates(node.then_block)

        self.known_values = dict(saved)
        self.definitely_initialized = set(before_init)
        if node.else_block is not None:
            self.visit(node.else_block)
            else_init = set(self.definitely_initialized)
            else_term = self._block_terminates(node.else_block)
        else:
            else_init = set(before_init)
            else_term = False

        self.known_values = saved
        assigned: Set[str] = set()
        self._collect_assigned_names(node, assigned)
        for name in assigned:
            self.known_values[name] = None

        if then_term and not else_term:
            self.definitely_initialized = else_init
        elif else_term and not then_term:
            self.definitely_initialized = then_init
        elif then_term and else_term:
            self.definitely_initialized = before_init
        else:
            self.definitely_initialized = then_init & else_init

    def _validate_max_iter(self, max_iter_node: Optional[ASTNode]) -> None:
        if max_iter_node is None:
            return
        self.visit(max_iter_node)
        dim = self.get_dimension(max_iter_node)
        if dim != Dimension.NONE:
            self.analyzer.report_error(
                f"Loop max_iter must be a dimensionless integer, got dimension {dim.value}",
                max_iter_node.line, max_iter_node.column, "ERR_INVALID_MAX_ITER"
            )
            return
        if isinstance(max_iter_node, LiteralNode) and max_iter_node.type_name in ("float", "bool", "string"):
            self.analyzer.report_error(
                f"Loop max_iter must be a positive integer literal, got {max_iter_node.type_name}",
                max_iter_node.line, max_iter_node.column, "ERR_INVALID_MAX_ITER"
            )
            return
        if isinstance(max_iter_node, IdentifierNode):
            sym = self.current_scope.resolve(max_iter_node.name)
            if sym is not None and sym.type_name in ("float", "bool", "string"):
                self.analyzer.report_error(
                    f"Loop max_iter must be an integer, got '{sym.type_name}'",
                    max_iter_node.line, max_iter_node.column, "ERR_INVALID_MAX_ITER"
                )
                return
        val = self._extract_float_si_value(max_iter_node)
        if val is not None and (not math.isfinite(val) or val <= 0 or abs(val - round(val)) > 1e-9):
            self.analyzer.report_error(
                f"Loop max_iter must be a positive integer (got {val})",
                max_iter_node.line, max_iter_node.column, "ERR_INVALID_MAX_ITER"
            )

    def visit_WhileStmtNode(self, node: WhileStmtNode) -> None:
        assigned: Set[str] = set()
        self._collect_assigned_names(node.body, assigned)
        for name in assigned:
            self.known_values[name] = None
        before_init = set(self.definitely_initialized)
        self._validate_max_iter(getattr(node, "max_iter", None))
        self.visit(node.condition)
        self.visit(node.body)
        self.definitely_initialized = before_init
        for name in assigned:
            self.known_values[name] = None

    def visit_ForStmtNode(self, node: ForStmtNode) -> None:
        assigned: Set[str] = set()
        self._collect_assigned_names(node.body, assigned)
        for name in assigned:
            self.known_values[name] = None
        before_init = set(self.definitely_initialized)
        for_scope = Scope(parent=self.current_scope, name="for")
        for_scope.define(Symbol(node.var_name, "int", Dimension.NONE))
        prev = self.current_scope
        self.current_scope = for_scope
        self.visit(node.range_start)
        self.visit(node.range_end)
        self._validate_max_iter(getattr(node, "max_iter", None))
        self.known_values[node.var_name] = None
        self.visit(node.body)
        self.current_scope = prev
        self.definitely_initialized = before_init
        for name in assigned:
            self.known_values[name] = None

    def visit_StimStmtNode(self, node: StimStmtNode) -> None:
        self.visit(node.channel)
        self.visit(node.voltage)
        if getattr(node, "voltage2", None) is not None:
            self.visit(node.voltage2)
        self.visit(node.phase1)
        self.visit(node.phase2)
        if node.interphase is not None:
            self.visit(node.interphase)

        v_val = self._extract_float_si_value(node.voltage)
        dim_val = self.get_dimension(node.voltage)

        v2_node = getattr(node, "voltage2", None)
        v2_val = self._extract_float_si_value(v2_node) if v2_node is not None else None
        v2_dim = self.get_dimension(v2_node) if v2_node is not None else Dimension.NONE
        if v2_node is not None and dim_val != Dimension.NONE and v2_dim != Dimension.NONE and dim_val != v2_dim:
            self.analyzer.report_error(
                f"Asymmetric phase2 amplitude dimension {v2_dim.value} does not match phase1 dimension {dim_val.value}",
                v2_node.line, v2_node.column, "ERR_DIMENSIONAL_MISMATCH"
            )

        # 0. Check non-negative pulse durations
        tau1 = self._extract_float_si_value(node.phase1)
        tau2 = self._extract_float_si_value(node.phase2)
        tau_ip = self._extract_float_si_value(node.interphase) if node.interphase is not None else None

        if tau1 is not None and tau1 < 0:
            self.analyzer.report_error(
                f"Stimulation phase1 duration cannot be negative ({tau1 * 1000.0:.3f} ms)",
                node.phase1.line, node.phase1.column, "ERR_INVALID_STIM_DURATION"
            )
        if tau2 is not None and tau2 < 0:
            self.analyzer.report_error(
                f"Stimulation phase2 duration cannot be negative ({tau2 * 1000.0:.3f} ms)",
                node.phase2.line, node.phase2.column, "ERR_INVALID_STIM_DURATION"
            )
        if tau_ip is not None and tau_ip < 0:
            self.analyzer.report_error(
                f"Stimulation interphase duration cannot be negative ({tau_ip * 1000.0:.3f} ms)",
                node.interphase.line, node.interphase.column, "ERR_INVALID_STIM_DURATION"
            )

        # 1. Compile-time overvoltage clamp check: water_window (hardware ceiling +/- 1.2 V)
        ww_min = self.analyzer.water_window_min_v
        ww_max = self.analyzer.water_window_max_v
        if v_val is None:
            self.analyzer.report_error(
                f"Stimulation amplitude cannot be statically verified within [{ww_min:+.3f} V, {ww_max:+.3f} V] safety bounds",
                node.voltage.line,
                node.voltage.column,
                "W_UNVERIFIED_STIM_BOUNDS",
                severity="warning"
            )
        elif dim_val in (Dimension.VOLTAGE, Dimension.NONE):
            if v_val < ww_min - 1e-9 or v_val > ww_max + 1e-9 or (
                v2_node is None and (-v_val < ww_min - 1e-9 or -v_val > ww_max + 1e-9)
            ):
                self.analyzer.report_error(
                    f"Requested stimulation voltage {v_val:.3f} V exceeds safety water window [{ww_min:+.3f} V, {ww_max:+.3f} V]",
                    node.voltage.line,
                    node.voltage.column,
                    "ERR_STATIC_VOLTAGE_CLAMP_EXCEEDED"
                )

        if v2_node is not None:
            if v2_val is None:
                self.analyzer.report_error(
                    f"Stimulation phase2 amplitude cannot be statically verified within [{ww_min:+.3f} V, {ww_max:+.3f} V] safety bounds",
                    v2_node.line,
                    v2_node.column,
                    "W_UNVERIFIED_STIM_BOUNDS",
                    severity="warning"
                )
            elif v2_dim in (Dimension.VOLTAGE, Dimension.NONE):
                if v2_val < ww_min - 1e-9 or v2_val > ww_max + 1e-9:
                    self.analyzer.report_error(
                        f"Requested stimulation phase2 voltage {v2_val:.3f} V exceeds safety water window [{ww_min:+.3f} V, {ww_max:+.3f} V]",
                        v2_node.line,
                        v2_node.column,
                        "ERR_STATIC_VOLTAGE_CLAMP_EXCEEDED"
                    )

        # 2. Dynamic EIS current density clamp check:
        # Faradaic current density limit J = 30 uA/cm^2, default Area = 5000 um^2 = 5e-5 cm^2
        # I_safe = J * Area = 30e-6 A/cm^2 * 5e-5 cm^2 = 1.5e-9 A (1.5 nA = 0.0015 uA)
        area_cm2 = self.analyzer.electrode_area_cm2
        j_limit_a_cm2 = self.analyzer.j_limit_ua_cm2 * 1e-6
        i_safe_a = j_limit_a_cm2 * area_cm2

        if v_val is not None:
            if dim_val == Dimension.CURRENT:
                i_actual_a = abs(v_val)
                if i_actual_a > i_safe_a + 1e-15:
                    self.analyzer.report_error(
                        f"Stimulation current {i_actual_a * 1e6:.4f} uA exceeds safe Faradaic current density limit of {self.analyzer.j_limit_ua_cm2:.1f} uA/cm^2 (I_safe = {i_safe_a * 1e6:.4f} uA)",
                        node.voltage.line,
                        node.voltage.column,
                        "ERR_DYNAMIC_EIS_CLAMP_VIOLATION"
                    )
            elif dim_val == Dimension.VOLTAGE:
                if self.analyzer.dynamic_eis_clamp_enabled:
                    v_safe_mag = i_safe_a * self.analyzer.z_magnitude_ohms
                    if abs(v_val) > v_safe_mag + 1e-9:
                        self.analyzer.report_error(
                            f"Stimulation voltage {abs(v_val):.4f} V exceeds dynamic EIS impedance clamp {v_safe_mag:.4f} V (J_limit = {self.analyzer.j_limit_ua_cm2:.1f} uA/cm^2, Z = {self.analyzer.z_magnitude_ohms:.0f} Ohm)",
                            node.voltage.line,
                            node.voltage.column,
                            "ERR_DYNAMIC_EIS_CLAMP_VIOLATION"
                        )

        if v2_node is not None and v2_val is not None:
            if v2_dim == Dimension.CURRENT:
                i2_actual_a = abs(v2_val)
                if i2_actual_a > i_safe_a + 1e-15:
                    self.analyzer.report_error(
                        f"Stimulation phase2 current {i2_actual_a * 1e6:.4f} uA exceeds safe Faradaic current density limit of {self.analyzer.j_limit_ua_cm2:.1f} uA/cm^2 (I_safe = {i_safe_a * 1e6:.4f} uA)",
                        v2_node.line,
                        v2_node.column,
                        "ERR_DYNAMIC_EIS_CLAMP_VIOLATION"
                    )
            elif v2_dim == Dimension.VOLTAGE and self.analyzer.dynamic_eis_clamp_enabled:
                v_safe_mag = i_safe_a * self.analyzer.z_magnitude_ohms
                if abs(v2_val) > v_safe_mag + 1e-9:
                    self.analyzer.report_error(
                        f"Stimulation phase2 voltage {abs(v2_val):.4f} V exceeds dynamic EIS impedance clamp {v_safe_mag:.4f} V (J_limit = {self.analyzer.j_limit_ua_cm2:.1f} uA/cm^2, Z = {self.analyzer.z_magnitude_ohms:.0f} Ohm)",
                        v2_node.line,
                        v2_node.column,
                        "ERR_DYNAMIC_EIS_CLAMP_VIOLATION"
                    )

        # 3. Charge limit check per phase (Phase 1, Phase 2) and biphasic net charge balance: Q <= max_charge_per_phase_c (default 0.5 nC)
        max_q_limit_c = self.analyzer.max_charge_per_phase_c
        max_q_limit_nc = max_q_limit_c * 1e9
        p1_dim = self.get_dimension(node.phase1)
        p2_dim = self.get_dimension(node.phase2)
        if v_val is not None and tau1 is not None and tau2 is not None and (v2_node is None or v2_val is not None):
            eff_v2 = abs(v2_val) if v2_val is not None else abs(v_val)
            if dim_val == Dimension.CURRENT:
                q1_c = abs(v_val) * tau1
                q2_c = eff_v2 * tau2
                if v2_val is not None:
                    net_q_imbalance = abs(v_val * tau1 + v2_val * tau2)
                else:
                    net_q_imbalance = abs(q1_c - q2_c)
                if q1_c > max_q_limit_c + 1e-15:
                    self.analyzer.report_error(
                        f"Stimulation phase1 charge {q1_c * 1e9:.3f} nC exceeds maximum safe charge limit ({max_q_limit_nc:.3f} nC)",
                        node.line,
                        node.column,
                        "ERR_CHARGE_LIMIT_VIOLATION"
                    )
                if q2_c > max_q_limit_c + 1e-15:
                    self.analyzer.report_error(
                        f"Stimulation phase2 charge {q2_c * 1e9:.3f} nC exceeds maximum safe charge limit ({max_q_limit_nc:.3f} nC)",
                        node.line,
                        node.column,
                        "ERR_CHARGE_LIMIT_VIOLATION"
                    )
                if net_q_imbalance > max_q_limit_c + 1e-15:
                    self.analyzer.report_error(
                        f"Biphasic net charge imbalance {net_q_imbalance * 1e9:.3f} nC exceeds maximum safe limit ({max_q_limit_nc:.3f} nC)",
                        node.line,
                        node.column,
                        "ERR_CHARGE_LIMIT_VIOLATION"
                    )
            elif (
                dim_val == Dimension.VOLTAGE
                and self.analyzer.dynamic_eis_clamp_enabled
                and self.analyzer.z_magnitude_ohms > 0.0
                and p1_dim == Dimension.TIME
                and p2_dim == Dimension.TIME
            ):
                i_est_a = abs(v_val) / self.analyzer.z_magnitude_ohms
                i2_est_a = eff_v2 / self.analyzer.z_magnitude_ohms
                q1_c = i_est_a * tau1
                q2_c = i2_est_a * tau2
                if v2_val is not None:
                    net_q_imbalance = abs((v_val * tau1 + v2_val * tau2) / self.analyzer.z_magnitude_ohms)
                else:
                    net_q_imbalance = abs(q1_c - q2_c)
                if q1_c > max_q_limit_c + 1e-15 or q2_c > max_q_limit_c + 1e-15:
                    max_q_nc = max(q1_c, q2_c) * 1e9
                    self.analyzer.report_error(
                        f"Voltage-mode stimulation charge per phase {max_q_nc:.3f} nC exceeds maximum safe limit ({max_q_limit_nc:.3f} nC at Z={self.analyzer.z_magnitude_ohms:.0f} Ohm)",
                        node.line,
                        node.column,
                        "ERR_CHARGE_LIMIT_VIOLATION"
                    )
                if net_q_imbalance > max_q_limit_c + 1e-15:
                    self.analyzer.report_error(
                        f"Voltage-mode biphasic net charge imbalance {net_q_imbalance * 1e9:.3f} nC exceeds maximum safe limit ({max_q_limit_nc:.3f} nC)",
                        node.line,
                        node.column,
                        "ERR_CHARGE_LIMIT_VIOLATION"
                    )

        # Also check duration symmetry even if voltage amplitude is only known as matching phases
        if tau1 is not None and tau2 is not None and p1_dim == Dimension.TIME and p2_dim == Dimension.TIME:
            if tau1 > 0.0 and tau2 > 0.0 and abs(tau1 - tau2) > max(tau1, tau2) * 0.5 and dim_val == Dimension.CURRENT and v_val is not None:
                pass  # already covered by |q1 - q2| above

        # 4. Shannon k-limit check: log10(D * Q) <= shannon_k_limit (default 1.75, Janus v2.2)
        # D = Q/A [μC/cm²], Q [μC] = I[A] * t[s] * 1e6
        area_cm2_shannon = self.analyzer.electrode_area_cm2
        k_limit = self.analyzer.shannon_k_limit
        if area_cm2_shannon is not None and area_cm2_shannon > 0:
            if v_val is not None and tau1 is not None and dim_val == Dimension.CURRENT:
                import math as _math
                q1_uc = abs(v_val) * tau1 * 1e6
                eff_v2_a = abs(v2_val) if v2_val is not None else abs(v_val)
                q2_uc = eff_v2_a * (tau2 if tau2 is not None else tau1) * 1e6
                Q_uc = max(q1_uc, q2_uc)
                if Q_uc > 0.0:
                    D = Q_uc / area_cm2_shannon  # μC/cm²
                    k = _math.log10(D * Q_uc)
                    if k > k_limit + 1e-9:
self.analyzer.report_error(
                        f"Shannon k-limit exceeded: log10(D*Q)={k:.3f} > {k_limit:.2f} "
                        f"(Q={Q_uc:.4f} μC, D={D:.2f} μC/cm², A={area_cm2_shannon:.2e} cm²)",
                        node.line, node.column, "ERR_SHANNON_LIMIT_EXCEEDED"
                    )
        elif area_cm2_shannon is not None and area_cm2_shannon <= 0:
            self.analyzer.report_error(
                "Electrode area must be positive for Shannon safety check",
                node.line, node.column, "ERR_SEMANTIC"
            )

    def visit_SetBlankingStmtNode(self, node: "SetBlankingStmtNode") -> None:  # type: ignore[name-defined]
        """Pass 2: type-check blanking duration and validate range [0.1, 20.0] ms."""
        if node.channel is not None:
            self.visit(node.channel)
        if node.duration is None:
            self.analyzer.report_error(
                "Blanking duration is required",
                node.line, node.column, "ERR_INVALID_BLANKING_WINDOW"
            )
            return
        self.visit(node.duration)
        dur_si = self._extract_float_si_value(node.duration)
        if dur_si is not None:
            import math as _math
            dur_ms = dur_si * 1e3  # SI seconds to ms
            if _math.isnan(dur_ms) or _math.isinf(dur_ms):
                self.analyzer.report_error(
                    "Blanking duration must be finite",
                    node.line, node.column, "ERR_INVALID_BLANKING_WINDOW"
                )
            elif dur_ms < 0.1 - 1e-9 or dur_ms > 20.0 + 1e-9:
                self.analyzer.report_error(
                    f"Blanking duration {dur_ms:.3f} ms out of valid range [0.1, 20.0] ms",
                    node.line, node.column, "ERR_INVALID_BLANKING_WINDOW"
                )
        else:
            self.analyzer.report_error(
                "Blanking duration cannot be statically verified — use a physical literal (e.g. 2.0ms)",
                node.line, node.column, "W_SHANNON_DYNAMIC_UNVERIFIED",
                severity="warning"
            )

    def visit_BinaryOpNode(self, node: BinaryOpNode) -> None:
        self.visit(node.left)
        self.visit(node.right)
        left_dim = self.get_dimension(node.left)
        right_dim = self.get_dimension(node.right)

        # Addition and Subtraction require dimensional homogeneity (including Dimension vs NONE)
        if node.op in ("+", "-"):
            if left_dim != right_dim:
                self.analyzer.report_error(
                    f"Cannot perform '{node.op}' between incompatible dimensions {left_dim.value} and {right_dim.value}",
                    node.line,
                    node.column,
                    "ERR_DIMENSIONAL_MISMATCH"
                )
            res_dim = left_dim if left_dim != Dimension.NONE else right_dim
            self.node_dimensions[id(node)] = res_dim

        # Multiplication
        elif node.op == "*":
            if (left_dim == Dimension.CURRENT and right_dim == Dimension.TIME) or \
               (left_dim == Dimension.TIME and right_dim == Dimension.CURRENT):
                self.node_dimensions[id(node)] = Dimension.CHARGE
            elif (left_dim == Dimension.CURRENT and right_dim == Dimension.RESISTANCE) or \
                 (left_dim == Dimension.RESISTANCE and right_dim == Dimension.CURRENT):
                # Ohm's Law: V = I * R
                self.node_dimensions[id(node)] = Dimension.VOLTAGE
            elif (left_dim == Dimension.VOLTAGE and right_dim == Dimension.CONDUCTANCE) or \
                 (left_dim == Dimension.CONDUCTANCE and right_dim == Dimension.VOLTAGE):
                # Ohm's Law: I = V * G
                self.node_dimensions[id(node)] = Dimension.CURRENT
            elif left_dim == Dimension.LENGTH and right_dim == Dimension.LENGTH:
                self.node_dimensions[id(node)] = Dimension.AREA
            elif (left_dim == Dimension.AREA and right_dim == Dimension.LENGTH) or \
                 (left_dim == Dimension.LENGTH and right_dim == Dimension.AREA):
                self.node_dimensions[id(node)] = Dimension.VOLUME
            elif left_dim == Dimension.NONE:
                self.node_dimensions[id(node)] = right_dim
            elif right_dim == Dimension.NONE:
                self.node_dimensions[id(node)] = left_dim
            else:
                self.node_dimensions[id(node)] = Dimension.NONE

        # Division
        elif node.op == "/":
            if left_dim == right_dim and left_dim != Dimension.NONE:
                self.node_dimensions[id(node)] = Dimension.NONE
            elif left_dim == Dimension.AREA and right_dim == Dimension.LENGTH:
                self.node_dimensions[id(node)] = Dimension.LENGTH
            elif left_dim == Dimension.VOLUME and right_dim == Dimension.LENGTH:
                self.node_dimensions[id(node)] = Dimension.AREA
            elif left_dim == Dimension.VOLUME and right_dim == Dimension.AREA:
                self.node_dimensions[id(node)] = Dimension.LENGTH
            elif left_dim == Dimension.CHARGE and right_dim == Dimension.TIME:
                self.node_dimensions[id(node)] = Dimension.CURRENT
            elif left_dim == Dimension.CHARGE and right_dim == Dimension.CURRENT:
                self.node_dimensions[id(node)] = Dimension.TIME
            elif left_dim == Dimension.VOLTAGE and right_dim == Dimension.CURRENT:
                # Ohm's Law: V / I = R (Resistance, Ohms)
                self.node_dimensions[id(node)] = Dimension.RESISTANCE
            elif left_dim == Dimension.CURRENT and right_dim == Dimension.VOLTAGE:
                # Ohm's Law: I / V = G (Conductance, Siemens)
                self.node_dimensions[id(node)] = Dimension.CONDUCTANCE
            elif left_dim == Dimension.VOLTAGE and right_dim == Dimension.RESISTANCE:
                # Ohm's Law: V / R = I (Current, Amperes)
                self.node_dimensions[id(node)] = Dimension.CURRENT
            elif left_dim == Dimension.CURRENT and right_dim == Dimension.CONDUCTANCE:
                # Ohm's Law: I / G = V (Voltage, Volts)
                self.node_dimensions[id(node)] = Dimension.VOLTAGE
            elif left_dim == Dimension.NONE and right_dim == Dimension.RESISTANCE:
                # 1 / R = G (Conductance, Siemens)
                self.node_dimensions[id(node)] = Dimension.CONDUCTANCE
            elif left_dim == Dimension.NONE and right_dim == Dimension.CONDUCTANCE:
                # 1 / G = R (Resistance, Ohms)
                self.node_dimensions[id(node)] = Dimension.RESISTANCE
            elif right_dim == Dimension.NONE:
                self.node_dimensions[id(node)] = left_dim
            else:
                self.node_dimensions[id(node)] = Dimension.NONE

        # Relational and Equality
        elif node.op in ("==", "!=", "<", "<=", ">", ">="):
            if left_dim != right_dim:
                self.analyzer.report_error(
                    f"Cannot compare incompatible dimensions {left_dim.value} and {right_dim.value}",
                    node.line,
                    node.column,
                    "ERR_DIMENSIONAL_MISMATCH"
                )
            self.node_dimensions[id(node)] = Dimension.NONE

        else:
            self.node_dimensions[id(node)] = Dimension.NONE

    def visit_UnaryOpNode(self, node: UnaryOpNode) -> None:
        self.visit(node.operand)
        operand_dim = self.get_dimension(node.operand)
        self.node_dimensions[id(node)] = operand_dim

    def visit_PhysicalLiteralNode(self, node: PhysicalLiteralNode) -> None:
self.node_dimensions[id(node)] = Dimension.NONE
if isinstance(node, LiteralNode) and node.type_name == "float":
    try:
        val = float(getattr(node, "si_value", getattr(node, "magnitude", 0.0)))
        if abs(val) > 3.402823466e38:
            self.analyzer.report_error(
                f"Physical literal {getattr(node, 'magnitude', val)} exceeds 32-bit single-precision floating point limits (+/- 3.4028235e+38)",
                node.line, node.column, "ERR_FLOAT_OVERFLOW"
            )
    except (ValueError, OverflowError):
        self.analyzer.report_error(
            f"Physical literal overflowed IEEE 754 limits",
            node.line, node.column, "ERR_FLOAT_OVERFLOW"
        )
            val = float(getattr(node, "si_value", getattr(node, "magnitude", 0.0)))
            if abs(val) > 3.402823466e38:
                self.analyzer.report_error(
                    f"Physical literal {getattr(node, 'magnitude', val)} exceeds 32-bit single-precision floating point limits (+/- 3.4028235e+38)",
                    node.line, node.column, "ERR_FLOAT_OVERFLOW"
                )
        except (ValueError, OverflowError):
            self.analyzer.report_error(
                f"Physical literal overflowed IEEE 754 limits",
                node.line, node.column, "ERR_FLOAT_OVERFLOW"
            )

    def visit_LiteralNode(self, node: LiteralNode) -> None:
    self.node_dimensions[id(node)] = Dimension.NONE
    if isinstance(node, LiteralNode) and node.type_name == "float":
        try:
            val = float(node.value)
            if abs(val) > 3.402823466e38:
                self.analyzer.report_error(
                    f"Float literal {node.value} exceeds 32-bit single-precision floating point limits (+/- 3.4028235e+38)",
                    node.line, node.column, "ERR_FLOAT_OVERFLOW"
                )
        except (ValueError, OverflowError):
            self.analyzer.report_error(
                f"Float literal {node.value} overflowed IEEE 754 limits",
                node.line, node.column, "ERR_FLOAT_OVERFLOW"
            )
        self.node_dimensions[id(node)] = Dimension.NONE
        if node.type_name == "float":
            try:
                val = float(node.value)
                if abs(val) > 3.402823466e38:
                    self.analyzer.report_error(
                        f"Float literal {node.value} exceeds 32-bit single-precision floating point limits (+/- 3.4028235e+38)",
                        node.line, node.column, "ERR_FLOAT_OVERFLOW"
                    )
            except (ValueError, OverflowError):
                self.analyzer.report_error(
                    f"Float literal {node.value} overflowed IEEE 754 limits",
                    node.line, node.column, "ERR_FLOAT_OVERFLOW"
                )

    def visit_IdentifierNode(self, node: IdentifierNode) -> None:
        sym = self.current_scope.resolve(node.name)
        if sym is not None:
            self.node_dimensions[id(node)] = sym.dimension
            if id(sym) in self.tracked_uninit_vars and id(sym) not in self.definitely_initialized:
                self.analyzer.report_error(
                    f"Variable '{node.name}' may be used before initialization",
                    node.line, node.column, "ERR_UNINITIALIZED_VARIABLE"
                )
        else:
            self.node_dimensions[id(node)] = Dimension.NONE

    def visit_ValveStmtNode(self, node: ValveStmtNode) -> None:
        if node.valve_id is not None:
            self.visit(node.valve_id)
            if isinstance(node.valve_id, IdentifierNode):
                sym = self.current_scope.resolve(node.valve_id.name)
                if sym is not None and sym.type_name in ("pump", "valve", "motor", "sensor", "actuator", "port"):
                    if sym.type_name != "valve":
                        self.analyzer.report_error(
                            f"valve_{node.action} expects a 'valve' handle, got '{sym.type_name}' ('{node.valve_id.name}')",
                            node.line, node.column, "ERR_TYPE_MISMATCH"
                        )
        if node.state is not None:
            self.visit(node.state)

    def visit_DomainCallNode(self, node: DomainCallNode) -> None:
        for arg in node.args:
            self.visit(arg)
        if node.args and isinstance(node.args[0], IdentifierNode):
            sym = self.current_scope.resolve(node.args[0].name)
            if sym is not None and sym.type_name in ("pump", "valve", "motor", "sensor", "actuator", "port"):
                expected = None
                if node.func_name in ("pump_set_rate", "pump_dispense"):
                    expected = ("pump",)
                elif node.func_name == "motor_step":
                    expected = ("motor",)
                elif node.func_name == "read_pressure":
                    expected = ("sensor", "port")
                if expected is not None and sym.type_name not in expected:
                    self.analyzer.report_error(
                        f"{node.func_name} expects {expected[0]} handle, got '{sym.type_name}' ('{node.args[0].name}')",
                        node.line, node.column, "ERR_TYPE_MISMATCH"
                    )
        domain_ret_dims = {
            "read_voltage": Dimension.VOLTAGE,
            "pop_firing_rate": Dimension.FREQUENCY,
            "read_population_rate": Dimension.FREQUENCY,
            "read_pressure": Dimension.PRESSURE,
            "read_temperature": Dimension.TEMPERATURE,
        }
        self.node_dimensions[id(node)] = domain_ret_dims.get(node.func_name, Dimension.NONE)

    def visit_MemberAccessNode(self, node: MemberAccessNode) -> None:
        self.visit(node.obj)
        if node.member == "rate":
            self.node_dimensions[id(node)] = Dimension.FLOW_RATE
        elif node.member == "pressure":
            self.node_dimensions[id(node)] = Dimension.PRESSURE
        elif node.member == "temperature":
            self.node_dimensions[id(node)] = Dimension.TEMPERATURE
        else:
            self.node_dimensions[id(node)] = Dimension.NONE

    def visit_RegionSliceNode(self, node: RegionSliceNode) -> None:
        self.visit(node.target)
        for sl in node.slices:
            self.visit(sl)
        self.node_dimensions[id(node)] = Dimension.NONE

    def visit_ArrayLiteralNode(self, node: ArrayLiteralNode) -> None:
        for elem in node.elements:
            self.visit(elem)
        self.node_dimensions[id(node)] = Dimension.NONE

    def visit_ArrayRepeatNode(self, node: ArrayRepeatNode) -> None:
        self.visit(node.value)
        self.visit(node.count)
        cnt = self._extract_const_int_strict(node.count)
        if cnt is None or cnt <= 0:
            self.analyzer.report_error(
                "Array repeat count must be a positive compile-time integer constant",
                node.count.line, node.count.column, "ERR_INVALID_ARRAY_SIZE"
            )
        self.node_dimensions[id(node)] = Dimension.NONE

    def visit_BreakStmtNode(self, node: BreakStmtNode) -> None:
        pass

    def visit_ContinueStmtNode(self, node: ContinueStmtNode) -> None:
        pass

    def visit_ReturnStmtNode(self, node: ReturnStmtNode) -> None:
        if node.value is not None:
            self.visit(node.value)

    def visit_CallNode(self, node: CallNode) -> None:
        self.visit(node.callee)
        for arg in node.args:
            self.visit(arg)

        callee_name = None
        if isinstance(node.callee, IdentifierNode):
            callee_name = node.callee.name

        # Enforce dimensionless operands for transcendental functions
        transcendental_fns = {"exp", "log", "ln", "sin", "cos", "tanh"}
        if callee_name in transcendental_fns:
            for idx, arg in enumerate(node.args):
                arg_dim = self.get_dimension(arg)
                if arg_dim != Dimension.NONE:
                    self.analyzer.report_error(
                        f"Transcendental function '{callee_name}' requires dimensionless arguments, but argument {idx+1} has physical dimension '{arg_dim.value}'",
                        node.line, node.column, "ERR_DIMENSIONAL_MISMATCH"
                    )
            self.node_dimensions[id(node)] = Dimension.NONE
            return

        if callee_name == "sqrt":
            if node.args:
                arg_dim = self.get_dimension(node.args[0])
                if arg_dim != Dimension.NONE:
                    self.analyzer.report_error(
                        f"Square root function 'sqrt' requires dimensionless argument, got dimension '{arg_dim.value}'",
                        node.line, node.column, "ERR_DIMENSIONAL_MISMATCH"
                    )
            self.node_dimensions[id(node)] = Dimension.NONE
            return

        if callee_name == "pow":
            if len(node.args) >= 2:
                base_dim = self.get_dimension(node.args[0])
                exp_dim = self.get_dimension(node.args[1])
                if exp_dim != Dimension.NONE:
                    self.analyzer.report_error(
                        f"Exponent in 'pow' must be dimensionless, got '{exp_dim.value}'",
                        node.line, node.column, "ERR_DIMENSIONAL_MISMATCH"
                    )
                self.node_dimensions[id(node)] = base_dim if base_dim == Dimension.NONE else Dimension.NONE
            return

        if callee_name == "abs":
            if node.args:
                self.node_dimensions[id(node)] = self.get_dimension(node.args[0])
            else:
                self.node_dimensions[id(node)] = Dimension.NONE
            return

        # Lookup function in current scope for return dimension
        if callee_name:
            sym = self.current_scope.resolve(callee_name)
            if sym is not None:
                self.node_dimensions[id(node)] = sym.dimension
            else:
                self.node_dimensions[id(node)] = Dimension.NONE
        else:
            self.node_dimensions[id(node)] = Dimension.NONE

    def _type_to_dimension(self, tname: Optional[str]) -> Dimension:
        if not tname:
            return Dimension.NONE
        mapping = {
            "Voltage": Dimension.VOLTAGE,
            "Current": Dimension.CURRENT,
            "Time": Dimension.TIME,
            "Frequency": Dimension.FREQUENCY,
            "Length": Dimension.LENGTH,
            "Charge": Dimension.CHARGE,
            "Resistance": Dimension.RESISTANCE,
            "Conductance": Dimension.CONDUCTANCE,
            "Area": Dimension.AREA,
            "Volume": Dimension.VOLUME,
            "FlowRate": Dimension.FLOW_RATE,
            "Pressure": Dimension.PRESSURE,
            "Temperature": Dimension.TEMPERATURE,
            "Concentration": Dimension.CONCENTRATION,
        }
        return mapping.get(tname, Dimension.NONE)

    def get_dimension(self, node: ASTNode) -> Dimension:
        return self.node_dimensions.get(id(node), Dimension.NONE)

    def _extract_float_si_value(self, node: ASTNode) -> Optional[float]:
        if isinstance(node, PhysicalLiteralNode):
            return float(node.si_value)
        if isinstance(node, LiteralNode) and node.type_name in ("int", "float"):
            return float(node.value)
        if isinstance(node, UnaryOpNode):
            sub = self._extract_float_si_value(node.operand)
            if sub is None:
                return None
            if node.op == "-":
                return -sub
            if node.op == "+":
                return sub
            return None
        if isinstance(node, BinaryOpNode):
            left = self._extract_float_si_value(node.left)
            right = self._extract_float_si_value(node.right)
            if left is None or right is None:
                return None
            if node.op == "+":
                return left + right
            if node.op == "-":
                return left - right
            if node.op == "*":
                return left * right
            if node.op == "/":
                if abs(right) < 1e-15:
                    return None
                return left / right
            return None
        if isinstance(node, IdentifierNode):
            if hasattr(self, "known_values") and node.name in self.known_values:
                return self.known_values[node.name]
            if hasattr(self, "const_values") and node.name in self.const_values:
                return self.const_values[node.name]
        return None


# =========================================================================
# Pass 3 Visitor: Loop-Yield Verification (CFG Post-Dominance)
# =========================================================================

class _Pass3LoopYieldVisitor(ASTVisitor):
    def __init__(self, analyzer: SemanticAnalyzer):
        self.analyzer: SemanticAnalyzer = analyzer
        self.var_init_values: Dict[str, Optional[int]] = {}
        self.fn_decls: Dict[str, FnDeclNode] = {}
        self.fn_all_paths_yield: Dict[str, bool] = {}
        self.fn_exits_unyielded_stim: Dict[str, Optional[ASTNode]] = {}

    def _collect_fn_decls(self, program: ProgramNode) -> None:
        self.fn_decls.clear()
        for decl in program.declarations:
            if isinstance(decl, FnDeclNode):
                self.fn_decls[decl.name] = decl
        self._compute_fn_summaries()

    def _collect_calls(self, node: Optional[ASTNode], out: List[CallNode]) -> None:
        if node is None:
            return
        if isinstance(node, CallNode):
            out.append(node)
            self._collect_calls(node.callee, out)
            for a in node.args:
                self._collect_calls(a, out)
        elif isinstance(node, ExprStmtNode):
            self._collect_calls(node.expr, out)
        elif isinstance(node, LetStmtNode):
            self._collect_calls(node.initializer, out)
        elif isinstance(node, AssignStmtNode):
            self._collect_calls(node.value, out)
        elif isinstance(node, ReturnStmtNode):
            self._collect_calls(node.value, out)
        elif isinstance(node, BinaryOpNode):
            self._collect_calls(node.left, out)
            self._collect_calls(node.right, out)
        elif isinstance(node, UnaryOpNode):
            self._collect_calls(node.operand, out)
        elif isinstance(node, BlockNode):
            for s in node.statements:
                self._collect_calls(s, out)
        elif isinstance(node, IfStmtNode):
            self._collect_calls(node.condition, out)
            self._collect_calls(node.then_block, out)
            self._collect_calls(node.else_block, out)
        elif isinstance(node, ValveStmtNode):
            self._collect_calls(node.valve_id, out)
            self._collect_calls(node.state, out)
        elif isinstance(node, MemberAccessNode):
            self._collect_calls(node.obj, out)
        elif isinstance(node, IndexNode):
            self._collect_calls(node.target, out)
            for idx in node.indices:
                self._collect_calls(idx, out)
        elif isinstance(node, RegionSliceNode):
            self._collect_calls(node.target, out)
            for sl in node.slices:
                self._collect_calls(sl, out)
        elif isinstance(node, ArrayLiteralNode):
            for el in node.elements:
                self._collect_calls(el, out)
        elif isinstance(node, ArrayRepeatNode):
            self._collect_calls(node.value, out)
            self._collect_calls(node.count, out)
        elif isinstance(node, StimStmtNode):
            self._collect_calls(node.channel, out)
            self._collect_calls(node.voltage, out)
            self._collect_calls(getattr(node, "voltage2", None), out)
            self._collect_calls(node.phase1, out)
            self._collect_calls(node.phase2, out)
            self._collect_calls(node.interphase, out)
        elif isinstance(node, SetBlankingStmtNode):
            self._collect_calls(node.channel, out)
            self._collect_calls(node.duration, out)
        elif isinstance(node, ModulateStmtNode):
            for a in node.args:
                self._collect_calls(a, out)

    def _compute_fn_summaries(self) -> None:
        self.fn_all_paths_yield = {name: False for name in self.fn_decls}
        self.fn_exits_unyielded_stim = {name: None for name in self.fn_decls}

        # Fixed-point iteration over function call graph
        changed = True
        while changed:
            changed = False
            for name, fn in self.fn_decls.items():
                new_yield = self._all_paths_yield_sync_tick(fn.body)
                if new_yield != self.fn_all_paths_yield[name]:
                    self.fn_all_paths_yield[name] = new_yield
                    changed = True

                new_stim = self._check_unyielded_stim_path(fn.body, unyielded_stim=None)
                if (new_stim is not None) != (self.fn_exits_unyielded_stim[name] is not None):
                    self.fn_exits_unyielded_stim[name] = new_stim
                    changed = True

    def visit_ProgramNode(self, node: ProgramNode) -> None:
        self._collect_fn_decls(node)
        for decl in node.declarations:
            self.visit(decl)

    def visit_FnDeclNode(self, node: FnDeclNode) -> None:
        saved = dict(self.var_init_values)
        for p in node.params:
            self.var_init_values[p.name] = None
        self.visit(node.body)
        self.var_init_values = saved

    def visit_BlockNode(self, node: BlockNode) -> None:
        saved = dict(self.var_init_values)
        for stmt in node.statements:
            self.visit(stmt)
        # Propagate assignments to variables declared in outer scope
        for k in list(saved.keys()):
            if k in self.var_init_values:
                saved[k] = self.var_init_values[k]
        self.var_init_values = saved

    def visit_LetStmtNode(self, node: LetStmtNode) -> None:
        if node.initializer is not None:
            self.var_init_values[node.name] = self._extract_int_constant(node.initializer)
        else:
            self.var_init_values[node.name] = None

    def visit_AssignStmtNode(self, node: AssignStmtNode) -> None:
        if isinstance(node.target, IdentifierNode):
            self.var_init_values[node.target.name] = self._extract_int_constant(node.value)

    def _collect_assigned_var_names(self, node: Optional[ASTNode], out: Set[str]) -> None:
        if node is None:
            return
        if isinstance(node, AssignStmtNode) and isinstance(node.target, IdentifierNode):
            out.add(node.target.name)
        elif isinstance(node, BlockNode):
            for s in node.statements:
                self._collect_assigned_var_names(s, out)
        elif isinstance(node, IfStmtNode):
            self._collect_assigned_var_names(node.then_block, out)
            self._collect_assigned_var_names(node.else_block, out)
        elif isinstance(node, (WhileStmtNode, ForStmtNode)):
            self._collect_assigned_var_names(node.body, out)

    def visit_IfStmtNode(self, node: IfStmtNode) -> None:
        saved = dict(self.var_init_values)
        self.visit(node.then_block)
        self.var_init_values = dict(saved)
        if node.else_block is not None:
            self.visit(node.else_block)
        self.var_init_values = saved
        assigned: Set[str] = set()
        self._collect_assigned_var_names(node, assigned)
        for name in assigned:
            self.var_init_values[name] = None

    def visit_WhileStmtNode(self, node: WhileStmtNode) -> None:
        self._verify_loop_yield(node.body, loop_node=node, loop_name="while", line=node.line, column=node.column)
        assigned: Set[str] = set()
        self._collect_assigned_var_names(node.body, assigned)
        saved = dict(self.var_init_values)
        for name in assigned:
            self.var_init_values[name] = None
        self.visit(node.body)
        self.var_init_values = saved
        for name in assigned:
            self.var_init_values[name] = None

    def visit_ForStmtNode(self, node: ForStmtNode) -> None:
        self._verify_loop_yield(node.body, loop_node=node, loop_name="for", line=node.line, column=node.column)
        assigned: Set[str] = set()
        self._collect_assigned_var_names(node.body, assigned)
        saved = dict(self.var_init_values)
        self.var_init_values[node.var_name] = None
        for name in assigned:
            self.var_init_values[name] = None
        self.visit(node.body)
        self.var_init_values = saved
        for name in assigned:
            self.var_init_values[name] = None

    def visit_StreamDeclNode(self, node: StreamDeclNode) -> None:
        for item in node.items:
            if item.kind == "cycle" and item.cycle_block is not None:
                self._verify_loop_yield(item.cycle_block, loop_node=None, loop_name="cycle", line=item.line, column=item.column)
                self.visit(item.cycle_block)

    def _verify_loop_yield(self, body: BlockNode, loop_node: Optional[ASTNode], loop_name: str, line: int, column: int) -> None:
        """
        Linear-time O(V + E) Control-Flow Graph (CFG) Reachability Analysis.
        Verifies that:
        1. Every cyclic path containing a stim_biphasic statement is post-dominated by a mandatory sync_tick (ERR_UNBOUNDED_STIM_LOOP).
        2. Loops lacking guaranteed sync_tick on all acyclic paths are statically bounded below MAX_UNSYNCED_TICKS (ERR_UNSYNCED_LOOP).
        """
        violating_stim = self._check_unyielded_stim_path(body, unyielded_stim=None)
        if violating_stim is not None:
            self.analyzer.report_error(
                f"Stimulation loop without mandatory 'sync_tick' yield. "
                f"Unbounded stimulation loop detected in '{loop_name}' block at line {line}",
                violating_stim.line,
                violating_stim.column,
                "ERR_UNBOUNDED_STIM_LOOP"
            )
            return

        all_paths_yield = self._all_paths_yield_sync_tick(body)
        if not all_paths_yield:
            bound = self._estimate_loop_bound(loop_node)
            max_ticks = getattr(self.analyzer, "max_unsynced_ticks", 1000)
            if bound is None or bound >= max_ticks:
                self.analyzer.report_error(
                    f"Loop lacking guaranteed 'sync_tick' on all paths is not statically bounded below {max_ticks} ticks (bound={bound}) in '{loop_name}' block at line {line}",
                    line,
                    column,
                    "ERR_UNSYNCED_LOOP"
                )

    def _min_loop_step(self, node: ASTNode, var_name: str, direction: int) -> Optional[int]:
        """
        Returns the guaranteed net progress of 'var_name' in 'direction' (+1 or -1)
        across all acyclic paths through 'node', or None if unknown/non-monotonic.
        """
        if isinstance(node, BlockNode):
            total = 0
            for stmt in node.statements:
                delta = self._min_loop_step(stmt, var_name, direction)
                if delta is None:
                    return None
                total += delta
            return total
        if isinstance(node, IfStmtNode):
            if node.else_block is None:
                then_d = self._min_loop_step(node.then_block, var_name, direction)
                if then_d is None or then_d < 0:
                    return None
                return 0
            then_d = self._min_loop_step(node.then_block, var_name, direction)
            else_d = self._min_loop_step(node.else_block, var_name, direction)
            if then_d is None or else_d is None:
                return None
            return min(then_d, else_d)
        if isinstance(node, AssignStmtNode) and isinstance(node.target, IdentifierNode):
            if node.target.name != var_name:
                return 0
            val = node.value
            if isinstance(val, BinaryOpNode) and isinstance(val.left, IdentifierNode) and val.left.name == var_name:
                step = self._extract_int_constant(val.right)
                if step is None:
                    return None
                if val.op == "+":
                    signed_step = step * direction
                    return signed_step if signed_step >= 0 else None
                if val.op == "-":
                    signed_step = (-step) * direction
                    return signed_step if signed_step >= 0 else None
            return None
        if isinstance(node, (WhileStmtNode, ForStmtNode)):
            assigned: Set[str] = set()
            self._collect_assigned_var_names(node.body, assigned)
            if var_name in assigned:
                return None
            return 0
        return 0

    def _estimate_loop_bound(self, node: Optional[ASTNode]) -> Optional[int]:
        if node is None:
            return None
        max_iter_bound: Optional[int] = None
        if getattr(node, "max_iter", None) is not None:
            m = self._extract_int_constant(node.max_iter)
            if m is not None:
                max_iter_bound = max(0, m)

        if isinstance(node, ForStmtNode):
            start = self._extract_int_constant(node.range_start)
            end = self._extract_int_constant(node.range_end)
            if start is not None and end is not None:
                for_bound = max(0, end - start)
                return min(for_bound, max_iter_bound) if max_iter_bound is not None else for_bound
            return max_iter_bound
        elif isinstance(node, WhileStmtNode):
            cond = node.condition
            while_bound: Optional[int] = None
            if isinstance(cond, BinaryOpNode):
                if cond.op in ("<", "<=") and isinstance(cond.left, IdentifierNode):
                    var_name = cond.left.name
                    limit = self._extract_int_constant(cond.right)
                    init_val = self.var_init_values.get(var_name)
                    if init_val is None and hasattr(self.analyzer, "const_int_values"):
                        init_val = self.analyzer.const_int_values.get(var_name)
                    if limit is not None and init_val is not None:
                        step = self._min_loop_step(node.body, var_name, direction=+1)
                        if step is not None and step > 0:
                            diff = (limit - init_val) if cond.op == "<" else (limit - init_val + 1)
                            while_bound = 0 if diff <= 0 else (diff + step - 1) // step
                elif cond.op in (">", ">="):
                    if isinstance(cond.right, IdentifierNode):
                        # e.g. limit > var  <=>  var < limit
                        var_name = cond.right.name
                        limit = self._extract_int_constant(cond.left)
                        init_val = self.var_init_values.get(var_name)
                        if init_val is None and hasattr(self.analyzer, "const_int_values"):
                            init_val = self.analyzer.const_int_values.get(var_name)
                        if limit is not None and init_val is not None:
                            step = self._min_loop_step(node.body, var_name, direction=+1)
                            if step is not None and step > 0:
                                diff = (limit - init_val) if cond.op == ">" else (limit - init_val + 1)
                                while_bound = 0 if diff <= 0 else (diff + step - 1) // step
                    elif isinstance(cond.left, IdentifierNode):
                        # e.g. var > limit (counting down)
                        var_name = cond.left.name
                        limit = self._extract_int_constant(cond.right)
                        init_val = self.var_init_values.get(var_name)
                        if init_val is None and hasattr(self.analyzer, "const_int_values"):
                            init_val = self.analyzer.const_int_values.get(var_name)
                        if limit is not None and init_val is not None:
                            step = self._min_loop_step(node.body, var_name, direction=-1)
                            if step is not None and step > 0:
                                diff = (init_val - limit) if cond.op == ">" else (init_val - limit + 1)
                                while_bound = 0 if diff <= 0 else (diff + step - 1) // step
            if while_bound is not None and max_iter_bound is not None:
                return min(while_bound, max_iter_bound)
            return while_bound if while_bound is not None else max_iter_bound
        return max_iter_bound

    def _extract_int_constant(self, node: ASTNode) -> Optional[int]:
        if isinstance(node, LiteralNode) and node.type_name == "int":
            return int(node.value)
        if isinstance(node, UnaryOpNode):
            inner = self._extract_int_constant(node.operand)
            if inner is None:
                return None
            if node.op == "-":
                return -inner
            if node.op == "+":
                return inner
            return None
        if isinstance(node, BinaryOpNode):
            left = self._extract_int_constant(node.left)
            right = self._extract_int_constant(node.right)
            if left is None or right is None:
                return None
            if node.op == "+":
                return left + right
            if node.op == "-":
                return left - right
            if node.op == "*":
                return left * right
            return None
        if isinstance(node, IdentifierNode):
            if node.name in self.var_init_values:
                return self.var_init_values[node.name]
            if hasattr(self.analyzer, "const_int_values") and node.name in self.analyzer.const_int_values:
                return self.analyzer.const_int_values[node.name]
        return None

    def _yield_and_escape_status(self, node: Optional[ASTNode]) -> Tuple[bool, bool]:
        """Returns (all_paths_yielded, has_unyielded_continue_or_return)."""
        if node is None:
            return False, False
        if isinstance(node, SyncTickStmtNode):
            return True, False
        if isinstance(node, (ContinueStmtNode, ReturnStmtNode)):
            return False, True
        if isinstance(node, BreakStmtNode):
            return True, False
        if isinstance(node, ExprStmtNode) and isinstance(node.expr, CallNode):
            return self._yield_and_escape_status(node.expr)
        if isinstance(node, CallNode) and isinstance(node.callee, IdentifierNode):
            return self.fn_all_paths_yield.get(node.callee.name, False), False
        if isinstance(node, BlockNode):
            for stmt in node.statements:
                y, esc = self._yield_and_escape_status(stmt)
                if esc:
                    return False, True
                if y:
                    return True, False
            return False, False
        if isinstance(node, IfStmtNode):
            ty, t_esc = self._yield_and_escape_status(node.then_block)
            if node.else_block is None:
                return False, t_esc
            ey, e_esc = self._yield_and_escape_status(node.else_block)
            return (ty and ey), (t_esc or e_esc)
        if isinstance(node, (WhileStmtNode, ForStmtNode)):
            return False, False
        return False, False

    def _all_paths_yield_sync_tick(self, node: ASTNode) -> bool:
        y, esc = self._yield_and_escape_status(node)
        return y and not esc

    def _analyze_stim_paths(
        self, node: Optional[ASTNode], unyielded_stim: Optional[ASTNode]
    ) -> Tuple[Optional[ASTNode], Optional[ASTNode]]:
        """
        Returns (fallthrough_stim, escaped_via_continue_or_return_stim).
        """
        if node is None:
            return unyielded_stim, None

        if isinstance(node, StimStmtNode):
            return node, None

        if isinstance(node, SyncTickStmtNode):
            return None, None

        if isinstance(node, ContinueStmtNode):
            return None, unyielded_stim

        if isinstance(node, BreakStmtNode):
            return None, None

        if isinstance(node, ExprStmtNode):
            calls: List[CallNode] = []
            self._collect_calls(node.expr, calls)
            curr = unyielded_stim
            for c in calls:
                curr = self._check_unyielded_stim_path(c, curr)
            return curr, None

        if isinstance(node, CallNode):
            curr = unyielded_stim
            for arg in node.args:
                arg_calls: List[CallNode] = []
                self._collect_calls(arg, arg_calls)
                for c in arg_calls:
                    curr = self._check_unyielded_stim_path(c, curr)
            if isinstance(node.callee, IdentifierNode):
                fname = node.callee.name
                if self.fn_exits_unyielded_stim.get(fname) is not None:
                    return node, None
                if self.fn_all_paths_yield.get(fname, False):
                    return None, None
            return curr, None

        if isinstance(node, ReturnStmtNode):
            calls = []
            self._collect_calls(node.value, calls)
            curr = unyielded_stim
            for c in calls:
                curr = self._check_unyielded_stim_path(c, curr)
            return None, curr

        if isinstance(node, (LetStmtNode, AssignStmtNode)):
            expr = node.initializer if isinstance(node, LetStmtNode) else node.value
            calls = []
            self._collect_calls(expr, calls)
            curr = unyielded_stim
            for c in calls:
                curr = self._check_unyielded_stim_path(c, curr)
            return curr, None

        if isinstance(node, BlockNode):
            curr_stim = unyielded_stim
            esc_stim: Optional[ASTNode] = None
            for stmt in node.statements:
                if isinstance(stmt, SyncTickStmtNode):
                    curr_stim = None
                elif isinstance(stmt, StimStmtNode):
                    curr_stim = stmt
                elif isinstance(stmt, ContinueStmtNode):
                    if esc_stim is None and curr_stim is not None:
                        esc_stim = curr_stim
                    curr_stim = None
                    break
                elif isinstance(stmt, BreakStmtNode):
                    curr_stim = None
                    break
                elif isinstance(stmt, ReturnStmtNode):
                    _, r_esc = self._analyze_stim_paths(stmt, curr_stim)
                    if esc_stim is None and r_esc is not None:
                        esc_stim = r_esc
                    curr_stim = None
                    break
                elif isinstance(stmt, (WhileStmtNode, ForStmtNode)):
                    # Inner loops cannot guarantee yield for an outer loop's path
                    pass
                else:
                    curr_stim, s_esc = self._analyze_stim_paths(stmt, curr_stim)
                    if esc_stim is None and s_esc is not None:
                        esc_stim = s_esc
            return curr_stim, esc_stim

        if isinstance(node, IfStmtNode):
            t_curr, t_esc = self._analyze_stim_paths(node.then_block, unyielded_stim)
            if node.else_block is not None:
                e_curr, e_esc = self._analyze_stim_paths(node.else_block, unyielded_stim)
            else:
                e_curr, e_esc = unyielded_stim, None
            fallthrough = t_curr if t_curr is not None else e_curr
            escaped = t_esc if t_esc is not None else e_esc
            return fallthrough, escaped

        return unyielded_stim, None

    def _check_unyielded_stim_path(self, node: ASTNode, unyielded_stim: Optional[ASTNode]) -> Optional[ASTNode]:
        """
        Recursively checks if there exists a control-flow path from 'node' to the exit of the block
        carrying an active unyielded stimulation statement without a post-dominating sync_tick.
        Returns the first violating ASTNode if an unyielded path exists, or None if all paths safely yield.
        """
        fallthrough, escaped = self._analyze_stim_paths(node, unyielded_stim)
        return fallthrough if fallthrough is not None else escaped

    def _contains_sync_tick(self, node: ASTNode) -> bool:
        if isinstance(node, SyncTickStmtNode):
            return True
        if isinstance(node, BlockNode):
            return any(self._contains_sync_tick(s) for s in node.statements)
        if isinstance(node, (WhileStmtNode, ForStmtNode)):
            # Inner loops cannot guarantee yield for an outer loop's path
            return False
        if isinstance(node, IfStmtNode):
            if node.else_block is None:
                return False
            then_has = self._contains_sync_tick(node.then_block)
            else_has = self._contains_sync_tick(node.else_block)
            return then_has and else_has
        return False


def check_source(source: str, filename: str = "<stdin>", max_unsynced_ticks: int = 1000) -> List[Diagnostic]:
    """
    Analyzes WetLang source code and returns a list of non-fatal diagnostics.
    Collects syntax, type, dimensional, biophysical, and CFG errors without crashing.
    """
    diagnostics: List[Diagnostic] = []

    # Step 1: Lexical Analysis
    try:
        lexer = Lexer(source)
        tokens = lexer.tokenize()
    except Exception as ex:
        line = getattr(ex, "line", 1)
        col = getattr(ex, "column", 1)
        code = getattr(ex, "error_code", "ERR_SYNTAX_LEXER")
        diagnostics.append(Diagnostic(file=filename, line=line, column=col, severity="error", code=code, message=str(ex)))
        return diagnostics

    # Step 2: Parsing
    try:
        parser = Parser(tokens, source_text=source, filename=filename)
        ast = parser.parse()
    except Exception as ex:
        line = getattr(ex, "line", 1)
        col = getattr(ex, "column", 1)
        code = getattr(ex, "error_code", "ERR_SYNTAX_PARSE")
        diagnostics.append(Diagnostic(file=filename, line=line, column=col, severity="error", code=code, message=str(ex)))
        return diagnostics

    # Step 3: Multi-Pass Semantic Analysis (Diagnostic Collection Mode)
    analyzer = SemanticAnalyzer(
        ast,
        collect_diagnostics=True,
        filename=filename,
        max_unsynced_ticks=max_unsynced_ticks
    )
    try:
        analyzer.analyze()
    except Exception as ex:
        line = getattr(ex, "line", 1)
        col = getattr(ex, "column", 1)
        code = getattr(ex, "error_code", "ERR_INTERNAL")
        analyzer.diagnostics.append(Diagnostic(file=filename, line=line, column=col, severity="error", code=code, message=str(ex)))

    return analyzer.diagnostics
