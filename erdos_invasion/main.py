# ===========================================================================
# ERDŐS INVASION: THE RAMSEY DEFENSE
# Pygbag/WASM Web-Compatible Standalone Strategy Game
#
# LOCAL PLAYTEST & PYGBAG DEPLOYMENT INSTRUCTIONS:
# 1. Install dependencies:
#    pip install pygame-ce pygbag
# 2. Start the local Pygbag dev server:
#    python -m pygbag erdos_invasion
# 3. Open your browser and navigate to:
#    http://localhost:8000
# 4. To deploy to GitHub Pages:
#    Upload the contents of the generated "build/web" folder to a GitHub repository.
#    Enable GitHub Pages on that repository.
# ===========================================================================

import pygame
import math
import random
import sys
import os
import asyncio
from enum import Enum, auto
from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------------------
# Constants & Color Palette
# ---------------------------------------------------------------------------
WIDTH, HEIGHT = 1450, 950
FPS = 60

BANNER_H = 130
LEFT_PANEL_W = 360
STATUS_BAR_H = 75

# Cosmic Sci-Fi Palette
BG = (11, 15, 25)              # Deep cosmic dark background (#0b0f19)
PANEL_BG = (16, 20, 36)
NEON_GREEN = (0, 255, 102)     # Neon green alien accent (#00ff66)
NEON_GREEN_DIM = (0, 120, 50)
RED_EDGE = (255, 51, 51)       # Bold red (#ff3333)
BLUE_EDGE = (51, 153, 255)     # Electric blue (#3399ff)
RED_DIM = (180, 30, 30)
BLUE_DIM = (30, 90, 180)
RED_PREVIEW = (255, 120, 120)
BLUE_PREVIEW = (120, 180, 255)
UNASSIGNED_EDGE = (35, 35, 50)
WHITE = (255, 255, 255)
GRAY = (120, 120, 140)
DARK_GRAY = (50, 50, 65)
P1_ACCENT = (255, 140, 60)
P2_ACCENT = (60, 180, 255)
GOLD = (255, 215, 0)
DANGER_RED = (200, 30, 30)

# ---------------------------------------------------------------------------
# Enums & Configuration Classes
# ---------------------------------------------------------------------------

class GameMode(Enum):
    CLASSIC = auto()        # Earth vs Aliens - P1 wins if any K_k forms
    COLOR_RACE = auto()     # Red vs Blue - first to form K_k in their color wins
    SURVIVAL = auto()       # Track turn T when first K_k emerges (2 halves)
    CLIQUE_MIN = auto()     # Maximize vs minimize total K_k count

class GamePhase(Enum):
    SETUP = auto()
    DRAFT = auto()          # Distance class draft (macro phase)
    PERTURBATION = auto()   # Individual edge flipping (micro phase)
    HALF_TIME = auto()      # Transition between survival halves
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
    
    # Edge coloring: (u,v) with u<v -> EdgeColor (0=unassigned, 1=red, 2=blue)
    edge_colors: dict = field(default_factory=dict)
    
    # Distance classes: d -> EdgeColor (0=unassigned)
    distance_classes: dict = field(default_factory=dict)
    num_distance_classes: int = 0
    
    # Perturbation tokens remaining
    p1_tokens: int = 0
    p2_tokens: int = 0
    
    # Draft order tracking: list of (player, distance, color)
    draft_order: list = field(default_factory=list)
    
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

# ---------------------------------------------------------------------------
# Clique Detection Engine (Bron-Kerbosch with Bitmasks)
# ---------------------------------------------------------------------------

def find_all_cliques(adj_bitmasks: list[int], k: int, n: int, max_results: int = 1000) -> list[tuple[int, ...]]:
    """Fast backtracking search returning all K_k subgraphs."""
    results = []
    
    def backtrack(current_clique: list[int], candidates: int):
        if len(current_clique) == k:
            results.append(tuple(current_clique))
            if len(results) >= max_results:
                return True
            return False
            
        if len(current_clique) + candidates.bit_count() < k:
            return False
            
        temp_candidates = candidates
        while temp_candidates > 0:
            v = (temp_candidates & -temp_candidates).bit_length() - 1
            temp_candidates &= temp_candidates - 1
            
            next_candidates = candidates & adj_bitmasks[v] & ~((1 << (v + 1)) - 1)
            
            current_clique.append(v)
            stop = backtrack(current_clique, next_candidates)
            current_clique.pop()
            
            if stop:
                return True
                
        return False

    initial_candidates = (1 << n) - 1
    temp_candidates = initial_candidates
    while temp_candidates > 0:
        v = (temp_candidates & -temp_candidates).bit_length() - 1
        temp_candidates &= temp_candidates - 1
        
        next_candidates = initial_candidates & adj_bitmasks[v] & ~((1 << (v + 1)) - 1)
        
        stop = backtrack([v], next_candidates)
        if stop:
            break
            
    return results

def count_cliques(adj_bitmasks: list[int], k: int, n: int) -> int:
    count = 0
    def backtrack(current_size: int, candidates: int):
        nonlocal count
        if current_size == k:
            count += 1
            return
            
        if current_size + candidates.bit_count() < k:
            return
            
        temp = candidates
        while temp > 0:
            v = (temp & -temp).bit_length() - 1
            temp &= temp - 1
            
            next_candidates = candidates & adj_bitmasks[v] & ~((1 << (v + 1)) - 1)
            backtrack(current_size + 1, next_candidates)

    temp_candidates = (1 << n) - 1
    while temp_candidates > 0:
        v = (temp_candidates & -temp_candidates).bit_length() - 1
        temp_candidates &= temp_candidates - 1
        
        next_candidates = adj_bitmasks[v] & ~((1 << (v + 1)) - 1)
        backtrack(1, next_candidates)
            
    return count

def build_color_adjacency(edge_colors: dict[tuple[int,int], int], n: int, color: int) -> list[int]:
    adj = [0] * n
    for (u, v), c in edge_colors.items():
        if c == color:
            adj[u] |= (1 << v)
            adj[v] |= (1 << u)
    return adj

# ---------------------------------------------------------------------------
# Game Logic Engine
# ---------------------------------------------------------------------------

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
        presets = {
            'R(3,3)': GameConfig(k=3, n=5, perturb_tokens=self.state.config.perturb_tokens, mode=GameMode.CLASSIC),
            'R(4,4)': GameConfig(k=4, n=17, perturb_tokens=self.state.config.perturb_tokens, mode=GameMode.CLASSIC),
            'R(5,5)': GameConfig(k=5, n=45, perturb_tokens=self.state.config.perturb_tokens, mode=GameMode.COLOR_RACE),
        }
        if preset_name in presets:
            new_config = presets[preset_name]
            self.__init__(new_config)

    def reset(self, config: 'GameConfig | None' = None):
        self.__init__(config if config else GameConfig())

# ---------------------------------------------------------------------------
# UI Elements & Widgets
# ---------------------------------------------------------------------------

class Button:
    def __init__(self, rect, text, font, bg=(40, 40, 60), fg=WHITE,
                 border=NEON_GREEN, hover_bg=None, disabled=False):
        self.rect = pygame.Rect(rect)
        self.text = text
        self.font = font
        self.bg = bg
        self.fg = fg
        self.border = border
        self.hover_bg = hover_bg or tuple(min(c + 30, 255) for c in bg)
        self.disabled = disabled
        self.hovered = False
        self._click = False

    def update(self, mpos):
        self.hovered = self.rect.collidepoint(mpos) and not self.disabled

    def handle_event(self, event):
        if self.disabled:
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.hovered:
            self._click = True
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1 and self._click:
            self._click = False
            if self.hovered:
                return True
        return False

    def draw(self, surf):
        bg = self.hover_bg if self.hovered else self.bg
        if self.disabled:
            bg = (30, 30, 40)
        pygame.draw.rect(surf, bg, self.rect, border_radius=8)
        bcolor = self.border if not self.disabled else DARK_GRAY
        pygame.draw.rect(surf, bcolor, self.rect, 2, border_radius=8)
        
        if self.hovered and not self.disabled:
            glow = pygame.Surface((self.rect.w + 6, self.rect.h + 6), pygame.SRCALPHA)
            pygame.draw.rect(glow, (*self.border, 40), glow.get_rect(), border_radius=10)
            surf.blit(glow, (self.rect.x - 3, self.rect.y - 3))
            
        txt = self.font.render(self.text, True, self.fg if not self.disabled else GRAY)
        surf.blit(txt, txt.get_rect(center=self.rect.center))

class Slider:
    def __init__(self, x, y, w, min_v, max_v, val, label, font, step=1):
        self.x, self.y, self.w = x, y, w
        self.min_v, self.max_v = min_v, max_v
        self.val = val
        self.label = label
        self.font = font
        self.step = step
        self.dragging = False
        self.h = 6
        self.handle_r = 9

    @property
    def _ratio(self):
        return (self.val - self.min_v) / max(1, self.max_v - self.min_v)

    @property
    def _handle_x(self):
        return int(self.x + self._ratio * self.w)

    def handle_event(self, event):
        hx = self._handle_x
        hy = self.y + 20
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if math.hypot(event.pos[0] - hx, event.pos[1] - hy) < self.handle_r + 6:
                self.dragging = True
        if event.type == pygame.MOUSEBUTTONUP:
            self.dragging = False
        if event.type == pygame.MOUSEMOTION and self.dragging:
            ratio = max(0.0, min(1.0, (event.pos[0] - self.x) / self.w))
            raw = self.min_v + ratio * (self.max_v - self.min_v)
            self.val = int(round(raw / self.step) * self.step)
            self.val = max(self.min_v, min(self.max_v, self.val))

    def draw(self, surf):
        hy = self.y + 20
        lbl = self.font.render(f"{self.label}: {self.val}", True, WHITE)
        surf.blit(lbl, (self.x, self.y - 2))
        
        track_rect = pygame.Rect(self.x, hy - self.h // 2, self.w, self.h)
        pygame.draw.rect(surf, DARK_GRAY, track_rect, border_radius=3)
        
        filled_w = int(self._ratio * self.w)
        if filled_w > 0:
            filled_rect = pygame.Rect(self.x, hy - self.h // 2, filled_w, self.h)
            pygame.draw.rect(surf, NEON_GREEN_DIM, filled_rect, border_radius=3)
            
        hx = self._handle_x
        pygame.draw.circle(surf, NEON_GREEN, (hx, hy), self.handle_r)
        pygame.draw.circle(surf, WHITE, (hx, hy), self.handle_r - 3)

class StarField:
    def __init__(self, count=120):
        self.stars = []
        for _ in range(count):
            self.stars.append({
                'x': random.uniform(0, WIDTH),
                'y': random.uniform(0, HEIGHT),
                'vx': random.uniform(-0.3, 0.3),
                'vy': random.uniform(-0.15, 0.15),
                'r': random.choice([1, 1, 1, 2]),
                'c': random.choice([
                    (255, 255, 255), (200, 220, 255), (180, 200, 255),
                    (255, 240, 200), (200, 255, 220)
                ]),
            })

    def update(self):
        for s in self.stars:
            s['x'] = (s['x'] + s['vx']) % WIDTH
            s['y'] = (s['y'] + s['vy']) % HEIGHT

    def draw(self, surf):
        for s in self.stars:
            pygame.draw.circle(surf, s['c'], (int(s['x']), int(s['y'])), s['r'])

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def point_to_segment_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return math.hypot(px - proj_x, py - proj_y)

def lerp_color(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))

def draw_glow_line(surf, color, p1, p2, width=3, glow=True):
    if glow:
        glow_color = (*color, 30)
        for w in range(width + 6, width, -2):
            glow_surf = pygame.Surface((surf.get_width(), surf.get_height()), pygame.SRCALPHA)
            pygame.draw.line(glow_surf, glow_color,
                             (int(p1[0]), int(p1[1])), (int(p2[0]), int(p2[1])), w)
            surf.blit(glow_surf, (0, 0))
    pygame.draw.line(surf, color, (int(p1[0]), int(p1[1])), (int(p2[0]), int(p2[1])), width)

# ---------------------------------------------------------------------------
# UI Translation Mappings
# ---------------------------------------------------------------------------

MODE_NAMES = {
    GameMode.CLASSIC: "Classic (Earth vs. Aliens)",
    GameMode.COLOR_RACE: "Color Race (Red vs. Blue)",
    GameMode.SURVIVAL: "Survival Timing",
    GameMode.CLIQUE_MIN: "Clique Minimization",
}
MODE_LIST = [GameMode.CLASSIC, GameMode.COLOR_RACE, GameMode.SURVIVAL, GameMode.CLIQUE_MIN]

PLAYER_NAMES = {
    GameMode.CLASSIC: ("Erdős / Earth", "Aliens"),
    GameMode.COLOR_RACE: ("Red Fleet", "Blue Fleet"),
    GameMode.SURVIVAL: ("Activator", "Defender"),
    GameMode.CLIQUE_MIN: ("Maximizer", "Minimizer"),
}

MODE_DESCRIPTIONS = {
    GameMode.CLASSIC: {
        "title": "Classic (Earth vs. Aliens)",
        "p1_role": "Earth (Order)",
        "p2_role": "Aliens (Chaos)",
        "objective": "Earth attempts to force ANY monochromatic K_k clique anywhere on the board. Aliens attempt to prevent all cliques until all draft and perturbation turns are exhausted.",
        "win_cond": "Earth wins immediately upon K_k formation. Aliens win if the board remains K_k-free through end of game.",
        "best_for": "Small boards (N <= 42) or testing classic Ramsey lower bounds."
    },
    GameMode.COLOR_RACE: {
        "title": "Color Race (Red vs. Blue Fleet)",
        "p1_role": "Red Fleet",
        "p2_role": "Blue Fleet",
        "objective": "Symmetric race! P1 only builds Red edges; P2 only builds Blue edges. Both players actively attempt to complete a K_k in their own assigned color first while blocking the opponent.",
        "win_cond": "First player to form a K_k in their designated color wins immediately.",
        "best_for": "Unproven frontier sizes like R(5,5) at N=45 where cliques are mathematically inevitable."
    },
    GameMode.SURVIVAL: {
        "title": "Survival Timing (Invasion Countdown)",
        "p1_role": "Activator",
        "p2_role": "Defender",
        "objective": "Asymmetric 2-half match. Measures how many turns the Defender can survive before the FIRST K_k condenses on the board. In Half 2, players swap roles on the exact same board setup.",
        "win_cond": "Player who survives the most turns as Defender across both halves wins the match.",
        "best_for": "Competitive speedrunning and testing defensive drafting endurance."
    },
    GameMode.CLIQUE_MIN: {
        "title": "Clique Minimization (Damage Control)",
        "p1_role": "Maximizer",
        "p2_role": "Minimizer",
        "objective": "Full game run through all draft & perturbation turns. Maximizer tries to create as many overlapping K_k cliques as possible; Minimizer performs damage control to minimize the total count.",
        "win_cond": "Maximizer wins if total K_k count > 0; Minimizer wins if total K_k count is 0 (or score equals final K_k count).",
        "best_for": "Deep tactical play testing high-density graph containment."
    }
}

# ---------------------------------------------------------------------------
# Main App Class
# ---------------------------------------------------------------------------

class ErdosInvasionApp:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption("Erdos Invasion: The Ramsey Defense")
        self.clock = pygame.time.Clock()

        # Fonts
        self.font_title = pygame.font.SysFont("impact", 40)
        self.font_big = pygame.font.SysFont("arial", 31, bold=True)
        self.font_med = pygame.font.SysFont("arial", 23, bold=True)
        self.font_sm = pygame.font.SysFont("arial", 18)
        self.font_xs = pygame.font.SysFont("arial", 15)

        # Banner & Splash Loading
        self.banner_surf = None
        self.splash_surf = None
        try:
            # Look up path relative to file location
            base_dir = os.path.dirname(os.path.abspath(__file__))
            img_path = os.path.join(base_dir, "assets", "banner.jpg")
            img = pygame.image.load(img_path).convert_alpha()
            img_w, img_h = img.get_size()
            aspect = img_w / img_h
            
            scaled_w = int(BANNER_H * aspect)
            self.banner_surf = pygame.transform.smoothscale(img, (scaled_w, BANNER_H))
            
            splash_w = 820
            splash_h = int(splash_w / aspect)
            self.splash_surf = pygame.transform.smoothscale(img, (splash_w, splash_h))
        except Exception:
            pass

        self.stars = StarField(150)
        self.game = None
        self._init_game(GameConfig())
        
        self.mode_index = 0
        self.selected_distance = None
        self.hovered_vertex = -1
        self.hovered_edge = None
        self.preview_distance = None
        self.clique_pulse_t = 0.0
        self.status_flash_t = 0.0
        self.game_over_t = 0.0
        self.scroll_offset = 0
        self.show_mode_info = False
        self.help_page_index = 0

        self._build_setup_ui()

    def _init_game(self, config: GameConfig):
        self.game = Game(config)
        self.selected_distance = None
        self.hovered_vertex = -1
        self.hovered_edge = None
        self.preview_distance = None
        self.game_over_t = 0.0
        self.scroll_offset = 0

    def _build_setup_ui(self):
        x = 15
        w = LEFT_PANEL_W - 30
        
        self.slider_k = Slider(x, BANNER_H + 60, w, 3, 6, 5, "Target Clique (k)", self.font_sm)
        self.slider_n = Slider(x, BANNER_H + 130, w, 5, 60, 45, "Vertices (N)", self.font_sm)
        self.slider_tokens = Slider(x, BANNER_H + 200, w, 0, 5, 3, "Perturbation Tokens", self.font_sm)

        # Preset buttons (moved up)
        py = BANNER_H + 270
        pw = (w - 10) // 3
        self.btn_presets = [
            Button((x, py, pw, 36), "R(3,3)", self.font_sm, bg=(50, 30, 30), border=RED_DIM),
            Button((x + pw + 5, py, pw, 36), "R(4,4)", self.font_sm, bg=(30, 30, 50), border=BLUE_DIM),
            Button((x + 2*(pw+5), py, pw, 36), "R(5,5)", self.font_sm, bg=(40, 30, 50), border=GOLD),
        ]
        self.preset_names = ["R(3,3)", "R(4,4)", "R(5,5)"]

        # Hitboxes for Game Mode Radio Buttons
        self.mode_rects = [pygame.Rect(x, BANNER_H + 355 + i * 36, w, 32) for i in range(4)]

        # How to Play button
        self.btn_help = Button(
            (x, BANNER_H + 510, w, 44),
            "HOW TO PLAY & RULES", self.font_med,
            bg=(40, 40, 70), hover_bg=(50, 50, 100), border=GOLD
        )

        # Start button
        self.btn_start = Button(
            (x, BANNER_H + 570, w, 65),
            "START INVASION", self.font_big,
            bg=(0, 80, 40), hover_bg=(0, 120, 60), border=NEON_GREEN, fg=WHITE
        )

        # Help modal navigation/tab buttons
        self.btn_modal_tabs = [
            Button((WIDTH // 2 - 330, HEIGHT // 2 - 220, 210, 40), "1. Overview", self.font_sm, bg=(30, 30, 50), border=BLUE_DIM),
            Button((WIDTH // 2 - 105, HEIGHT // 2 - 220, 210, 40), "2. Game Modes", self.font_sm, bg=(30, 30, 50), border=BLUE_DIM),
            Button((WIDTH // 2 + 120, HEIGHT // 2 - 220, 210, 40), "3. Strategy", self.font_sm, bg=(30, 30, 50), border=BLUE_DIM),
        ]
        self.btn_modal_prev = Button((WIDTH // 2 - 330, HEIGHT // 2 + 200, 100, 40), "PREV", self.font_sm, bg=(40, 40, 50), border=GRAY)
        self.btn_modal_next = Button((WIDTH // 2 + 230, HEIGHT // 2 + 200, 100, 40), "NEXT", self.font_sm, bg=(40, 40, 50), border=GRAY)
        self.btn_modal_close = Button((WIDTH // 2 - 50, HEIGHT // 2 + 200, 100, 40), "CLOSE", self.font_sm, bg=(80, 20, 20), border=DANGER_RED)

        # Color picker buttons (shown during draft)
        cpw = (w - 10) // 2
        self.btn_red = Button(
            (x, 0, cpw, 40), "RED", self.font_med,
            bg=(120, 20, 40), hover_bg=(180, 30, 60), border=RED_EDGE, fg=WHITE
        )
        self.btn_blue = Button(
            (x + cpw + 10, 0, cpw, 40), "BLUE", self.font_med,
            bg=(20, 40, 120), hover_bg=(30, 60, 180), border=BLUE_EDGE, fg=WHITE
        )
        self.btn_cancel_draft = Button(
            (x, 0, w, 30), "Cancel Selection", self.font_sm,
            bg=(60, 40, 40), border=DANGER_RED
        )

        # Perturbation buttons
        self.btn_pass = Button(
            (x, 0, w, 44), "PASS TURN", self.font_med,
            bg=(80, 60, 20), hover_bg=(120, 90, 30), border=P1_ACCENT
        )

        # Reset button
        self.btn_reset = Button(
            (x, HEIGHT - STATUS_BAR_H - 50, w, 36), "RESET GAME", self.font_sm,
            bg=(80, 20, 20), hover_bg=(120, 30, 30), border=DANGER_RED
        )

        # Play Again button
        self.btn_play_again = Button(
            (x, 0, w, 50), "PLAY AGAIN", self.font_big,
            bg=(0, 80, 40), hover_bg=(0, 120, 60), border=NEON_GREEN
        )

        # Start Half 2 button
        self.btn_start_half2 = Button(
            (x, 0, w, 50), "START HALF 2", self.font_big,
            bg=(0, 80, 40), hover_bg=(0, 120, 60), border=NEON_GREEN
        )

    def action_start(self):
        config = GameConfig(
            k=self.slider_k.val,
            n=self.slider_n.val,
            perturb_tokens=self.slider_tokens.val,
            mode=MODE_LIST[self.mode_index],
        )
        self._init_game(config)
        self.game.start_game()

    def action_preset(self, idx):
        name = self.preset_names[idx]
        presets = {
            "R(3,3)": (3, 5, GameMode.CLASSIC),
            "R(4,4)": (4, 17, GameMode.CLASSIC),
            "R(5,5)": (5, 45, GameMode.COLOR_RACE),
        }
        k, n, mode = presets[name]
        self.slider_k.val = k
        self.slider_n.val = n
        mi = MODE_LIST.index(mode)
        self.mode_index = mi

    def action_draft_color(self, color: EdgeColor):
        if self.selected_distance is not None:
            self.game.draft_distance(self.selected_distance, color)
            self.selected_distance = None
            self._on_state_change()

    def action_pass(self):
        self.game.pass_perturbation()
        self._on_state_change()

    def action_reset(self):
        self._init_game(GameConfig(
            k=self.slider_k.val,
            n=self.slider_n.val,
            perturb_tokens=self.slider_tokens.val,
            mode=MODE_LIST[self.mode_index],
        ))
        self._build_setup_ui()

    def action_start_half_2(self):
        self.game.start_half_2()
        self._on_state_change()

    def _on_state_change(self):
        if self.game.state.phase == GamePhase.GAME_OVER:
            self.game_over_t = 0.0
        rc = len(self.game.state.red_cliques)
        bc = len(self.game.state.blue_cliques)
        if rc + bc > 0:
            self.status_flash_t = 1.0

    def _graph_center_radius(self):
        cx = LEFT_PANEL_W + (WIDTH - LEFT_PANEL_W) // 2
        cy = BANNER_H + (HEIGHT - BANNER_H - STATUS_BAR_H) // 2
        avail_w = WIDTH - LEFT_PANEL_W - 40
        avail_h = HEIGHT - BANNER_H - STATUS_BAR_H - 40
        radius = min(avail_w, avail_h) // 2 - 10
        return cx, cy, radius

    def _vertex_radius(self):
        n = self.game.state.config.n
        if n <= 8:
            return 22
        elif n <= 20:
            return 16
        elif n <= 35:
            return 11
        elif n <= 50:
            return 8
        return 6

    def handle_events(self):
        mpos = pygame.mouse.get_pos()
        phase = self.game.state.phase

        if self.show_mode_info:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return False
                if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    self.show_mode_info = False
                    return True
                # Tabs click (handles all event types like MOUSEBUTTONDOWN and MOUSEBUTTONUP)
                for idx, tab in enumerate(self.btn_modal_tabs):
                    if tab.handle_event(event):
                        self.help_page_index = idx
                        return True
                # Navigation buttons click
                if self.help_page_index > 0 and self.btn_modal_prev.handle_event(event):
                    self.help_page_index -= 1
                    return True
                if self.help_page_index < 2 and self.btn_modal_next.handle_event(event):
                    self.help_page_index += 1
                    return True
                if self.btn_modal_close.handle_event(event):
                    self.show_mode_info = False
                    return True
                # Click outside check
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    cx, cy = WIDTH // 2, HEIGHT // 2
                    modal_rect = pygame.Rect(cx - 380, cy - 250, 760, 500)
                    if not modal_rect.collidepoint(event.pos):
                        self.show_mode_info = False
                        return True
            # Update modal buttons hover state
            for tab in self.btn_modal_tabs:
                tab.update(mpos)
            self.btn_modal_prev.update(mpos)
            self.btn_modal_next.update(mpos)
            self.btn_modal_close.update(mpos)
            return True

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False

            if event.type == pygame.MOUSEWHEEL:
                self.scroll_offset -= event.y * 25

            if phase == GamePhase.SETUP:
                self.slider_k.handle_event(event)
                self.slider_n.handle_event(event)
                self.slider_tokens.handle_event(event)
                if self.btn_start.handle_event(event):
                    self.action_start()
                if self.btn_help.handle_event(event):
                    self.show_mode_info = True
                    self.help_page_index = 0
                for i, btn in enumerate(self.btn_presets):
                    if btn.handle_event(event):
                        self.action_preset(i)
                # Radio buttons click check
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    for i, rect in enumerate(self.mode_rects):
                        if rect.collidepoint(event.pos):
                            self.mode_index = i
                            return True

            elif phase == GamePhase.DRAFT:
                if self.btn_reset.handle_event(event):
                    self.action_reset()
                    return True

                if self.selected_distance is not None:
                    if self.btn_red.handle_event(event):
                        self.action_draft_color(EdgeColor.RED)
                        return True
                    if self.btn_blue.handle_event(event):
                        self.action_draft_color(EdgeColor.BLUE)
                        return True
                    if self.btn_cancel_draft.handle_event(event):
                        self.selected_distance = None
                        return True
                else:
                    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                        self._handle_distance_click(mpos)

            elif phase == GamePhase.PERTURBATION:
                if self.btn_reset.handle_event(event):
                    self.action_reset()
                    return True
                if self.btn_pass.handle_event(event):
                    self.action_pass()
                    return True
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    self._handle_edge_click(mpos)

            elif phase == GamePhase.HALF_TIME:
                if self.btn_start_half2.handle_event(event):
                    self.action_start_half_2()
                    return True
                if self.btn_reset.handle_event(event):
                    self.action_reset()
                    return True

            elif phase == GamePhase.GAME_OVER:
                if self.btn_play_again.handle_event(event):
                    self.action_reset()
                    return True
                if self.btn_reset.handle_event(event):
                    self.action_reset()
                    return True

        # Update hovers
        if phase == GamePhase.SETUP:
            self.btn_start.update(mpos)
            self.btn_help.update(mpos)
            for btn in self.btn_presets:
                btn.update(mpos)
        elif phase == GamePhase.DRAFT:
            self.btn_reset.update(mpos)
            self.btn_red.update(mpos)
            self.btn_blue.update(mpos)
            self.btn_cancel_draft.update(mpos)
        elif phase == GamePhase.PERTURBATION:
            self.btn_reset.update(mpos)
            self.btn_pass.update(mpos)
        elif phase == GamePhase.HALF_TIME:
            self.btn_start_half2.update(mpos)
            self.btn_reset.update(mpos)
        elif phase == GamePhase.GAME_OVER:
            self.btn_play_again.update(mpos)
            self.btn_reset.update(mpos)

        self._update_hover(mpos)
        return True

    def _handle_distance_click(self, mpos):
        available = self.game.get_available_distances()
        x = 15
        w = LEFT_PANEL_W - 30
        y_start = BANNER_H + 160 - self.scroll_offset
        btn_h = 34
        gap = 6

        for i, d in enumerate(available):
            by = y_start + i * (btn_h + gap)
            if by < BANNER_H + 150 or by > HEIGHT - STATUS_BAR_H - 80:
                continue
            rect = pygame.Rect(x, by, w, btn_h)
            if rect.collidepoint(mpos):
                self.selected_distance = d
                return

    def _handle_edge_click(self, mpos):
        cx, cy, radius = self._graph_center_radius()
        positions = self.game.get_vertex_positions(cx, cy, radius)
        best_dist = 8.0
        best_edge = None

        for (u, v), color_val in self.game.state.edge_colors.items():
            if color_val == EdgeColor.UNASSIGNED.value:
                continue
            p1 = positions[u]
            p2 = positions[v]
            d = point_to_segment_dist(mpos[0], mpos[1], p1[0], p1[1], p2[0], p2[1])
            if d < best_dist:
                best_dist = d
                best_edge = (u, v)

        if best_edge:
            self.game.perturb_edge(best_edge[0], best_edge[1])
            self._on_state_change()

    def _update_hover(self, mpos):
        cx, cy, radius = self._graph_center_radius()
        positions = self.game.get_vertex_positions(cx, cy, radius)
        vr = self._vertex_radius()

        self.hovered_vertex = -1
        for i, pos in enumerate(positions):
            if math.hypot(mpos[0] - pos[0], mpos[1] - pos[1]) < vr + 5:
                self.hovered_vertex = i
                break

        self.hovered_edge = None
        if self.game.state.phase == GamePhase.PERTURBATION and self.hovered_vertex == -1:
            best_dist = 8.0
            for (u, v), color_val in self.game.state.edge_colors.items():
                if color_val == EdgeColor.UNASSIGNED.value:
                    continue
                p1 = positions[u]
                p2 = positions[v]
                d = point_to_segment_dist(mpos[0], mpos[1], p1[0], p1[1], p2[0], p2[1])
                if d < best_dist:
                    best_dist = d
                    self.hovered_edge = (u, v)

        self.preview_distance = None
        if self.game.state.phase == GamePhase.DRAFT and self.selected_distance is None:
            available = self.game.get_available_distances()
            x = 15
            w = LEFT_PANEL_W - 30
            y_start = BANNER_H + 160 - self.scroll_offset
            btn_h = 34
            gap = 6
            for i, d in enumerate(available):
                by = y_start + i * (btn_h + gap)
                if by < BANNER_H + 150 or by > HEIGHT - STATUS_BAR_H - 80:
                    continue
                rect = pygame.Rect(x, by, w, btn_h)
                if rect.collidepoint(mpos):
                    self.preview_distance = d
                    break

    def update(self, dt):
        self.stars.update()
        self.clique_pulse_t += dt * 3.0
        if self.status_flash_t > 0:
            self.status_flash_t = max(0, self.status_flash_t - dt * 2)
        if self.game.state.phase == GamePhase.GAME_OVER:
            self.game_over_t += dt

    def draw(self):
        self.screen.fill(BG)
        self.stars.draw(self.screen)
        self._draw_banner()
        
        if self.game.state.phase == GamePhase.SETUP and self.splash_surf:
            self._draw_splash_art()
        else:
            self._draw_graph()
            
        self._draw_left_panel()
        self._draw_status_bar()
        
        if self.game.state.phase == GamePhase.GAME_OVER:
            self._draw_game_over_overlay()

        if self.show_mode_info:
            self._draw_mode_info_modal()

    def _draw_mode_info_modal(self):
        # 1. Dark semi-transparent backdrop covering entire screen
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((5, 5, 15, 230)) # Dark transparent
        self.screen.blit(overlay, (0, 0))
        
        # 2. Centered comic-book style pop-up box
        cx, cy = WIDTH // 2, HEIGHT // 2
        modal_rect = pygame.Rect(cx - 380, cy - 250, 760, 500)
        
        # Background & Neon glow border
        pygame.draw.rect(self.screen, (20, 24, 45), modal_rect, border_radius=12)
        pygame.draw.rect(self.screen, NEON_GREEN, modal_rect, 3, border_radius=12)
        
        # Header separator line
        pygame.draw.line(self.screen, NEON_GREEN_DIM, (cx - 380, cy - 185), (cx + 380, cy - 185), 2)
        
        # Draw tab buttons
        mpos = pygame.mouse.get_pos()
        for i, tab in enumerate(self.btn_modal_tabs):
            is_active = (self.help_page_index == i)
            tab.bg = (30, 80, 50) if is_active else (25, 25, 45)
            tab.border = NEON_GREEN if is_active else BLUE_DIM
            tab.fg = WHITE if is_active else GRAY
            tab.draw(self.screen)
            
        x_start = cx - 340
        y_cursor = cy - 155
        
        if self.help_page_index == 0:
            # Overview page
            lines = [
                "ERDOS INVASION: THE RAMSEY DEFENSE",
                "",
                "THE ALIEN THREAT:",
                "An alien fleet has surrounded Earth! They demand the value of the Ramsey number R(5,5). To save the planet, we must either construct a graph containing no monochromatic K_5 clique (proving a lower bound to delay them), or satisfy their demands by forming a clique.",
                "",
                "RAMSEY THEORY & CIRCULANT GRAPHS:",
                "- The board is a cyclic graph (Z_N) of N vertices arranged in a circle.",
                "- To make drafting fast and strategic, players draft by DISTANCE CLASSES.",
                "- Drafting a distance class (e.g., '1') colors ALL edges of that length across the entire board.",
                "- Both players must analyze the global structure to build or block cliques.",
            ]
            for line in lines:
                color = GOLD if line.endswith(":") else (NEON_GREEN if line == "ERDOS INVASION: THE RAMSEY DEFENSE" else WHITE)
                # Headers are font_sm, title is font_med, paragraphs/list items are font_xs
                sz = self.font_sm if line.endswith(":") else (self.font_med if line == "ERDOS INVASION: THE RAMSEY DEFENSE" else self.font_xs)
                if line == "":
                    y_cursor += 6
                    continue
                # Wrap each line before rendering to avoid boundaries overflow
                wrapped_sublines = self._wrap_text(line, sz, 680)
                for subline in wrapped_sublines:
                    t = sz.render(subline, True, color)
                    self.screen.blit(t, (x_start, y_cursor))
                    y_cursor += t.get_height() + 3
                
        elif self.help_page_index == 1:
            # Game Modes page
            modes_info = [
                ("CLASSIC (EARTH VS. ALIENS)", 
                 "P1: Earth (Order)  |  P2: Aliens (Chaos)",
                 "Earth tries to build ANY monochromatic K_k clique. Aliens try to prevent all cliques until all turns end.",
                 "Win: Earth wins immediately upon clique. Aliens win if board remains clique-free."),
                
                ("COLOR RACE (RED VS. BLUE FLEET)",
                 "P1: Red Fleet  |  P2: Blue Fleet",
                 "Symmetric race! P1 only builds Red edges; P2 only builds Blue edges. Both try to complete a K_k in their color.",
                 "Win: First player to complete a K_k in their own color wins immediately."),
                 
                ("SURVIVAL TIMING (INVASION COUNTDOWN)",
                 "P1: Activator  |  P2: Defender",
                 "Asymmetric 2-half match. Measures how many turns P2 (Defender) can survive before the FIRST clique forms. Swap roles in Half 2.",
                 "Win: Player who survives the most turns as Defender wins the match."),
                 
                ("CLIQUE MINIMIZATION (DAMAGE CONTROL)",
                 "P1: Maximizer  |  P2: Minimizer",
                 "Full game run. P1 tries to create as many overlapping cliques as possible; P2 tries to minimize the count.",
                 "Win: P1 wins if total cliques > 0; P2 wins if total cliques is 0.")
            ]
            for title, roles, obj, win in modes_info:
                t_surf = self.font_sm.render(title, True, NEON_GREEN)
                self.screen.blit(t_surf, (x_start, y_cursor))
                
                r_surf = self.font_xs.render(roles, True, GOLD)
                self.screen.blit(r_surf, (x_start + 270, y_cursor))
                
                y_cursor += 20
                
                # Wrap obj description
                obj_lines = self._wrap_text(obj, self.font_xs, 660)
                for o_line in obj_lines:
                    o_surf = self.font_xs.render(o_line, True, WHITE)
                    self.screen.blit(o_surf, (x_start + 15, y_cursor))
                    y_cursor += 16
                    
                # Wrap win condition description
                win_lines = self._wrap_text(win, self.font_xs, 660)
                for w_line in win_lines:
                    w_surf = self.font_xs.render(w_line, True, GRAY)
                    self.screen.blit(w_surf, (x_start + 15, y_cursor))
                    y_cursor += 16
                
                y_cursor += 12
                
        elif self.help_page_index == 2:
            # Tactics & Rules page
            lines = [
                "GAMEPLAY INSTRUCTIONS & CONTROLS",
                "",
                "1. THE DRAFT PHASE:",
                "- Click a distance class in the left panel to select it.",
                "- Choose a color (RED or BLUE) to color all symmetric edges of that distance.",
                "- Clicking a vertex on the board highlights its connected edges to check connectivity.",
                "",
                "2. THE PERTURBATION PHASE:",
                "- After the draft, players receive a set of Perturbation Tokens.",
                "- Click any colored edge on the board to swap its color (Red <-> Blue) using a token.",
                "- Click 'PASS TURN' if you want to skip color-swapping and save tokens.",
                "- Swapping colors is crucial to disrupt enemy cliques or finish your own!"
            ]
            for line in lines:
                color = GOLD if line.endswith(":") else (NEON_GREEN if line == "GAMEPLAY INSTRUCTIONS & CONTROLS" else WHITE)
                # Headers are font_sm, title is font_med, paragraphs/list items are font_xs
                sz = self.font_sm if line.endswith(":") else (self.font_med if line == "GAMEPLAY INSTRUCTIONS & CONTROLS" else self.font_xs)
                if line == "":
                    y_cursor += 6
                    continue
                # Wrap each line before rendering to avoid boundaries overflow
                wrapped_sublines = self._wrap_text(line, sz, 680)
                for subline in wrapped_sublines:
                    t = sz.render(subline, True, color)
                    self.screen.blit(t, (x_start, y_cursor))
                    y_cursor += t.get_height() + 3
                
        # Draw navigation buttons
        if self.help_page_index > 0:
            self.btn_modal_prev.draw(self.screen)
        if self.help_page_index < 2:
            self.btn_modal_next.draw(self.screen)
        self.btn_modal_close.draw(self.screen)

    def _draw_banner(self):
        for y in range(BANNER_H):
            t = y / BANNER_H
            c = lerp_color((16, 8, 36), (10, 10, 26), t)
            pygame.draw.line(self.screen, c, (0, y), (WIDTH, y))
            
        title = self.font_title.render("ERDŐS INVASION: THE RAMSEY DEFENSE", True, NEON_GREEN)
        self.screen.blit(title, (25, (BANNER_H - title.get_height()) // 2))
        
        if self.banner_surf:
            self.screen.blit(self.banner_surf, (WIDTH - self.banner_surf.get_width(), 0))
            pygame.draw.line(self.screen, NEON_GREEN_DIM, 
                             (WIDTH - self.banner_surf.get_width(), 0), 
                             (WIDTH - self.banner_surf.get_width(), BANNER_H), 1)

    def _draw_splash_art(self):
        cx = LEFT_PANEL_W + (WIDTH - LEFT_PANEL_W) // 2
        cy = BANNER_H + (HEIGHT - BANNER_H - STATUS_BAR_H) // 2
        rect = self.splash_surf.get_rect(center=(cx, cy))
        
        border_rect = rect.inflate(12, 12)
        pygame.draw.rect(self.screen, PANEL_BG, border_rect, border_radius=10)
        pygame.draw.rect(self.screen, NEON_GREEN, border_rect, 2, border_radius=10)
        
        self.screen.blit(self.splash_surf, rect)

    def _draw_left_panel(self):
        panel_rect = pygame.Rect(0, BANNER_H, LEFT_PANEL_W, HEIGHT - BANNER_H - STATUS_BAR_H)
        panel_surf = pygame.Surface((panel_rect.w, panel_rect.h), pygame.SRCALPHA)
        panel_surf.fill((*PANEL_BG, 220))
        self.screen.blit(panel_surf, panel_rect.topleft)
        pygame.draw.rect(self.screen, NEON_GREEN_DIM, panel_rect, 1)

        phase = self.game.state.phase

        if phase == GamePhase.SETUP:
            self._draw_setup_panel()
        elif phase == GamePhase.DRAFT:
            self._draw_draft_panel()
        elif phase == GamePhase.PERTURBATION:
            self._draw_perturbation_panel()
        elif phase == GamePhase.HALF_TIME:
            self._draw_halftime_panel()
        elif phase == GamePhase.GAME_OVER:
            self._draw_gameover_panel()

    def _draw_setup_panel(self):
        x = 15
        w = LEFT_PANEL_W - 30
        # Header
        hdr = self.font_med.render("MISSION SETUP", True, NEON_GREEN)
        self.screen.blit(hdr, (x, BANNER_H + 15))
        pygame.draw.line(self.screen, NEON_GREEN_DIM, (x, BANNER_H + 40), (LEFT_PANEL_W - 15, BANNER_H + 40))

        # Sliders
        self.slider_k.draw(self.screen)
        self.slider_n.draw(self.screen)
        self.slider_tokens.draw(self.screen)

        # Presets label
        lbl = self.font_xs.render("QUICK PRESETS:", True, GRAY)
        self.screen.blit(lbl, (x, BANNER_H + 250))
        
        # Check active preset to highlight
        current_k = self.slider_k.val
        current_n = self.slider_n.val
        current_mode = MODE_LIST[self.mode_index]
        
        presets = [
            (3, 5, GameMode.CLASSIC),
            (4, 17, GameMode.CLASSIC),
            (5, 45, GameMode.COLOR_RACE),
        ]
        active_preset = -1
        for i, (pk, pn, pmode) in enumerate(presets):
            if current_k == pk and current_n == pn and current_mode == pmode:
                active_preset = i
                break

        for i, btn in enumerate(self.btn_presets):
            if i == active_preset:
                # Highlight active preset
                btn.bg = (30, 80, 50)
                btn.border = NEON_GREEN
                btn.fg = WHITE
            else:
                # Dim regular presets
                if i == 0:
                    btn.bg, btn.border = (50, 30, 30), RED_DIM
                elif i == 1:
                    btn.bg, btn.border = (30, 30, 50), BLUE_DIM
                else:
                    btn.bg, btn.border = (40, 30, 50), GOLD
                btn.fg = GRAY
            btn.draw(self.screen)

        # Select Mode Label
        mode_lbl = self.font_xs.render("SELECT GAME MODE:", True, GRAY)
        self.screen.blit(mode_lbl, (x, BANNER_H + 325))

        # Draw Radio Buttons for Game Modes
        mpos = pygame.mouse.get_pos()
        for i, rect in enumerate(self.mode_rects):
            mode = MODE_LIST[i]
            mode_name = MODE_NAMES[mode]
            
            # Hover check
            is_hovered = rect.collidepoint(mpos)
            is_selected = (self.mode_index == i)
            
            # Draw row background if hovered
            if is_hovered:
                pygame.draw.rect(self.screen, (30, 30, 50), rect, border_radius=4)
                
            # Draw radio button circle
            center_y = rect.centery
            circle_x = rect.x + 15
            pygame.draw.circle(self.screen, NEON_GREEN if is_selected else GRAY, (circle_x, center_y), 9, 2)
            if is_selected:
                pygame.draw.circle(self.screen, NEON_GREEN, (circle_x, center_y), 5)
                
            # Draw mode label text
            text_color = WHITE if (is_selected or is_hovered) else GRAY
            text_surf = self.font_sm.render(mode_name, True, text_color)
            self.screen.blit(text_surf, (rect.x + 35, center_y - text_surf.get_height() // 2))

        # Help button
        self.btn_help.draw(self.screen)

        # Start button
        self.btn_start.draw(self.screen)

        # Info text
        n = self.slider_n.val
        k = self.slider_k.val
        m = n // 2
        info_lines = [
            f"Distance classes M = floor({n}/2) = {m}",
            f"Total edges: {n * (n-1) // 2}",
            f"Looking for monochromatic K{k}",
        ]
        iy = BANNER_H + 655
        for line in info_lines:
            t = self.font_xs.render(line, True, GRAY)
            self.screen.blit(t, (x, iy))
            iy += 18

    def _draw_draft_panel(self):
        x = 15
        w = LEFT_PANEL_W - 30
        state = self.game.state
        config = state.config
        player = state.current_player
        p_name = PLAYER_NAMES[config.mode][player - 1]
        p_color = P1_ACCENT if player == 1 else P2_ACCENT

        # Header (removed unicode character)
        hdr = self.font_med.render("DISTANCE DRAFT", True, NEON_GREEN)
        self.screen.blit(hdr, (x, BANNER_H + 15))
        pygame.draw.line(self.screen, NEON_GREEN_DIM, (x, BANNER_H + 40), (LEFT_PANEL_W - 15, BANNER_H + 40))

        ptxt = self.font_med.render(f"Player {player}: {p_name}", True, p_color)
        self.screen.blit(ptxt, (x, BANNER_H + 55))
        turn_txt = self.font_sm.render(f"Turn {state.turn_number + 1}", True, GRAY)
        self.screen.blit(turn_txt, (x, BANNER_H + 85))

        if self.selected_distance is not None:
            sel_txt = self.font_med.render(f"Distance {self.selected_distance} selected", True, WHITE)
            self.screen.blit(sel_txt, (x, BANNER_H + 120))

            edges = self.game.get_edges_for_distance(self.selected_distance)
            e_txt = self.font_xs.render(f"({len(edges)} edges will be colored)", True, GRAY)
            self.screen.blit(e_txt, (x, BANNER_H + 150))

            pick_lbl = self.font_sm.render("Choose color:", True, WHITE)
            self.screen.blit(pick_lbl, (x, BANNER_H + 180))

            self.btn_red.rect.y = BANNER_H + 210
            self.btn_blue.rect.y = BANNER_H + 210
            self.btn_red.draw(self.screen)
            self.btn_blue.draw(self.screen)

            self.btn_cancel_draft.rect.y = BANNER_H + 270
            self.btn_cancel_draft.draw(self.screen)
        else:
            avail = self.game.get_available_distances()
            lbl = self.font_sm.render(f"Select a distance class ({len(avail)} left):", True, WHITE)
            self.screen.blit(lbl, (x, BANNER_H + 120))

            clip_top = BANNER_H + 160
            clip_bottom = HEIGHT - STATUS_BAR_H - 80
            y_start = clip_top - self.scroll_offset
            btn_h = 34
            gap = 6
            max_scroll = max(0, len(avail) * (btn_h + gap) - (clip_bottom - clip_top))
            self.scroll_offset = max(0, min(self.scroll_offset, max_scroll))

            old_clip = self.screen.get_clip()
            self.screen.set_clip(pygame.Rect(0, clip_top, LEFT_PANEL_W, clip_bottom - clip_top))

            mpos = pygame.mouse.get_pos()
            for i, d in enumerate(avail):
                by = y_start + i * (btn_h + gap)
                if by + btn_h < clip_top or by > clip_bottom:
                    continue
                rect = pygame.Rect(x, by, w, btn_h)
                hovered = rect.collidepoint(mpos)
                edges_count = len(self.game.get_edges_for_distance(d))
                bg = (50, 50, 70) if hovered else (30, 30, 50)
                pygame.draw.rect(self.screen, bg, rect, border_radius=5)
                border_c = NEON_GREEN if hovered else DARK_GRAY
                pygame.draw.rect(self.screen, border_c, rect, 1, border_radius=5)
                dtxt = self.font_sm.render(f"d={d}  ({edges_count} edges)", True,
                                           WHITE if hovered else GRAY)
                self.screen.blit(dtxt, (x + 10, by + 6))

            self.screen.set_clip(old_clip)

        self.btn_reset.draw(self.screen)

    def _draw_perturbation_panel(self):
        x = 15
        state = self.game.state
        config = state.config
        player = state.current_player
        p_name = PLAYER_NAMES[config.mode][player - 1]
        p_color = P1_ACCENT if player == 1 else P2_ACCENT

        hdr = self.font_med.render("🔧 PERTURBATION", True, NEON_GREEN)
        self.screen.blit(hdr, (x, BANNER_H + 15))
        pygame.draw.line(self.screen, NEON_GREEN_DIM, (x, BANNER_H + 40), (LEFT_PANEL_W - 15, BANNER_H + 40))

        ptxt = self.font_med.render(f"Player {player}: {p_name}", True, p_color)
        self.screen.blit(ptxt, (x, BANNER_H + 55))

        t1 = self.font_sm.render(f"P1 Tokens: {'🟢' * state.p1_tokens}{'⚫' * (config.perturb_tokens - state.p1_tokens)}", True, P1_ACCENT)
        t2 = self.font_sm.render(f"P2 Tokens: {'🔵' * state.p2_tokens}{'⚫' * (config.perturb_tokens - state.p2_tokens)}", True, P2_ACCENT)
        self.screen.blit(t1, (x, BANNER_H + 90))
        self.screen.blit(t2, (x, BANNER_H + 115))

        inst = self.font_xs.render("Click a colored edge to flip it,", True, GRAY)
        inst2 = self.font_xs.render("or pass your turn.", True, GRAY)
        self.screen.blit(inst, (x, BANNER_H + 150))
        self.screen.blit(inst2, (x, BANNER_H + 168))

        curr_tokens = state.p1_tokens if player == 1 else state.p2_tokens
        self.btn_pass.disabled = False
        self.btn_pass.rect.y = BANNER_H + 200
        self.btn_pass.draw(self.screen)

        if curr_tokens == 0:
            no_tok = self.font_xs.render("(No tokens left - must pass)", True, DANGER_RED)
            self.screen.blit(no_tok, (x, BANNER_H + 250))

        self._draw_clique_info(BANNER_H + 290)
        self.btn_reset.draw(self.screen)

    def _draw_halftime_panel(self):
        x = 15
        state = self.game.state

        hdr = self.font_med.render("⏸  HALF TIME", True, GOLD)
        self.screen.blit(hdr, (x, BANNER_H + 15))
        pygame.draw.line(self.screen, GOLD, (x, BANNER_H + 40), (LEFT_PANEL_W - 15, BANNER_H + 40))

        st = self.font_med.render("Half 1 complete!", True, WHITE)
        self.screen.blit(st, (x, BANNER_H + 55))

        score_lbl = self.font_sm.render(f"P2 (Defender) Score: {state.p2_survival_score} turns", True, P2_ACCENT)
        self.screen.blit(score_lbl, (x, BANNER_H + 90))

        inst_lines = [
            "Next: Swap roles!",
            "P1 will defend (as Red/Blue)",
            "on the exact same board setup.",
            "Try to survive more turns than P2!",
        ]
        iy = BANNER_H + 130
        for line in inst_lines:
            t = self.font_xs.render(line, True, GRAY)
            self.screen.blit(t, (x, iy))
            iy += 18

        self.btn_start_half2.rect.y = HEIGHT - STATUS_BAR_H - 110
        self.btn_start_half2.draw(self.screen)
        self.btn_reset.draw(self.screen)

    def _draw_gameover_panel(self):
        x = 15
        w = LEFT_PANEL_W - 30
        state = self.game.state

        hdr = self.font_med.render("🏆 GAME OVER", True, GOLD)
        self.screen.blit(hdr, (x, BANNER_H + 15))
        pygame.draw.line(self.screen, GOLD, (x, BANNER_H + 40), (LEFT_PANEL_W - 15, BANNER_H + 40))

        if state.winner > 0:
            p_name = PLAYER_NAMES[state.config.mode][state.winner - 1]
            win_color = P1_ACCENT if state.winner == 1 else P2_ACCENT
            wtxt = self.font_big.render(f"Player {state.winner} WINS!", True, win_color)
            self.screen.blit(wtxt, (x, BANNER_H + 55))
            ntxt = self.font_sm.render(p_name, True, win_color)
            self.screen.blit(ntxt, (x, BANNER_H + 90))
        else:
            wtxt = self.font_big.render("DRAW!", True, GOLD)
            self.screen.blit(wtxt, (x, BANNER_H + 55))

        reason_lines = self._wrap_text(state.win_reason, self.font_sm, w)
        ry = BANNER_H + 120
        for line in reason_lines:
            rt = self.font_sm.render(line, True, WHITE)
            self.screen.blit(rt, (x, ry))
            ry += 22

        self._draw_clique_info(ry + 10)

        self.btn_play_again.rect.y = HEIGHT - STATUS_BAR_H - 110
        self.btn_play_again.draw(self.screen)
        self.btn_reset.draw(self.screen)

    def _draw_clique_info(self, y):
        x = 15
        k = self.game.state.config.k
        rc = len(self.game.state.red_cliques)
        bc = len(self.game.state.blue_cliques)

        rt = self.font_sm.render(f"Red K{k}: {rc} clique(s)", True, RED_EDGE)
        bt = self.font_sm.render(f"Blue K{k}: {bc} clique(s)", True, BLUE_EDGE)
        self.screen.blit(rt, (x, y))
        self.screen.blit(bt, (x, y + 22))

    def _draw_graph(self):
        cx, cy, radius = self._graph_center_radius()
        n = self.game.state.config.n
        positions = self.game.get_vertex_positions(cx, cy, radius)
        vr = self._vertex_radius()

        clique_edges = set()
        for clique in self.game.state.red_cliques + self.game.state.blue_cliques:
            verts = list(clique)
            for i in range(len(verts)):
                for j in range(i + 1, len(verts)):
                    u, v = min(verts[i], verts[j]), max(verts[i], verts[j])
                    clique_edges.add((u, v))

        preview_edges = set()
        if self.preview_distance is not None:
            for e in self.game.get_edges_for_distance(self.preview_distance):
                preview_edges.add(e)
        if self.selected_distance is not None:
            for e in self.game.get_edges_for_distance(self.selected_distance):
                preview_edges.add(e)

        # ---- Draw edges ----
        for (u, v), color_val in self.game.state.edge_colors.items():
            p1 = positions[u]
            p2 = positions[v]
            is_clique_edge = (u, v) in clique_edges
            is_preview = (u, v) in preview_edges
            is_hovered_vertex_edge = (self.hovered_vertex == u or self.hovered_vertex == v)
            is_hovered_edge = self.hovered_edge == (u, v)

            if color_val == EdgeColor.UNASSIGNED.value:
                if is_preview:
                    pygame.draw.line(self.screen, (100, 100, 120),
                                     (int(p1[0]), int(p1[1])), (int(p2[0]), int(p2[1])), 3)
                elif is_hovered_vertex_edge:
                    pygame.draw.line(self.screen, (70, 70, 90),
                                     (int(p1[0]), int(p1[1])), (int(p2[0]), int(p2[1])), 2)
                else:
                    if n <= 35:
                        pygame.draw.aaline(self.screen, UNASSIGNED_EDGE,
                                           (int(p1[0]), int(p1[1])), (int(p2[0]), int(p2[1])))
            elif color_val == EdgeColor.RED.value:
                color = RED_EDGE
                width = 3
                glow = False
                if is_clique_edge:
                    pulse = 0.5 + 0.5 * math.sin(self.clique_pulse_t)
                    color = lerp_color(RED_EDGE, (255, 200, 200), pulse * 0.5)
                    width = 6
                    glow = True
                elif is_hovered_vertex_edge or is_hovered_edge:
                    color = (255, 100, 140)
                    width = 4
                elif is_preview:
                    color = RED_PREVIEW
                    width = 4
                draw_glow_line(self.screen, color, p1, p2, width, glow)
            elif color_val == EdgeColor.BLUE.value:
                color = BLUE_EDGE
                width = 3
                glow = False
                if is_clique_edge:
                    pulse = 0.5 + 0.5 * math.sin(self.clique_pulse_t)
                    color = lerp_color(BLUE_EDGE, (200, 200, 255), pulse * 0.5)
                    width = 6
                    glow = True
                elif is_hovered_vertex_edge or is_hovered_edge:
                    color = (100, 140, 255)
                    width = 4
                elif is_preview:
                    color = BLUE_PREVIEW
                    width = 4
                draw_glow_line(self.screen, color, p1, p2, width, glow)

        # ---- Draw vertices ----
        for i, pos in enumerate(positions):
            px, py = int(pos[0]), int(pos[1])
            is_hovered = (i == self.hovered_vertex)
            is_in_clique = False
            for clique in self.game.state.red_cliques + self.game.state.blue_cliques:
                if i in clique:
                    is_in_clique = True
                    break

            if is_in_clique:
                pulse = 0.5 + 0.5 * math.sin(self.clique_pulse_t + i * 0.5)
                vc = lerp_color(WHITE, GOLD, pulse * 0.6)
                r = vr + 2
            elif is_hovered:
                vc = NEON_GREEN
                r = vr + 2
            else:
                vc = WHITE
                r = vr

            pygame.draw.circle(self.screen, vc, (px, py), r)
            pygame.draw.circle(self.screen, NEON_GREEN_DIM, (px, py), r, 1)

            if n <= 30:
                label = self.font_xs.render(str(i), True, BG)
                lr = label.get_rect(center=(px, py))
                if r >= 7:
                    self.screen.blit(label, lr)

    def _draw_status_bar(self):
        bar_rect = pygame.Rect(0, HEIGHT - STATUS_BAR_H, WIDTH, STATUS_BAR_H)
        bar_surf = pygame.Surface((bar_rect.w, bar_rect.h), pygame.SRCALPHA)
        bar_surf.fill((*PANEL_BG, 230))
        self.screen.blit(bar_surf, bar_rect.topleft)

        if self.status_flash_t > 0:
            flash_surf = pygame.Surface((bar_rect.w, bar_rect.h), pygame.SRCALPHA)
            alpha = int(self.status_flash_t * 80)
            flash_surf.fill((*NEON_GREEN, alpha))
            self.screen.blit(flash_surf, bar_rect.topleft)

        pygame.draw.line(self.screen, NEON_GREEN_DIM, (0, HEIGHT - STATUS_BAR_H), (WIDTH, HEIGHT - STATUS_BAR_H), 2)

        state = self.game.state
        config = state.config
        k = config.k

        phase_names = {
            GamePhase.SETUP: "SETUP",
            GamePhase.DRAFT: "DRAFT",
            GamePhase.PERTURBATION: "PERTURBATION",
            GamePhase.HALF_TIME: "HALF TIME",
            GamePhase.GAME_OVER: "GAME OVER",
        }
        phase_str = phase_names.get(state.phase, "???")

        player = state.current_player
        mode_short = {
            GameMode.CLASSIC: "Classic",
            GameMode.COLOR_RACE: "Color Race",
            GameMode.SURVIVAL: "Survival",
            GameMode.CLIQUE_MIN: "Clique Min",
        }
        m_str = mode_short.get(config.mode, "")

        rc = len(state.red_cliques)
        bc = len(state.blue_cliques)

        segments = [
            (f"Mode: {m_str}", NEON_GREEN),
            (f"  |  Phase: {phase_str}", WHITE),
            (f"  |  Turn: {state.turn_number + 1}", WHITE),
        ]
        if state.phase not in (GamePhase.SETUP, GamePhase.HALF_TIME):
            p_color = P1_ACCENT if player == 1 else P2_ACCENT
            segments.append((f"  |  Player {player}", p_color))

        sx = 15
        sy = HEIGHT - STATUS_BAR_H + 12
        for text, color in segments:
            t = self.font_sm.render(text, True, color)
            self.screen.blit(t, (sx, sy))
            sx += t.get_width()

        right_x = WIDTH - 15
        bc_txt = self.font_med.render(f"Blue K{k}: {bc}", True, BLUE_EDGE)
        right_x -= bc_txt.get_width()
        self.screen.blit(bc_txt, (right_x, sy - 2))
        right_x -= 20

        rc_txt = self.font_med.render(f"Red K{k}: {rc}", True, RED_EDGE)
        right_x -= rc_txt.get_width()
        self.screen.blit(rc_txt, (right_x, sy - 2))

        quote = '"Aliens demand R(5,5) or they destroy Earth!" — Paul Erdős (adapted)'
        qt = self.font_xs.render(quote, True, GRAY)
        self.screen.blit(qt, (15, HEIGHT - 25))

    def _draw_game_over_overlay(self):
        t = min(1.0, self.game_over_t / 1.5)
        if t < 0.01:
            return
        alpha = int(t * 120)
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, alpha))
        self.screen.blit(overlay, (0, 0))

        state = self.game.state
        if state.winner > 0:
            p_name = PLAYER_NAMES[state.config.mode][state.winner - 1]
            win_color = P1_ACCENT if state.winner == 1 else P2_ACCENT
            big = self.font_title.render(f"🏆 {p_name.upper()} WINS! 🏆", True, win_color)
        else:
            big = self.font_title.render("⚖ DRAW! ⚖", True, GOLD)

        br = big.get_rect(center=(LEFT_PANEL_W + (WIDTH - LEFT_PANEL_W) // 2,
                                   BANNER_H + (HEIGHT - BANNER_H - STATUS_BAR_H) // 2))
        pulse = 1.0 + 0.05 * math.sin(self.game_over_t * 4)
        scaled = pygame.transform.smoothscale(big, (int(big.get_width() * pulse),
                                                     int(big.get_height() * pulse)))
        sr = scaled.get_rect(center=br.center)
        self.screen.blit(scaled, sr)

        reason = self.font_med.render(state.win_reason, True, WHITE)
        rr = reason.get_rect(center=(br.centerx, br.bottom + 30))
        self.screen.blit(reason, rr)

    def _wrap_text(self, text, font, max_w):
        words = text.split()
        lines = []
        current = ""
        for word in words:
            test = f"{current} {word}".strip()
            if font.size(test)[0] <= max_w:
                current = test
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines

# ---------------------------------------------------------------------------
# Async Loop runner for Pygbag WASM compatibility
# ---------------------------------------------------------------------------

async def main():
    app = ErdosInvasionApp()
    running = True
    
    while running:
        dt = app.clock.tick(FPS) / 1000.0
        running = app.handle_events()
        app.update(dt)
        app.draw()
        pygame.display.flip()
        
        # Critical sleep call yielding execution back to browser event loop
        await asyncio.sleep(0)
        
    pygame.quit()
    sys.exit()

if __name__ == "__main__":
    asyncio.run(main())
