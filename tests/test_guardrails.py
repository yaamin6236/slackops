"""Tests for the guardrails module.

These are the easiest tests to run — no DB or external APIs needed.
They verify that our input sanitization and tool validation work correctly.
"""

from __future__ import annotations

import pytest

from slackops.agent.guardrails import sanitize_input, validate_tool_input


class TestSanitizeInput:
    def test_strips_null_bytes(self) -> None:
        assert "\x00" not in sanitize_input("hello\x00world")

    def test_strips_control_characters(self) -> None:
        assert "\x01" not in sanitize_input("hello\x01world")

    def test_preserves_newlines(self) -> None:
        result = sanitize_input("line one\nline two")
        assert "\n" in result

    def test_truncates_long_input(self) -> None:
        long_text = "a" * 3000
        result = sanitize_input(long_text)
        assert len(result) <= 2100  # 2000 + "[truncated]" suffix

    def test_truncated_message_has_suffix(self) -> None:
        long_text = "a" * 3000
        result = sanitize_input(long_text)
        assert result.endswith("... [truncated]")

    def test_normal_message_unchanged(self) -> None:
        msg = "The checkout button is broken on mobile Safari"
        assert sanitize_input(msg) == msg

    def test_collapses_excessive_blank_lines(self) -> None:
        text = "line one\n\n\n\n\nline two"
        result = sanitize_input(text)
        assert "\n\n\n" not in result


class TestValidateToolInput:
    def test_valid_create_jira_ticket(self) -> None:
        error = validate_tool_input("create_jira_ticket", {
            "title": "Button broken",
            "description": "The checkout button does not respond on mobile Safari",
            "ticket_type": "Bug",
            "priority": "High",
            "team": "frontend",
        })
        assert error is None

    def test_invalid_ticket_type_rejected(self) -> None:
        error = validate_tool_input("create_jira_ticket", {
            "title": "Test",
            "description": "Test description",
            "ticket_type": "Exploit",  # not in allow-list
            "priority": "High",
            "team": "frontend",
        })
        assert error is not None
        assert "ticket_type" in error

    def test_invalid_priority_rejected(self) -> None:
        error = validate_tool_input("create_jira_ticket", {
            "title": "Test",
            "description": "Test description",
            "ticket_type": "Bug",
            "priority": "CRITICAL",  # not in allow-list
            "team": "backend",
        })
        assert error is not None
        assert "priority" in error

    def test_label_with_space_rejected(self) -> None:
        error = validate_tool_input("create_jira_ticket", {
            "title": "Test",
            "description": "Test description",
            "ticket_type": "Bug",
            "priority": "Medium",
            "team": "backend",
            "labels": ["bad label"],  # space not allowed in Jira labels
        })
        assert error is not None
        assert "space" in error

    def test_unknown_tool_passes(self) -> None:
        # Unknown tools don't have dangerous side effects — allow through
        error = validate_tool_input("some_safe_tool", {"anything": "goes"})
        assert error is None

    def test_empty_title_rejected(self) -> None:
        error = validate_tool_input("create_jira_ticket", {
            "title": "",
            "description": "some description",
            "ticket_type": "Bug",
            "priority": "Low",
            "team": "backend",
        })
        assert error is not None
