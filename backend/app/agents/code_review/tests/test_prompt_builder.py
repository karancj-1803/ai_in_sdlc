from code_review_agent.prompt_builder import SYSTEM_PROMPT


def test_system_prompt_includes_conditional_language_specific_security_checks():
    assert "Language/framework-specific checks — apply only when the relevant feature or API is present" in SYSTEM_PROMPT
    for check in (
        "prototype pollution",
        "unsafe pickle/YAML deserialization",
        "unsafe object deserialization",
        "unsafe unserialize",
        "unsafe dynamic SQL",
        "XPath/XSLT injection",
        "disabled TLS validation",
    ):
        assert check in SYSTEM_PROMPT
