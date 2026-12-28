"""Tests for DataclassInitializer: various types, defaults, and error cases."""

from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Generic, Literal, Optional, TypeVar, Union, cast  # pyright: ignore[reportDeprecated]

import pytest
from omegaconf import OmegaConf

from dataclass_initializer import DataclassInitializer

# --- Type fixtures ---


class StrEnum(Enum):
    A = "a"
    B = "b"


class IntEnumEx(IntEnum):
    ONE = 1
    TWO = 2


@dataclass
class Nested:
    x: int
    y: str


@dataclass
class AllTypes:
    """Dataclass with various supported types."""

    i: int
    s: str
    f: float
    b: bool
    e: StrEnum
    ie: IntEnumEx
    lit: Literal["ok", "ng"]
    # typing.Optional/Union exercise the typing.Union branch, distinct from types.UnionType before 3.14.
    opt: Optional[int]  # noqa: UP045  # pyright: ignore[reportDeprecated]
    # Bare containers exercise the unparameterized list/tuple branch.
    lst: list  # type: ignore[type-arg]  # pyright: ignore[reportMissingTypeArgument]
    tup: tuple  # type: ignore[type-arg]  # pyright: ignore[reportMissingTypeArgument]
    nested: Nested


@dataclass
class WithDefaults:
    """Fields with default and default_factory; only 'required' must be given."""

    required: int
    with_default: str = "default_str"
    with_factory: list[int] = field(default_factory=list)


@dataclass
class NoDefaults:
    a: int
    b: str


class NotDataclass:
    """Plain class, not a dataclass."""

    pass


@dataclass
class Level1:
    value: str


@dataclass
class Level2:
    inner: Level1


@dataclass
class Level3:
    inner: Level2


@dataclass
class WithLiteralInt:
    level: Literal[1, 2, 3]


@dataclass
class WithUnion:
    u: Union[str, int]  # noqa: UP007  # pyright: ignore[reportDeprecated]


@dataclass
class WithTypedList:
    items: list[int]


@dataclass
class WithTypedTuple:
    pair: tuple[int, str]


@dataclass
class WithVariadicTuple:
    names: tuple[str, ...]


ModelT_A = TypeVar("ModelT_A")
LayerT_A = TypeVar("LayerT_A")
ModelT_B = TypeVar("ModelT_B")
LayerT_B = TypeVar("LayerT_B")


@dataclass
class GenericBase(Generic[ModelT_A, LayerT_A]):
    """Mimics a Parameters[ModelNameT, LayerT] base: fields typed as bare TypeVars."""

    model_name: ModelT_A
    layer: LayerT_A


@dataclass
class MidGeneric(GenericBase[ModelT_B, LayerT_B]):
    """Mimics an intermediate Parameters subclass that forwards, but does not bind, its TypeVars."""

    pass


@dataclass
class ConcreteParameters(MidGeneric[StrEnum, IntEnumEx]):
    """Mimics a leaf Parameters subclass binding the TypeVars two inheritance levels up."""

    pass


# --- Tests: various types ---


class TestVariousTypes:
    """DataclassInitializer can initialize various types correctly."""

    def test_basic_types(self) -> None:
        cfg: dict[str, object] = {
            "i": 1,
            "s": "hello",
            "f": 3.14,
            "b": True,
            "e": "a",
            "ie": 2,
            "lit": "ok",
            "opt": 10,
            "lst": [1, 2],
            "tup": (1, 2),
            "nested": {"x": 1, "y": "n"},
        }
        obj = DataclassInitializer.build(AllTypes, cfg)
        assert obj.i == 1
        assert obj.s == "hello"
        assert obj.f == 3.14
        assert obj.b is True
        assert obj.e is StrEnum.A
        assert obj.ie is IntEnumEx.TWO
        assert obj.lit == "ok"
        assert obj.opt == 10
        assert cast(object, obj.lst) == [1, 2]
        assert cast(object, obj.tup) == (1, 2)
        assert isinstance(obj.nested, Nested)
        assert obj.nested.x == 1
        assert obj.nested.y == "n"

    def test_list_from_config_converted_to_list(self) -> None:
        cfg: dict[str, object] = {
            "i": 0,
            "s": "",
            "f": 0.0,
            "b": False,
            "e": "a",
            "ie": 1,
            "lit": "ok",
            "opt": None,
            "lst": [1, 2, 3],
            "tup": [4, 5],
            "nested": {"x": 0, "y": ""},
        }
        obj = DataclassInitializer.build(AllTypes, cfg)
        assert cast(object, obj.lst) == [1, 2, 3]
        assert cast(object, obj.tup) == (4, 5)

    def test_optional_none(self) -> None:
        cfg: dict[str, object] = {
            "i": 0,
            "s": "",
            "f": 0.0,
            "b": False,
            "e": "a",
            "ie": 1,
            "lit": "ok",
            "opt": None,
            "lst": [],
            "tup": (),
            "nested": {"x": 0, "y": ""},
        }
        obj = DataclassInitializer.build(AllTypes, cfg)
        assert obj.opt is None

    def test_works_with_omegaconf_dictconfig(self) -> None:
        cfg = OmegaConf.create(
            {
                "i": 1,
                "s": "x",
                "f": 1.0,
                "b": True,
                "e": "b",
                "ie": 1,
                "lit": "ng",
                "opt": 5,
                "lst": [],
                "tup": [],
                "nested": {"x": 2, "y": "y"},
            }
        )
        obj = DataclassInitializer.build(AllTypes, cfg)
        assert obj.i == 1
        assert obj.e is StrEnum.B
        assert obj.lit == "ng"
        assert obj.nested.x == 2

    def test_nested_field_as_dictconfig(self) -> None:
        """Nested field value can be OmegaConf DictConfig; it is converted and built."""
        cfg: dict[str, object] = {
            "i": 0,
            "s": "",
            "f": 0.0,
            "b": False,
            "e": "a",
            "ie": 1,
            "lit": "ok",
            "opt": None,
            "lst": [],
            "tup": (),
            "nested": OmegaConf.create({"x": 10, "y": "nested_from_omegaconf"}),
        }
        obj = DataclassInitializer.build(AllTypes, cfg)
        assert isinstance(obj.nested, Nested)
        assert obj.nested.x == 10
        assert obj.nested.y == "nested_from_omegaconf"

    def test_literal_with_int_values(self) -> None:
        """Literal can have int (or other) allowed values."""
        obj = DataclassInitializer.build(WithLiteralInt, {"level": 2})
        assert obj.level == 2
        obj2 = DataclassInitializer.build(WithLiteralInt, {"level": 1})
        assert obj2.level == 1

    def test_union_str_or_int(self) -> None:
        """Union[str, int] accepts either type from config."""
        obj_str = DataclassInitializer.build(WithUnion, {"u": "hello"})
        assert obj_str.u == "hello"
        obj_int = DataclassInitializer.build(WithUnion, {"u": 42})
        assert obj_int.u == 42

    def test_typed_tuple(self) -> None:
        """Tuple with type args is converted from list and validated."""
        obj = DataclassInitializer.build(WithTypedTuple, {"pair": [1, "two"]})
        assert obj.pair == (1, "two")
        assert isinstance(obj.pair[0], int)
        assert isinstance(obj.pair[1], str)

    def test_variadic_tuple(self) -> None:
        """tuple[T, ...] accepts any length and validates every element."""
        obj = DataclassInitializer.build(WithVariadicTuple, {"names": ["a", "b", "c"]})
        assert obj.names == ("a", "b", "c")
        assert DataclassInitializer.build(WithVariadicTuple, {"names": []}).names == ()
        with pytest.raises(TypeError):
            _ = DataclassInitializer.build(WithVariadicTuple, {"names": ["a", 1]})

    def test_typed_list_int(self) -> None:
        """list[int] accepts list of ints and is validated."""
        obj = DataclassInitializer.build(WithTypedList, {"items": [1, 2, 3]})
        assert obj.items == [1, 2, 3]


# --- Tests: TypeVar resolution through Generic inheritance ---


class TestGenericTypeVarResolution:
    """Fields inherited from a Generic base resolve through Generic[...] subscription, even across multiple inheritance levels."""

    def test_resolves_typevar_through_generic_inheritance_chain(self) -> None:
        obj = DataclassInitializer.build(
            ConcreteParameters, {"model_name": "a", "layer": 2}
        )
        assert obj.model_name is StrEnum.A
        assert obj.layer is IntEnumEx.TWO

    def test_unresolved_typevar_in_chain_falls_back_permissively(self) -> None:
        """A TypeVar no subclass ever binds to a concrete type validates permissively instead of raising."""
        obj = cast(
            "MidGeneric[object, object]",
            DataclassInitializer.build(MidGeneric, {"model_name": "x", "layer": 123}),
        )
        assert obj.model_name == "x"
        assert obj.layer == 123


# --- Tests: deep nesting ---


class TestDeepNesting:
    """Deeper than two levels of nested dataclasses build correctly."""

    def test_three_level_nesting(self) -> None:
        cfg: dict[str, object] = {"inner": {"inner": {"value": "deep"}}}
        obj = DataclassInitializer.build(Level3, cfg)
        assert isinstance(obj.inner, Level2)
        assert isinstance(obj.inner.inner, Level1)
        assert obj.inner.inner.value == "deep"


# --- Tests: default values ---


class TestDefaults:
    """When a field has a default or default_factory, it can be omitted from config."""

    def test_only_required_given(self) -> None:
        obj = DataclassInitializer.build(WithDefaults, {"required": 42})
        assert obj.required == 42
        assert obj.with_default == "default_str"
        assert obj.with_factory == []

    def test_override_default(self) -> None:
        obj = DataclassInitializer.build(
            WithDefaults,
            {"required": 1, "with_default": "custom", "with_factory": [1, 2]},
        )
        assert obj.required == 1
        assert obj.with_default == "custom"
        assert obj.with_factory == [1, 2]

    def test_default_factory_creates_new_list_each_time(self) -> None:
        a = DataclassInitializer.build(WithDefaults, {"required": 1})
        b = DataclassInitializer.build(WithDefaults, {"required": 2})
        assert a.with_factory is not b.with_factory
        assert a.with_factory == b.with_factory == []


# --- Tests: error cases ---


class TestErrors:
    """DataclassInitializer raises appropriate errors in invalid cases."""

    def test_target_not_dataclass_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="not a dataclass"):
            _ = DataclassInitializer.build(NotDataclass, {})

    def test_extra_keys_raise_value_error(self) -> None:
        with pytest.raises(ValueError, match="Unexpected keys"):
            _ = DataclassInitializer.build(
                NoDefaults, {"a": 1, "b": "x", "unknown_key": 0}
            )

    def test_missing_required_field_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Missing value for field"):
            _ = DataclassInitializer.build(NoDefaults, {"a": 1})
        with pytest.raises(ValueError, match="Missing value for field"):
            _ = DataclassInitializer.build(NoDefaults, {"b": "x"})
        with pytest.raises(ValueError, match="Missing value for field"):
            _ = DataclassInitializer.build(NoDefaults, {})

    def test_literal_invalid_value_raises_value_error(self) -> None:
        cfg: dict[str, object] = {
            "i": 0,
            "s": "",
            "f": 0.0,
            "b": False,
            "e": "a",
            "ie": 1,
            "lit": "invalid",
            "opt": None,
            "lst": [],
            "tup": (),
            "nested": {"x": 0, "y": ""},
        }
        with pytest.raises(ValueError, match="not one of the allowed literal values"):
            _ = DataclassInitializer.build(AllTypes, cfg)

    def test_enum_invalid_string_raises(self) -> None:
        cfg: dict[str, object] = {
            "i": 0,
            "s": "",
            "f": 0.0,
            "b": False,
            "e": "nonexistent",
            "ie": 1,
            "lit": "ok",
            "opt": None,
            "lst": [],
            "tup": (),
            "nested": {"x": 0, "y": ""},
        }
        with pytest.raises(ValueError):
            _ = DataclassInitializer.build(AllTypes, cfg)

    def test_wrong_type_after_build_raises_type_error(self) -> None:
        # e.g. passing str where int is expected causes constructor to accept it,
        # but DataclassValidator.valid_type should catch wrong type
        @dataclass
        class Strict:
            n: int

        # Dataclass allows any value; validator checks type. So we need a case where
        # _convert_value doesn't convert and we get wrong type. For int field,
        # passing "123" stays as str and validation fails.
        with pytest.raises(TypeError, match="incorrect type"):
            _ = DataclassInitializer.build(Strict, {"n": "not_an_int"})

    def test_literal_int_invalid_value_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="not one of the allowed literal values"):
            _ = DataclassInitializer.build(WithLiteralInt, {"level": 99})

    def test_int_enum_invalid_int_raises(self) -> None:
        """IntEnum with value not in enum raises."""
        cfg: dict[str, object] = {
            "i": 0,
            "s": "",
            "f": 0.0,
            "b": False,
            "e": "a",
            "ie": 999,
            "lit": "ok",
            "opt": None,
            "lst": [],
            "tup": (),
            "nested": {"x": 0, "y": ""},
        }
        with pytest.raises(ValueError):
            _ = DataclassInitializer.build(AllTypes, cfg)

    def test_typed_list_wrong_element_type_raises_type_error(self) -> None:
        """list[int] with non-int elements fails validation."""
        with pytest.raises(TypeError, match="incorrect type"):
            _ = DataclassInitializer.build(WithTypedList, {"items": ["a", "b"]})

    def test_union_value_incompatible_raises_value_error(self) -> None:
        """Union[str, int] with e.g. list raises."""
        with pytest.raises(ValueError, match="not compatible with any union type"):
            _ = DataclassInitializer.build(WithUnion, {"u": [1, 2, 3]})


# --- Containers of dataclasses ---


@dataclass
class Member:
    name: str
    weight: float = 1.0


@dataclass
class Group:
    members: tuple[Member, ...]
    leader: Member


@dataclass
class Containers:
    tup: tuple[Member, ...] = ()
    pair: tuple[Member, int] = (Member(name="p"), 0)
    lst: list[Member] = field(default_factory=list)
    named: dict[str, Member] = field(default_factory=dict)
    groups: dict[str, Group] = field(default_factory=dict)


@dataclass
class EnumTuple:
    values: tuple[StrEnum, ...]


class TestContainersOfDataclasses:
    """Dataclasses inside tuple, list, and dict fields."""

    def test_variadic_tuple_builds_each_element(self) -> None:
        obj = DataclassInitializer.build(
            Containers, {"tup": [{"name": "a"}, {"name": "b", "weight": 2.0}]}
        )
        assert obj.tup == (Member(name="a"), Member(name="b", weight=2.0))

    def test_fixed_tuple_builds_dataclass_positions(self) -> None:
        obj = DataclassInitializer.build(Containers, {"pair": [{"name": "x"}, 3]})
        assert obj.pair == (Member(name="x"), 3)

    def test_list_builds_each_element(self) -> None:
        obj = DataclassInitializer.build(Containers, {"lst": [{"name": "a"}]})
        assert obj.lst == [Member(name="a")]

    def test_dict_builds_each_value(self) -> None:
        obj = DataclassInitializer.build(
            Containers, {"named": {"first": {"name": "a"}, "second": {"name": "b"}}}
        )
        assert obj.named == {"first": Member(name="a"), "second": Member(name="b")}

    def test_two_levels_of_nesting(self) -> None:
        obj = DataclassInitializer.build(
            Containers,
            {
                "groups": {
                    "g": {
                        "members": [{"name": "a"}, {"name": "b"}],
                        "leader": {"name": "a"},
                    }
                }
            },
        )
        assert obj.groups["g"] == Group(
            members=(Member(name="a"), Member(name="b")), leader=Member(name="a")
        )

    def test_dict_config_input(self) -> None:
        cfg = OmegaConf.create(
            {
                "tup": [{"name": "a"}],
                "named": {"k": {"name": "b"}},
                "lst": [{"name": "c"}],
            }
        )
        obj = DataclassInitializer.build(Containers, cfg)
        assert obj.tup == (Member(name="a"),)
        assert obj.named == {"k": Member(name="b")}
        assert obj.lst == [Member(name="c")]

    def test_element_strictness_is_kept(self) -> None:
        with pytest.raises(TypeError):
            _ = DataclassInitializer.build(
                Containers, {"tup": [{"name": "a", "weight": 2}]}
            )

    def test_tuple_of_enum_strings_is_rejected(self) -> None:
        with pytest.raises(TypeError):
            _ = DataclassInitializer.build(EnumTuple, {"values": ["a", "b"]})


# --- Dataclasses in unions ---


@dataclass
class Circle:
    radius: float
    label: str = ""


@dataclass
class Rectangle:
    width: float
    height: float
    label: str = ""


@dataclass
class Square:
    width: float


@dataclass
class OptionalMember:
    member: Member | None = None


@dataclass
class TypingOptionalMember:
    # typing.Optional exercises the typing.Union branch.
    member: Optional[Member]  # noqa: UP045  # pyright: ignore[reportDeprecated]


@dataclass
class OptionalMemberContainers:
    lst: list[Member | None] = field(default_factory=list)
    tup: tuple[Member | None, ...] = ()
    named: dict[str, Member | None] = field(default_factory=dict)


@dataclass
class OneOfShapes:
    shape: Circle | Rectangle | Square | None


@dataclass
class Named:
    name: str


@dataclass
class MemberOrNamed:
    value: Member | Named


@dataclass
class MemberOrDict:
    value: Member | dict[str, object]


class TestDataclassesInUnions:
    """Dataclasses declared as members of a union."""

    @pytest.mark.parametrize("cls_", [OptionalMember, TypingOptionalMember])
    def test_mapping_builds_the_dataclass(
        self, cls_: type[OptionalMember] | type[TypingOptionalMember]
    ) -> None:
        obj = DataclassInitializer.build(cls_, {"member": {"name": "a", "weight": 2.0}})
        assert obj.member == Member(name="a", weight=2.0)

    def test_dict_config_builds_the_dataclass(self) -> None:
        cfg = OmegaConf.create({"member": {"name": "a"}})
        assert DataclassInitializer.build(OptionalMember, cfg).member == Member("a")

    def test_none_and_instances_are_kept(self) -> None:
        member = Member(name="a")
        assert (
            DataclassInitializer.build(OptionalMember, {"member": None}).member is None
        )
        assert (
            DataclassInitializer.build(OptionalMember, {"member": member}).member
            is member
        )

    def test_unknown_key_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Member: Unexpected keys"):
            _ = DataclassInitializer.build(
                OptionalMember, {"member": {"name": "a", "size": 1}}
            )

    def test_missing_key_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Member: Missing value for field name"):
            _ = DataclassInitializer.build(OptionalMember, {"member": {}})

    def test_container_elements_are_built(self) -> None:
        obj = DataclassInitializer.build(
            OptionalMemberContainers,
            {
                "lst": [{"name": "a"}, None],
                "tup": [None, {"name": "b"}],
                "named": {"c": {"name": "c"}, "none": None},
            },
        )
        assert obj.lst == [Member("a"), None]
        assert obj.tup == (None, Member("b"))
        assert obj.named == {"c": Member("c"), "none": None}

    def test_the_only_dataclass_taking_the_keys_is_built(self) -> None:
        def shape_of(**values: object) -> object:
            return DataclassInitializer.build(OneOfShapes, {"shape": values}).shape

        assert shape_of(radius=1.0) == Circle(radius=1.0)
        assert shape_of(width=1.0, height=2.0) == Rectangle(width=1.0, height=2.0)
        assert shape_of(width=1.0) == Square(width=1.0)

    def test_keys_no_dataclass_takes_raise_value_error(self) -> None:
        with pytest.raises(ValueError, match="fit none of Circle, Rectangle, Square"):
            _ = DataclassInitializer.build(OneOfShapes, {"shape": {"label": "a"}})

    def test_keys_several_dataclasses_take_raise_value_error(self) -> None:
        with pytest.raises(ValueError, match="fit more than one of Member, Named"):
            _ = DataclassInitializer.build(MemberOrNamed, {"value": {"name": "a"}})

    def test_mapping_is_kept_where_a_dict_is_declared(self) -> None:
        obj = DataclassInitializer.build(MemberOrDict, {"value": {"name": "a"}})
        assert obj.value == {"name": "a"}


# --- Containers declared in unions ---


@dataclass
class OptionalContainers:
    numbers: tuple[int, ...] | None = None
    pair: tuple[int, Member] | None = None
    members: list[Member] | None = None
    named: dict[str, Member] | None = None


@dataclass
class OptionalLiteral:
    level: Literal["low", "high"] | None


@dataclass
class TypingOptionalTuple:
    # typing.Optional exercises the typing.Union branch.
    numbers: Optional[tuple[int, ...]]  # noqa: UP045  # pyright: ignore[reportDeprecated]


@dataclass
class ListOrTuple:
    value: list[Member] | tuple[Member, ...]


@dataclass
class NumbersOrLabels:
    value: tuple[int, ...] | tuple[str, ...]


@dataclass
class ShapesOrMembers:
    value: tuple[Circle | Rectangle, ...] | tuple[Member, ...]


@dataclass
class MembersOrNamed:
    value: list[Member] | list[Named]


@dataclass
class MemberOrCounts:
    value: Member | dict[str, int]


@dataclass
class NestedContainers:
    points: list[tuple[int, int]] = field(default_factory=list)
    groups: dict[str, list[Member]] = field(default_factory=dict)


class TestContainersInUnions:
    """Tuples, lists, and dicts declared as members of a union, or inside another container."""

    def test_containers_are_converted_as_outside_a_union(self) -> None:
        cfg: dict[str, object] = {
            "numbers": [1, 2],
            "pair": [1, {"name": "p"}],
            "members": [{"name": "a"}],
            "named": {"b": {"name": "b"}},
        }
        expected = OptionalContainers(
            numbers=(1, 2),
            pair=(1, Member("p")),
            members=[Member("a")],
            named={"b": Member("b")},
        )
        assert DataclassInitializer.build(OptionalContainers, cfg) == expected
        assert (
            DataclassInitializer.build(OptionalContainers, OmegaConf.create(cfg))
            == expected
        )

    def test_typing_optional_is_converted(self) -> None:
        obj = DataclassInitializer.build(TypingOptionalTuple, {"numbers": [1, 2]})
        assert obj.numbers == (1, 2)

    def test_literal_in_a_union_takes_its_values_only(self) -> None:
        obj = DataclassInitializer.build(OptionalLiteral, {"level": "low"})
        assert obj.level == "low"
        with pytest.raises(ValueError, match="not compatible with any union type"):
            _ = DataclassInitializer.build(OptionalLiteral, {"level": "middle"})

    def test_none_is_kept(self) -> None:
        cfg = {"numbers": None, "pair": None, "members": None, "named": None}
        assert (
            DataclassInitializer.build(OptionalContainers, cfg) == OptionalContainers()
        )

    def test_empty_containers_are_converted(self) -> None:
        obj = DataclassInitializer.build(
            OptionalContainers, {"numbers": [], "members": [], "named": {}}
        )
        assert obj == OptionalContainers(numbers=(), members=[], named={})

    def test_wrong_element_raises_type_error(self) -> None:
        with pytest.raises(TypeError, match="incorrect type"):
            _ = DataclassInitializer.build(OptionalContainers, {"numbers": ["a"]})

    def test_wrong_length_raises_type_error(self) -> None:
        with pytest.raises(TypeError, match="incorrect type"):
            _ = DataclassInitializer.build(OptionalContainers, {"pair": [1]})

    def test_wrong_key_of_an_element_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Member: Unexpected keys"):
            _ = DataclassInitializer.build(
                OptionalContainers, {"members": [{"name": "a", "size": 1}]}
            )

    def test_container_no_member_takes_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="not compatible with any union type"):
            _ = DataclassInitializer.build(OptionalContainers, {"members": {"a": 1}})

    def test_the_type_of_the_value_is_preferred(self) -> None:
        items = [{"name": "a"}]
        assert DataclassInitializer.build(ListOrTuple, {"value": items}).value == [
            Member("a")
        ]
        assert DataclassInitializer.build(
            ListOrTuple, {"value": tuple(items)}
        ).value == (Member("a"),)

    def test_the_only_container_taking_the_elements_is_built(self) -> None:
        def value_of(*items: object) -> object:
            return DataclassInitializer.build(
                ShapesOrMembers, {"value": list(items)}
            ).value

        assert value_of({"name": "a"}) == (Member("a"),)
        assert value_of({"radius": 1.0}, {"width": 1.0, "height": 2.0}) == (
            Circle(1.0),
            Rectangle(1.0, 2.0),
        )

    def test_elements_no_container_takes_raise_value_error(self) -> None:
        with pytest.raises(ValueError, match="fit none of"):
            _ = DataclassInitializer.build(NumbersOrLabels, {"value": [1, "a"]})

    def test_elements_built_differently_raise_value_error(self) -> None:
        with pytest.raises(ValueError, match="fit more than one of"):
            _ = DataclassInitializer.build(MembersOrNamed, {"value": [{"name": "a"}]})

    def test_members_giving_the_same_value_are_not_ambiguous(self) -> None:
        assert DataclassInitializer.build(NumbersOrLabels, {"value": []}).value == ()

    def test_dataclass_is_built_where_the_dict_does_not_take_the_values(self) -> None:
        def value_of(**values: object) -> object:
            return DataclassInitializer.build(MemberOrCounts, {"value": values}).value

        assert value_of(name="a") == Member("a")
        assert value_of(name=1) == {"name": 1}

    def test_containers_inside_containers_are_converted(self) -> None:
        obj = DataclassInitializer.build(
            NestedContainers,
            {"points": [[1, 2], [3, 4]], "groups": {"g": [{"name": "a"}]}},
        )
        assert obj.points == [(1, 2), (3, 4)]
        assert obj.groups == {"g": [Member("a")]}


# --- Booleans given to integer fields ---


@dataclass
class IntegerField:
    value: int


@dataclass
class OptionalIntegerField:
    value: int | None


@dataclass
class IntegerListField:
    value: list[int]


@dataclass
class IntegerDictField:
    value: dict[str, int]


@dataclass
class IntegerTupleField:
    value: tuple[int, ...]


@dataclass
class IntEnumField:
    value: IntEnumEx


@dataclass
class OptionalIntEnumField:
    value: IntEnumEx | None


@dataclass
class IntegerLiteralField:
    value: Literal[0, 1]


@dataclass
class IntegerLiteralListField:
    value: list[Literal[0, 1]]


@dataclass
class IntegerDefaultingToBoolean:
    value: int = True


@dataclass
class BooleanField:
    value: bool


@dataclass
class IntegerOrBooleanField:
    value: int | bool


@dataclass
class IntegerOrBooleanListField:
    value: list[int | bool]


@dataclass
class BooleanLiteralField:
    value: Literal[True, "auto"]


class TestBooleansAreNotIntegers:
    """A boolean is refused where an integer is declared, though bool is a subclass of int."""

    @pytest.mark.parametrize(
        ("cls_", "value"),
        [
            (IntegerField, True),
            (IntegerField, False),
            (IntegerListField, [1, True]),
            (IntegerDictField, {"a": True}),
            (IntegerTupleField, [1, True]),
            (IntEnumField, True),
            (IntegerLiteralListField, [True]),
        ],
    )
    def test_boolean_raises_type_error(self, cls_: type[object], value: object) -> None:
        with pytest.raises(TypeError, match="incorrect type"):
            _ = DataclassInitializer.build(cls_, {"value": value})

    def test_boolean_default_raises_type_error(self) -> None:
        with pytest.raises(TypeError, match="incorrect type"):
            _ = DataclassInitializer.build(IntegerDefaultingToBoolean, {})

    @pytest.mark.parametrize("cls_", [OptionalIntegerField, OptionalIntEnumField])
    def test_boolean_in_union_raises_value_error(self, cls_: type[object]) -> None:
        """A value no member of a union takes is a ValueError, as for any other type."""
        with pytest.raises(ValueError, match="not compatible with any union type"):
            _ = DataclassInitializer.build(cls_, {"value": True})

    def test_boolean_for_integer_literal_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="not one of the allowed literal values"):
            _ = DataclassInitializer.build(IntegerLiteralField, {"value": True})

    def test_integer_for_boolean_literal_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="not one of the allowed literal values"):
            _ = DataclassInitializer.build(BooleanLiteralField, {"value": 1})

    def test_boolean_is_kept_where_declared(self) -> None:
        cfg: dict[str, object] = {"value": True}
        assert DataclassInitializer.build(BooleanField, cfg).value is True
        assert DataclassInitializer.build(IntegerOrBooleanField, cfg).value is True
        assert DataclassInitializer.build(BooleanLiteralField, cfg).value is True
        items = DataclassInitializer.build(
            IntegerOrBooleanListField, {"value": [1, True]}
        ).value
        assert items == [1, True]
        assert items[1] is True
