# Copyright (c) 2022-2024 by Fraunhofer Institute for Energy Economics and Energy System Technology (IEE)
# Kassel and individual contributors (see AUTHORS file for details).
# All rights reserved.
# Copyright (c) 2024-2026 DAVE_core contributors
# Use of this source code is governed by a BSD-style license that can be found in the LICENSE file.

import networkx as nx

from dave_core.plausibility.structural_check import check_terminal_subgraph
from dave_core.plausibility.structural_check import disconnected_nodes
from dave_core.plausibility.structural_check import disconnected_nodes_subgraph
from dave_core.plausibility.structural_check import find_open_ends


def test_check_terminal_subgraph_reports_other_component(capsys):
    graph = nx.Graph()
    graph.add_edges_from([(0, 1), (2, 3)])

    check_terminal_subgraph(graph, [0, 2])

    assert "terminal nodes in another subgraph: [2]" in capsys.readouterr().out


def test_check_terminal_subgraph_single_component(capsys):
    graph = nx.Graph([(0, 1), (1, 2)])

    check_terminal_subgraph(graph, [0, 2])

    assert capsys.readouterr().out == ""


def test_check_terminal_subgraph_without_terminals(capsys):
    check_terminal_subgraph(nx.Graph([(0, 1)]), [])
    assert capsys.readouterr().out == ""


def test_disconnected_nodes_filters_small_components(capsys, make_nodes, make_lines):
    nodes = make_nodes(n=4)
    edges = make_lines(n=2)
    edges.loc[len(edges)] = [5, 6, None]

    disconnected = disconnected_nodes(nodes, edges, min_number_nodes=3)

    assert disconnected == {3, 5, 6}
    assert "Disconnected nodes (3)" in capsys.readouterr().out


def test_disconnected_nodes_subgraph(make_nodes, make_lines, capsys):
    nodes = make_nodes(n=4)
    edges = make_lines(n=2)
    edges.loc[len(edges)] = [3, 4, None]

    disconnected = disconnected_nodes_subgraph(nodes, edges, [0, 3])

    assert disconnected == {0, 1, 2, 3, 4}
    assert "terminal nodes in another subgraph" in capsys.readouterr().out


def test_find_open_ends(make_nodes, make_lines):
    nodes = make_nodes(n=4)
    edges = make_lines(n=2)

    assert set(find_open_ends(nodes, edges)) == {0, 2}
