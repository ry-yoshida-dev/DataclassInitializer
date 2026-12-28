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
        - tuple fields: convert from list or tuple to tuple.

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

        # Handle OmegaConf containers
        if type(value) in (ListConfig, DictConfig):
            value = cast(object, OmegaConf.to_container(value, resolve=True))

        origin = cast(object, get_origin(expected_type))
        container_type: object = origin if origin is not None else expected_type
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

                # Check if value type matches union type directly
                if type(value) is union_type or type(value) is get_origin(union_type):
                    return value

            built = DataclassInitializer._build_element(expected_type, value)
            if built is not value:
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

        # Handle tuple/list fields, both parameterized (tuple[int, str]) and bare (tuple)
        type_args = cast("tuple[object, ...]", get_args(expected_type))
        if container_type is tuple and isinstance(value, (list, tuple, ListConfig)):
            items = list(cast(Iterable[object], value))
            if len(type_args) == 2 and type_args[1] is Ellipsis:
                return tuple(
                    DataclassInitializer._build_element(type_args[0], item)
                    for item in items
                )
            if type_args and len(type_args) == len(items):
                return tuple(
                    DataclassInitializer._build_element(item_type, item)
                    for item_type, item in zip(type_args, items, strict=True)
                )
            return tuple(items)

        if container_type is list and isinstance(value, (list, ListConfig)):
            items = list(cast(Iterable[object], value))
            if len(type_args) == 1:
                return [
                    DataclassInitializer._build_element(type_args[0], item)
                    for item in items
                ]
            return items

        if container_type is dict and len(type_args) == 2:
            return DataclassInitializer._build_values(type_args[1], value)

        # Handle nested dataclasses
        return DataclassInitializer._build_element(expected_type, value)

    @staticmethod
    def _build_values(value_type: object, value: object) -> object:
        """
        Build the values of a dict field as dataclasses when their type is one.

        Parameters
        ----------
        value_type: object
            The declared type of the dict values.
        value: object
            The raw field value from the configuration.

        Returns
        -------
        object
            A dict with built values, or the value unchanged if it is not a dict.
        """
        if isinstance(value, dict):
            mapping = cast("dict[object, object]", value)
            return {
                key: DataclassInitializer._build_element(value_type, item)
                for key, item in mapping.items()
            }
        return value

    @staticmethod
    def _build_element(element_type: object, value: object) -> object:
        """
        Build a field value or container element as a dataclass when its type declares one.

        Only dataclasses are built; other values, Enum members included,
        are returned unchanged and left to type validation.

        Parameters
        ----------
        element_type: object
            The declared type: a dataclass, or a union with dataclass members.
        value: object
            The raw value from the configuration.

        Returns
        -------
        object
            The built dataclass, or the value unchanged.
        """
        if not isinstance(value, dict):
            return value
        dict_value = cast("dict[object, object]", value)
        element_cfg: dict[str, object] = {
            str(key): item for key, item in dict_value.items()
        }
        dataclass_type = DataclassInitializer._select_dataclass(
            element_type, set(element_cfg)
        )
        if dataclass_type is None:
            return value
        return DataclassInitializer.build(cls_=dataclass_type, cfg=element_cfg)

    @staticmethod
    def _select_dataclass(declared_type: object, keys: set[str]) -> type | None:
        """
        Select the dataclass to build from a mapping with the given keys.

        A single declared dataclass is selected whatever the keys are, so that
        building it reports the wrong ones. Among several members of a union,
        the only one that knows every key and needs no other is selected.

        Parameters
        ----------
        declared_type: object
            The declared type of the value.
        keys: set[str]
            The keys of the mapping.

        Returns
        -------
        type | None
            The dataclass, or None if the type declares none or a union also takes the mapping as a dict.

        Raises
        ------
        ValueError
            If the keys fit none or more than one of several dataclasses.
        """
        origin = cast(object, get_origin(declared_type))
        members: tuple[object, ...] = (declared_type,)
        if origin is Union or origin is UnionType:  # pyright: ignore[reportDeprecated]
            members = cast("tuple[object, ...]", get_args(declared_type))
        if any(member is dict or get_origin(member) is dict for member in members):
            return None

        candidates: list[type] = [
            member
            for member in members
            if isinstance(member, type) and is_dataclass(member)
        ]
        if len(candidates) <= 1:
            return candidates[0] if candidates else None

        fitting = [
            candidate
            for candidate in candidates
            if DataclassInitializer._is_fitting(candidate, keys)
        ]
        if len(fitting) == 1:
            return fitting[0]
        names = ", ".join(candidate.__name__ for candidate in fitting or candidates)
        raise ValueError(
            f"Keys {sorted(keys)} fit {'more than one' if fitting else 'none'} of {names}"
        )

    @staticmethod
    def _is_fitting(cls_: type, keys: set[str]) -> bool:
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
