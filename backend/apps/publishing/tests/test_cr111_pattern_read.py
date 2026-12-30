"""
CR-111: a path read back through a pattern of codes gives each token's value (``templates.read``), as the render
farm sync needs to tie a farm job's scene file to its task.
"""

from __future__ import annotations

import pytest

from apps.publishing.domain.templates import TemplateError, read
from apps.publishing.providers import WorkPaths

PATTERN = "{project}/{sequence}/{shot}/{department}"


class TestRead:
    def test_the_folders_give_each_token_its_code(self):
        assert read(PATTERN, "MUS/SQ010/SH0100/lighting") == {
            "project": "MUS",
            "sequence": "SQ010",
            "shot": "SH0100",
            "department": "lighting",
        }

    def test_a_path_may_go_on_below_the_pattern(self):
        assert read(PATTERN, "MUS/SQ010/SH0100/lighting/maya/scenes/sh0100_v012.mb") == {
            "project": "MUS",
            "sequence": "SQ010",
            "shot": "SH0100",
            "department": "lighting",
        }

    def test_a_path_shorter_than_the_pattern_does_not_fit(self):
        assert read(PATTERN, "MUS/SQ010/SH0100") is None

    def test_literal_text_must_be_there_in_any_case(self):
        pattern = "{project}/shots/{shot}_{task}"
        assert read(pattern, "MUS/Shots/SH0100_LGT/scene.mb") == {
            "project": "MUS",
            "shot": "SH0100",
            "task": "LGT",
        }
        assert read(pattern, "MUS/assets/SH0100_LGT/scene.mb") is None

    def test_a_folder_is_not_matched_by_the_start_of_a_longer_name(self):
        assert read("{project}/shots", "MUS/shotsold/x.mb") is None

    def test_a_token_used_twice_needs_the_same_value(self):
        pattern = "{shot}/{shot}_comp"
        assert read(pattern, "SH0100/sh0100_comp") == {"shot": "SH0100"}
        assert read(pattern, "SH0100/SH0200_comp") is None

    def test_a_token_that_is_not_a_code_is_refused(self):
        with pytest.raises(TemplateError):
            read("{project}/{version}", "MUS/3")

    def test_the_provider_answers_none_for_a_malformed_pattern(self):
        assert WorkPaths().read("{project", "MUS/x") is None
        assert WorkPaths().read(PATTERN, "MUS/SQ010/SH0100/lighting") is not None
