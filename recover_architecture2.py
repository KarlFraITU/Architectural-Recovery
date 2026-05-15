import os
import ast
import networkx as nx
from pyvis.network import Network
from collections import defaultdict

def get_python_files(root_dir):
    """
    AST-BASED EXTRACTION (Step 1): Traverse directory, ignoring test/utility noise.
    """
    py_files = []
    # Ignore common noise directories in architectural recovery
    ignore_dirs = {'tests', 'tools', 'venv', '.git', '__pycache__'}
    
    for dirpath, dirnames, filenames in os.walk(root_dir):
        # Modify dirnames in-place to prevent os.walk from entering ignored directories
        dirnames[:] = [d for d in dirnames if d not in ignore_dirs]
        
        for file in filenames:
            if file.endswith('.py'):
                py_files.append(os.path.join(dirpath, file))
    return py_files

def get_module_name_from_path(filepath, root_dir, depth):
    """
    HIERARCHICAL AGGREGATION (Source Mapping): 
    Maps a physical file path to its logical module based on the desired depth.
    depth=1 (Top-Level): 'zeeguu/core/model/user.py' -> 'zeeguu.core'
    depth=2 (Detailed):  'zeeguu/core/model/user.py' -> 'zeeguu.core.model'
    """
    rel_path = os.path.relpath(filepath, root_dir)
    parts = rel_path.split(os.sep)
    
    # Strip the .py extension from the last element if we hit the file level
    parts[-1] = parts[-1].replace('.py', '')
    
    # Map to the requested depth, but don't exceed the actual depth of the file
    actual_depth = min(depth + 1, len(parts)) 
    return ".".join(parts[:actual_depth])

def get_module_name_from_import(import_str, depth):
    """
    HIERARCHICAL AGGREGATION (Target Mapping):
    Maps an import statement to its logical module target.
    """
    parts = import_str.split('.')
    actual_depth = min(depth + 1, len(parts))
    return ".".join(parts[:actual_depth])

def extract_ast_data(filepath):
    """
    METRICS COLLECTION & AST EXTRACTION:
    Parses a single file to extract LOC and internal imports.
    """
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        source_code = f.read()
    
    # Calculate Lines of Code (LOC)
    loc = len(source_code.splitlines())
    imports = []
    
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        # Skip files with syntax errors (e.g., Python 2 artifacts or unfinished code)
        return loc, imports

    # Walk the Abstract Syntax Tree
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                # node.module represents the 'from X' part of 'from X import Y'
                imports.append(node.module)
                
    return loc, imports

def process_repository(root_dir, target_namespace="zeeguu", depth=1):
    """
    HIERARCHICAL AGGREGATION: Groups file-level metrics into the chosen Module View.
    """
    module_loc = defaultdict(int)
    dependency_edges = defaultdict(int)
    
    py_files = get_python_files(root_dir)
    
    for filepath in py_files:
        source_module = get_module_name_from_path(filepath, root_dir, depth)
        loc, raw_imports = extract_ast_data(filepath)
        
        # Aggregate LOC into the parent module
        module_loc[source_module] += loc
        
        for imp in raw_imports:
            # Filter: Only track internal dependencies (starting with target_namespace)
            if imp.startswith(target_namespace):
                target_module = get_module_name_from_import(imp, depth)
                
                # Avoid self-loops (imports contained within the same aggregated component)
                if source_module != target_module:
                    dependency_edges[(source_module, target_module)] += 1
                    
    return module_loc, dependency_edges

def filter_architecture(module_loc, dependency_edges, min_loc=100, min_weight=3):
    """
    KNOWLEDGE INFERENCE FILTERING: Cleans the graph based on specified thresholds.
    """
    # Threshold 1: Modules must have >= min_loc
    filtered_nodes = {mod: loc for mod, loc in module_loc.items() if loc >= min_loc}
    
    filtered_edges = {}
    for (src, tgt), weight in dependency_edges.items():
        # Threshold 2: Edges must have >= min_weight 
        # AND both source and target must have survived the node filter
        if weight >= min_weight and src in filtered_nodes and tgt in filtered_nodes:
            filtered_edges[(src, tgt)] = weight
            
    return filtered_nodes, filtered_edges


def visualize_polymetric_graph(nodes, edges, output_filename, title):
    """
    POLYMETRIC VISUALIZATION: Renders an interactive HTML graph.
    """
    net = Network(height="1000px", width="100%", bgcolor="#222222", font_color="white", directed=True)
    
    # Force global options to guarantee label rendering and straight, long edges
    # Force global options, straight edges, and build the UI menu directly in the JSON
    net.set_options("""
    var options = {
      "configure": {
        "enabled": true,
        "filter": ["physics"]
      },
      "edges": {
        "smooth": false, 
        "font": {
          "size": 16,
          "color": "#ffffff",
          "strokeWidth": 3,
          "strokeColor": "#000000",
          "align": "horizontal",
          "background": "rgba(0,0,0,0.5)"
        }
      },
      "physics": {
        "barnesHut": {
          "gravitationalConstant": -10000,
          "centralGravity": 0.1,
          "springLength": 300,
          "springConstant": 0.04
        }
      }
    }
    """)
    
    # Add Nodes
    for node, loc in nodes.items():
        # Scale node size logarithmically or linearly
        scaled_size = max(15, loc / 100) 
        
        # Create a label that includes the LOC count on a second line
        visible_label = f"{node}\n[{loc} LOC]"
        
        net.add_node(
            node, 
            label=visible_label, # <-- Make sure this is visible_label, not just node
            title=f"Module: {node}\nSize: {loc} LOC", 
            size=scaled_size, 
            color="#4CAF50",
            borderWidth=2,
            borderWidthSelected=4
        )
        
    # Add Edges
    for (src, tgt), weight in edges.items():
        # Scale edge width based on import count
        scaled_width = max(1, weight / 2)
        
        net.add_edge(
            src, tgt, 
            value=weight, 
            label=str(weight), # <-- THIS IS THE MAGIC LINE YOU WERE MISSING
            title=f"Dependencies: {weight} imports", 
            width=scaled_width, 
            color="#A0A0A0",
            arrows="to"
        )
    
    # Add this right before net.show()
    # net.show_buttons(filter_=['physics'])

    net.show(output_filename, notebook=False)
    print(f"[{title}] Exported successfully to: {output_filename}")

if __name__ == "__main__":
    # Point this to your local cloned repository of the Zeeguu API
    REPO_PATH = "./zeeguu-api" 
    TARGET_NAMESPACE = "zeeguu"
    
    print("--- Executing Architectural Recovery ---")
    
    # ---------------------------------------------------------
    # VIEW 1: Top-Level Module View (Depth = 1)
    # Aggregates at the root folder level (e.g., zeeguu.core, zeeguu.api)
    # ---------------------------------------------------------
    print("\nExtracting Top-Level Module View...")
    top_nodes, top_edges = process_repository(REPO_PATH, target_namespace=TARGET_NAMESPACE, depth=1)
    
    # Apply Filters (LOC >= 100, Weight >= 3)
    f_top_nodes, f_top_edges = filter_architecture(top_nodes, top_edges, min_loc=100, min_weight=3)
    print(f"  -> Reduced to {len(f_top_nodes)} modules and {len(f_top_edges)} edges after filtering.")
    
    visualize_polymetric_graph(f_top_nodes, f_top_edges, "zeeguu_top_level_architecture.html", "Top-Level View")
    
    # ---------------------------------------------------------
    # VIEW 2: Detailed Module View (Depth = 2)
    # Aggregates at the sub-folder level (e.g., zeeguu.core.model, zeeguu.api.endpoints)
    # ---------------------------------------------------------
    print("\nExtracting Detailed Module View...")
    det_nodes, det_edges = process_repository(REPO_PATH, target_namespace=TARGET_NAMESPACE, depth=2)
    
    # Apply Filters (LOC >= 100, Weight >= 3)
    f_det_nodes, f_det_edges = filter_architecture(det_nodes, det_edges, min_loc=100, min_weight=3)
    print(f"  -> Reduced to {len(f_det_nodes)} modules and {len(f_det_edges)} edges after filtering.")
    
    visualize_polymetric_graph(f_det_nodes, f_det_edges, "zeeguu_detailed_architecture.html", "Detailed View")
    
    print("\nProcess Complete. Open the generated HTML files in your browser.")