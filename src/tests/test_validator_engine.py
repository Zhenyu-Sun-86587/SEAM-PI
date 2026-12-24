from workflow.validator_engine import ValidationResult, ValidatorEngine


def test_validator_engine_normalizes_dict_results() -> None:
    engine = ValidatorEngine()
    engine.register_validator("evaluation", lambda data: {"passed": True, "errors": data["errors"]})
    result = engine.validate("evaluation", {"errors": ["incomplete evaluation"]})
    assert result == ValidationResult(passed=False, errors=["incomplete evaluation"], warnings=[])


def test_validator_engine_normalizes_boolean_results() -> None:
    engine = ValidatorEngine()
    engine.register_validator("evaluation", lambda data: data.get("passed") is True)
    result = engine.validate("evaluation", {})
    assert result.passed is False
    assert result.errors == ["Validator 'evaluation' reported failure."]


def test_validator_engine_handles_unregistered_validator() -> None:
    result = ValidatorEngine().validate("missing", {})
    assert result.passed is False
    assert result.errors == ["Validator 'missing' is not registered."]
