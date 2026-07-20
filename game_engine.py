"""Game engine for Erdos Invasion - manages game state, turns, and rules."""
import math
from enum import Enum, auto
from dataclasses import dataclass, field
from clique_engine import find_all_cliques, find_first_clique, count_cliques, build_color_adjacency

class GameMode(Enum):
    CLASSIC = auto()        # Earth vs Aliens - P1 wins if any K_k forms
    COLOR_RACE = auto()     # Red vs Blue - first to form K_k in their color wins
    SURVIVAL = auto()       # Track turn T when first K_k emerges
    CLIQUE_MIN = auto()     # Maximize vs minimize total K_k count

class GamePhase(Enum):
    SETUP = auto()
    DRAFT = auto()          # Distance class draft (macro phase)
    PERTURBATION = auto()   # Individual edge flipping (micro phase)
    HALF_TIME = auto()
    GAME_OVER = auto()

class EdgeColor(Enum):
    UNASSIGNED = 0
    RED = 1
    BLUE = 2

@dataclass
class GameConfig:
    k: int = 5              # Target clique size
    n: int = 45             # Number of vertices
    perturb_tokens: int = 3 # Perturbation tokens per player
    mode: GameMode = GameMode.CLASSIC

@dataclass
class GameState:
    config: GameConfig
    phase: GamePhase = GamePhase.SETUP
    current_player: int = 1     # 1 or 2
    turn_number: int = 0
    
    # Edge coloring: (u,v) with u<v -> EdgeColor
    edge_colors: dict = field(default_factory=dict)
    
    # Distance classes: d -> EdgeColor (0=unassigned)
    distance_classes: dict = field(default_factory=dict)
    num_distance_classes: int = 0
    
    # Perturbation tokens remaining
    p1_tokens: int = 0
    p2_tokens: int = 0
    
    # Draft order tracking
    draft_order: list = field(default_factory=list)  # list of (player, distance, color)
    
    # Perturbation tracking  
    perturb_history: list = field(default_factory=list)
    consecutive_passes: int = 0
    
    # Game result
    winner: int = 0  # 0=none, 1=P1, 2=P2
    win_reason: str = ""
    
    # Clique tracking
    red_cliques: list = field(default_factory=list)
    blue_cliques: list = field(default_factory=list)
    first_clique_turn: int = -1
    
    # Survival mode scoring
    p1_survival_score: int = 0
    p2_survival_score: int = 0
    survival_half: int = 1  # 1 or 2


class Game:
    def __init__(self, config: GameConfig):
        self.state = GameState(config=config)
        self.state.num_distance_classes = config.n // 2
        for d in range(1, self.state.num_distance_classes + 1):
            self.state.distance_classes[d] = EdgeColor.UNASSIGNED
            
        for u in range(config.n):
            for v in range(u + 1, config.n):
                self.state.edge_colors[(u, v)] = EdgeColor.UNASSIGNED.value
                
        self.state.p1_tokens = config.perturb_tokens
        self.state.p2_tokens = config.perturb_tokens

    def get_distance(self, u: int, v: int) -> int:
        diff = abs(u - v)
        return min(diff, self.state.config.n - diff)

    def get_edges_for_distance(self, d: int) -> list[tuple[int,int]]:
        edges = []
        n = self.state.config.n
        for u in range(n):
            for v in range(u + 1, n):
                if self.get_distance(u, v) == d:
                    edges.append((u, v))
        return edges
        
    def start_game(self):
        if self.state.phase == GamePhase.SETUP:
            self.state.phase = GamePhase.DRAFT
            
    def draft_distance(self, distance: int, color: EdgeColor) -> bool:
        if self.state.phase != GamePhase.DRAFT:
            return False
        if distance not in self.state.distance_classes:
            return False
        if self.state.distance_classes[distance] != EdgeColor.UNASSIGNED:
            return False
            
        self.state.distance_classes[distance] = color
        edges = self.get_edges_for_distance(distance)
        for (u, v) in edges:
            self.state.edge_colors[(u, v)] = color.value
            
        self.state.draft_order.append((self.state.current_player, distance, color))
        
        self.check_cliques()
        
        if self.check_win_condition():
            self.end_game_or_half()
        else:
            if not self.get_available_distances():
                self.state.phase = GamePhase.PERTURBATION
            self.advance_turn()
            
        return True

    def get_available_distances(self) -> list[int]:
        return [d for d, c in self.state.distance_classes.items() if c == EdgeColor.UNASSIGNED]
        
    def perturb_edge(self, u: int, v: int) -> bool:
        if self.state.phase != GamePhase.PERTURBATION:
            return False
            
        if u > v:
            u, v = v, u
            
        if (u, v) not in self.state.edge_colors:
            return False
            
        current_color = self.state.edge_colors[(u, v)]
        if current_color == EdgeColor.UNASSIGNED.value:
            return False
            
        if self.state.current_player == 1:
            if self.state.p1_tokens <= 0: return False
            self.state.p1_tokens -= 1
        else:
            if self.state.p2_tokens <= 0: return False
            self.state.p2_tokens -= 1
            
        new_color = EdgeColor.BLUE.value if current_color == EdgeColor.RED.value else EdgeColor.RED.value
        self.state.edge_colors[(u, v)] = new_color
        
        self.state.perturb_history.append((self.state.current_player, u, v, current_color, new_color))
        self.state.consecutive_passes = 0
        
        self.check_cliques()
        
        if self.check_win_condition():
            self.end_game_or_half()
        else:
            self.check_perturbation_end()
            if self.state.phase != GamePhase.GAME_OVER and self.state.phase != GamePhase.HALF_TIME:
                self.advance_turn()
            
        return True
        
    def pass_perturbation(self):
        if self.state.phase != GamePhase.PERTURBATION:
            return
            
        self.state.consecutive_passes += 1
        
        if self.check_win_condition():
            self.end_game_or_half()
        else:
            self.check_perturbation_end()
            if self.state.phase != GamePhase.GAME_OVER and self.state.phase != GamePhase.HALF_TIME:
                self.advance_turn()
                
    def check_perturbation_end(self):
        both_passed = self.state.consecutive_passes >= 2
        no_tokens = self.state.p1_tokens == 0 and self.state.p2_tokens == 0
        
        if both_passed or no_tokens:
            self.end_game_or_half()

    def check_cliques(self):
        n = self.state.config.n
        k = self.state.config.k
        
        red_adj = build_color_adjacency(self.state.edge_colors, n, EdgeColor.RED.value)
        blue_adj = build_color_adjacency(self.state.edge_colors, n, EdgeColor.BLUE.value)
        
        self.state.red_cliques = find_all_cliques(red_adj, k, n)
        self.state.blue_cliques = find_all_cliques(blue_adj, k, n)
        
        if (self.state.red_cliques or self.state.blue_cliques) and self.state.first_clique_turn == -1:
            self.state.first_clique_turn = self.state.turn_number

    def check_win_condition(self) -> bool:
        mode = self.state.config.mode
        
        if mode == GameMode.CLASSIC:
            if self.state.red_cliques or self.state.blue_cliques:
                self.state.winner = 1
                self.state.win_reason = f"Player 1 formed a K_{self.state.config.k}."
                return True
                
        elif mode == GameMode.COLOR_RACE:
            if self.state.red_cliques and not self.state.blue_cliques:
                self.state.winner = 1
                self.state.win_reason = f"Player 1 formed a red K_{self.state.config.k}."
                return True
            elif self.state.blue_cliques and not self.state.red_cliques:
                self.state.winner = 2
                self.state.win_reason = f"Player 2 formed a blue K_{self.state.config.k}."
                return True
            elif self.state.red_cliques and self.state.blue_cliques:
                self.state.winner = self.state.current_player
                self.state.win_reason = f"Both formed cliques, active player wins."
                return True
                
        elif mode == GameMode.SURVIVAL:
            if self.state.first_clique_turn != -1:
                return True
                
        return False
        
    def resolve_final_score(self):
        mode = self.state.config.mode
        k = self.state.config.k
        if mode == GameMode.CLASSIC:
            if not self.state.red_cliques and not self.state.blue_cliques:
                self.state.winner = 2
                self.state.win_reason = f"Aliens win! No K{k} was formed. Earth is destroyed!"
            else:
                self.state.winner = 1
                self.state.win_reason = f"Earth wins! A K{k} was found!"
        elif mode == GameMode.COLOR_RACE:
            rc = len(self.state.red_cliques)
            bc = len(self.state.blue_cliques)
            if rc > bc:
                self.state.winner = 1
                self.state.win_reason = f"Red Fleet wins with {rc} clique(s)!"
            elif bc > rc:
                self.state.winner = 2
                self.state.win_reason = f"Blue Fleet wins with {bc} clique(s)!"
            else:
                self.state.winner = 0
                self.state.win_reason = f"Draw! Both fleets tied at {rc} clique(s)."
        elif mode == GameMode.CLIQUE_MIN:
            total_cliques = len(self.state.red_cliques) + len(self.state.blue_cliques)
            if total_cliques > 0:
                self.state.winner = 1
                self.state.win_reason = f"Maximizer scores! {total_cliques} total K{k} clique(s)."
            else:
                self.state.winner = 2
                self.state.win_reason = f"Minimizer wins! No K{k} cliques formed."
        elif mode == GameMode.SURVIVAL:
            s1 = self.state.p2_survival_score
            s2 = self.state.p1_survival_score
            if s1 > s2:
                self.state.winner = 2
                self.state.win_reason = f"Player 2 wins the survival match! Survived {s1} turns as Defender. Player 1 (as Defender) survived {s2} turns."
            elif s2 > s1:
                self.state.winner = 1
                self.state.win_reason = f"Player 1 wins the survival match! Survived {s2} turns as Defender. Player 2 (as Defender) survived {s1} turns."
            else:
                self.state.winner = 0
                self.state.win_reason = f"Draw! Both players survived exactly {s1} turns as Defender."

    def end_game_or_half(self):
        k = self.state.config.k
        if self.state.config.mode == GameMode.SURVIVAL:
            if self.state.survival_half == 1:
                self.state.p2_survival_score = self.state.first_clique_turn if self.state.first_clique_turn != -1 else self.state.turn_number
                self.state.phase = GamePhase.HALF_TIME
                self.state.win_reason = f"Half 1 complete! P2 (Defender) survived {self.state.p2_survival_score} turns before K{k} emerged."
            else:
                self.state.p1_survival_score = self.state.first_clique_turn if self.state.first_clique_turn != -1 else self.state.turn_number
                self.state.phase = GamePhase.GAME_OVER
                self.resolve_final_score()
        else:
            self.state.phase = GamePhase.GAME_OVER
            self.resolve_final_score()

    def start_half_2(self):
        if self.state.phase != GamePhase.HALF_TIME:
            return False
        config = self.state.config
        p2_score = self.state.p2_survival_score
        self.__init__(config)
        self.state.survival_half = 2
        self.state.p2_survival_score = p2_score
        self.state.phase = GamePhase.DRAFT
        self.state.current_player = 2
        return True

    def advance_turn(self):
        self.state.current_player = 2 if self.state.current_player == 1 else 1
        self.state.turn_number += 1
        
    def get_vertex_positions(self, center_x, center_y, radius) -> list[tuple[float,float]]:
        positions = []
        n = self.state.config.n
        for i in range(n):
            angle = 2 * math.pi * i / n - math.pi / 2
            x = center_x + radius * math.cos(angle)
            y = center_y + radius * math.sin(angle)
            positions.append((x, y))
        return positions
        
    def apply_preset(self, preset_name: str):
        """Apply a preset configuration."""
        presets = {
            'R(3,3)': GameConfig(k=3, n=5, perturb_tokens=self.state.config.perturb_tokens, mode=GameMode.CLASSIC),
            'R(4,4)': GameConfig(k=4, n=17, perturb_tokens=self.state.config.perturb_tokens, mode=GameMode.CLASSIC),
            'R(5,5)': GameConfig(k=5, n=45, perturb_tokens=self.state.config.perturb_tokens, mode=GameMode.COLOR_RACE),
        }
        if preset_name in presets:
            new_config = presets[preset_name]
            self.__init__(new_config)

    def reset(self, config: 'GameConfig | None' = None):
        """Reset the game. Optionally provide a new config."""
        self.__init__(config if config else GameConfig())
