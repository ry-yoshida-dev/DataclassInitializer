from dataclasses import fields
from typing import Generic, TypeVar, cast, get_args, get_origin, get_type_hints


class TypeVarResolver:
    """
    Resolve TypeVars in dataclass field type hints to the types subclasses bound.

    A TypeVar appearing in a dataclass field's type hint, bare or inside a container
    or union, is resolved to the concrete type a subclass supplied via Generic[...]
    subscription.

    `typing.get_type_hints` does not perform this substitution: a field
    inherited from a generic base (e.g. `value: T` on `Generic[T]`) keeps
    its TypeVar even when a subclass binds `T` to a concrete type via
    `Base[Concrete]`. This follows the `__orig_bases__` of the class to recover
    that binding, through multiple inheritance levels. Bindings are kept per
    class, since classes may share one TypeVar and bind it differently.
    """

    @staticmethod
    def resolve_hints(cls_: type) -> dict[str, object]:
        """
        Get the type of every field of a dataclass, its TypeVars resolved.

        A TypeVar no subclass ever binds to a concrete type gives its `__bound__`
        (or `object` if unbound), so validation degrades permissively.

        Parameters
        ----------
        cls_: type
            The dataclass class.

        Returns
        -------
        dict[str, object]
            The type of each field by its name. Types that cannot be evaluated stay
            as they were written.
        """
        hints: dict[str, object]
        try:
            hints = get_type_hints(cls_)
        except Exception:
            hints = {}
        bindings: dict[type, dict[TypeVar, object]] = {}
        TypeVarResolver._collect_bindings(cls_, {}, bindings)

        resolved: dict[str, object] = {}
        for field in fields(cls_):
            # Subclasses share the Field object of the class that declares it, the last one in the MRO.
            owner = [
                klass
                for klass in cls_.__mro__
                if cast(
                    "dict[str, object]", klass.__dict__.get("__dataclass_fields__", {})
                ).get(field.name)
                is field
            ][-1]
            hint = TypeVarResolver._substitute(
                hints.get(field.name, field.type), bindings.get(owner, {})
            )
            resolved[field.name] = TypeVarResolver._substitute_bounds(hint)
        return resolved

    @staticmethod
    def _collect_bindings(
        cls_: type,
        binding: dict[TypeVar, object],
        bindings: dict[type, dict[TypeVar, object]],
    ) -> None:
        """
        Collect what the TypeVars of a class and of its ancestors stand for.

        Parameters
        ----------
        cls_: type
            The class.
        binding: dict[TypeVar, object]
            What the TypeVars of `cls_` stand for.
        bindings: dict[type, dict[TypeVar, object]]
            The bindings by class, which this adds to. Where paths to one ancestor
            differ, one that binds a TypeVar is preferred to one that leaves it open.
        """
        known = bindings.setdefault(cls_, {})
        for parameter, argument in binding.items():
            if isinstance(known.get(parameter, parameter), TypeVar):
                known[parameter] = argument
        bases = cast(
            "tuple[object, ...]", cls_.__dict__.get("__orig_bases__", cls_.__bases__)
        )
        for base in bases:
            origin = cast(object, get_origin(base)) or base
            if origin is Generic or not isinstance(origin, type):
                continue
            parameters = cast(
                "tuple[TypeVar, ...]", getattr(origin, "__parameters__", ())
            )
            arguments = cast("tuple[object, ...]", get_args(base))
            TypeVarResolver._collect_bindings(
                origin,
                {
                    parameter: TypeVarResolver._substitute(argument, binding)
                    for parameter, argument in zip(parameters, arguments, strict=False)
                },
                bindings,
            )

    @staticmethod
    def _substitute(hint: object, binding: dict[TypeVar, object]) -> object:
        """
        Replace the TypeVars in a type hint, leaving those without a binding.

        Parameters
        ----------
        hint: object
            The type hint.
        binding: dict[TypeVar, object]
            What the TypeVars stand for.

        Returns
        -------
        object
            The type hint with the substitutions.
        """
        if isinstance(hint, TypeVar):
            return binding.get(hint, hint)
        parameters = cast("tuple[TypeVar, ...]", getattr(hint, "__parameters__", ()))
        # A class lists its own TypeVars, which a hint without [...] leaves open.
        if isinstance(hint, type) or not any(
            parameter in binding for parameter in parameters
        ):
            return hint
        # Hints with parameters are subscripted like a mapping, which no type describes.
        return cast("dict[object, object]", hint)[
            tuple(binding.get(parameter, parameter) for parameter in parameters)
        ]

    @staticmethod
    def _substitute_bounds(hint: object) -> object:
        """
        Replace the TypeVars left in a type hint by their bounds, or by object without one.

        Parameters
        ----------
        hint: object
            The type hint.

        Returns
        -------
        object
            The type hint without TypeVars.
        """
        left = cast(
            "tuple[object, ...]",
            (hint,)
            if isinstance(hint, TypeVar)
            else getattr(hint, "__parameters__", ()),
        )
        return TypeVarResolver._substitute(
            hint,
            {
                parameter: cast("object | None", parameter.__bound__) or object
                for parameter in left
                if isinstance(parameter, TypeVar)
            },
        )
