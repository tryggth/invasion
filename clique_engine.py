"""Fast k-clique detection for Ramsey Theory game using bitmask operations."""
from typing import Optional

def find_all_cliques(adj_bitmasks: list[int], k: int, n: int, max_results: int = 1000) -> list[tuple[int, ...]]:
    """
    Find all cliques of size k in a graph represented by adjacency bitmasks.
    adj_bitmasks[v] is an int where bit i is set if vertex v is adjacent to vertex i.
    Uses recursive backtracking with bitmask intersection pruning.
    Returns list of vertex tuples representing cliques.
    Should handle N<=60 with k<=6 in <10ms.
    """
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

def find_first_clique(adj_bitmasks: list[int], k: int, n: int) -> Optional[tuple[int, ...]]:
    """Find any single clique of size k, or None. Early termination version."""
    def backtrack(current_clique: list[int], candidates: int):
        if len(current_clique) == k:
            return tuple(current_clique)
            
        if len(current_clique) + candidates.bit_count() < k:
            return None
            
        temp = candidates
        while temp > 0:
            v = (temp & -temp).bit_length() - 1
            temp &= temp - 1
            
            next_candidates = candidates & adj_bitmasks[v] & ~((1 << (v + 1)) - 1)
            current_clique.append(v)
            res = backtrack(current_clique, next_candidates)
            if res:
                return res
            current_clique.pop()
            
        return None

    temp_candidates = (1 << n) - 1
    while temp_candidates > 0:
        v = (temp_candidates & -temp_candidates).bit_length() - 1
        temp_candidates &= temp_candidates - 1
        
        next_candidates = adj_bitmasks[v] & ~((1 << (v + 1)) - 1)
        res = backtrack([v], next_candidates)
        if res:
            return res
            
    return None

def count_cliques(adj_bitmasks: list[int], k: int, n: int) -> int:
    """Count total number of k-cliques."""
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
    """
    Build adjacency bitmasks for edges of a specific color.
    edge_colors maps (u,v) with u<v to color (0=unassigned, 1=red, 2=blue).
    Returns list of bitmasks, one per vertex.
    """
    adj = [0] * n
    for (u, v), c in edge_colors.items():
        if c == color:
            adj[u] |= (1 << v)
            adj[v] |= (1 << u)
    return adj
