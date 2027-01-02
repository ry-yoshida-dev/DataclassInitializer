"""Tests for declared types and fields beyond those of the basic tests."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from pathlib import Path
from typing import (  # noqa: UP035
    Any,
    Dict,  # pyright: ignore[reportDeprecated]
    Generic,
    List,  # pyright: ignore[reportDeprecated]
    Tuple,  # pyright: ignore[reportDeprecated]
    TypeVar,
)

import pytest
from omegaconf import OmegaConf

from dataclass_initializer import DataclassInitializer

BoundT = TypeVar("BoundT", bound=int)


class Mode(Enum):
    FAST = "fast"
    SLOW = "slow"


class Level(IntEnum):
    LOW = 1
    HIGH = 2


class Priority(IntEnum):
    URGENT = 7


@dataclass
class AnyField:
    value: Any  # pyright: ignore[reportExplicitAny]


@dataclass
class ModeOrLevel:
    value: Mode | Level | None


@dataclass
class LevelOrNumber:
    value: Level | int


@dataclass
class LevelOrPriority:
    value: Level | Priority | None


@dataclass
class ModeOrText:
    value: Mode | str


@dataclass
class BareContainers:
    items: list = field(default_factory=list)  # type: ignore[type-arg]  # pyright: ignore[reportUnknownVariableType, reportMissingTypeArgument]
    pair: tuple = ()  # type: ignore[type-arg]  # pyright: ignore[reportMissingTypeArgument]
    table: dict = field(default_factory=dict)  # type: ignore[type-arg]  # pyright: ignore[reportUnknownVariableType, reportMissingTypeArgument]


@dataclass
class BareAliases:
    items: List = field(default_factory=list)  # type: ignore[type-arg]  # noqa: UP006  # pyright: ignore[reportDeprecated, reportMissingTypeArgument, reportUnknownVariableType]
    table: Dict = field(default_factory=dict)  # type: ignore[type-arg]  # noqa: UP006  # pyright: ignore[reportDeprecated, reportMissingTypeArgument, reportUnknownVariableType]


@dataclass
class EmptyTuple:
    value: tuple[()]


@dataclass
class EmptyTupleOrNumbers:
    value: tuple[()] | list[int]


@dataclass
class BareTupleAlias:
    value: Tuple  # type: ignore[type-arg]  # noqa: UP006  # pyright: ignore[reportDeprecated, reportMissingTypeArgument]


@dataclass
class TypedDict:
    value: dict[str, int]


@dataclass
class Point:
    x: int


@dataclass
class NumbersOrPoints:
    value: dict[str, int] | dict[str, Point]


@dataclass
class Interpolated:
    size: int
    items: list[int]
    table: dict[str, int]
    point: Point


@dataclass
class OtherClasses:
    path: Path
    numbers: Sequence[int] = ()


@dataclass
class BoundGeneric(Generic[BoundT]):
    value: BoundT


@dataclass
class UnknownName:
    value: "Missing"  # type: ignore[name-defined]  # noqa: F821  # pyright: ignore[reportUndefinedVariable]


@dataclass
class DerivedField:
    value: int
    double: int = field(init=False)

    def __post_init__(self) -> None:
        self.double = 2 * self.value


@dataclass
class WronglyDerivedField:
    value: int
    text: str = field(init=False)

    def __post_init__(self) -> None:
        self.text = self.value  # type: ignore[assignment]  # pyright: ignore[reportAttributeAccessIssue]


class TestDeclaredTypes:
    @pytest.mark.parametrize("value", [None, 1, "a", [1, "a"]])
    def test_any_takes_everything(self, value: object) -> None:
        built: AnyField = DataclassInitializer.build(AnyField, {"value": value})
        assert built == AnyField(value)

    @pytest.mark.parametrize(
        ("value", "expected"),
        [("slow", Mode.SLOW), (2, Level.HIGH), (None, None), (Mode.FAST, Mode.FAST)],
    )
    def test_enums_in_a_union(self, value: object, expected: object) -> None:
        assert (
            DataclassInitializer.build(ModeOrLevel, {"value": value}).value is expected
        )

    def test_text_no_enum_of_a_union_has(self) -> None:
        with pytest.raises(ValueError, match="ModeOrLevel.value"):
            _ = DataclassInitializer.build(ModeOrLevel, {"value": "medium"})
        assert (
            DataclassInitializer.build(ModeOrText, {"value": "medium"}).value
            == "medium"
        )
        assert (
            DataclassInitializer.build(ModeOrText, {"value": "fast"}).value is Mode.FAST
        )

    def test_number_no_enum_of_a_union_has(self) -> None:
        built = DataclassInitializer.build(LevelOrNumber, {"value": 5}).value
        assert type(built) is int and built == 5
        assert (
            DataclassInitializer.build(LevelOrNumber, {"value": 2}).value is Level.HIGH
        )
        assert (
            DataclassInitializer.build(LevelOrPriority, {"value": 7}).value
            is Priority.URGENT
        )
        for cls_, value in (
            (LevelOrNumber, True),
            (LevelOrNumber, 1.0),
            (LevelOrNumber, "1"),
            (LevelOrPriority, 5),
            (LevelOrPriority, True),
        ):
            with pytest.raises(ValueError, match="not compatible"):
                _ = DataclassInitializer.build(cls_, {"value": value})

    def test_containers_without_element_types(self) -> None:
        built = DataclassInitializer.build(
            BareContainers,
            {"items": [1, "a"], "pair": [1, "a"], "table": {"a": 1, 2: None}},
        )
        assert built == BareContainers(
            items=[1, "a"], pair=(1, "a"), table={"a": 1, 2: None}
        )
        for name, value in (("items", (1,)), ("pair", {"a": 1}), ("table", [1])):
            with pytest.raises(TypeError, match=name):
                _ = DataclassInitializer.build(BareContainers, {name: value})

    @pytest.mark.parametrize("value", [{"a": "1"}, {1: 1}, [1], None])
    def test_wrong_dict(self, value: object) -> None:
        with pytest.raises(TypeError, match="TypedDict"):
            _ = DataclassInitializer.build(TypedDict, {"value": value})

    @pytest.mark.parametrize(
        ("value", "expected"),
        [({"a": 1}, {"a": 1}), ({"a": {"x": 1}}, {"a": Point(1)}), ({}, {})],
    )
    def test_dicts_in_a_union_are_told_by_their_values(
        self, value: object, expected: object
    ) -> None:
        built = DataclassInitializer.build(NumbersOrPoints, {"value": value})
        assert built.value == expected

    def test_interpolations_are_resolved(self) -> None:
        cfg = OmegaConf.create(
            {
                "size": 3,
                "items": ["${size}", 4],
                "table": {"a": "${size}"},
                "point": {"x": "${size}"},
            }
        )
        built = DataclassInitializer.build(Interpolated, cfg)
        assert built == Interpolated(
            size=3, items=[3, 4], table={"a": 3}, point=Point(3)
        )

    def test_aliases_of_typing_without_element_types(self) -> None:
        cfg: dict[str, object] = {"items": [1, "a"], "table": {"a": 1, 2: None}}
        built = DataclassInitializer.build(BareAliases, cfg)
        assert built == BareAliases(items=[1, "a"], table={"a": 1, 2: None})
        assert DataclassInitializer.build(
            BareAliases, {"items": [], "table": {}}
        ) == BareAliases([], {})
        for name, value in (("items", {"a": 1}), ("table", [1])):
            with pytest.raises(TypeError, match=name):
                _ = DataclassInitializer.build(BareAliases, {name: value})

    def test_empty_tuple_refuses_elements(self) -> None:
        nothing: tuple[object, ...] = (list[int](), ())
        for value in nothing:
            built = DataclassInitializer.build(EmptyTuple, {"value": value})
            assert built.value == ()
        for wrong in ([1], (1,), [None]):
            with pytest.raises(TypeError, match="value"):
                _ = DataclassInitializer.build(EmptyTuple, {"value": wrong})
        either = DataclassInitializer.build(EmptyTupleOrNumbers, {"value": [1]})
        assert either.value == [1]
        with pytest.raises(ValueError, match="fit none"):
            _ = DataclassInitializer.build(EmptyTupleOrNumbers, {"value": ["a"]})

    def test_tuple_of_typing_without_element_types(self) -> None:
        built = DataclassInitializer.build(BareTupleAlias, {"value": [1, "a"]})
        assert built == BareTupleAlias((1, "a"))

    def test_classes_are_taken_by_instance_only(self) -> None:
        path: Path = Path("a")
        built = DataclassInitializer.build(
            OtherClasses, {"path": path, "numbers": [1, 2]}
        )
        assert (built.path, built.numbers) == (path, [1, 2])
        with pytest.raises(TypeError, match="path"):
            _ = DataclassInitializer.build(OtherClasses, {"path": "a"})
        with pytest.raises(TypeError, match="numbers"):
            _ = DataclassInitializer.build(OtherClasses, {"path": path, "numbers": 1})

    def test_type_variable_without_a_type_takes_its_bound(self) -> None:
        assert DataclassInitializer.build(BoundGeneric, {"value": 3}) == BoundGeneric(3)
        with pytest.raises(TypeError, match="value"):
            _ = DataclassInitializer.build(BoundGeneric, {"value": "3"})  # pyright: ignore[reportUnknownVariableType]

    def test_type_that_cannot_be_found(self) -> None:
        with pytest.raises(ValueError, match="Missing"):
            _ = DataclassInitializer.build(UnknownName, {"value": 1})


class TestFieldsOutsideTheConstructor:
    def test_they_are_computed_and_never_configured(self) -> None:
        assert DataclassInitializer.build(DerivedField, {"value": 3}).double == 6
        with pytest.raises(ValueError, match="double"):
            _ = DataclassInitializer.build(DerivedField, {"value": 3, "double": 6})

    def test_their_type_is_checked(self) -> None:
        with pytest.raises(TypeError, match="text"):
            _ = DataclassInitializer.build(WronglyDerivedField, {"value": 3})
