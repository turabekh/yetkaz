import pytest

from app.core.errors import Conflict, DomainError, Forbidden, NotFound, ValidationFailed


@pytest.mark.parametrize(
    ("error_class", "code", "status"),
    [
        (DomainError, "domain.error", 400),
        (NotFound, "not_found", 404),
        (Conflict, "conflict", 409),
        (Forbidden, "forbidden", 403),
        (ValidationFailed, "validation.failed", 422),
    ],
)
def test_each_domain_error_has_a_stable_default_code_and_status(error_class, code, status):
    error = error_class()
    assert (error.code, error.status, error.fields) == (code, status, None)
    assert error.message


def test_a_domain_error_keeps_a_specific_code_message_and_fields():
    error = Conflict("stock.insufficient", "Not enough stock.", {"lines.0.qty": "too_much"})
    assert error.code == "stock.insufficient"
    assert error.message == "Not enough stock."
    assert error.fields == {"lines.0.qty": "too_much"}
    assert error.status == 409


def test_a_specific_code_does_not_change_the_class_default():
    NotFound("product.not_found")
    assert NotFound().code == "not_found"
