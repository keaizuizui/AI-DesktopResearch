#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MaterialClusterer 小簇/噪声处理的离线回归测试。"""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (ROOT, RESEARCH_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from material_synthesizer import MaterialClusterer


class _VectorClusterer(MaterialClusterer):
    """跳过 Ollama，直接回放给定向量。"""

    def __init__(self, vectors, **kwargs):
        super().__init__(**kwargs)
        self._vectors = np.asarray(vectors, dtype=np.float32)

    def embed(self, texts):
        assert len(texts) == len(self._vectors)
        return self._vectors


def _block_vectors(groups):
    """同组向量完全一致，异组正交，便于确定性地构造高/低相似主题。"""
    vectors = np.zeros((sum(groups), len(groups)), dtype=np.float32)
    start = 0
    for group_index, size in enumerate(groups):
        vectors[start:start + size, group_index] = 1.0
        start += size
    return vectors


def _materials(n):
    return [{"title": f"素材{i}", "content": f"正文{i}"} for i in range(n)]


def _material_ids(clusters):
    """回收簇中保留的输入素材索引。"""
    return sorted(
        material["id"]
        for cluster in clusters
        for material in cluster.all_materials
    )


def test_all_small_clusters_are_retained_instead_of_dropped():
    vectors = _block_vectors([2, 2, 2])
    materials = [dict(m, id=i) for i, m in enumerate(_materials(6))]
    clusterer = _VectorClusterer(
        vectors, min_cluster_size=3, similarity_threshold=0.5
    )

    clusters = clusterer.cluster(materials, min_clusters=3, max_clusters=6)

    assert len(clusters) == 3
    assert sorted(c.total_count for c in clusters) == [2, 2, 2]
    assert _material_ids(clusters) == list(range(6))


def test_low_similarity_small_clusters_are_not_forced_into_big_cluster():
    vectors = _block_vectors([4, 2, 2])
    materials = [dict(m, id=i) for i, m in enumerate(_materials(8))]
    clusterer = _VectorClusterer(
        vectors, min_cluster_size=3, similarity_threshold=0.5
    )

    clusters = clusterer.cluster(materials, min_clusters=3, max_clusters=8)

    assert len(clusters) == 3
    assert sorted(c.total_count for c in clusters) == [2, 2, 4]
    assert _material_ids(clusters) == list(range(8))


def test_high_similarity_singleton_still_merges_into_big_cluster():
    vectors = _block_vectors([4, 1, 1])
    # 两个孤立点与大簇余弦相似度约 0.99，应在小簇处理阶段并回大簇。
    vectors[4:, 0] = 0.99
    vectors[4:, 1] = 0.141
    materials = [dict(m, id=i) for i, m in enumerate(_materials(6))]
    clusterer = _VectorClusterer(
        vectors, min_cluster_size=3, similarity_threshold=0.5
    )

    clusters = clusterer.cluster(materials, min_clusters=3, max_clusters=6)

    assert len(clusters) == 1
    assert clusters[0].total_count == 6
    assert _material_ids(clusters) == list(range(6))
