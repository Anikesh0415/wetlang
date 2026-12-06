"""
WetLang Compiler - Recursive-Descent Pratt Parser
Hand-crafted from first principles. Precedence climbing for expressions.
Zero external parser generator dependencies.
"""

import copy
from typing import List, Optional, Tuple, Any, Dict, TypeVar
from compiler.token import (
    Token,
    TokenType,
    Dimension,
    UNIT_SUFFIXES,
    SORTED_UNIT_SUFFIXES,
)
from compiler.ast_nodes import (
    ASTNode,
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
    _alloc_node_id,
)

_T = TypeVar("_T", bound=ASTNode)


class ParseError(Exception):
    """Rich parser diagnostic error with line and column reporting."""
    def __init__(self, message: str, line: int, column: int, expected: Optional[str] = None, found: Optional[str] = None):
        detail = message
        if expected and found:
            detail = f"{message} (expected {expected}, found {found})"
        super().__init__(f"ParseError at line {line}, column {column}: {detail}")
        self.message = message
        self.line = line
        self.column = column
        self.expected = expected
        self.found = found


# Precedence Binding Powers: (left_bp, right_bp)
INFIX_BINDING_POWERS = {
    TokenType.OR_OR: (10, 11),
    TokenType.AND_AND: (20, 21),
    TokenType.EQ_EQ: (30, 31),
    TokenType.NOT_EQ: (30, 31),
    TokenType.LT: (40, 41),
    TokenType.LT_EQ: (40, 41),
    TokenType.GT: (40, 41),
    TokenType.GT_EQ: (40, 41),
    TokenType.PLUS: (50, 51),
    TokenType.MINUS: (50, 51),
    TokenType.STAR: (60, 61),
    TokenType.SLASH: (60, 61),
    TokenType.PERCENT: (60, 61),
}

PREFIX_BINDING_POWER = 70
POSTFIX_BINDING_POWER = 80


class Parser:
    """
    Recursive-descent Pratt parser.
    Parses top-level declarations, statements, domain blocks, and expressions.
    """
    def __init__(self, tokens: List[Token], source_text: str = "", filename: str = "<stdin>"):
        self.tokens: List[Token] = tokens
        self.source_text: str = source_text
        self.filename: str = filename
        self.cursor: int = 0
        self._last_token: Optional[Token] = None

    def _current(self) -> Token:
        if self.cursor < len(self.tokens):
            return self.tokens[self.cursor]
        return self.tokens[-1]

    def _peek(self, offset: int = 0) -> Token:
        idx = self.cursor + offset
        if idx < len(self.tokens):
            return self.tokens[idx]
        return self.tokens[-1]

    def _advance(self) -> Token:
        tok = self._current()
        self._last_token = tok
        if self.cursor < len(self.tokens):
            self.cursor += 1
        return tok

    def _token_end(self, tok: Token) -> Tuple[int, int]:
        text = tok.raw_text if tok.raw_text else (str(tok.value) if tok.value is not None else "")
        if not text:
            return tok.line, tok.column
        if "\n" in text:
            lines = text.split("\n")
            end_line = tok.line + len(lines) - 1
            end_col = max(1, len(lines[-1]))
            return end_line, end_col
        return tok.line, tok.column + max(1, len(text)) - 1

    def _finish_node(self, node: _T, start_tok: Token, end_tok: Optional[Token] = None) -> _T:
        if end_tok is None:
            end_tok = self._last_token if self._last_token is not None else start_tok
        end_line, end_col = self._token_end(end_tok)
        if end_line < start_tok.line or (end_line == start_tok.line and end_col < start_tok.column):
            end_line, end_col = self._token_end(start_tok)
        node.line = start_tok.line
        node.column = start_tok.column
        node.span = SourceSpan(
            file=self.filename,
            start_line=start_tok.line,
            start_col=start_tok.column,
            end_line=end_line,
            end_col=end_col,
        )
        return node

    def _match(self, expected_type: TokenType) -> bool:
        if self._current().type == expected_type:
            self._advance()
            return True
        return False

    def _is_identifier_token(self, tok: Token) -> bool:
        return tok.type in (
            TokenType.IDENTIFIER,
            TokenType.CHANNEL,
            TokenType.CYCLE,
            TokenType.STREAM,
            TokenType.MODE,
            TokenType.SENSOR,
            TokenType.MOTOR,
            TokenType.PUMP,
            TokenType.VALVE,
            TokenType.PORT,
            TokenType.ACTUATOR,
            TokenType.TISSUE,
            TokenType.REGION,
            TokenType.CHANNEL_GROUP,
            TokenType.ROUTE,
            TokenType.MAX_ITER,
            TokenType.SAFETY,
            TokenType.ELECTRODE_AREA,
            TokenType.TYPE_AREA,
            TokenType.TYPE_VOLUME,
            TokenType.TYPE_FLOW_RATE,
            TokenType.TYPE_PRESSURE,
            TokenType.TYPE_TEMPERATURE,
            TokenType.TYPE_CONCENTRATION,
        )

    def _expect_identifier(self, context: str = "") -> Token:
        curr = self._current()
        if self._is_identifier_token(curr):
            return self._advance()
        msg = f"Unexpected token '{curr.raw_text or curr.type.name}'"
        if context:
            msg += f" while parsing {context}"
        raise ParseError(
            msg,
            curr.line,
            curr.column,
            expected="IDENTIFIER",
            found=curr.type.name
        )

    def _expect(self, expected_type: TokenType, context: str = "") -> Token:
        curr = self._current()
        if curr.type == expected_type:
            return self._advance()
        msg = f"Unexpected token '{curr.raw_text or curr.type.name}'"
        if context:
            msg += f" while parsing {context}"
        raise ParseError(
            msg,
            curr.line,
            curr.column,
            expected=expected_type.name,
            found=curr.type.name
        )

    # =========================================================================
    # Program & Top-Level Declarations
    # =========================================================================

    def parse(self) -> ProgramNode:
        """Parse full compilation unit into a ProgramNode."""
        start_tok = self._current() if self.tokens else Token(TokenType.EOF, "", 1, 1)
        program = ProgramNode(declarations=[], line=start_tok.line, column=start_tok.column)
        while self._current().type != TokenType.EOF:
            decl = self._parse_top_level_decl()
            if decl is not None:
                program.declarations.append(decl)
        end_tok = self._last_token if self._last_token is not None else start_tok
        return self._finish_node(program, start_tok, end_tok)

    def _parse_top_level_decl(self) -> Optional[ASTNode]:
        curr = self._current()

        # MEA Grid declaration
        if curr.type == TokenType.GRID:
            return self._parse_grid_decl()

        # Multi-Organoid Universal Architecture Declarations
        if curr.type in (TokenType.ORGANOID, TokenType.TISSUE):
            return self._parse_organoid_decl()

        if curr.type == TokenType.CONNECT:
            return self._parse_connect_decl()

        if curr.type == TokenType.PORT and self._is_identifier_token(self._peek(1)):
            return self._parse_port_decl()

        # Cyber-physical hardware declarations: pump, valve, motor, sensor, actuator
        if curr.type in (
            TokenType.PUMP, TokenType.VALVE, TokenType.MOTOR,
            TokenType.SENSOR, TokenType.ACTUATOR
        ) and self._is_identifier_token(self._peek(1)):
            return self._parse_hardware_decl()

        # HD-MEA region / channel_group and route declarations
        if curr.type in (TokenType.REGION, TokenType.CHANNEL_GROUP) and self._is_identifier_token(self._peek(1)):
            return self._parse_region_decl()

        if curr.type == TokenType.ROUTE and (
            self._is_identifier_token(self._peek(1)) or self._peek(1).type == TokenType.LBRACKET
        ):
            return self._parse_route_decl()

        # Declarative safety envelope block
        if curr.type == TokenType.SAFETY and self._peek(1).type == TokenType.LBRACE:
            return self._parse_safety_block()

        # Top-level constant declaration
        if curr.type == TokenType.CONST:
            return self._parse_const_decl()

        # Channel declaration
        if curr.type == TokenType.CHANNEL:
            return self._parse_channel_decl()

        # Function declaration
        if curr.type == TokenType.FN:
            return self._parse_fn_decl()

        # Stream declaration
        if curr.type == TokenType.STREAM:
            return self._parse_stream_decl()

        # Top-level statements (e.g. scripts, variable declarations, control loops)
        return self._parse_statement()

    # =========================================================================
    # Universal Multi-Organoid, Connectome, and Grid Declarations
    # =========================================================================

    def _parse_organoid_decl(self) -> OrganoidDeclNode:
        tok = self._advance()  # 'organoid' or 'tissue'
        kind = "tissue" if tok.type == TokenType.TISSUE else "organoid"
        name_tok = self._expect_identifier("organoid name")
        node = OrganoidDeclNode(name=name_tok.value, kind=kind, line=tok.line, column=tok.column)

        curr = self._current()
        if curr.type == TokenType.LBRACKET:
            # Parametric array: organoid Cluster[1024]; or organoid Hive[N];
            self._advance()
            node.count = self.parse_expression()
            self._expect(TokenType.RBRACKET, "organoid array closing ']'")
            if self._match(TokenType.SEMICOLON):
                return self._finish_node(node, tok)

        if self._match(TokenType.LBRACE):
            while not self._match(TokenType.RBRACE):
                if self._current().type == TokenType.EOF:
                    raise ParseError("Unterminated organoid block, missing '}'", tok.line, tok.column)
                prop_tok = self._expect_identifier("organoid property name")
                self._expect(TokenType.COLON, "organoid property colon")
                prop_val = self.parse_expression()
                self._match(TokenType.SEMICOLON)

                pname = prop_tok.value if isinstance(prop_tok.value, str) else prop_tok.raw_text
                node.properties[pname] = prop_val
                if pname in ("cells", "density"):
                    node.cells = prop_val
                elif pname in ("radius", "geometry"):
                    node.radius = prop_val
                elif pname == "perfusion":
                    node.perfusion = prop_val
            return self._finish_node(node, tok)
        elif self._match(TokenType.SEMICOLON):
            return self._finish_node(node, tok)
        else:
            raise ParseError("Expected '{' or ';' after organoid declaration", tok.line, tok.column)

    def _parse_connect_decl(self) -> ConnectDeclNode:
        tok = self._expect(TokenType.CONNECT, "connect declaration")
        src = self.parse_expression()
        self._expect(TokenType.ARROW_RIGHT, "connect arrow '->'")
        tgt = self.parse_expression()
        node = ConnectDeclNode(source=src, target=tgt, line=tok.line, column=tok.column)

        if self._current().raw_text == "with" or self._current().type == TokenType.LBRACE:
            if self._current().raw_text == "with":
                self._advance()
            self._expect(TokenType.LBRACE, "connect properties opening '{'")
            while not self._match(TokenType.RBRACE):
                if self._current().type == TokenType.EOF:
                    raise ParseError("Unterminated connect properties block, missing '}'", tok.line, tok.column)
                prop_tok = self._expect_identifier("connect property name")
                self._expect(TokenType.COLON, "connect property colon")
                prop_val = self.parse_expression()
                self._match(TokenType.SEMICOLON)
                pname = prop_tok.value if isinstance(prop_tok.value, str) else prop_tok.raw_text
                if "delay" in pname:
                    node.delay_ms = prop_val
                elif "weight" in pname:
                    node.weight = prop_val
                elif "plasticity" in pname:
                    node.plasticity = str(prop_val)
        self._match(TokenType.SEMICOLON)
        return self._finish_node(node, tok)

    def _parse_port_decl(self) -> PortDeclNode:
        tok = self._expect(TokenType.PORT, "port declaration")
        name_tok = self._expect_identifier("port name")
        node = PortDeclNode(name=name_tok.value, line=tok.line, column=tok.column)
        if self._match(TokenType.ASSIGN):
            node.target = self.parse_expression()
            self._expect(TokenType.SEMICOLON, "port declaration semicolon")
            return self._finish_node(node, tok)
        if self._match(TokenType.LBRACE):
            while not self._match(TokenType.RBRACE):
                if self._current().type == TokenType.EOF:
                    raise ParseError("Unterminated port block, missing '}'", tok.line, tok.column)
                prop_tok = self._expect_identifier("port property name")
                self._expect(TokenType.COLON, "port property colon")
                pname = prop_tok.value if isinstance(prop_tok.value, str) else prop_tok.raw_text
                if pname == "mode":
                    mode_tok = self._current()
                    if mode_tok.type in (
                        TokenType.BIPHASIC_STIM,
                        TokenType.SPIKE_READOUT,
                        TokenType.VOLTAGE_SENSE,
                        TokenType.BIDIRECTIONAL,
                        TokenType.IDENTIFIER,
                        TokenType.PUMP,
                        TokenType.VALVE,
                        TokenType.MOTOR,
                        TokenType.SENSOR,
                        TokenType.ACTUATOR,
                    ):
                        node.mode = mode_tok.value or mode_tok.raw_text
                        node.properties[pname] = self._finish_node(
                            IdentifierNode(name=node.mode),
                            mode_tok,
                            mode_tok,
                        )
                        self._advance()
                    else:
                        prop_val = self.parse_expression()
                        node.mode = str(prop_val)
                        node.properties[pname] = prop_val
                else:
                    prop_val = self.parse_expression()
                    node.properties[pname] = prop_val
                    if pname == "channels":
                        node.channels = prop_val
                self._match(TokenType.SEMICOLON)
            self._match(TokenType.SEMICOLON)
            return self._finish_node(node, tok)
        self._match(TokenType.SEMICOLON)
        return self._finish_node(node, tok)

    def _parse_hardware_decl(self) -> HardwareDeclNode:
        tok = self._advance()
        cls_map = {
            TokenType.PUMP: PumpDeclNode,
            TokenType.VALVE: ValveDeclNode,
            TokenType.MOTOR: MotorDeclNode,
            TokenType.SENSOR: SensorDeclNode,
            TokenType.ACTUATOR: ActuatorDeclNode,
        }
        kind = tok.raw_text or tok.value
        node_cls = cls_map.get(tok.type, HardwareDeclNode)
        name_tok = self._expect_identifier(f"{kind} name")
        target: Optional[ASTNode] = None
        properties: Dict[str, ASTNode] = {}

        if self._match(TokenType.ASSIGN):
            target = self.parse_expression()
            self._expect(TokenType.SEMICOLON, f"{kind} declaration semicolon")
        elif self._match(TokenType.LBRACE):
            while not self._match(TokenType.RBRACE):
                if self._current().type == TokenType.EOF:
                    raise ParseError(f"Unterminated {kind} block, missing '}}'", tok.line, tok.column)
                prop_tok = self._expect_identifier(f"{kind} property name")
                self._expect(TokenType.COLON, f"{kind} property colon")
                prop_val = self.parse_expression()
                self._match(TokenType.SEMICOLON)
                pname = prop_tok.value if isinstance(prop_tok.value, str) else prop_tok.raw_text
                properties[pname] = prop_val
            self._match(TokenType.SEMICOLON)
        elif self._match(TokenType.SEMICOLON):
            pass
        else:
            raise ParseError(
                f"Expected '=', '{{', or ';' after {kind} identifier '{name_tok.value}'",
                self._current().line,
                self._current().column,
            )

        return self._finish_node(
            node_cls(kind=kind, name=name_tok.value, target=target, properties=properties),
            tok,
        )

    def _parse_region_decl(self) -> RegionDeclNode:
        tok = self._advance()  # 'region' or 'channel_group'
        name_tok = self._expect_identifier("region name")
        target: Optional[ASTNode] = None
        mode_val: Optional[str] = None
        properties: Dict[str, ASTNode] = {}

        if self._match(TokenType.ASSIGN):
            target = self.parse_expression()
            if self._match(TokenType.MODE):
                self._expect(TokenType.COLON, "region mode colon")
                mode_tok = self._current()
                if mode_tok.type in (
                    TokenType.BIPHASIC_STIM, TokenType.SPIKE_READOUT,
                    TokenType.VOLTAGE_SENSE, TokenType.BIDIRECTIONAL, TokenType.IDENTIFIER,
                ):
                    mode_val = mode_tok.value or mode_tok.raw_text
                    self._advance()
                else:
                    raise ParseError(f"Invalid region mode '{mode_tok.raw_text}'", mode_tok.line, mode_tok.column)
            if self._match(TokenType.LBRACE):
                while not self._match(TokenType.RBRACE):
                    if self._current().type == TokenType.EOF:
                        raise ParseError("Unterminated region block", tok.line, tok.column)
                    pk = self._expect_identifier("region property name")
                    self._expect(TokenType.COLON, "region property colon")
                    pv = self.parse_expression()
                    self._match(TokenType.SEMICOLON)
                    properties[pk.value if isinstance(pk.value, str) else pk.raw_text] = pv
                self._match(TokenType.SEMICOLON)
            else:
                self._expect(TokenType.SEMICOLON, "region declaration semicolon")
        elif self._match(TokenType.LBRACE):
            while not self._match(TokenType.RBRACE):
                if self._current().type == TokenType.EOF:
                    raise ParseError("Unterminated region block", tok.line, tok.column)
                pk = self._expect_identifier("region property name")
                self._expect(TokenType.COLON, "region property colon")
                pv = self.parse_expression()
                self._match(TokenType.SEMICOLON)
                pname = pk.value if isinstance(pk.value, str) else pk.raw_text
                properties[pname] = pv
                if pname == "target":
                    target = pv
                elif pname == "mode":
                    mode_val = getattr(pv, "name", str(pv))
            self._match(TokenType.SEMICOLON)
        else:
            raise ParseError("Expected '=' or '{' in region declaration", self._current().line, self._current().column)

        return self._finish_node(
            RegionDeclNode(name=name_tok.value, target=target, mode=mode_val, properties=properties),
            tok,
        )

    def _parse_route_decl(self) -> RouteDeclNode:
        tok = self._expect(TokenType.ROUTE, "route declaration")
        name = ""
        source: Optional[ASTNode] = None
        target: Optional[ASTNode] = None
        mode_val: Optional[str] = None
        properties: Dict[str, ASTNode] = {}

        if self._is_identifier_token(self._current()) and self._peek(1).type == TokenType.ASSIGN:
            name_tok = self._advance()
            name = name_tok.value if isinstance(name_tok.value, str) else name_tok.raw_text
            self._advance()  # =
            source = self.parse_expression()
            self._expect(TokenType.ARROW_RIGHT, "route arrow '->'")
            target = self.parse_expression()
        elif self._is_identifier_token(self._current()) and self._peek(1).type == TokenType.LBRACE:
            name_tok = self._advance()
            name = name_tok.value if isinstance(name_tok.value, str) else name_tok.raw_text
            self._advance()  # {
            while not self._match(TokenType.RBRACE):
                if self._current().type == TokenType.EOF:
                    raise ParseError("Unterminated route block", tok.line, tok.column)
                pk = self._expect_identifier("route property name")
                self._expect(TokenType.COLON, "route property colon")
                pv = self.parse_expression()
                self._match(TokenType.SEMICOLON)
                pname = pk.value if isinstance(pk.value, str) else pk.raw_text
                properties[pname] = pv
                if pname in ("source", "src", "from"):
                    source = pv
                elif pname in ("target", "dst", "to"):
                    target = pv
                elif pname == "mode":
                    mode_val = getattr(pv, "name", str(pv))
            self._match(TokenType.SEMICOLON)
            return self._finish_node(
                RouteDeclNode(name=name, source=source, target=target, mode=mode_val, properties=properties),
                tok,
            )
        else:
            source = self.parse_expression()
            self._expect(TokenType.ARROW_RIGHT, "route arrow '->'")
            target = self.parse_expression()

        if self._match(TokenType.MODE):
            self._expect(TokenType.COLON, "route mode colon")
            mode_tok = self._current()
            if mode_tok.type in (
                TokenType.BIPHASIC_STIM, TokenType.SPIKE_READOUT,
                TokenType.VOLTAGE_SENSE, TokenType.BIDIRECTIONAL, TokenType.IDENTIFIER,
            ):
                mode_val = mode_tok.value or mode_tok.raw_text
                self._advance()
            else:
                raise ParseError(f"Invalid route mode '{mode_tok.raw_text}'", mode_tok.line, mode_tok.column)

        if self._current().raw_text == "with" or self._current().type == TokenType.LBRACE:
            if self._current().raw_text == "with":
                self._advance()
            self._expect(TokenType.LBRACE, "route properties '{'")
            while not self._match(TokenType.RBRACE):
                if self._current().type == TokenType.EOF:
                    raise ParseError("Unterminated route properties block", tok.line, tok.column)
                pk = self._expect_identifier("route property name")
                self._expect(TokenType.COLON, "route property colon")
                pv = self.parse_expression()
                self._match(TokenType.SEMICOLON)
                properties[pk.value if isinstance(pk.value, str) else pk.raw_text] = pv

        self._expect(TokenType.SEMICOLON, "route declaration semicolon")
        return self._finish_node(
            RouteDeclNode(name=name, source=source, target=target, mode=mode_val, properties=properties),
            tok,
        )

    def _parse_safety_block(self) -> SafetyBlockNode:
        tok = self._expect(TokenType.SAFETY, "safety block")
        self._expect(TokenType.LBRACE, "safety block opening '{'")
        properties: Dict[str, ASTNode] = {}
        while not self._match(TokenType.RBRACE):
            if self._current().type == TokenType.EOF:
                raise ParseError("Unterminated safety block, missing '}'", tok.line, tok.column)
            prop_tok = self._expect_identifier("safety property name")
            self._expect(TokenType.COLON, "safety property colon")
            prop_val = self.parse_expression()
            self._match(TokenType.SEMICOLON)
            pname = prop_tok.value if isinstance(prop_tok.value, str) else prop_tok.raw_text
            properties[pname] = prop_val
        self._match(TokenType.SEMICOLON)
        return self._finish_node(SafetyBlockNode(properties=properties), tok)

    def _parse_const_decl(self) -> ConstDeclNode:
        tok = self._expect(TokenType.CONST, "const declaration")
        name_tok = self._expect_identifier("constant name")
        type_name: Optional[str] = None
        if self._match(TokenType.COLON):
            type_name = self._parse_type_name()
        self._expect(TokenType.ASSIGN, "constant assignment '='")
        init_expr = self.parse_expression()
        self._expect(TokenType.SEMICOLON, "const declaration semicolon")
        return self._finish_node(
            ConstDeclNode(
                name=name_tok.value,
                is_mut=False,
                type_name=type_name,
                initializer=init_expr,
            ),
            tok,
        )

    def _parse_grid_decl(self) -> GridDeclNode:
        tok = self._expect(TokenType.GRID, "grid declaration")
        name_tok = self._expect_identifier("grid name")
        node = GridDeclNode(name=name_tok.value, line=tok.line, column=tok.column)

        curr = self._current()
        if curr.type == TokenType.LBRACKET:
            # Array syntax: grid mea[8, 8]; or grid mea[64];
            self._advance() # [
            first_dim = self.parse_expression()
            second_dim = None
            if self._match(TokenType.COMMA):
                second_dim = self.parse_expression()
            self._expect(TokenType.RBRACKET, "grid dimensions")
            self._expect(TokenType.SEMICOLON, "grid declaration end")

            if second_dim is not None:
                node.rows = first_dim
                node.cols = second_dim
            else:
                node.rows = first_dim
                node.cols = None
            return self._finish_node(node, tok)

        elif curr.type == TokenType.LBRACE:
            # Block property syntax: grid mea { rows: 8; cols: 8; pitch: 200um; }
            self._advance() # {
            while not self._match(TokenType.RBRACE):
                prop_name_tok = self._expect_identifier("grid property name")
                self._expect(TokenType.COLON, "grid property colon")
                prop_val = self.parse_expression()
                self._expect(TokenType.SEMICOLON, "grid property semicolon")

                pname = prop_name_tok.value
                if pname == "rows":
                    node.rows = prop_val
                elif pname == "cols":
                    node.cols = prop_val
                elif pname == "pitch":
                    node.pitch = prop_val
                elif pname == "base_voltage":
                    node.base_voltage = prop_val
            return self._finish_node(node, tok)
        else:
            raise ParseError(
                f"Expected '[' or '{{' after grid identifier '{name_tok.value}'",
                curr.line,
                curr.column,
                expected="[ or {",
                found=curr.type.name
            )

    def _parse_channel_decl(self) -> ChannelDeclNode:
        tok = self._expect(TokenType.CHANNEL, "channel declaration")
        name_tok = self._expect_identifier("channel name")
        self._expect(TokenType.ASSIGN, "channel assignment '='")

        # Target can be: mea[0, 2], mea[0], or [0 .. 15]
        target = self.parse_expression()

        mode_val: Optional[str] = None
        if self._match(TokenType.MODE):
            self._expect(TokenType.COLON, "channel mode colon")
            mode_tok = self._current()
            if mode_tok.type in (
                TokenType.BIPHASIC_STIM,
                TokenType.SPIKE_READOUT,
                TokenType.VOLTAGE_SENSE,
                TokenType.BIDIRECTIONAL,
                TokenType.IDENTIFIER,
            ):
                mode_val = mode_tok.value or mode_tok.raw_text
                self._advance()
            else:
                raise ParseError(
                    f"Invalid channel mode '{mode_tok.raw_text}'",
                    mode_tok.line,
                    mode_tok.column
                )

        self._expect(TokenType.SEMICOLON, "channel declaration semicolon")
        return self._finish_node(ChannelDeclNode(name=name_tok.value, target=target, mode=mode_val), tok)

    # =========================================================================
    # Function & Stream Declarations
    # =========================================================================

    def _parse_fn_decl(self) -> FnDeclNode:
        tok = self._expect(TokenType.FN, "function declaration")
        name_tok = self._expect_identifier("function name")
        self._expect(TokenType.LPAREN, "function parameter list")

        params: List[ParamNode] = []
        if self._current().type != TokenType.RPAREN:
            while True:
                p_name_tok = self._expect_identifier("parameter name")
                self._expect(TokenType.COLON, "parameter colon")
                p_type = self._parse_type_name()
                p_end = self._last_token or p_name_tok
                params.append(self._finish_node(ParamNode(name=p_name_tok.value, type_name=p_type), p_name_tok, p_end))
                if not self._match(TokenType.COMMA):
                    break

        self._expect(TokenType.RPAREN, "function parameter list end")

        return_type: Optional[str] = None
        if self._match(TokenType.ARROW_RIGHT):
            return_type = self._parse_type_name()

        body = self._parse_block()
        return self._finish_node(
            FnDeclNode(
                name=name_tok.value,
                params=params,
                return_type=return_type,
                body=body,
            ),
            tok,
        )

    def _parse_stream_decl(self) -> StreamDeclNode:
        tok = self._expect(TokenType.STREAM, "stream declaration")
        name_tok = self._expect(TokenType.IDENTIFIER, "stream name")
        self._expect(TokenType.LBRACE, "stream block opening")

        items: List[StreamItemNode] = []
        while not self._match(TokenType.RBRACE):
            item_tok = self._current()
            if self._match(TokenType.BIND):
                left_tok = self._expect_identifier("bind source")
                if self._match(TokenType.ARROW_RIGHT):
                    right_tok = self._expect_identifier("bind target")
                    semi_tok = self._expect(TokenType.SEMICOLON, "bind statement semicolon")
                    items.append(self._finish_node(
                        StreamItemNode(
                            kind="bind_out",
                            left=left_tok.value,
                            right=right_tok.value,
                        ),
                        item_tok,
                        semi_tok,
                    ))
                elif self._match(TokenType.ARROW_LEFT):
                    right_tok = self._expect_identifier("bind source")
                    semi_tok = self._expect(TokenType.SEMICOLON, "bind statement semicolon")
                    items.append(self._finish_node(
                        StreamItemNode(
                            kind="bind_in",
                            left=left_tok.value,
                            right=right_tok.value,
                        ),
                        item_tok,
                        semi_tok,
                    ))
                else:
                    raise ParseError("Expected '->' or '<-' in bind statement", self._current().line, self._current().column)
            elif self._match(TokenType.CYCLE):
                cycle_block = self._parse_block()
                items.append(self._finish_node(
                    StreamItemNode(
                        kind="cycle",
                        cycle_block=cycle_block,
                    ),
                    item_tok,
                ))
            else:
                raise ParseError(
                    f"Unexpected token '{self._current().raw_text}' in stream declaration",
                    self._current().line,
                    self._current().column
                )

        return self._finish_node(StreamDeclNode(name=name_tok.value, items=items), tok)

    def _format_type_size_expr(self, expr: ASTNode) -> str:
        if isinstance(expr, LiteralNode):
            return str(expr.value)
        if isinstance(expr, IdentifierNode):
            return expr.name
        if isinstance(expr, UnaryOpNode):
            return f"{expr.op}{self._format_type_size_expr(expr.operand)}"
        if isinstance(expr, BinaryOpNode):
            return f"({self._format_type_size_expr(expr.left)} {expr.op} {self._format_type_size_expr(expr.right)})"
        if isinstance(expr, PhysicalLiteralNode):
            return f"{expr.magnitude}{expr.unit_suffix}"
        return str(expr)

    def _parse_type_name(self) -> str:
        curr = self._current()
        if self._match(TokenType.LBRACKET):
            elem_type = self._parse_type_name()
            self._expect(TokenType.SEMICOLON, "fixed-size array type ';'")
            size_expr = self.parse_expression()
            self._expect(TokenType.RBRACKET, "fixed-size array type ']'")
            size_str = self._format_type_size_expr(size_expr)
            return f"[{elem_type}; {size_str}]"

        type_tokens = (
            TokenType.INT, TokenType.FLOAT, TokenType.BOOL, TokenType.STRING,
            TokenType.CHANNEL, TokenType.GRID,
            TokenType.PUMP, TokenType.VALVE, TokenType.MOTOR,
            TokenType.SENSOR, TokenType.ACTUATOR, TokenType.PORT,
            TokenType.ORGANOID, TokenType.TISSUE, TokenType.REGION,
            TokenType.TYPE_VOLTAGE, TokenType.TYPE_CURRENT, TokenType.TYPE_TIME,
            TokenType.TYPE_FREQUENCY, TokenType.TYPE_LENGTH, TokenType.TYPE_CHARGE,
            TokenType.TYPE_RESISTANCE, TokenType.TYPE_CONDUCTANCE,
            TokenType.TYPE_AREA, TokenType.TYPE_VOLUME, TokenType.TYPE_FLOW_RATE,
            TokenType.TYPE_PRESSURE, TokenType.TYPE_TEMPERATURE, TokenType.TYPE_CONCENTRATION,
            TokenType.IDENTIFIER
        )
        if curr.type in type_tokens:
            self._advance()
            return curr.raw_text or curr.value
        raise ParseError(f"Expected type name, found '{curr.raw_text}'", curr.line, curr.column)

    # =========================================================================
    # Statements
    # =========================================================================

    def _is_array_typed_var_decl(self) -> bool:
        """Lookahead for C-style fixed-size array variable declaration: [T; N] name [= expr];"""
        if self._current().type != TokenType.LBRACKET:
            return False
        depth = 0
        has_semicolon = False
        idx = self.cursor
        while idx < len(self.tokens):
            tt = self.tokens[idx].type
            if tt == TokenType.LBRACKET:
                depth += 1
            elif tt == TokenType.RBRACKET:
                depth -= 1
                if depth == 0:
                    if has_semicolon and idx + 2 < len(self.tokens):
                        name_tok = self.tokens[idx + 1]
                        after_tok = self.tokens[idx + 2]
                        return (
                            self._is_identifier_token(name_tok)
                            and after_tok.type in (TokenType.ASSIGN, TokenType.SEMICOLON)
                        )
                    return False
            elif tt == TokenType.SEMICOLON and depth == 1:
                has_semicolon = True
            elif tt == TokenType.EOF:
                return False
            idx += 1
        return False

    def _parse_statement(self) -> ASTNode:
        curr = self._current()

        # Block statement
        if curr.type == TokenType.LBRACE:
            return self._parse_block()

        # let [mut] x [: type] = expr;
        if curr.type == TokenType.LET:
            return self._parse_let_statement()

        # const x [: type] = expr;
        if curr.type == TokenType.CONST:
            return self._parse_const_decl()

        # C/Rust-style array typed declaration: [float; 16] win [= expr];
        if curr.type == TokenType.LBRACKET and self._is_array_typed_var_decl():
            return self._parse_typed_var_decl()

        # C/Rust-style typed declaration: int x = 0; float y = 1.0; Voltage v;
        if curr.type in (
            TokenType.INT, TokenType.FLOAT, TokenType.BOOL, TokenType.STRING,
            TokenType.TYPE_VOLTAGE, TokenType.TYPE_CURRENT, TokenType.TYPE_TIME,
            TokenType.TYPE_FREQUENCY, TokenType.TYPE_LENGTH, TokenType.TYPE_CHARGE,
            TokenType.TYPE_RESISTANCE, TokenType.TYPE_CONDUCTANCE,
            TokenType.TYPE_AREA, TokenType.TYPE_VOLUME, TokenType.TYPE_FLOW_RATE,
            TokenType.TYPE_PRESSURE, TokenType.TYPE_TEMPERATURE, TokenType.TYPE_CONCENTRATION,
        ) and self._is_identifier_token(self._peek(1)) and self._peek(2).type in (TokenType.ASSIGN, TokenType.SEMICOLON):
            return self._parse_typed_var_decl()

        # stim_biphasic(...)
        if curr.type == TokenType.STIM_BIPHASIC:
            return self._parse_stim_statement()

        # set_blanking(duration_ms) or set_blanking(channel, duration_ms)
        if curr.type == TokenType.SET_BLANKING:
            return self._parse_set_blanking_statement()

        # valve_open(v), valve_close(v), valve_set(v, state)
        if curr.type in (TokenType.VALVE_OPEN, TokenType.VALVE_CLOSE, TokenType.VALVE_SET):
            return self._parse_valve_statement()

        # modulate_stdp(...)
        if curr.type == TokenType.MODULATE_STDP:
            return self._parse_modulate_statement()

        # sync_tick [()];
        if curr.type == TokenType.SYNC_TICK:
            return self._parse_sync_tick_statement()

        # safety { ... }
        if curr.type == TokenType.SAFETY and self._peek(1).type == TokenType.LBRACE:
            return self._parse_safety_block()

        # Block-level hardware topology declarations
        if curr.type in (TokenType.ORGANOID, TokenType.TISSUE) and self._is_identifier_token(self._peek(1)) and self._peek(2).type in (
            TokenType.LBRACE, TokenType.LBRACKET, TokenType.SEMICOLON
        ):
            return self._parse_organoid_decl()

        if curr.type == TokenType.PORT and self._is_identifier_token(self._peek(1)):
            return self._parse_port_decl()

        if curr.type in (
            TokenType.PUMP, TokenType.VALVE, TokenType.MOTOR,
            TokenType.SENSOR, TokenType.ACTUATOR
        ) and self._is_identifier_token(self._peek(1)):
            return self._parse_hardware_decl()

        # region / route inside blocks
        if curr.type in (TokenType.REGION, TokenType.CHANNEL_GROUP) and self._is_identifier_token(self._peek(1)):
            return self._parse_region_decl()

        if curr.type == TokenType.ROUTE and (
            self._is_identifier_token(self._peek(1)) or self._peek(1).type == TokenType.LBRACKET
        ):
            return self._parse_route_decl()

        # if (...) ... [else ...]
        if curr.type == TokenType.IF:
            return self._parse_if_statement()

        # while (...) [max_iter N] ...
        if curr.type == TokenType.WHILE:
            return self._parse_while_statement()

        # for identifier in start .. end [max_iter N] ...
        if curr.type == TokenType.FOR:
            return self._parse_for_statement()

        # break;
        if curr.type == TokenType.BREAK:
            tok = self._advance()
            self._expect(TokenType.SEMICOLON, "break semicolon")
            return self._finish_node(BreakStmtNode(), tok)

        # continue;
        if curr.type == TokenType.CONTINUE:
            tok = self._advance()
            self._expect(TokenType.SEMICOLON, "continue semicolon")
            return self._finish_node(ContinueStmtNode(), tok)

        # return [expr];
        if curr.type == TokenType.RETURN:
            return self._parse_return_statement()

        # Assignment or Expression Statement
        return self._parse_assign_or_expr_statement()

    def _parse_block(self) -> BlockNode:
        tok = self._expect(TokenType.LBRACE, "block opening '{'")
        stmts: List[ASTNode] = []
        while not self._match(TokenType.RBRACE):
            if self._current().type == TokenType.EOF:
                raise ParseError("Unterminated block statement, missing '}'", tok.line, tok.column)
            stmt = self._parse_statement()
            if stmt is not None:
                stmts.append(stmt)
        return self._finish_node(BlockNode(statements=stmts), tok)

    def _parse_let_statement(self) -> LetStmtNode:
        tok = self._expect(TokenType.LET, "let statement")
        is_mut = self._match(TokenType.MUT)
        name_tok = self._expect_identifier("variable name")

        type_name: Optional[str] = None
        if self._match(TokenType.COLON):
            type_name = self._parse_type_name()

        self._expect(TokenType.ASSIGN, "assignment '='")
        init_expr = self.parse_expression()
        self._expect(TokenType.SEMICOLON, "let statement semicolon")
        return self._finish_node(
            LetStmtNode(
                name=name_tok.value,
                is_mut=is_mut,
                type_name=type_name,
                initializer=init_expr,
            ),
            tok,
        )

    def _parse_typed_var_decl(self) -> LetStmtNode:
        start_tok = self._current()
        type_name = self._parse_type_name()
        name_tok = self._expect_identifier("variable name")
        init_expr = None
        if self._match(TokenType.ASSIGN):
            init_expr = self.parse_expression()
        self._expect(TokenType.SEMICOLON, "variable declaration semicolon")
        return self._finish_node(
            LetStmtNode(
                name=name_tok.value,
                is_mut=True,
                type_name=type_name,
                initializer=init_expr,
                is_typed_decl=True,
            ),
            start_tok,
        )

    def _parse_stim_statement(self) -> StimStmtNode:
        tok = self._expect(TokenType.STIM_BIPHASIC, "stim_biphasic call")
        self._expect(TokenType.LPAREN, "stim_biphasic arguments '('")

        pos_args: List[ASTNode] = []
        named_args: Dict[str, ASTNode] = {}
        saw_named = False

        alias_map = {
            "ch": "ch",
            "channel": "ch",
            "amp": "amp",
            "voltage": "amp",
            "amp2": "amp2",
            "voltage2": "amp2",
            "phase2_amp": "amp2",
            "dur": "dur",
            "phase1": "dur",
            "dur2": "dur2",
            "phase2": "dur2",
            "interphase": "interphase",
        }

        if self._current().type != TokenType.RPAREN:
            while True:
                curr = self._current()
                if self._is_identifier_token(curr) and self._peek(1).type == TokenType.COLON:
                    saw_named = True
                    key_tok = self._advance()
                    self._advance()  # :
                    raw_key = key_tok.raw_text or key_tok.value
                    canon_key = alias_map.get(raw_key)
                    if canon_key is None:
                        raise ParseError(
                            f"Unknown named argument '{raw_key}' in stim_biphasic",
                            key_tok.line,
                            key_tok.column,
                        )
                    if canon_key in named_args:
                        raise ParseError(
                            f"Duplicate argument '{raw_key}' in stim_biphasic",
                            key_tok.line,
                            key_tok.column,
                        )
                    named_args[canon_key] = self.parse_expression()
                else:
                    if saw_named:
                        raise ParseError(
                            "Positional argument cannot follow named argument in stim_biphasic",
                            curr.line,
                            curr.column,
                        )
                    pos_args.append(self.parse_expression())

                if not self._match(TokenType.COMMA):
                    break

        self._expect(TokenType.RPAREN, "stim_biphasic closing ')'")
        self._expect(TokenType.SEMICOLON, "stim_biphasic semicolon")

        if saw_named:
            if pos_args:
                pos_order = ("ch", "amp", "dur", "dur2", "interphase", "amp2")
                if len(pos_args) > len(pos_order):
                    raise ParseError(
                        f"Too many positional arguments in stim_biphasic (got {len(pos_args)})",
                        tok.line,
                        tok.column,
                    )
                for idx, pos_expr in enumerate(pos_args):
                    pname = pos_order[idx]
                    if pname in named_args:
                        raise ParseError(
                            f"Duplicate argument '{pname}' in stim_biphasic (both positional and named)",
                            tok.line,
                            tok.column,
                        )
                    named_args[pname] = pos_expr
            for req in ("ch", "amp", "dur"):
                if req not in named_args:
                    raise ParseError(
                        f"Missing required named argument '{req}' in stim_biphasic",
                        tok.line,
                        tok.column,
                    )
            channel = named_args["ch"]
            voltage = named_args["amp"]
            phase1 = named_args["dur"]
            phase2 = named_args.get("dur2")
            if phase2 is None:
                phase2 = copy.copy(phase1)
                phase2.node_id = _alloc_node_id()
            interphase = named_args.get("interphase")
            voltage2 = named_args.get("amp2")
        else:
            if len(pos_args) not in (4, 5, 6):
                raise ParseError(
                    f"stim_biphasic expects 4, 5, or 6 positional arguments, got {len(pos_args)}",
                    tok.line,
                    tok.column,
                )
            channel = pos_args[0]
            voltage = pos_args[1]
            phase1 = pos_args[2]
            phase2 = pos_args[3]
            interphase = pos_args[4] if len(pos_args) >= 5 else None
            voltage2 = pos_args[5] if len(pos_args) >= 6 else None

        return self._finish_node(
            StimStmtNode(
                channel=channel,
                voltage=voltage,
                phase1=phase1,
                phase2=phase2,
                interphase=interphase,
                voltage2=voltage2,
            ),
            tok,
        )

    def _parse_set_blanking_statement(self) -> SetBlankingStmtNode:
        """Parse: set_blanking(duration_ms) or set_blanking(channel, duration_ms)"""
        tok = self._expect(TokenType.SET_BLANKING, "set_blanking call")
        self._expect(TokenType.LPAREN, "set_blanking arguments '('")
        args: List[ASTNode] = []
        if self._current().type != TokenType.RPAREN:
            while True:
                args.append(self.parse_expression())
                if not self._match(TokenType.COMMA):
                    break
        self._expect(TokenType.RPAREN, "set_blanking closing ')'")
        self._expect(TokenType.SEMICOLON, "set_blanking semicolon")

        if len(args) == 1:
            channel_node = None
            duration_node = args[0]
        elif len(args) == 2:
            channel_node = args[0]
            duration_node = args[1]
        else:
            raise ParseError(
                f"set_blanking expects 1 or 2 arguments, got {len(args)}",
                tok.line,
                tok.column,
            )

        return self._finish_node(
            SetBlankingStmtNode(
                channel=channel_node,
                duration=duration_node,
            ),
            tok,
        )

    def _parse_valve_statement(self) -> ValveStmtNode:
        """Parse: valve_open(v), valve_close(v), valve_set(v, state)"""
        tok = self._advance()
        func_name = tok.raw_text or tok.value
        self._expect(TokenType.LPAREN, f"{func_name} arguments '('")
        args: List[ASTNode] = []
        if self._current().type != TokenType.RPAREN:
            while True:
                args.append(self.parse_expression())
                if not self._match(TokenType.COMMA):
                    break
        self._expect(TokenType.RPAREN, f"{func_name} closing ')'")
        self._expect(TokenType.SEMICOLON, f"{func_name} semicolon")

        if tok.type == TokenType.VALVE_OPEN:
            if len(args) != 1:
                raise ParseError(f"valve_open expects exactly 1 argument, got {len(args)}", tok.line, tok.column)
            return self._finish_node(ValveStmtNode(action="open", valve_id=args[0], state=None, op_kind="valve_open"), tok)
        elif tok.type == TokenType.VALVE_CLOSE:
            if len(args) != 1:
                raise ParseError(f"valve_close expects exactly 1 argument, got {len(args)}", tok.line, tok.column)
            return self._finish_node(ValveStmtNode(action="close", valve_id=args[0], state=None, op_kind="valve_close"), tok)
        else:
            if len(args) != 2:
                raise ParseError(f"valve_set expects exactly 2 arguments, got {len(args)}", tok.line, tok.column)
            return self._finish_node(ValveStmtNode(action="set", valve_id=args[0], state=args[1], op_kind="valve_set"), tok)

    def _parse_modulate_statement(self) -> ModulateStmtNode:
        tok = self._expect(TokenType.MODULATE_STDP, "modulate_stdp call")
        self._expect(TokenType.LPAREN, "modulate_stdp arguments '('")

        args: List[ASTNode] = []
        if self._current().type != TokenType.RPAREN:
            while True:
                args.append(self.parse_expression())
                if not self._match(TokenType.COMMA):
                    break

        self._expect(TokenType.RPAREN, "modulate_stdp closing ')'")
        self._expect(TokenType.SEMICOLON, "modulate_stdp semicolon")
        return self._finish_node(ModulateStmtNode(args=args), tok)

    def _parse_sync_tick_statement(self) -> SyncTickStmtNode:
        tok = self._expect(TokenType.SYNC_TICK, "sync_tick statement")
        count: Optional[ASTNode] = None
        if self._match(TokenType.LPAREN):
            if self._current().type != TokenType.RPAREN:
                count = self.parse_expression()
            self._expect(TokenType.RPAREN, "sync_tick closing ')'")
        self._expect(TokenType.SEMICOLON, "sync_tick semicolon")
        return self._finish_node(SyncTickStmtNode(count=count), tok)

    def _parse_if_statement(self) -> IfStmtNode:
        tok = self._expect(TokenType.IF, "if statement")
        self._expect(TokenType.LPAREN, "if condition opening '('")
        cond = self.parse_expression()
        self._expect(TokenType.RPAREN, "if condition closing ')'")

        then_block = self._parse_block()
        else_block: Optional[ASTNode] = None

        if self._match(TokenType.ELSE):
            if self._current().type == TokenType.IF:
                else_block = self._parse_if_statement()
            else:
                else_block = self._parse_block()

        return self._finish_node(
            IfStmtNode(
                condition=cond,
                then_block=then_block,
                else_block=else_block,
            ),
            tok,
        )

    def _parse_while_statement(self) -> WhileStmtNode:
        tok = self._expect(TokenType.WHILE, "while statement")
        self._expect(TokenType.LPAREN, "while condition opening '('")
        cond = self.parse_expression()
        self._expect(TokenType.RPAREN, "while condition closing ')'")
        max_iter: Optional[ASTNode] = None
        if self._match(TokenType.MAX_ITER):
            self._match(TokenType.COLON)
            max_iter = self.parse_expression()
        body = self._parse_block()
        return self._finish_node(WhileStmtNode(condition=cond, body=body, max_iter=max_iter), tok)

    def _parse_for_statement(self) -> ForStmtNode:
        tok = self._expect(TokenType.FOR, "for statement")
        var_tok = self._expect_identifier("for loop variable")
        self._expect(TokenType.IN, "for loop 'in'")
        range_start = self.parse_expression()
        self._expect(TokenType.DOT_DOT, "range '..'")
        range_end = self.parse_expression()
        max_iter: Optional[ASTNode] = None
        if self._match(TokenType.MAX_ITER):
            self._match(TokenType.COLON)
            max_iter = self.parse_expression()
        body = self._parse_block()
        return self._finish_node(
            ForStmtNode(
                var_name=var_tok.value,
                range_start=range_start,
                range_end=range_end,
                body=body,
                max_iter=max_iter,
            ),
            tok,
        )

    def _parse_return_statement(self) -> ReturnStmtNode:
        tok = self._expect(TokenType.RETURN, "return statement")
        val: Optional[ASTNode] = None
        if self._current().type != TokenType.SEMICOLON:
            val = self.parse_expression()
        self._expect(TokenType.SEMICOLON, "return statement semicolon")
        return self._finish_node(ReturnStmtNode(value=val), tok)

    def _parse_assign_or_expr_statement(self) -> ASTNode:
        start_tok = self._current()
        expr = self.parse_expression()

        # Check if this expression is followed by '='
        if self._match(TokenType.ASSIGN):
            if not isinstance(expr, (IdentifierNode, IndexNode, MemberAccessNode)):
                raise ParseError(
                    f"Invalid assignment target at line {start_tok.line}, column {start_tok.column}",
                    start_tok.line,
                    start_tok.column
                )
            val = self.parse_expression()
            self._expect(TokenType.SEMICOLON, "assignment semicolon")
            return self._finish_node(AssignStmtNode(target=expr, value=val), start_tok)

        self._expect(TokenType.SEMICOLON, "expression statement semicolon")
        return self._finish_node(ExprStmtNode(expr=expr), start_tok)

    # =========================================================================
    # Pratt Expression Parser
    # =========================================================================

    def parse_expression(self, min_bp: int = 0) -> ASTNode:
        """Pratt precedence climbing expression parser."""
        token = self._advance()
        left = self._parse_prefix(token)

        while True:
            curr = self._current()
            if curr.type == TokenType.EOF or curr.type in (
                TokenType.SEMICOLON, TokenType.RPAREN, TokenType.RBRACKET,
                TokenType.RBRACE, TokenType.COMMA, TokenType.COLON, TokenType.DOT_DOT
            ):
                break

            # Handle immediate unit suffix following a numeric literal on the SAME line (e.g. 1.0 V or 50 uL/min)
            if isinstance(left, LiteralNode) and left.type_name in ("int", "float"):
                if curr.type == TokenType.IDENTIFIER and curr.line == left.line:
                    unit_text = curr.raw_text or curr.value
                    # Check contiguous 3-token compound unit (e.g. 50 uL/min or 50 mL/min) before single token
                    if unit_text in ("uL", "mL"):
                        slash_tok = self._peek(1)
                        min_tok = self._peek(2)
                        if (
                            slash_tok.type == TokenType.SLASH
                            and slash_tok.line == curr.line
                            and slash_tok.column == curr.column + len(unit_text)
                            and min_tok.type == TokenType.IDENTIFIER
                            and (min_tok.raw_text or min_tok.value) == "min"
                            and min_tok.line == slash_tok.line
                            and min_tok.column == slash_tok.column + 1
                        ):
                            self._advance()
                            self._advance()
                            self._advance()
                            compound_unit = f"{unit_text}/min"
                            dim, scale = UNIT_SUFFIXES[compound_unit]
                            mag = float(left.value)
                            left = self._finish_node(
                                PhysicalLiteralNode(
                                    magnitude=mag,
                                    dimension=dim,
                                    si_value=mag * scale,
                                    unit_suffix=compound_unit,
                                ),
                                token,
                                min_tok,
                            )
                            continue
                    if unit_text in UNIT_SUFFIXES:
                        unit_tok = self._advance()
                        dim, scale = UNIT_SUFFIXES[unit_text]
                        mag = float(left.value)
                        left = self._finish_node(
                            PhysicalLiteralNode(
                                magnitude=mag,
                                dimension=dim,
                                si_value=mag * scale,
                                unit_suffix=unit_text,
                            ),
                            token,
                            unit_tok,
                        )
                        continue

            # Infix Member Access: left.member
            if curr.type == TokenType.DOT:
                if POSTFIX_BINDING_POWER < min_bp:
                    break
                self._advance()  # .
                member_tok = self._expect_identifier("member access name")
                member_name = member_tok.value if isinstance(member_tok.value, str) else member_tok.raw_text
                left = self._finish_node(
                    MemberAccessNode(obj=left, member=member_name),
                    token,
                    member_tok,
                )
                continue

            # Infix Function Call: left(...)
            if curr.type == TokenType.LPAREN:
                if POSTFIX_BINDING_POWER < min_bp:
                    break
                self._advance() # (
                args: List[ASTNode] = []
                if self._current().type != TokenType.RPAREN:
                    while True:
                        args.append(self.parse_expression(0))
                        if not self._match(TokenType.COMMA):
                            break
                rparen_tok = self._expect(TokenType.RPAREN, "call argument closing ')'")
                left = self._finish_node(CallNode(callee=left, args=args), token, rparen_tok)
                continue

            # Infix Indexing or 2D Region Slice: left[...] or left[r, c] or left[r0..r1, c0..c1]
            if curr.type == TokenType.LBRACKET:
                if POSTFIX_BINDING_POWER < min_bp:
                    break
                self._advance() # [
                indices: List[ASTNode] = []
                has_slice = False
                while True:
                    elem_start = self._current()
                    elem = self.parse_expression(0)
                    if self._match(TokenType.DOT_DOT):
                        end_expr = self.parse_expression(0)
                        elem = self._finish_node(RangeNode(start=elem, end=end_expr), elem_start)
                        has_slice = True
                    indices.append(elem)
                    if not self._match(TokenType.COMMA):
                        break
                rbracket_tok = self._expect(TokenType.RBRACKET, "indexing closing ']'")
                if has_slice:
                    left = self._finish_node(RegionSliceNode(target=left, slices=indices), token, rbracket_tok)
                else:
                    left = self._finish_node(IndexNode(target=left, indices=indices), token, rbracket_tok)
                continue

            # Standard Binary Infix Operators
            if curr.type in INFIX_BINDING_POWERS:
                l_bp, r_bp = INFIX_BINDING_POWERS[curr.type]
                if l_bp < min_bp:
                    break
                op_tok = self._advance()
                right = self.parse_expression(r_bp)
                left = self._finish_node(
                    BinaryOpNode(
                        left=left,
                        op=op_tok.raw_text,
                        right=right,
                    ),
                    token,
                )
                continue

            break

        return left

    def _parse_prefix(self, token: Token) -> ASTNode:
        """Parses prefix expressions: literals, unary operators, grouping, identifiers."""
        # Unary operators: +, -, !
        if token.type in (TokenType.PLUS, TokenType.MINUS, TokenType.NOT):
            operand = self.parse_expression(PREFIX_BINDING_POWER)
            return self._finish_node(UnaryOpNode(op=token.raw_text, operand=operand), token)

        # Parenthesized expression: (expr)
        if token.type == TokenType.LPAREN:
            expr = self.parse_expression(0)
            self._expect(TokenType.RPAREN, "closing ')'")
            return expr

        # Range literal, array literal, repeat array literal, or bracketed expression
        if token.type == TokenType.LBRACKET:
            if self._match(TokenType.RBRACKET):
                return self._finish_node(ArrayLiteralNode(elements=[]), token)
            start_expr = self.parse_expression(0)
            if self._match(TokenType.DOT_DOT):
                end_expr = self.parse_expression(0)
                rbracket_tok = self._expect(TokenType.RBRACKET, "range closing ']'")
                return self._finish_node(RangeNode(start=start_expr, end=end_expr), token, rbracket_tok)
            if self._match(TokenType.SEMICOLON):
                count_expr = self.parse_expression(0)
                rbracket_tok = self._expect(TokenType.RBRACKET, "array repeat closing ']'")
                return self._finish_node(ArrayRepeatNode(value=start_expr, count=count_expr), token, rbracket_tok)
            if self._match(TokenType.COMMA):
                elements: List[ASTNode] = [start_expr]
                while True:
                    elements.append(self.parse_expression(0))
                    if not self._match(TokenType.COMMA):
                        break
                rbracket_tok = self._expect(TokenType.RBRACKET, "array literal closing ']'")
                return self._finish_node(ArrayLiteralNode(elements=elements), token, rbracket_tok)
            self._expect(TokenType.RBRACKET, "closing ']'")
            return start_expr

        # Integer literal
        if token.type == TokenType.INT_LIT:
            return self._finish_node(LiteralNode(value=token.value, type_name="int"), token)

        # Float literal
        if token.type == TokenType.FLOAT_LIT:
            return self._finish_node(LiteralNode(value=token.value, type_name="float"), token)

        # Boolean literal
        if token.type == TokenType.BOOL_LIT:
            return self._finish_node(LiteralNode(value=token.value, type_name="bool"), token)

        # String literal
        if token.type == TokenType.STRING_LIT:
            return self._finish_node(LiteralNode(value=token.value, type_name="string"), token)

        # Physical literal with immediate suffix (e.g. 10ms, 0.5V)
        if token.type == TokenType.PHYSICAL_LIT:
            suffix = token.unit_suffix
            if not suffix:
                for s in SORTED_UNIT_SUFFIXES:
                    if token.raw_text.endswith(s):
                        suffix = s
                        break
            return self._finish_node(
                PhysicalLiteralNode(
                    magnitude=float(token.value),
                    dimension=token.dimension,
                    si_value=float(token.si_value) if token.si_value is not None else float(token.value),
                    unit_suffix=suffix,
                ),
                token,
            )

        # Built-in Domain Expression Calls (excluding statement-only valve_* primitives)
        if token.type in (
            TokenType.READ_SPIKES,
            TokenType.READ_VOLTAGE,
            TokenType.POP_FIRING_RATE,
            TokenType.READ_POPULATION_RATE,
            TokenType.PUMP_SET_RATE,
            TokenType.PUMP_DISPENSE,
            TokenType.MOTOR_STEP,
            TokenType.READ_PRESSURE,
            TokenType.READ_TEMPERATURE,
        ):
            func_name = token.raw_text
            self._expect(TokenType.LPAREN, f"{func_name} arguments '('")
            args: List[ASTNode] = []
            if self._current().type != TokenType.RPAREN:
                while True:
                    args.append(self.parse_expression(0))
                    if not self._match(TokenType.COMMA):
                        break
            rparen_tok = self._expect(TokenType.RPAREN, f"{func_name} closing ')'")
            return self._finish_node(DomainCallNode(func_name=func_name, args=args), token, rparen_tok)

        # Standard Identifier or contextual keyword used as expression
        if self._is_identifier_token(token):
            name = token.raw_text or token.value
            return self._finish_node(IdentifierNode(name=name), token)

        # Type conversion calls: int(expr), float(expr)
        if token.type in (TokenType.INT, TokenType.FLOAT, TokenType.BOOL, TokenType.STRING):
            if self._current().type == TokenType.LPAREN:
                # Type cast expression: float(spikes)
                self._advance() # (
                arg = self.parse_expression(0)
                rparen_tok = self._expect(TokenType.RPAREN, "cast closing ')'")
                return self._finish_node(
                    CallNode(
                        callee=self._finish_node(IdentifierNode(name=token.raw_text), token),
                        args=[arg],
                    ),
                    token,
                    rparen_tok,
                )
            return self._finish_node(IdentifierNode(name=token.raw_text), token)

        raise ParseError(
            f"Expected expression, found '{token.raw_text or token.type.name}'",
            token.line,
            token.column
        )
