from dataclasses import Field, fields, is_dataclass
from enum import Enum, IntEnum
from types import UnionType
from typing import (
    Any,
    Literal,
    TypeVar,
    Union,  # pyright: ignore[reportDeprecated]
    cast,
    get_args,
    get_origin,
)

from .typevar_resolver import TypeVarResolver

T = TypeVar("T")


class DataclassValidator:
    """Validate that the fields of a dataclass instance match their type annotations."""

    @staticmethod
    def valid_type(instance_object: object, cls_: type[T]) -> None:
        """
        Validate that the output instance has the correct types for all fields.

        This method checks that each field in the dataclass instance matches
        the expected type annotation, including handling of generic types,
        optional types, and nested dataclasses.

        Parameters
        ----------
        instance_object: object
            The dataclass instance to validate.
        cls_: type[T]
            The expected dataclass class type.

        Raises
        ------
        TypeError
            If any field has an incorrect type.
        """
        if not is_dataclass(cls_):
            raise TypeError(f"Class {cls_.__name__} is not a dataclass")

        resolved_hints = TypeVarResolver.resolve_hints(cls_)

        for field in fields(cls_):
            DataclassValidator._validate_field(
                field=field,
                instance_object=instance_object,
                cls_=cls_,
                expected_type=resolved_hints[field.name],
            )

    @staticmethod
    def is_literal_value(value: object, literal_values: tuple[object, ...]) -> bool:
        """
        Check if a value is one of the values a Literal allows.

        Booleans match booleans only, although True equals 1 and False equals 0.

        Parameters
        ----------
        value: object
            The value to check.
        literal_values: tuple[object, ...]
            The values the Literal allows.

        Returns
        -------
        bool
            True if the Literal allows the value.
        """
        return any(
            value == literal_value
            and isinstance(value, bool) is isinstance(literal_value, bool)
            for literal_value in literal_values
        )

    @staticmethod
    def is_empty_tuple(expected_type: object) -> bool:
        """
        Check if a type is tuple[()], which has no arguments like a tuple of anything.

        Parameters
        ----------
        expected_type: object
            The type annotation.

        Returns
        -------
        bool
            True for the type of the empty tuple.
        """
        # typing.Tuple has no __args__ at all, where get_args gives the same for both.
        return (
            get_origin(expected_type) is tuple
            and getattr(expected_type, "__args__", None) == ()
        )

    @staticmethod
    def _validate_field(
        field: Field[object],
        instance_object: object,
        cls_: type,
        expected_type: object = None,
    ) -> None:
        """
        Validate a field of the dataclass instance.

        Parameters
        ----------
        field: Field[object]
            The field to validate.
        instance_object: object
            The dataclass instance to validate.
        cls_: type
            The dataclass class being validated, included in the error message.
        expected_type: object, optional
            Resolved type for the field (e.g. from get_type_hints).
            If None, field.type is used (may be a string under PEP 563).

        Raises
        ------
        TypeError
            If the field has an incorrect type.
        """
        field_name = field.name
        field_value = cast(object, getattr(instance_object, field_name))
        if expected_type is None:
            expected_type = cast(object, field.type)

        # Skip validation if field value is None and type allows None
        if field_value is None and DataclassValidator._allows_none(
            type_hint=expected_type
        ):
            return

        # Validate the field type
        if DataclassValidator.is_valid_value(
            value=field_value, expected_type=expected_type
        ):
            return
        raise TypeError(
            f"{cls_.__name__}: Field '{field_name}' has incorrect type. "
            + f"Expected {expected_type}, got {type(field_value).__name__}"
        )

    @staticmethod
    def _allows_none(type_hint: object) -> bool:
        """
        Check if a type hint allows None values (Union[SomeType, None] or SomeType | None).

        Parameters
        ----------
        type_hint: object
            The type hint to check.

        Returns
        -------
        bool
            True if the type hint allows None values.
        """
        # Handle Union types (Union[X, None] or X | None)
        origin = cast(object, get_origin(type_hint))
        if origin is Union or origin is UnionType:  # pyright: ignore[reportDeprecated]
            args = cast("tuple[object, ...]", get_args(type_hint))
            return type(None) in args
        elif origin is type(None):
            return True
        return False

    @staticmethod
    def is_valid_value(value: object, expected_type: object) -> bool:
        """
        Check if a value matches the expected type, the elements of containers included.

        Parameters
        ----------
        value: object
            The value to validate.
        expected_type: object
            The expected type annotation.

        Returns
        -------
        bool
            True if the value matches the expected type.
        """
        # typing.Any should accept any value (including None) without validation.
        if expected_type is Any:
            return True

        # Handle None values
        if value is None:
            return DataclassValidator._allows_none(type_hint=expected_type)

        # Handle generic types first (before direct type matches)
        origin = cast(object, get_origin(expected_type))

        # Handle Union types
        if origin is Union or origin is UnionType:  # pyright: ignore[reportDeprecated]
            args = cast("tuple[object, ...]", get_args(expected_type))
            return any(DataclassValidator.is_valid_value(value, arg) for arg in args)

        if origin is not None:
            return DataclassValidator._validate_generic_type(value, expected_type)

        return DataclassValidator._validate_simple_types(expected_type, value)

    @staticmethod
    def _validate_simple_types(expected_type: object, value: object) -> bool:
        """
        Validate that a value matches the expected type.

        Parameters
        ----------
        expected_type: object
            The expected type.
        value: object
            The value to validate.

        Returns
        -------
        bool
            True if the value matches the expected type.
        """
        # Handle Enum types
        if isinstance(expected_type, type) and issubclass(expected_type, Enum):
            return isinstance(value, expected_type)
        if isinstance(expected_type, type) and issubclass(expected_type, IntEnum):
            return isinstance(value, expected_type)
        # Handle dataclass types
        if isinstance(expected_type, type) and is_dataclass(expected_type):
            return isinstance(value, expected_type)

        # bool is a subclass of int, but a boolean is not meant as a number
        if expected_type is int:
            return isinstance(value, int) and not isinstance(value, bool)

        # Handle basic built-in types
        if isinstance(expected_type, type) and expected_type in (
            tuple,
            list,
            dict,
            str,
            float,
            bool,
        ):
            return isinstance(value, expected_type)

        # Handle other types (only if they are not parameterized generics)
        if isinstance(expected_type, type):
            return isinstance(value, expected_type)

        raise ValueError(
            f"Expected type {expected_type} is not supported in _validate_simple_types"
        )

    @staticmethod
    def _validate_generic_type(value: object, expected_type: object) -> bool:
        """
        Validate generic types like List[T], Dict[K, V], Literal[T], etc.

        Parameters
        ----------
        value: object
            The value to validate.
        expected_type: object
            The expected generic type.

        Returns
        -------
        bool
            True if the value matches the expected generic type.
        """
        origin = cast(object, get_origin(expected_type))
        args = cast("tuple[object, ...]", get_args(expected_type))

        if origin is Literal:
            return DataclassValidator.is_literal_value(value, args)

        if origin is list:
            if not isinstance(value, list):
                return False
            list_value = cast("list[object]", value)
            if not args:  # List without type parameters
                return True
            # Check that all elements match the list type parameter
            element_type = args[0]
            return all(
                DataclassValidator.is_valid_value(
                    value=item,
                    expected_type=element_type,
                )
                for item in list_value
            )

        elif origin is dict:
            if not isinstance(value, dict):
                return False
            dict_value = cast("dict[object, object]", value)
            if not args:  # Dict without type parameters
                return True
            # Check key and value types
            key_type, value_type = args[0], args[1]
            return all(
                DataclassValidator.is_valid_value(value=k, expected_type=key_type)
                and DataclassValidator.is_valid_value(value=v, expected_type=value_type)
                for k, v in dict_value.items()
            )

        elif origin is tuple:
            if not isinstance(value, tuple):
                return False
            tuple_value = cast("tuple[object, ...]", value)
            if not args:
                return not tuple_value or not DataclassValidator.is_empty_tuple(
                    expected_type
                )
            # Check that all elements match their respective types
            if len(args) == 2 and args[1] is Ellipsis:  # Tuple[T, ...]
                element_type = args[0]
                return all(
                    DataclassValidator.is_valid_value(
                        value=item,
                        expected_type=element_type,
                    )
                    for item in tuple_value
                )
            else:  # Tuple[T1, T2, ...]
                if len(tuple_value) != len(args):
                    return False
                return all(
                    DataclassValidator.is_valid_value(
                        value=item,
                        expected_type=arg_type,
                    )
                    for item, arg_type in zip(tuple_value, args, strict=True)
                )

        if isinstance(origin, type):
            return isinstance(value, origin)

        raise ValueError(
            f"Expected type {expected_type} is not supported in _validate_generic_type"
        )
