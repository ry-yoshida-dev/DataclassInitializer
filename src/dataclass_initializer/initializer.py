from collections.abc import Iterable, Mapping
from dataclasses import MISSING, Field, fields, is_dataclass
from enum import Enum, IntEnum
from types import UnionType

# typing.Union is still needed at runtime to recognize Union[...] and Optional[...] hints.
from typing import (
    Literal,
    TypeVar,
    Union,  # pyright: ignore[reportDeprecated]
    cast,
    get_args,
    get_origin,
    get_type_hints,
)

from omegaconf import DictConfig, ListConfig, OmegaConf

from .typevar_resolver import TypeVarResolver
from .validator import DataclassValidator

T = TypeVar("T")


class DataclassInitializer:
    """Build dataclass instances from configuration mappings with strict type validation."""

    @staticmethod
    def build(cls_: type[T], cfg: Mapping[str, object] | DictConfig) -> T:
        """
        Build a dataclass instance from a configuration dictionary or DictConfig object.

        This method performs the following steps:
        1. Validate that the config does not contain unexpected keys.
        2. Process each field of the dataclass to determine its value,
           taking defaults and nested dataclasses into account.
        3. Instantiate and return the dataclass with the resolved values.

        Parameters
        ----------
        cls_: type[T]
            The dataclass class to instantiate.
        cfg: Mapping[str, object] | DictConfig
            The configuration dictionary or DictConfig object containing values for fields.

        Returns
        -------
        T
            An instance of the dataclass `cls_` populated with values from `cfg`.
        """
        if not is_dataclass(cls_):
            raise ValueError(f"Target class {cls_.__name__} is not a dataclass")

        DataclassInitializer._valid_cfg(cls_=cls_, cfg=cfg)  # Validate keys

        resolved_hints: dict[str, object]
        try:
            resolved_hints = get_type_hints(cls_)
        except Exception:
            resolved_hints = {}

        # Resolve TypeVars inherited from Generic bases (e.g. `value: T` on
        # `Generic[T]`) to the concrete type a subclass bound them to via
        # `Base[Concrete]`; get_type_hints alone does not do this substitution.
        typevar_map = TypeVarResolver.build_typevar_map(cls_)

        # Build initialization arguments for the dataclass
        init_kwargs: dict[str, object] = {
            f.name: DataclassInitializer._process_field(
                f,
                cfg,
                cls_,
                TypeVarResolver.resolve(
                    resolved_hints.get(f.name, f.type), typevar_map
                ),
            )
            for f in fields(cls_)
            if f.init
        }
        instance_object = cls_(**init_kwargs)

        DataclassValidator.valid_type(instance_object, cls_)
        return instance_object

    @staticmethod
    def _valid_cfg(cls_: type, cfg: Mapping[str, object] | DictConfig) -> None:
        """
        Validate that the config contains only keys corresponding to the dataclass fields.

        Parameters
        ----------
        cls_: type
            The dataclass class to validate against.
        cfg: Mapping[str, object] | DictConfig
            The configuration to check.

        Raises
        ------
        ValueError
            If there are unexpected keys in `cfg` that are not fields of `cls`.
        """
        # Only validate keys that could be passed to the constructor.
        # This avoids accepting configuration for dataclass fields declared with init=False.
        field_names = {f.name for f in fields(cls_) if f.init}
        extra_keys = set(cfg.keys()) - field_names
        if extra_keys:
            raise ValueError(f"{cls_.__name__}: Unexpected keys in input: {extra_keys}")

    @staticmethod
    def _process_field(
        f: Field[object],
        cfg: Mapping[str, object] | DictConfig,
        cls_: type,
        expected_type: object = None,
    ) -> object:
        """
        Determine the value to use for a given dataclass field.

        Resolution order:
        1. If the key exists in `cfg`, use the converted value.
        2. Else if the field has a default, use the default.
        3. Else if the field has a default factory, call it to obtain the value.
        4. Otherwise, raise an error for missing value.

        Parameters
        ----------
        f: Field[object]
            The dataclass field object.
        cfg: Mapping[str, object] | DictConfig
            The configuration containing potential values.
        cls_: type
            The dataclass class `f` belongs to, included in error messages.
        expected_type: object, optional
            Resolved type for the field (e.g. from get_type_hints).
            Used for Enum/dataclass conversion when f.type is a string (PEP 563).

        Returns
        -------
        object
            The value for the field.
        """
        key = f.name
        if expected_type is None:
            expected_type = cast(object, f.type)
        if key in cfg:
            return DataclassInitializer._convert_value(f, cfg[key], cls_, expected_type)
        if f.default is not MISSING:
            return f.default
        if f.default_factory is not MISSING:
            factory = f.default_factory
            return factory() if callable(factory) else factory
        raise ValueError(f"{cls_.__name__}: Missing value for field {key}")

    @staticmethod
    def _convert_value(
        f: Field[object],
        value: object,
        cls_: type,
        expected_type: object = None,
    ) -> object:
        """
        Convert the value from the config to match the dataclass field type if necessary.

        Special cases handled:
        - Enum fields: convert from string to the appropriate Enum member.
        - Nested dataclass fields, unions with a dataclass included: recursively build the nested dataclass.
        - tuple, list, and dict fields, inside unions and one another too: convert lists to tuples and build the
          dataclasses inside.

        Parameters
        ----------
        f: Field[object]
            The dataclass field whose type should be matched.
        value: object
            The raw value from the configuration.
        cls_: type
            The dataclass class `f` belongs to, included in error messages.
        expected_type: object, optional
            Resolved type for the field (e.g. from get_type_hints).
            When using PEP 563, f.type may be a string; expected_type is the actual type.

        Returns
        -------
        object
            The value converted to the appropriate type for the field.
        """
        if expected_type is None:
            expected_type = cast(object, f.type)
        # Kept apart from expected_type, whose type the checks below narrow
        declared_type: object = expected_type

        # Handle OmegaConf containers
        if type(value) in (ListConfig, DictConfig):
            value = cast(object, OmegaConf.to_container(value, resolve=True))

        origin = cast(object, get_origin(expected_type))
        if origin is Union or origin is UnionType:  # pyright: ignore[reportDeprecated]
            union_types = cast("tuple[object, ...]", get_args(expected_type))

            for union_type in union_types:
                # Handle None type
                if union_type is type(None) or union_type is None:
                    if value is None:
                        return value
                    continue

                # Handle Enum types in union - try to convert string to Enum
                if isinstance(union_type, type):
                    if (
                        issubclass(union_type, IntEnum)
                        and isinstance(value, int)
                        and not isinstance(value, bool)
                    ):
                        return union_type(value)
                    if issubclass(union_type, Enum) and isinstance(value, str):
                        try:
                            return union_type(value)
                        except (ValueError, KeyError):
                            continue

                # Containers may still need their elements built
                if type(value) is union_type and union_type not in (list, tuple, dict):
                    return value

            built = DataclassInitializer._build_element(expected_type, value)
            if built is not value or DataclassValidator.is_valid_value(
                value, expected_type
            ):
                return built
            raise ValueError(
                f"{cls_.__name__}.{f.name}: Value [{type(value).__name__}: {value}] "
                + f"is not compatible with any union type {union_types}"
            )

        if (
            isinstance(expected_type, type)
            and issubclass(expected_type, IntEnum)
            and isinstance(value, int)
            and not isinstance(value, bool)
        ):
            return expected_type(value)

        if (
            isinstance(expected_type, type)
            and issubclass(expected_type, Enum)
            and isinstance(value, str)
        ):
            return expected_type(value)

        if origin is Literal:
            literal_values = cast("tuple[object, ...]", get_args(expected_type))
            if not DataclassValidator.is_literal_value(value, literal_values):
                raise ValueError(
                    f"{cls_.__name__}.{f.name}: Value '{value}' is not one of the "
                    + f"allowed literal values: {literal_values}"
                )
            return value

        # Handle containers and nested dataclasses
        return DataclassInitializer._build_element(declared_type, value)

    @staticmethod
    def _build_element(declared_type: object, value: object) -> object:
        """
        Convert a container or mapping to its declared type, building the dataclasses inside.

        Fields, container elements, and union members are all converted here. Other
        values, Enum members included, are returned unchanged and left to type validation.

        Parameters
        ----------
        declared_type: object
            The declared type: a dataclass, a tuple, list, or dict, or a union of them.
        value: object
            The raw value from the configuration.

        Returns
        -------
        object
            The converted value, or the value unchanged if the type does not take it.
        """
        origin = cast(object, get_origin(declared_type))
        type_args = cast("tuple[object, ...]", get_args(declared_type))
        if origin is Union or origin is UnionType:  # pyright: ignore[reportDeprecated]
            return DataclassInitializer._build_union_member(type_args, value)
        if not DataclassInitializer._is_convertible(declared_type, value):
            return value

        if isinstance(value, dict):
            mapping = cast("dict[object, object]", value)
            if isinstance(declared_type, type) and is_dataclass(declared_type):
                return DataclassInitializer.build(
                    cls_=declared_type,
                    cfg={str(key): item for key, item in mapping.items()},
                )
            if len(type_args) != 2:
                return mapping
            return {
                key: DataclassInitializer._build_element(type_args[1], item)
                for key, item in mapping.items()
            }

        items = cast("list[object] | tuple[object, ...]", value)
        item_types = DataclassInitializer._item_types(declared_type, len(items))
        # A wrong number of items is left to type validation
        built_items: Iterable[object] = (
            items
            if item_types is None
            else (
                DataclassInitializer._build_element(item_type, item)
                for item_type, item in zip(item_types, items, strict=True)
            )
        )
        is_tuple = declared_type is tuple or origin is tuple
        return tuple(built_items) if is_tuple else list(built_items)

    @staticmethod
    def _build_union_member(
        members: tuple[object, ...],
        value: object,
    ) -> object:
        """
        Convert a container or mapping to the member of a union that takes it.

        A value that already matches a member is kept. A single member taking the
        kind of the value is built whatever is inside, so that building it reports
        what is wrong. Among several, those whose contents fit are built, the ones of
        the value's own type before others, and they must all give the same value, so
        that the order of the members never decides.

        Parameters
        ----------
        members: tuple[object, ...]
            The member types of the union.
        value: object
            The raw value from the configuration.

        Returns
        -------
        object
            The converted value, or the value unchanged if no member takes its kind.

        Raises
        ------
        ValueError
            If the contents fit none of several members, or several that give different values.
        """
        if any(DataclassValidator.is_valid_value(value, member) for member in members):
            return value
        candidates = [
            member
            for member in members
            if DataclassInitializer._is_convertible(member, value)
        ]
        if not candidates:
            return value
        if len(candidates) == 1:
            return DataclassInitializer._build_element(candidates[0], value)

        fitting = [
            candidate
            for candidate in candidates
            if DataclassInitializer._is_fitting(candidate, value)
        ]
        same_type = [
            candidate for candidate in fitting if get_origin(candidate) is type(value)
        ]
        built = [
            DataclassInitializer._build_element(candidate, value)
            for candidate in same_type or fitting
        ]
        if built and all(other == built[0] for other in built[1:]):
            return built[0]
        names = ", ".join(
            candidate.__name__ if isinstance(candidate, type) else str(candidate)
            for candidate in fitting or candidates
        )
        raise ValueError(
            f"The contents of {value} fit {'more than one' if fitting else 'none'} of {names}"
        )

    @staticmethod
    def _is_convertible(declared_type: object, value: object) -> bool:
        """
        Check if a type takes the kind of a container or mapping, whatever is inside.

        Parameters
        ----------
        declared_type: object
            The declared type, not a union.
        value: object
            The raw value from the configuration.

        Returns
        -------
        bool
            True for a list or tuple given to a tuple, a list given to a list, and a dict given to a dict or dataclass.
        """
        container_type = cast(object, get_origin(declared_type)) or declared_type
        if container_type is tuple:
            return isinstance(value, (list, tuple))
        if container_type is list:
            return isinstance(value, list)
        return isinstance(value, dict) and (
            container_type is dict
            or (isinstance(declared_type, type) and is_dataclass(declared_type))
        )

    @staticmethod
    def _item_types(declared_type: object, length: int) -> tuple[object, ...] | None:
        """
        List the declared type of each item of a list or tuple.

        Parameters
        ----------
        declared_type: object
            The declared list or tuple type.
        length: int
            The number of items given.

        Returns
        -------
        tuple[object, ...] | None
            One type per item, or None if the type declares no items or another number of them.
        """
        type_args = cast("tuple[object, ...]", get_args(declared_type))
        is_repeated = get_origin(declared_type) is list or (
            len(type_args) == 2 and type_args[1] is Ellipsis
        )
        if is_repeated:
            return type_args[:1] * length
        return type_args if type_args and len(type_args) == length else None

    @staticmethod
    def _is_fitting(declared_type: object, value: object) -> bool:
        """
        Check if a value can be converted to a type, judging mappings for dataclasses by their keys.

        Parameters
        ----------
        declared_type: object
            The declared type.
        value: object
            The raw value from the configuration.

        Returns
        -------
        bool
            True if the value matches the type already, or everything inside it fits.
        """
        if DataclassValidator.is_valid_value(value, declared_type):
            return True
        origin = cast(object, get_origin(declared_type))
        type_args = cast("tuple[object, ...]", get_args(declared_type))
        if origin is Union or origin is UnionType:  # pyright: ignore[reportDeprecated]
            return any(
                DataclassInitializer._is_fitting(member, value) for member in type_args
            )
        if not DataclassInitializer._is_convertible(declared_type, value):
            return False

        if isinstance(value, dict):
            mapping = cast("dict[object, object]", value)
            if isinstance(declared_type, type) and is_dataclass(declared_type):
                return DataclassInitializer._is_taking_keys(
                    declared_type, {str(key) for key in mapping}
                )
            return len(type_args) == 2 and all(
                DataclassValidator.is_valid_value(key, type_args[0])
                and DataclassInitializer._is_fitting(type_args[1], item)
                for key, item in mapping.items()
            )

        items = cast("list[object] | tuple[object, ...]", value)
        if not type_args:
            return True
        item_types = DataclassInitializer._item_types(declared_type, len(items))
        return item_types is not None and all(
            DataclassInitializer._is_fitting(item_type, item)
            for item_type, item in zip(item_types, items, strict=True)
        )

    @staticmethod
    def _is_taking_keys(cls_: type, keys: set[str]) -> bool:
        """
        Check if a dataclass knows every key and needs no other.

        Parameters
        ----------
        cls_: type
            The dataclass class.
        keys: set[str]
            The keys of the mapping.

        Returns
        -------
        bool
            True if the keys are fields of the dataclass and include those without a default.
        """
        init_fields = [f for f in fields(cls_) if f.init]
        required = {
            f.name
            for f in init_fields
            if f.default is MISSING and f.default_factory is MISSING
        }
        return required <= keys <= {f.name for f in init_fields}
