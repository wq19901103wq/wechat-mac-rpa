import numpy as np
import pytest

from scripts.experiments.expand_lora import expand_lora


def test_expand_preserves_projection_and_allows_new_dimensions_to_learn():
    rng = np.random.default_rng(42)
    a = rng.normal(size=(32, 8)).astype(np.float32)
    b = rng.normal(size=(8, 24)).astype(np.float32)
    left, right = expand_lora(a, b, 16, rng)
    assert left.dtype == right.dtype == np.float32
    assert left.shape == (32, 16) and right.shape == (16, 24)
    np.testing.assert_array_equal(left[:, :8], a)
    np.testing.assert_array_equal(right[:8], b)
    np.testing.assert_array_equal(right[8:], 0)
    np.testing.assert_allclose(left @ right, a @ b, rtol=1e-5, atol=1e-6)

    grad = rng.normal(size=(32, 24)).astype(np.float32)
    grad_b = left.T @ grad
    assert np.all(np.any(grad_b[8:] != 0, axis=1))
    right -= 0.01 * grad_b
    grad_a = grad @ right.T
    assert np.all(np.any(grad_a[:, 8:] != 0, axis=0))
    assert np.linalg.matrix_rank(left @ right) == 16


@pytest.mark.parametrize("width, rank", [(7, 16), (8, 8), (8, 4)])
def test_expand_rejects_mismatched_or_nonincreasing_rank(width, rank):
    with pytest.raises(ValueError):
        expand_lora(np.ones((32, 8)), np.ones((width, 24)), rank, np.random.default_rng(42))
