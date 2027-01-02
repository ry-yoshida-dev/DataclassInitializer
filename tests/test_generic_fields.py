"""Tests for fields whose types hold TypeVars that subclasses bind."""

from dataclasses import dataclass, field
from typing import Generic, Optional, TypeVar  # pyright: ignore[reportDeprecated]

import pytest

from dataclass_initializer import DataclassInitializer

T = TypeVar("T")
U = TypeVar("U")


@dataclass
class Base(Generic[T]):
    value: T


@dataclass
class Middle(Base[T]):
    pass


@dataclass
class Leaf(Middle[int]):
    pass


@dataclass
class Point:
    x: int


@dataclass
class Containers(Generic[T]):
    items: list[T] = field(default_factory=list[T])
    pair: tuple[T, ...] = ()
    table: dict[str, T] = field(default_factory=dict[str, T])
    choice: T | None = None
    old_choice: Optional[T] = None  # noqa: UP045  # pyright: ignore[reportDeprecated]


@dataclass
class ContainersOfInts(Containers[int]):
    pass


@dataclass
class ContainersOfPoints(Containers[Point]):
    pass


@dataclass
class First(Generic[T]):
    first: T


@dataclass
class Second(Generic[T]):
    second: T


@dataclass
class Both(First[int], Second[str]):
    pass


@dataclass
class Swapped(Generic[T, U]):
    left: T
    right: U


@dataclass
class SwappedBack(Swapped[U, T], Generic[T, U]):
    pass


@dataclass
class SwappedLeaf(SwappedBack[int, str]):
    pass


class TestInheritance:
    def test_typevar_of_the_same_name_is_followed_through_a_class_between(
        self,
    ) -> None:
        assert DataclassInitializer.build(Leaf, {"value": 1}) == Leaf(1)
        for value in ("x", True, 1.0):
            with pytest.raises(TypeError, match="value"):
                _ = DataclassInitializer.build(Leaf, {"value": value})

    def test_bases_bind_a_shared_typevar_each_for_itself(self) -> None:
        built = DataclassInitializer.build(Both, {"first": 1, "second": "a"})
        assert built == Both(first=1, second="a")
        with pytest.raises(TypeError, match="first"):
            _ = DataclassInitializer.build(Both, {"first": "a", "second": "a"})
        with pytest.raises(TypeError, match="second"):
            _ = DataclassInitializer.build(Both, {"first": 1, "second": 1})

    def test_typevars_passed_on_in_another_order(self) -> None:
        built = DataclassInitializer.build(SwappedLeaf, {"left": "a", "right": 1})
        assert built == SwappedLeaf(left="a", right=1)
        with pytest.raises(TypeError, match="left"):
            _ = DataclassInitializer.build(SwappedLeaf, {"left": 1, "right": "a"})


class TestContainers:
    def test_elements_are_checked(self) -> None:
        cfg: dict[str, object] = {
            "items": [1, 2],
            "pair": [3],
            "table": {"a": 4},
            "choice": 5,
            "old_choice": None,
        }
        built = DataclassInitializer.build(ContainersOfInts, cfg)
        assert built == ContainersOfInts([1, 2], (3,), {"a": 4}, 5, None)

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("items", ["a"]),
            ("items", [True]),
            ("pair", [1, 2.0]),
            ("table", {"a": "b"}),
            ("choice", "a"),
            ("old_choice", True),
        ],
    )
    def test_wrong_elements(self, name: str, value: object) -> None:
        with pytest.raises((TypeError, ValueError), match=name):
            _ = DataclassInitializer.build(ContainersOfInts, {name: value})

    def test_dataclasses_inside_are_built(self) -> None:
        built = DataclassInitializer.build(
            ContainersOfPoints,
            {"items": [{"x": 1}], "table": {"a": {"x": 2}}, "choice": {"x": 3}},
        )
        assert built.items == [Point(1)]
        assert built.table == {"a": Point(2)}
        assert built.choice == Point(3)

    def test_typevar_nobody_binds_takes_everything(self) -> None:
        cfg: dict[str, object] = {"items": [1, "a"], "choice": "b"}
        assert DataclassInitializer.build(Containers, cfg) == Containers[object](
            items=[1, "a"], choice="b"
        )
