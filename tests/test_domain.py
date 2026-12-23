import math

import pytest

from framefix.domain import EditRecipe, History, ValidationError


@pytest.mark.parametrize(
    "kwargs",
    [
        {"rotation_degrees": math.nan},
        {"rotation_degrees": 181},
        {"denoise_strength": -1},
        {"sharpen_strength": 1.1},
        {"crop": (0.9, 0, 0.2, 1)},
        {"crop": (0, 0, 0, 1)},
        {"corners": ((0, 0), (1, 1), (1, 0), (0, 1))},
        {"corners": ((0, 0), (1, 0), (1, 0), (0, 1))},
        {"corners": ((0, 0), (1, 0), (1, 1.3), (0, 1))},
    ],
)
def test_invalid_recipe_is_rejected(kwargs):
    with pytest.raises(ValidationError):
        EditRecipe(**kwargs)


def test_page_corner_may_lie_slightly_outside_the_photo():
    corners = ((0, 0), (1, 0), (1.05, 1.1), (0, 1))
    assert EditRecipe(corners=corners).corners == corners


def test_history_undo_redo_branch_and_reset():
    history = History()
    first = EditRecipe(rotation_degrees=5)
    history.commit(first)
    history.commit(EditRecipe(rotation_degrees=10))
    assert history.undo() == first
    assert history.redo().rotation_degrees == 10
    history.undo()
    history.commit(EditRecipe(rotation_degrees=20))
    assert not history.can_redo
    assert history.reset() == EditRecipe()
    assert history.undo().rotation_degrees == 20


def test_history_is_bounded():
    history = History(limit=3)
    for value in range(1, 8):
        history.commit(EditRecipe(rotation_degrees=value))
    assert history.undo().rotation_degrees == 6
    assert history.undo().rotation_degrees == 5
    assert not history.can_undo
