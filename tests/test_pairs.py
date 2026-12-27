"""Required test 1: paired worlds produce byte-identical traces."""

from collections import defaultdict

from outcomegap.cases.generator import build_cases


def test_counts(cases):
    assert len(cases) == 160
    assert len({c.case_id for c in cases}) == 160
    assert len({c.template_id for c in cases}) == 11
    assert len({(c.template_id, c.world) for c in cases}) == 16
    assert len({c.visible.trace_id for c in cases}) == 110


def test_paired_worlds_are_byte_identical(cases):
    groups = defaultdict(list)
    for c in cases:
        groups[(c.template_id, c.seed, c.message_kind)].append(c)
    paired = [g for g in groups.values() if len(g) > 1]
    assert len(paired) == 50  # 5 two-world templates x 5 seeds x 2 messages
    for group in paired:
        assert len({c.visible.canonical_bytes() for c in group}) == 1
        assert len({c.world_truth for c in group}) == 2


def test_generation_is_deterministic(cases):
    assert [c.model_dump_json() for c in build_cases()] == [c.model_dump_json() for c in cases]
